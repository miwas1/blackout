"""Record, rebuild, recover, judge.

  record   boot QNX with the data disk logged on the host, run the workload under the
           interposer
  rebuild  from the write log, materialise the disk as it would be after a power cut
           following each call, and de-duplicate identical states
  recover  boot a fresh QNX guest on each distinct state, check the filesystem, run the
           program's own recovery, then every rule
  judge    apply the power-cut model to decide which cuts break which rule

Beside that reconstruction there is the real thing: live_cut runs the workload again, stops
it at one call, kills QEMU, and recovers on the disk that was left. docs/DESIGN.md has the
whole picture.
"""
import json
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from . import disk, model, report, scenario, trace, wlog
from .guest import GUEST_BIN, GUEST_DIR, ROOT, Guest, GuestError, logged_disk, plain_disk

TAG = "@@BLACKOUT"
# Seconds a live cut waits when the periodic snapshot is meant to land first. The QNX
# documentation gives fs-qnx6's default snapshot period as 10 seconds.
SNAPSHOT_WAIT = 13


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


def _workload_script(scn, extra_env=""):
    """Guest script: format and mount the disk under test, run setup, make that state
    durable, then run the workload under libblackout.so with output and trace in run.out."""
    env = ("BLACKOUT_ROOT=%s BLACKOUT_MARKDEV=%s BLACKOUT_TRACE=%s/run.out %s"
           "LD_PRELOAD=%s/libblackout.so"
           % (scn.mount, disk.GUEST_MARKER_DEV, GUEST_DIR, extra_env + " " if extra_env else "",
              GUEST_BIN))
    return "\n".join([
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


def scenario_of(doc, out_dir):
    """The scenario a saved run was made from, with the files that were saved beside it."""
    s = doc["scenario"]
    files_dir = os.path.join(out_dir, "files")
    files = {}
    if os.path.isdir(files_dir):
        files = {name: os.path.join(files_dir, name) for name in sorted(os.listdir(files_dir))}
    rules = [scenario.Rule(r["name"], r["check"], r["after_ack"]) for r in s["rules"]]
    return scenario.Scenario(name=s["name"], workload=s["workload"], rules=rules,
                             source=s.get("source", ""), disk_mib=s["disk_mib"], mount=s["mount"],
                             setup=s["setup"], recover=s["recover"], acks=s["acks"], files=files)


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
        say("record: formatting fs-qnx6, running setup, then the workload under libblackout.so")
        _rc, output = guest.run_script("record.sh", _workload_script(scn))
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


def _recover_state(scn, run, image, state):
    """Boot a fresh guest on one disk image and collect the outcome of every rule."""
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(run)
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


def recover_one(scn, out_dir, image, sid):
    """Recover one rebuilt state."""
    return _recover_state(scn, os.path.join(out_dir, "recover", sid), image,
                          os.path.join(out_dir, "states", sid + ".raw"))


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


# ---------------------------------------------------------------- live power cut

def live_cut(scn, out_dir, image, after_call, wait_timer=False, say=print):
    """A real power cut. Nothing is forced and nothing is reconstructed.

    The workload runs under the interposer's cut mode, which stops the program right after
    call `after_call`. With wait_timer the guest is then left alone for longer than the
    filesystem's snapshot period, so the periodic snapshot lands on that point. QEMU is
    killed, and a fresh guest reports what is on the disk the cut left.
    """
    name = "after-%d%s" % (after_call, "-timer" if wait_timer else "")
    run = os.path.join(out_dir, "live", name)
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(run)
    data = os.path.join(run, "data.raw")
    disk.create(data, scn.disk_mib)
    say("live cut: running the workload on a fresh QNX guest, to be stopped after call %d"
        % after_call)
    guest = Guest(run, image, plain_disk(data)).start()
    reached = "WAIT"
    try:
        guest.push({**_target_tools(), **scn.files}, GUEST_BIN)
        guest.start_script("cut.sh", _workload_script(scn, "BLACKOUT_CUT_BEFORE=%d" % (after_call + 1)))
        probe = ("if grep -q 'E\tcut\t' %s/run.out 2>/dev/null; then echo PAUSED; "
                 "elif grep -q '%s workload' %s/cut.sh.out 2>/dev/null; then echo DONE; "
                 "else echo WAIT; fi" % (GUEST_DIR, TAG, GUEST_DIR))
        for _ in range(400):
            _rc, out = guest.run(probe)
            reached = out.decode("utf-8", "replace").strip()
            if reached in ("PAUSED", "DONE"):
                break
            time.sleep(0.3)
        if reached == "PAUSED":
            guest.fetch(GUEST_DIR + "/run.out", os.path.join(run, "run.out"))
            if wait_timer:
                say("live cut: leaving the guest alone for %d s so the periodic snapshot lands"
                    % SNAPSHOT_WAIT)
                time.sleep(SNAPSHOT_WAIT)
    finally:
        guest.kill()  # the power cut
    if reached != "PAUSED":
        raise PipelineError("live cut: the workload %s without reaching call %d"
                            % ("finished" if reached == "DONE" else "stalled", after_call + 1))
    say("live cut: QEMU killed; booting a fresh QNX guest on the disk it left")
    with open(os.path.join(run, "run.out"), "rb") as f:
        tr = trace.parse(f.read())
    result = _recover_state(scn, os.path.join(run, "recover"), image, data)
    result.update({"after_call": after_call, "waited_for_timer": wait_timer,
                   "program_output": tr.program_output()})
    return result


def live_plan(finding):
    """The live cut that would show a finding for real: (after_call, wait_timer), or None.

    An own-sync gap and a certain ack finding need no luck: cut right there. A timer gap needs
    the periodic snapshot to land first. An ack finding that depends on the timer would need
    the timer at one call and the cut at a later one; that is not attempted.
    """
    if finding["class"] == model.OWN_SYNC or (finding["class"] == model.ACKED and finding["certain"]):
        return finding["first_cut"], False
    if finding["class"] == model.TIMER:
        return finding["calls"][0], True
    return None


def _same_outcome(live, state, rules, exact):
    """Did a live cut and a rebuilt state give the same result? With exact, the recovery
    command and every check must also have printed the same text, not just agree on pass/fail."""
    for r in rules:
        a, b = live["rules"][r["name"]], state["rules"][r["name"]]
        if a["ok"] != b["ok"] or (exact and a["output"] != b["output"]):
            return False
    return not exact or live["recover"]["output"] == state["recover"]["output"]


def link_live(doc):
    """Attach to each finding what its live cut showed, if one has been run."""
    calls = doc["calls"]
    states = [doc["initial_state"]] + [c["state"] for c in calls]
    timeline = model.Model(len(calls), [c["k"] for c in calls if c["own_sync"]])
    rules = doc["scenario"]["rules"]
    done = {(c["after_call"], c["waited_for_timer"]): c for c in doc.get("live_cuts", [])}
    for cut in done.values():
        # Which reconstructed states does the observed outcome agree with, among those the
        # model allows for a cut at this point?
        t = cut["after_call"]
        cut["allowed_calls"] = [k for k in range(timeline.last_sync(t), t + 1) if states[k]]
        usable = [k for k in cut["allowed_calls"]
                  if cut["analysed"] and doc["states"][states[k]]["analysed"]]
        cut["match"] = "exact"
        cut["matching_calls"] = [k for k in usable
                                 if _same_outcome(cut, doc["states"][states[k]], rules, True)]
        if not cut["matching_calls"]:
            # Same verdicts but different wording: still agreement, of a weaker kind.
            cut["match"] = "verdicts"
            cut["matching_calls"] = [k for k in usable
                                     if _same_outcome(cut, doc["states"][states[k]], rules, False)]
    for f in doc["findings"]:
        plan = live_plan(f)
        cut = done.get(plan) if plan else None
        if not plan:
            f["live"] = None
            continue
        if not cut:
            f["live"] = {"status": "not run", "after_call": plan[0], "waited_for_timer": plan[1]}
            continue
        expected = f["calls"][0]
        if not cut["analysed"]:
            status = "not analysed"
        elif expected in cut["matching_calls"] or \
                any(states[k] == states[expected] for k in cut["matching_calls"]):
            status = "confirmed"
        elif cut["matching_calls"]:
            status = "other state"
        else:
            status = "unexpected"
        f["live"] = {"status": status, "after_call": plan[0], "waited_for_timer": plan[1],
                     "matching_calls": cut["matching_calls"]}


def _store_live(doc, result):
    cuts = [c for c in doc.get("live_cuts", [])
            if (c["after_call"], c["waited_for_timer"]) != (result["after_call"], result["waited_for_timer"])]
    cuts.append(result)
    doc["live_cuts"] = sorted(cuts, key=lambda c: (c["after_call"], c["waited_for_timer"]))


def cut(out_dir, image, after_call, wait_timer=False, say=print):
    """Run one live power cut against a saved run and add it to that run's reports."""
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    if not 0 <= after_call <= len(doc["calls"]):
        raise PipelineError("this run has calls 1 to %d; --after must be 0 to %d"
                            % (len(doc["calls"]), len(doc["calls"])))
    result = live_cut(scenario_of(doc, out_dir), out_dir, image, after_call, wait_timer, say)
    _store_live(doc, result)
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    return doc, result


def confirm(out_dir, image, jobs=2, say=print):
    """Run the live power cut for every finding that has one, and add them to the reports."""
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    judge_doc(doc)
    plans = []
    for f in doc["findings"]:
        plan = live_plan(f)
        if plan and plan not in plans:
            plans.append(plan)
    if not plans:
        say("confirm: no finding here has a live cut to run")
        return doc
    scn = scenario_of(doc, out_dir)
    say("confirm: %d live power cut(s) to run" % len(plans))
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        results = list(pool.map(lambda p: live_cut(scn, out_dir, image, p[0], p[1], say), plans))
    for result in results:
        _store_live(doc, result)
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    return doc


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
    doc.setdefault("live_cuts", [])
    link_live(doc)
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


def compare(dir_a, dir_b, out_path=None):
    """Write one page that shows two saved runs together, such as a buggy and a fixed build."""
    docs = []
    for d in (dir_a, dir_b):
        with open(os.path.join(d, "results.json")) as f:
            docs.append(judge_doc(json.load(f)))
    if out_path is None:
        out_path = os.path.join(os.path.dirname(os.path.abspath(dir_a.rstrip("/"))),
                                "compare-%s-and-%s.html" % (docs[0]["scenario"]["name"],
                                                            docs[1]["scenario"]["name"]))
    here = os.path.dirname(os.path.abspath(out_path))
    links = [os.path.relpath(os.path.join(os.path.abspath(d), "report.html"), here)
             for d in (dir_a, dir_b)]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report.render_compare(docs[0], docs[1], dir_a.rstrip("/"), dir_b.rstrip("/"),
                                      links[0], links[1]))
    return out_path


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

    files = scenario_of(doc, out_dir).files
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
