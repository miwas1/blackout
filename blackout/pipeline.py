"""Record, rebuild, recover, judge.

  record   boot QNX with the data disk logged on the host, run the workload under the
           interposer
  rebuild  from the write log, materialise the disk as it would be after a power cut
           following each call, and de-duplicate identical states
  recover  boot a fresh QNX guest on each distinct state, check the filesystem, run the
           program's own recovery, then every rule
  judge    apply the power-cut model to decide which cuts break which rule
"""
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import disk, model, report, scenario, trace, wlog
from .guest import GUEST_BIN, GUEST_DIR, ROOT, Guest, GuestError, logged_disk, plain_disk

TAG = "@@BLACKOUT"


class PipelineError(Exception):
    pass


def _target_tools():
    """Files every guest needs: our qcc-built tools, and mkqnx6fs from the QNX SDP."""
    build = os.environ.get("BLACKOUT_TARGET_BUILD") or os.path.join(ROOT, "build", "qnx-x86_64")
    tools = {name: os.path.join(build, name) for name in ("libblackout.so", "blackout-helper")}
    for name, path in tools.items():
        if not os.path.isfile(path):
            raise PipelineError("%s not found at %s; run 'make' with the QNX SDP environment "
                                "loaded" % (name, path))
    qnx_target = os.environ.get("QNX_TARGET") or os.path.expanduser("~/qnx800/target/qnx")
    mkfs = os.path.join(qnx_target, "x86_64", "sbin", "mkqnx6fs")
    if not os.path.isfile(mkfs):
        raise PipelineError("mkqnx6fs not found under %s; source qnxsdp-env.sh first" % qnx_target)
    tools["mkqnx6fs"] = mkfs
    return tools


def _statuses(output):
    """{tag: exit status} from the '@@BLACKOUT tag status' lines a guest script printed."""
    found = {}
    for line in output.decode("utf-8", "replace").splitlines():
        m = re.match(re.escape(TAG) + r" (\S+) (-?\d+)$", line.strip())
        if m:
            found[m.group(1)] = int(m.group(2))
    return found


def _sh_quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------- record

def record(scn, out_dir, image, say):
    rec = os.path.join(out_dir, "record")
    shutil.rmtree(rec, ignore_errors=True)
    os.makedirs(rec)
    base = os.path.join(rec, "base.raw")
    data = os.path.join(rec, "data.raw")
    log = os.path.join(rec, "data.log")
    layout = disk.create(base, scn.disk_mib)
    subprocess.run(["cp", "--sparse=always", base, data], check=True)
    with open(log, "wb") as f:
        f.truncate(max(4 * 1024 ** 3, 16 * scn.disk_mib * 1024 ** 2))  # sparse

    # Keep the scenario's files with the results, so a replay needs nothing else.
    files_dir = os.path.join(out_dir, "files")
    shutil.rmtree(files_dir, ignore_errors=True)
    os.makedirs(files_dir)
    for name, src in scn.files.items():
        shutil.copy(src, os.path.join(files_dir, name))

    say("record: booting QNX 8.0 with a %d MiB data disk logged on the host" % scn.disk_mib)
    guest = Guest(rec, image, logged_disk(data, log)).start()
    try:
        guest.push({**_target_tools(), **scn.files}, GUEST_BIN)
        env = ("BLACKOUT_ROOT=%s BLACKOUT_MARKDEV=%s BLACKOUT_TRACE=%s/run.out "
               "LD_PRELOAD=%s/libblackout.so"
               % (scn.mount, disk.GUEST_MARKER_DEV, GUEST_DIR, GUEST_BIN))
        script = "\n".join([
            "export PATH=%s:$PATH" % GUEST_BIN,
            "chmod +x %s/*" % GUEST_BIN,
            "cd %s || exit 97" % GUEST_DIR,
            "mkqnx6fs -q %s; echo '%s format '$?" % (disk.GUEST_FS_DEV, TAG),
            "mount -t qnx6 %s %s; echo '%s mount '$?" % (disk.GUEST_FS_DEV, scn.mount, TAG),
            "( %s ) > setup.out 2>&1; echo '%s setup '$?" % (scn.setup or "true", TAG),
            "blackout-helper settle %s %s; echo '%s settle '$?"
            % (scn.mount, disk.GUEST_MARKER_DEV, TAG),
            ": > run.out",
            "%s sh -c %s >> run.out 2>&1; echo '%s workload '$?"
            % (env, _sh_quote(scn.workload), TAG),
            ""])
        say("record: formatting fs-qnx6, running setup, then the workload under libblackout.so")
        _rc, output = guest.run_script("record.sh", script)
        status = _statuses(output)
        for step in ("format", "mount", "setup", "settle"):
            if status.get(step) != 0:
                raise PipelineError("record: step '%s' failed on the guest:\n%s"
                                    % (step, output.decode("utf-8", "replace")))
        if "workload" not in status:
            raise PipelineError("record: the workload did not finish:\n%s"
                                % output.decode("utf-8", "replace"))
        guest.fetch(GUEST_DIR + "/run.out", os.path.join(rec, "run.out"))
        guest.fetch(GUEST_DIR + "/setup.out", os.path.join(rec, "setup.out"))
    finally:
        guest.kill()
    return {"dir": rec, "base": base, "log": log, "layout": layout,
            "workload_status": status["workload"]}


# ---------------------------------------------------------------- rebuild

def rebuild(scn, out_dir, rec, say):
    with open(os.path.join(rec["dir"], "run.out"), "rb") as f:
        tr = trace.parse(f.read())
    layout = rec["layout"]
    rb = wlog.Rebuilder(rec["base"], rec["log"], layout)
    markers = wlog.find_markers(rec["log"], rb.entries, rb.sector_size, layout)
    if (0, 0) not in markers:
        raise PipelineError("rebuild: the marker for the initial state is not in the write log")

    # Where in the log each D(k) ends. Calls made under a hold have no marker of their own.
    positions = {0: markers[(0, 0)]}
    for call in tr.calls:
        index = markers.get((call.pid, call.seq))
        if index is not None:
            positions[call.k] = index

    states_dir = os.path.join(out_dir, "states")
    shutil.rmtree(states_dir, ignore_errors=True)
    os.makedirs(states_dir)
    states = [None] * (len(tr.calls) + 1)
    for k, index in sorted(positions.items(), key=lambda kv: kv[1]):
        rb.advance(index)
        sid = rb.state_id()[:12]
        states[k] = sid
        path = os.path.join(states_dir, sid + ".raw")
        if not os.path.exists(path):
            rb.materialise(path)
    flushes = sum(1 for e in rb.entries if e.is_flush)
    writes = sum(1 for e in rb.entries if e.nr_sectors)
    rb.close()
    distinct = len({s for s in states if s})
    say("rebuild: %d log entries (%d writes, %d flushes); %d disk states, %d distinct"
        % (len(rb.entries), writes, flushes, sum(1 for s in states if s), distinct))
    return tr, states, {"entries": len(rb.entries), "writes": writes, "flushes": flushes}


# ---------------------------------------------------------------- recover

def _recover_script(scn):
    lines = ["export PATH=%s:$PATH" % GUEST_BIN, "chmod +x %s/*" % GUEST_BIN,
             "cd %s || exit 97" % GUEST_DIR,
             "chkqnx6fs %s > chk.out 2>&1; echo '%s chk '$?" % (disk.GUEST_FS_DEV, TAG),
             "mount -t qnx6 %s %s > mount.out 2>&1; echo '%s mount '$?"
             % (disk.GUEST_FS_DEV, scn.mount, TAG),
             "( %s ) > recover.out 2>&1; echo '%s recover '$?" % (scn.recover or "true", TAG)]
    names = ["chk", "mount", "recover"]
    for i, rule in enumerate(scn.rules):
        lines.append("( %s ) > rule%d.out 2>&1; echo '%s rule%d '$?" % (rule.check, i, TAG, i))
        names.append("rule%d" % i)
    for name in names:
        lines.append("echo '%s-FILE %s'; cat %s.out" % (TAG, name, name))
    return "\n".join(lines) + "\n"


def _split_files(output):
    files, current = {}, None
    for line in output.decode("utf-8", "replace").splitlines():
        if line.startswith(TAG + "-FILE "):
            current = line.split(" ", 1)[1].strip()
            files[current] = []
        elif current is not None:
            files[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in files.items()}


def recover_one(scn, out_dir, image, sid):
    """Boot a fresh guest on one rebuilt state and collect the outcome of every rule."""
    run = os.path.join(out_dir, "recover", sid)
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(run)
    state = os.path.join(out_dir, "states", sid + ".raw")
    overlay = os.path.join(run, "state.qcow2")  # recovery may write; the state itself stays intact
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", state, "-F", "raw", overlay],
                   check=True)
    guest = Guest(run, image, plain_disk(overlay, "qcow2"), smp=1).start()
    try:
        guest.push(scn.files, GUEST_BIN)
        _rc, output = guest.run_script("recover.sh", _recover_script(scn))
    finally:
        guest.kill()
    status, files = _statuses(output), _split_files(output)
    result = {"analysed": status.get("chk") == 0 and status.get("mount") == 0,
              "chkqnx6fs": {"status": status.get("chk"), "output": files.get("chk", "")},
              "mount": {"status": status.get("mount"), "output": files.get("mount", "")},
              "recover": {"status": status.get("recover"), "output": files.get("recover", "")},
              "rules": {}}
    for i, rule in enumerate(scn.rules):
        rc = status.get("rule%d" % i)
        result["rules"][rule.name] = {"ok": rc == 0, "status": rc,
                                      "output": files.get("rule%d" % i, "")}
    os.remove(overlay)
    return result


def recover(scn, out_dir, image, states, jobs, say):
    distinct = []
    for sid in states:
        if sid and sid not in distinct:
            distinct.append(sid)
    say("recover: booting a fresh QNX guest on each of %d states, %d at a time"
        % (len(distinct), min(jobs, len(distinct))))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        outcomes = list(pool.map(lambda sid: recover_one(scn, out_dir, image, sid), distinct))
    return dict(zip(distinct, outcomes))


# ---------------------------------------------------------------- judge and report

def judge_doc(doc):
    """Apply the model to a results document, filling in its verdict. Needs no guest."""
    calls = doc["calls"]
    states = [doc["initial_state"]] + [c["state"] for c in calls]
    sync_points = [c["k"] for c in calls if c["own_sync"]]
    acks = {a["name"]: a["after_call"] for a in doc["acks"]}
    rules = [scenario.Rule(r["name"], r["check"], r["after_ack"]) for r in doc["scenario"]["rules"]]
    verdict = model.judge(len(calls), states, sync_points, acks, rules, doc["states"])
    timeline = model.Model(len(calls), sync_points)
    for rule in doc["scenario"]["rules"]:
        # The first k whose state the rule must hold on; None when its ack never went out.
        if not rule["after_ack"]:
            rule["applies_from"] = 0
        elif rule["after_ack"] in acks:
            rule["applies_from"] = timeline.last_sync(acks[rule["after_ack"]])
        else:
            rule["applies_from"] = None
    doc["not_analysed"] = sorted(sid for sid, r in doc["states"].items() if not r["analysed"])
    doc["pairs_checked"] = verdict.pairs_checked
    doc["pairs_unanalysed"] = verdict.pairs_unanalysed
    doc["findings"] = [f.to_json() for f in verdict.findings]
    doc["notes"] = verdict.notes
    return doc


def write_reports(doc, out_dir, shown_dir=None):
    """results.json, report.html and junit.xml. shown_dir is how replay commands name the run."""
    shown = shown_dir or out_dir
    doc["results_dir"] = shown
    with open(os.path.join(out_dir, "results.json"), "w") as f:
        json.dump(doc, f, indent=2)
    with open(os.path.join(out_dir, "report.html"), "w", encoding="utf-8") as f:
        f.write(report.render_html(doc, shown))
    with open(os.path.join(out_dir, "junit.xml"), "w", encoding="utf-8") as f:
        f.write(report.render_junit(doc, shown))


def run(scn, out_dir, image, jobs=4, say=print):
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    rec = record(scn, out_dir, image, say)
    tr, states, log_stats = rebuild(scn, out_dir, rec, say)
    results = recover(scn, out_dir, image, states, jobs, say)
    acks = tr.find_acks(scn.acks)
    doc = {
        "blackout": 1,
        "scenario": scn.to_json(),
        "target": {"os": "QNX 8.0", "arch": "x86_64", "filesystem": "fs-qnx6", "machine": "QEMU"},
        "workload_status": rec["workload_status"],
        "program_output": tr.program_output(),
        "calls": [{"k": c.k, "name": c.name, "detail": c.detail, "ret": c.ret, "errno": c.errno,
                   "own_sync": c.own_sync, "under_hold": c.held, "state": states[c.k]}
                  for c in tr.calls],
        "initial_state": states[0],
        "events": [{"after_call": e.after_call, "name": e.name, "detail": e.detail} for e in tr.events],
        "acks": [{"name": n, "after_call": t} for n, t in sorted(acks.items(), key=lambda kv: kv[1])],
        "write_log": log_stats,
        "states": results,
    }
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    return doc


def rereport(out_dir):
    """Judge a saved run again and rewrite its reports, without booting anything."""
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    return doc


def replay(out_dir, which, image, command=None, say=print):
    """Boot QNX on one rebuilt state and hand the user a shell on it."""
    out_dir = os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    scn = doc["scenario"]
    by_call = {0: doc["initial_state"], **{c["k"]: c["state"] for c in doc["calls"]}}
    sid = by_call.get(int(which)) if which.isdigit() else None
    if sid is None:
        matches = [s for s in doc["states"] if s.startswith(which)]
        if len(matches) != 1:
            raise PipelineError("no single state matches %r; use a call number or a state id" % which)
        sid = matches[0]

    files_dir = os.path.join(out_dir, "files")
    files = {name: os.path.join(files_dir, name) for name in sorted(os.listdir(files_dir))} \
        if os.path.isdir(files_dir) else {}
    run_dir = os.path.join(out_dir, "replay", sid)
    shutil.rmtree(run_dir, ignore_errors=True)
    os.makedirs(run_dir)
    overlay = os.path.join(run_dir, "state.qcow2")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b",
                    os.path.join(out_dir, "states", sid + ".raw"), "-F", "raw", overlay], check=True)
    say("replay: booting QNX 8.0 on state %s" % sid)
    guest = Guest(run_dir, image, plain_disk(overlay, "qcow2")).start()
    try:
        if files:
            guest.push(files, GUEST_BIN)
        guest.run("chmod +x %s/*; mount -t qnx6 %s %s" % (GUEST_BIN, disk.GUEST_FS_DEV, scn["mount"]))
        say("replay: the disk is mounted at %s, exactly as the power cut left it." % scn["mount"])
        if scn["recover"]:
            say("replay: recovery has NOT been run. The scenario's recovery command is:  %s"
                % scn["recover"])
        if command:
            rc, output = guest.run("cd %s; PATH=%s:$PATH; %s" % (scn["mount"], GUEST_BIN, command))
            print(output.decode("utf-8", "replace"), end="")
            return rc
        say("replay: leave the shell with 'exit'; nothing you do here changes the saved state.")
        guest.shell("cd %s; PATH=%s:$PATH exec sh -l" % (scn["mount"], GUEST_BIN))
    finally:
        guest.kill()
    return 0
