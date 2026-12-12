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
from collections import Counter
import fcntl
import grp
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager

from . import disk, evidence, model, report, scenario, trace, wlog
from .explain import ack_label, cut_timing
from .explain import problems as explain_problems
from .guest import GUEST_BIN, GUEST_DIR, ROOT, Guest, GuestError, GuestImage, logged_disk, plain_disk

TAG = "@@BLACKOUT"
# Seconds a live cut waits when the periodic snapshot is meant to land first. The QNX
# documentation gives fs-qnx6's default snapshot period as 10 seconds.
SNAPSHOT_WAIT = 13
TIMED_OUT = 124  # blackout-helper limit: the command did not finish in time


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


def _write_atomic(path, text):
    """Write UTF-8 text via a sibling temporary file, fsync, and atomic rename."""
    fd, tmp = tempfile.mkstemp(prefix=".blackout-", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        _unlink_quiet(tmp)


@contextmanager
def edit_run(path):
    if not os.path.isfile(os.path.join(path, "results.json")):
        raise PipelineError("saved run not found: %s" % path)
    with open(os.path.join(path, ".blackout-lock"), "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise PipelineError("another command is updating %s" % path) from exc
        yield


def _unlink_quiet(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _note_anomalies(out_dir, entries, say):
    if not entries:
        return
    path = os.path.join(ROOT, "NOTES", "anomalies.md")
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n" + "".join("- %s · %s\n" % (out_dir, entry) for entry in entries))
    say("Evidence needs investigation. Details in %s" % path)


def _workload_script(scn, extra_env=""):
    """Guest script: format and mount the disk under test, run setup, make that state
    durable, then run the workload under libblackout.so with output and trace in run.out."""
    qmount = _sh_quote(scn.mount)
    env = ("BLACKOUT_ROOT=%s BLACKOUT_MARKDEV=%s BLACKOUT_TRACE=%s/run.out %s"
           "LD_PRELOAD=%s/libblackout.so"
           % (qmount, disk.GUEST_MARKER_DEV, GUEST_DIR, extra_env + " " if extra_env else "",
              GUEST_BIN))
    return "\n".join([
        "export PATH=%s:$PATH" % GUEST_BIN,
        "chmod +x %s/*" % GUEST_BIN,
        "cd %s || exit 97" % GUEST_DIR,
        "mkqnx6fs -q %s; echo '%s format '$?" % (disk.GUEST_FS_DEV, TAG),
        "mount -t qnx6 %s %s; echo '%s mount '$?" % (disk.GUEST_FS_DEV, qmount, TAG),
        "( %s ) > setup.out 2>&1; echo '%s setup '$?" % (scn.setup or "true", TAG),
        "blackout-helper settle %s %s; echo '%s settle '$?"
        % (qmount, disk.GUEST_MARKER_DEV, TAG),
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
    rules = [scenario.Rule.from_json(r) for r in s["rules"]]
    retry_rules = [scenario.Rule.from_json(r) for r in s.get("retry_rules", [])]
    return scenario.Scenario(name=s["name"], workload=s["workload"], rules=rules,
                             source=s.get("source", ""), disk_mib=s["disk_mib"], mount=s["mount"],
                             setup=s["setup"], recover=s["recover"],
                             retry=s.get("retry", ""), retry_rules=retry_rules,
                             retry_statuses=s.get("retry_statuses", [0]),
                             timeout=s.get("timeout", 60),
                             acks=s["acks"], files=files)


def expand_rules(rules, acks):
    """Bind a reusable rule to each operation observed under its acknowledgment."""
    expanded = []
    for rule in rules:
        operations = [a["id"] for a in acks if a["name"] == rule.after_ack and "id" in a]
        if operations:
            expanded.extend(replace(rule, name="%s [id=%s]" % (rule.name, op), operation_id=op,
                                    template=rule.name) for op in operations)
        else:
            expanded.append(rule)
    if len({rule.name for rule in expanded}) != len(expanded):
        raise PipelineError("expanded rule names collide; give the scenario rules distinct names")
    return expanded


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
        rc, identity = guest.run("uname -s && uname -r && uname -m")
        identity = identity.decode("utf-8", "replace").splitlines()
        if rc or len(identity) != 3 or identity[0] != "QNX" or not identity[1].startswith("8.0"):
            raise PipelineError("record: could not verify QNX 8.0 guest identity")
        archived = {name: os.path.join(files_dir, name) for name in scn.files}
        guest.push({**_target_tools(), **archived}, GUEST_BIN)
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
        _unlink_quiet(os.path.join(rec, "sys.qcow2"))
    return {"dir": rec, "base": base, "log": log, "layout": layout,
            "workload_status": status["workload"], "identity": identity}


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
    released = {}
    for event in tr.events:
        match = re.search(r" settles=(\d+)$", event.detail) if event.name == "release" else None
        if match:
            released[(event.pid, int(match[1]))] = event.flags
    issues = {}
    # Each release settles the *last* pending call from that process. Earlier
    # calls in the same hold legitimately have no recoverable snapshot.
    pending = {}
    for call in tr.calls:
        if call.held:
            pending[call.pid] = call.k
            if (call.pid, call.seq) in released:
                pending.pop(call.pid)
    for k in pending.values():
        issues[k] = "held writes have no observed release before process exit"
    for call in tr.calls:
        key = (call.pid, call.seq)
        if call.held and key not in released:
            continue
        index = markers.get(key)
        flags = released.get(key, call.flags)
        if "f" in flags or "m" in flags or index is None:
            issues[call.k] = ("forced snapshot failed" if "f" in flags
                              else "snapshot marker missing or could not be written")
        else:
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
    return tr, states, {"entries": len(rb.entries), "writes": writes, "flushes": flushes}, issues


# ---------------------------------------------------------------- recover

def _limited(scn, command):
    """A guest command line that gives `command` the scenario's time limit."""
    return "blackout-helper limit %d sh -c %s" % (scn.timeout, _sh_quote(command))


def _recover_script(scn, rules=None, run_retry=False):
    """Check and mount the disk, then only if both succeed run recover, rules, and optional retry.

    The recovery command, each check and the retry run under blackout-helper's time limit,
    so one that never returns ends with status TIMED_OUT instead of hanging the guest."""
    active_rules = scn.rules if rules is None else rules
    qmount = _sh_quote(scn.mount)
    lines = [
        "export PATH=%s:$PATH" % GUEST_BIN,
        "chmod +x %s/*" % GUEST_BIN,
        "cd %s || exit 97" % GUEST_DIR,
        ": > chk.out; : > mount.out; : > recover.out",
    ]
    names = ["chk", "mount", "recover"]
    for i in range(len(active_rules)):
        lines.append(": > rule%d.out" % i)
        names.append("rule%d" % i)
    if run_retry and scn.retry:
        lines.append(": > retry.out")
        names.append("retry")
    lines.extend([
        "chkqnx6fs %s > chk.out 2>&1; chk_rc=$?; echo '%s chk '$chk_rc" % (disk.GUEST_FS_DEV, TAG),
        "if [ $chk_rc -eq 0 ]; then",
        "  mount -t qnx6 %s %s > mount.out 2>&1; mnt_rc=$?; echo '%s mount '$mnt_rc"
        % (disk.GUEST_FS_DEV, qmount, TAG),
        "  if [ $mnt_rc -eq 0 ]; then",
        "    %s > recover.out 2>&1; rec_rc=$?; echo '%s recover '$rec_rc"
        % (_limited(scn, scn.recover or "true"), TAG),
        "    if [ $rec_rc -eq 0 ]; then",
        "      :",
    ])
    for i, rule in enumerate(active_rules):
        command = rule.check
        if rule.operation_id is not None:
            command = "export BLACKOUT_ACK_ID=%s; %s" % (_sh_quote(rule.operation_id), command)
        lines.append("    %s > rule%d.out 2>&1; echo '%s rule%d '$?" % (_limited(scn, command), i, TAG, i))
    if run_retry and scn.retry:
        lines.append("    %s > retry.out 2>&1; echo '%s retry '$?" % (_limited(scn, scn.retry), TAG))
    lines.extend([
        "    fi",
        "  fi",
        "fi",
    ])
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


def _parse_recovery_outcome(scn, output, rules=None):
    active_rules = scn.rules if rules is None else rules
    status, files = _statuses(output), _split_files(output)
    chk_rc = status.get("chk")
    mnt_rc = status.get("mount")
    rec_rc = status.get("recover")
    reasons = []
    # A recovery that never returns is a failure of the program, not a state we could not
    # look at: every rule is reported as broken on that disk.
    stuck = chk_rc == 0 and mnt_rc == 0 and rec_rc == TIMED_OUT
    if chk_rc != 0:
        reasons.append("chkqnx6fs failed (status %s)" % chk_rc)
    elif mnt_rc != 0:
        reasons.append("mount failed (status %s)" % mnt_rc)
    elif not stuck:
        if scn.recover and rec_rc != 0:
            reasons.append("recover command failed (status %s)" % rec_rc)
        for i, rule in enumerate(active_rules):
            rc = status.get("rule%d" % i)
            if rc is None:
                reasons.append("rule %r did not finish" % rule.name)
            elif rc >= 126:
                reasons.append("rule %r could not run (status %d)" % (rule.name, rc))
    result = {"analysed": not reasons,
              "chkqnx6fs": {"status": chk_rc, "output": files.get("chk", "")},
              "mount": {"status": mnt_rc, "output": files.get("mount", "")},
              "recover": {"status": rec_rc, "output": files.get("recover", "")},
              "rules": {}}
    if reasons:
        result["unanalysed_reason"] = "; ".join(reasons)
    for i, rule in enumerate(active_rules):
        rc = status.get("rule%d" % i)
        result["rules"][rule.name] = {"ok": rc == 0, "status": rc,
                                      "output": files.get("rule%d" % i, "")}
        if stuck:
            result["rules"][rule.name] = {
                "ok": False, "status": TIMED_OUT,
                "output": "the recovery command did not finish within %d seconds, so this check was not run"
                          % scn.timeout}
    return result, status, files


def _script_timeout(scn, commands):
    """How long the host waits for a recovery script: every command's limit, plus slack."""
    return 120 + scn.timeout * commands


def _guest_ready(run, image, disk_args, scn):
    """A booted guest with the scenario's files and Blackout's own tools on it.

    Booting a guest or copying files to it fails now and then for reasons that have nothing
    to do with the disk under test (a slow start, an SSH connection that times out). One
    such failure used to end the whole run, so it is tried a second time before giving up."""
    for attempt in (1, 2):
        guest = Guest(run, image, disk_args, smp=1)
        try:
            guest.start()
            guest.push({**_target_tools(), **scn.files}, GUEST_BIN)
            return guest
        except GuestError:
            guest.kill()
            _unlink_quiet(os.path.join(run, "sys.qcow2"))
            if attempt == 2:
                raise


def _recover_state(scn, run, image, state, do_retry=True):
    """Boot a fresh guest on one disk image and collect the outcome of every rule."""
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(run)
    overlay = os.path.join(run, "state.qcow2")  # recovery may write; the state itself stays intact
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", state, "-F", "raw", overlay],
                   check=True)
    try:
        guest = _guest_ready(run, image, plain_disk(overlay, "qcow2"), scn)
        try:
            _rc, output = guest.run_script("recover.sh",
                                           _recover_script(scn, run_retry=bool(do_retry and scn.retry)),
                                           timeout=_script_timeout(scn, len(scn.rules) + 2))
        finally:
            guest.kill()
            _unlink_quiet(os.path.join(run, "sys.qcow2"))
        result, status, files = _parse_recovery_outcome(scn, output)
        if do_retry and scn.retry and result["analysed"]:
            retry_command = {"status": status.get("retry"), "output": files.get("retry", "")}
            if retry_command["status"] not in scn.retry_statuses:
                result["retry"] = {"analysed": False, "retry_command": retry_command,
                                   "unanalysed_reason": "retry exit status was outside the accepted codes"}
                return result
            # Cold-boot a second fresh guest on the post-retry overlay to verify durability.
            retry_run = os.path.join(run, "retry")
            os.makedirs(retry_run, exist_ok=True)
            retry_guest = _guest_ready(retry_run, image, plain_disk(overlay, "qcow2"), scn)
            try:
                _rrc, rout = retry_guest.run_script(
                    "retry_check.sh", _recover_script(scn, rules=scn.retry_rules, run_retry=False),
                    timeout=_script_timeout(scn, len(scn.retry_rules) + 1))
            finally:
                retry_guest.kill()
                _unlink_quiet(os.path.join(retry_run, "sys.qcow2"))
            retry_res, _, _ = _parse_recovery_outcome(scn, rout, rules=scn.retry_rules)
            retry_res["command"] = scn.retry
            retry_res["retry_command"] = retry_command
            result["retry"] = retry_res
        return result
    finally:
        _unlink_quiet(overlay)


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

def _wait_for_boundary(guest, run, script, event):
    probe = ("if grep -q 'E\t%s\t' %s/run.out 2>/dev/null; then echo PAUSED; "
             "elif grep -q '%s workload' %s/%s.out 2>/dev/null; then echo DONE; "
             "else echo WAIT; fi" % (event, GUEST_DIR, TAG, GUEST_DIR, script))
    for _ in range(400):
        try:
            rc, out = guest.run(probe, timeout=10)
        except subprocess.TimeoutExpired:
            continue
        reached = out.decode("utf-8", "replace").strip()
        if rc == 0 and reached in ("PAUSED", "DONE"):
            break
        time.sleep(0.3)
    else:
        raise PipelineError("guest stalled while waiting for a cut")
    local = os.path.join(run, "run.out")
    guest.fetch(GUEST_DIR + "/run.out", local)
    with open(local, "rb") as f:
        return reached, trace.parse(f.read())


def _stop_for_cut(guest, run, script, after_call, wait_timer, say):
    reached, tr = _wait_for_boundary(guest, run, script, "cut")
    if after_call is not None:
        # The interposer stops whichever process is about to make call after_call + 1. If
        # there is no such call, nothing is stopped and the workload runs to its end: that
        # is the cut after the last call, taken the moment the workload has returned.
        stopped = reached == "PAUSED" and any(e.name == "cut" for e in tr.events)
        if len(tr.calls) != after_call or not (stopped or reached == "DONE"):
            raise PipelineError("cut after call %d was not reached (trace has %d calls)"
                                % (after_call, len(tr.calls)))
        if wait_timer:
            say("live cut: waiting for the periodic snapshot")
            time.sleep(SNAPSHOT_WAIT)
    return tr


def _check_live_trace(doc, tr, after_call):
    """Require the same prefix, ignoring volatile process IDs, descriptors and marker flags."""
    def signature(name, detail, ret, errno, held, own_sync):
        size = ret if name in ("write", "pwrite", "writev") else None
        return name, detail, ret < 0, errno if ret < 0 else 0, size, held, own_sync

    if len(tr.calls) != after_call or after_call > len(doc["calls"]):
        raise PipelineError("live workload changed length before the requested boundary")
    for c, saved in zip(tr.calls, doc["calls"]):
        if signature(c.name, c.detail, c.ret, c.errno, c.held, c.own_sync) != signature(
                saved["name"], saved["detail"], saved["ret"], saved["errno"],
                saved["under_hold"], saved["own_sync"]):
            raise PipelineError("live workload diverged at call %d, cannot attach this cut" % c.k)
    # Release sequence numbers change when a staged pause adds trace events.
    events = ("hold", "release", "mmap")
    expected = [(e["after_call"], e["name"], e["detail"].split(" settles=")[0])
                for e in doc.get("events", []) if e["name"] in events and e["after_call"] <= after_call]
    actual = [(e.after_call, e.name, e.detail.split(" settles=")[0]) for e in tr.events if e.name in events]
    if expected != actual:
        raise PipelineError("live workload has different snapshot holds or mappings")


def _verify_inputs(doc, scn, image):
    recorded = doc.get("provenance")
    if recorded and (recorded["files"] != evidence.inputs(scn.files) or
                     recorded["guest"] != evidence.guest_inputs(image, _target_tools())):
        raise PipelineError("guest, tools or archived files changed since this recording")


def live_cut(scn, out_dir, image, after_call, wait_timer=False, say=print, *, snapshot_after=None, recorded=None):
    """A real power cut. Nothing is forced and nothing is reconstructed.

    The workload runs under the interposer's cut mode, which stops the process that is about
    to make call `after_call` + 1. For a cut after the last call nothing is stopped; the
    workload finishes, with whatever it says on the way out, and the cut comes then. With
    wait_timer the guest is then left alone for longer than the filesystem's snapshot period,
    so the periodic snapshot can land on that point. With snapshot_after, pause earlier,
    wait for Power-Safe to become clean, then resume to the final cut boundary.
    """
    name = "after-%d%s" % (after_call, "-timer" if wait_timer else "")
    if snapshot_after is not None:
        name += "-snapshot-at-%d" % snapshot_after
    run = os.path.join(out_dir, "live", name)
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(run)
    data = os.path.join(run, "data.raw")
    disk.create(data, scn.disk_mib)
    say("live cut: running the workload on a fresh QNX guest, to be stopped after call %d"
        % after_call)
    guest = Guest(run, image, plain_disk(data)).start()
    try:
        guest.push({**_target_tools(), **scn.files}, GUEST_BIN)
        env = "BLACKOUT_CUT_BEFORE=%d" % (after_call + 1)
        if snapshot_after is not None:
            resume_file = "%s/.snapshot-resume-%s" % (GUEST_DIR, os.urandom(8).hex())
            env += " BLACKOUT_SNAPSHOT_BEFORE=%d BLACKOUT_SNAPSHOT_RESUME=%s" % (
                snapshot_after + 1, resume_file)
        guest.start_script("cut.sh", _workload_script(scn, env))
        if snapshot_after is not None:
            reached, paused = _wait_for_boundary(guest, run, "cut.sh", "snapshot_pause")
            if reached != "PAUSED" or len(paused.calls) != snapshot_after:
                raise PipelineError("snapshot pause after call %d was not reached" % snapshot_after)
            say("live cut: waiting for Power-Safe to commit the state after call %d" % snapshot_after)
            rc, out = guest.run("%s/blackout-helper wait-snapshot %s %d && : > %s" % (
                GUEST_BIN, _sh_quote(scn.mount), SNAPSHOT_WAIT, resume_file), timeout=SNAPSHOT_WAIT + 10)
            if rc:
                raise PipelineError("could not stage the snapshot after call %d: %s" % (
                    snapshot_after, out.decode("utf-8", "replace").strip()))
        tr = _stop_for_cut(guest, run, "cut.sh", after_call, wait_timer, say)
        if snapshot_after is not None and not any(
                e.name == "snapshot_resume" and e.after_call == snapshot_after for e in tr.events):
            raise PipelineError("workload did not resume from the snapshot pause after call %d" % snapshot_after)
    finally:
        guest.kill()  # the power cut
        _unlink_quiet(os.path.join(run, "sys.qcow2"))
    if recorded is not None:
        _check_live_trace(recorded, tr, after_call)
    say("live cut: QEMU killed; booting a fresh QNX guest on the disk it left")
    result = _recover_state(scn, os.path.join(run, "recover"), image, data, do_retry=False)
    result.update({"after_call": after_call, "waited_for_timer": wait_timer,
                   "program_output": tr.program_output(), "acks": tr.acknowledgments(scn.acks)})
    if snapshot_after is not None:
        result["snapshot_after"] = snapshot_after
    return result


def live_plan(finding):
    """The live cut plan: (after_call, wait_here, snapshot_after), or None."""
    if finding["class"] == model.OWN_SYNC or (finding["class"] == model.ACKED and finding["certain"]):
        return finding["first_cut"], False, None
    if finding["class"] in (model.ACKED, model.TIMER):
        k = finding["calls"][0]
        t = finding["first_cut"] if finding["class"] == model.ACKED else k
        return (t, False, k) if k < t else (t, True, None)
    return None


def _live_key(cut):
    return cut["after_call"], cut["waited_for_timer"], cut.get("snapshot_after")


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
    done = {_live_key(c): c for c in doc.get("live_cuts", [])}
    observed = {}
    for plan, cut in done.items():
        # Which reconstructed states does the observed outcome agree with, among those the
        # model allows for a cut at this point?
        t = cut["after_call"]
        acks = cut.get("acks")
        if acks is None:  # older runs kept the output captured before the cut
            patterns = doc["scenario"].get("acks", {})
            acks = trace.Trace([], [], [trace.Output(t, cut.get("program_output", ""))]).acknowledgments(patterns)
        expected = {model.ack_key(a["name"], a.get("id")): ack_label(a)
                    for a in doc["acks"] if a["after_call"] <= t}
        actual = {model.ack_key(a["name"], a.get("id")): ack_label(a)
                  for a in acks if a["after_call"] <= t}
        observed[plan] = set(actual)
        cut["ack_differences"] = (
            sorted("missing " + expected[key] for key in expected.keys() - actual.keys())
            + sorted("unexpected " + actual[key] for key in actual.keys() - expected.keys()))
        earliest = max(timeline.last_sync(t), cut.get("snapshot_after", 0))
        cut["allowed_calls"] = [k for k in range(earliest, t + 1) if states[k]]
        usable = [k for k in range(timeline.last_sync(t), t + 1)
                  if states[k] and cut["analysed"] and doc["states"][states[k]]["analysed"]]
        cut["match"] = "exact"
        exact_calls = [k for k in usable if _same_outcome(cut, doc["states"][states[k]], rules, True)]
        cut["matching_calls"] = [k for k in exact_calls if k >= earliest]
        if not exact_calls:
            # Same verdicts but different wording: still agreement, of a weaker kind.
            cut["match"] = "verdicts"
            cut["matching_calls"] = [k for k in usable
                                     if k >= earliest and _same_outcome(cut, doc["states"][states[k]], rules, False)]
    for f in doc["findings"]:
        plan = live_plan(f)
        cut = done.get(plan) if plan else None
        if not plan:
            f["live"] = None
            continue
        t, wait, snapshot = plan
        f["live"] = {"status": "not run", "after_call": t, "waited_for_timer": wait}
        if snapshot is not None:
            f["live"]["snapshot_after"] = snapshot
        if not cut:
            continue
        expected = f["calls"][0]
        if not cut["analysed"]:
            status = "not analysed"
        elif f.get("ack") and model.ack_key(f["ack"], f.get("operation_id")) not in observed[plan]:
            status = "ack missing"
        elif expected in cut["matching_calls"] or \
                any(states[k] == states[expected] for k in cut["matching_calls"]):
            status = "confirmed"
        elif cut["matching_calls"]:
            status = "other state"
        else:
            status = "unexpected"
        f["live"].update(status=status, matching_calls=cut["matching_calls"], match=cut["match"],
                         compatible_images=len({states[k] for k in cut["matching_calls"]}))


def _store_live(doc, result):
    cuts = [c for c in doc.get("live_cuts", []) if _live_key(c) != _live_key(result)]
    cuts.append(result)
    doc["live_cuts"] = sorted(cuts, key=lambda c: (c["after_call"], c["waited_for_timer"],
                                                  c.get("snapshot_after", -1)))


def _live_anomalies(result):
    label = "Live cut after call %d%s" % (result["after_call"], cut_timing(result))
    if not result["analysed"]:
        return ["%s · %s" % (label, result.get("unanalysed_reason", "evidence unavailable"))]
    if not result["matching_calls"]:
        return ["%s · observed output and verdicts match none of the allowed states." % label]
    return []


def cut(out_dir, image, after_call, wait_timer=False, say=print, *, snapshot_after=None):
    """Run one live power cut against a saved run and add it to that run's reports."""
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = json.load(f)
    if not 0 <= after_call <= len(doc["calls"]):
        raise PipelineError("this run has calls 1 to %d; --after must be 0 to %d"
                            % (len(doc["calls"]), len(doc["calls"])))
    if snapshot_after is not None and not 1 <= snapshot_after < after_call:
        raise PipelineError("--snapshot-after must be at least 1 and less than --after")
    if snapshot_after is not None and wait_timer:
        raise PipelineError("choose either --wait or --snapshot-after")
    scn = scenario_of(doc, out_dir)
    _verify_inputs(doc, scn, image)
    result = live_cut(scn, out_dir, image, after_call, wait_timer, say,
                      snapshot_after=snapshot_after, recorded=doc)
    _store_live(doc, result)
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    _note_anomalies(out_dir, _live_anomalies(result), say)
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
    _verify_inputs(doc, scn, image)
    say("confirm: %d live power cut(s) to run" % len(plans))
    failures = []
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = {pool.submit(live_cut, scn, out_dir, image, k, wait, say,
                               snapshot_after=snapshot, recorded=doc): (k, wait, snapshot) for k, wait, snapshot in plans}
        for future in as_completed(futures):
            try:
                result = future.result()
            except (PipelineError, GuestError, OSError, ValueError, subprocess.SubprocessError) as exc:
                k, _, snapshot = futures[future]
                label = "call %d" % k
                if snapshot is not None:
                    label += " with snapshot after call %d" % snapshot
                failures.append("%s: %s" % (label, exc))
                continue
            _store_live(doc, result)
            judge_doc(doc)
            write_reports(doc, out_dir, shown_dir)
            _note_anomalies(out_dir, _live_anomalies(result), say)
    if failures:
        raise PipelineError("some live cuts could not run: " + ", ".join(failures))
    return doc


def applicable_rules(scn, acks, cut_after):
    observed = {model.ack_key(a["name"], a.get("id"))
                for a in acks if a["after_call"] <= cut_after}
    return [rule for rule in scn.rules if not rule.after_ack
            or model.ack_key(rule.after_ack, rule.operation_id) in observed]


def recovery_cut(out_dir, image, state_after, recovery_after=None, workload_cut=None,
                 wait_timer=False, say=print):
    """Start recovery from one rebuilt state, and optionally kill its VM at a traced call."""
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    with open(os.path.join(out_dir, "results.json")) as f:
        doc = judge_doc(json.load(f))
    scn = scenario_of(doc, out_dir)
    _verify_inputs(doc, scn, image)
    if not scn.recover:
        raise PipelineError("this scenario needs a recovery command")
    calls = doc["calls"]
    timeline = model.Model(len(calls), [c["k"] for c in calls if c["own_sync"]])
    workload_cut = state_after if workload_cut is None else workload_cut
    if not 0 <= state_after <= workload_cut <= len(calls) or timeline.last_sync(workload_cut) > state_after:
        raise PipelineError("the selected disk state is unreachable at that workload cut")
    sid = calls[state_after - 1]["state"] if state_after else doc["initial_state"]
    if not sid or not doc["states"][sid]["analysed"]:
        raise PipelineError("the selected disk state must have been analysed")
    if recovery_after is not None and recovery_after < 0:
        raise PipelineError("the recovery cut must be after call 0 or later")

    root = os.path.join(out_dir, "recovery-cuts")
    os.makedirs(root, exist_ok=True)
    run = tempfile.mkdtemp(prefix="trial-", dir=root)
    data = os.path.join(run, "data.raw")
    subprocess.run(["cp", "--sparse=always", os.path.join(out_dir, "states", sid + ".raw"),
                    data], check=True)
    guest = Guest(run, image, plain_disk(data), smp=1).start()
    try:
        guest.push({**_target_tools(), **scn.files}, GUEST_BIN)
        rc, output = guest.run("chmod +x %s/* && chkqnx6fs %s && mount -t qnx6 %s %s"
                               % (GUEST_BIN, disk.GUEST_FS_DEV, disk.GUEST_FS_DEV,
                                  _sh_quote(scn.mount)))
        if rc:
            raise PipelineError("could not mount the state for recovery: " + output.decode(errors="replace"))
        stop = 2147483647 if recovery_after is None else recovery_after + 1
        script = ("cd %s || exit 97\nexport PATH=%s:$PATH\n"
                  "BLACKOUT_ROOT=%s BLACKOUT_TRACE=%s/run.out BLACKOUT_CUT_BEFORE=%d "
                  "LD_PRELOAD=%s/libblackout.so sh -c %s > run.out 2>&1\n"
                  "echo '%s workload '$?\n") % (
                      GUEST_DIR, GUEST_BIN, _sh_quote(scn.mount), GUEST_DIR, stop,
                      GUEST_BIN, _sh_quote(scn.recover), TAG)
        guest.start_script("recovery.sh", script)
        tr = _stop_for_cut(guest, run, "recovery.sh", recovery_after, wait_timer, say)
        if recovery_after is None:
            _, output = guest.run("cat %s/recovery.sh.out" % GUEST_DIR)
            if _statuses(output).get("workload") != 0:
                raise PipelineError("tracing the recovery command failed: " + tr.program_output())
    finally:
        guest.kill()
        _unlink_quiet(os.path.join(run, "sys.qcow2"))
        if recovery_after is None:
            _unlink_quiet(data)
    if recovery_after is None:
        return doc, tr

    checked = replace(scn, rules=applicable_rules(scn, doc["acks"], workload_cut))
    result = _recover_state(checked, os.path.join(run, "reboot"), image, data, do_retry=False)
    result.update({"trial": os.path.basename(run), "state_after": state_after, "workload_cut": workload_cut,
                   "recovery_after": recovery_after, "waited_for_timer": wait_timer,
                   "interrupted_recovery": tr.program_output()})
    result["violations"] = [
        {"rule": rule.name, "rule_template": rule.template, "operation_id": rule.operation_id}
        for rule in checked.rules if result["analysed"] and not result["rules"][rule.name]["ok"]]
    doc.setdefault("recovery_cuts", []).append(result)
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    if result["chkqnx6fs"]["status"] not in (0, None):
        _note_anomalies(out_dir, ["Recovery cut %s · %s" % (result["trial"], result["unanalysed_reason"])], say)
    return doc, result


# ---------------------------------------------------------------- judge and report

def judge_doc(doc):
    """Apply the model to a results document, filling in its verdict. Needs no guest."""
    calls = doc["calls"]
    states = [doc["initial_state"]] + [c["state"] for c in calls]
    sync_points = [c["k"] for c in calls if c["own_sync"]]
    acks = {model.ack_key(a["name"], a.get("id")): a["after_call"] for a in doc["acks"]}
    rules = [scenario.Rule.from_json(r) for r in doc["scenario"]["rules"]]
    retry_rules = [scenario.Rule.from_json(r) for r in doc["scenario"].get("retry_rules", [])]
    released = {e["after_call"] for e in doc.get("events", [])
                if e["name"] == "release" and " settles=" in e["detail"]}
    missing = {c["k"]: c.get("snapshot_error") or "snapshot marker missing"
               for c in calls if c.get("snapshot_error") or
               (c["state"] is None and (not c.get("under_hold") or c["k"] in released))}
    # Also protect reports and CI gate comparisons of older saved runs.
    for i, call in enumerate(calls):
        if (call.get("under_hold") and not call["state"] and
                (i + 1 == len(calls) or not calls[i + 1].get("under_hold"))):
            missing.setdefault(call["k"], "held writes have no observed release before process exit")
    verdict = model.judge(len(calls), states, sync_points, acks, rules, doc["states"],
                          workload_status=doc.get("workload_status", 0),
                          retry_rules=retry_rules or None,
                          retry_statuses=doc["scenario"].get("retry_statuses", [0]),
                          missing_snapshots=missing)
    timeline = model.Model(len(calls), sync_points)
    for rule in doc["scenario"]["rules"]:
        # The first k whose state the rule must hold on; None when its ack never went out.
        if not rule["after_ack"]:
            rule["applies_from"] = 0
        else:
            ack = acks.get(model.ack_key(rule["after_ack"], rule.get("operation_id")))
            rule["applies_from"] = timeline.last_sync(ack) if ack is not None else None
    doc["not_analysed"] = sorted(sid for sid, r in doc["states"].items() if not r["analysed"])
    doc["pairs_checked"] = verdict.pairs_checked
    doc["pairs_unanalysed"] = verdict.pairs_unanalysed
    doc["findings"] = [f.to_json() for f in verdict.findings]
    doc["notes"] = verdict.notes
    doc["missing_snapshots"] = [{"call": k, "reason": reason} for k, reason in sorted(missing.items())]
    doc["incomplete"] = verdict.incomplete + [
        "Call %d could not be reconstructed (%s)." % (k, reason) for k, reason in sorted(missing.items())]
    if not calls:
        doc["incomplete"].append("No file-changing calls captured. Verify a dynamically linked writer, "
                                 "the mount path and LD_PRELOAD before relying on this run.")
    mmap_events = [e for e in doc.get("events", []) if e["name"] == "mmap"]
    if mmap_events:
        paths = []
        for e in mmap_events:
            target = (e.get("detail") or "").split(" ", 1)[0]
            if target and target not in paths:
                paths.append(target)
        suffix = " (%s)" % ", ".join(paths) if paths else ""
        doc["incomplete"].append(
            "Writes through a shared memory map are not seen%s; Blackout cannot declare this run clean."
            % suffix)
    doc.setdefault("live_cuts", [])
    link_live(doc)
    doc["problems"] = explain_problems(doc)
    for cut in doc["live_cuts"]:
        if not cut["analysed"] or not cut["matching_calls"]:
            doc["incomplete"].append("Live cut after call %d%s lacks a matching analysed state."
                                     % (cut["after_call"], cut_timing(cut)))
        if cut["ack_differences"]:
            doc["incomplete"].append("Live cut after call %d observed different acknowledgments (%s)."
                                     % (cut["after_call"], ", ".join(cut["ack_differences"])))
    for cut in doc.get("recovery_cuts", []):
        if not cut["analysed"]:
            doc["incomplete"].append("Recovery cut %s could not be analysed (%s)."
                                     % (cut["trial"], cut.get("unanalysed_reason", "unknown cause")))
    return doc


def write_reports(doc, out_dir, shown_dir=None):
    """results.json, report.html and junit.xml. shown_dir is how replay commands name the run."""
    shown = os.fspath(shown_dir or out_dir)
    doc["results_dir"] = shown
    _write_atomic(os.path.join(out_dir, "results.json"), json.dumps(doc, indent=2) + "\n")
    _write_atomic(os.path.join(out_dir, "report.html"), report.render_html(doc, shown))
    _write_atomic(os.path.join(out_dir, "junit.xml"), report.render_junit(doc, shown))


def run(scn, out_dir, image, jobs=4, say=print):
    shown_dir, out_dir = out_dir, os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    if os.listdir(out_dir):
        raise PipelineError("output directory already contains files: %s" % shown_dir)
    # Claim even a caller-provided empty directory before writing any artifacts.
    try:
        with open(os.path.join(out_dir, ".blackout-run"), "x"):
            pass
    except FileExistsError as exc:
        raise PipelineError("another run already claimed %s" % shown_dir) from exc
    rec = record(scn, out_dir, image, say)
    tr, states, log_stats, issues = rebuild(scn, out_dir, rec, say)
    acks = tr.acknowledgments(scn.acks)
    rule_templates = [rule.to_json() for rule in scn.rules]
    scn = replace(scn, rules=expand_rules(scn.rules, acks), files={
        name: os.path.join(out_dir, "files", name) for name in scn.files})
    results = recover(scn, out_dir, image, states, jobs, say)
    system, release, machine = rec["identity"]
    doc = {
        "blackout": 2,
        "provenance": evidence.provenance(scn, image, _target_tools(), scn.files),
        "scenario": scn.to_json(),
        "rule_templates": rule_templates,
        "target": {"os": system + " " + release, "arch": machine, "filesystem": "fs-qnx6", "machine": "QEMU"},
        "workload_status": rec["workload_status"],
        "program_output": tr.program_output(),
        "calls": [{"k": c.k, "name": c.name, "detail": c.detail, "ret": c.ret, "errno": c.errno,
                   "own_sync": c.own_sync, "under_hold": c.held, "state": states[c.k],
                   **({"snapshot_error": issues[c.k]} if c.k in issues else {})}
                  for c in tr.calls],
        "initial_state": states[0],
        "events": [{"after_call": e.after_call, "name": e.name, "detail": e.detail} for e in tr.events],
        "acks": acks,
        "write_log": log_stats,
        "states": results,
    }
    judge_doc(doc)
    write_reports(doc, out_dir, shown_dir)
    _note_anomalies(out_dir, ["State %s · %s" % (sid, outcome["unanalysed_reason"])
                              for sid, outcome in results.items()
                              if outcome["chkqnx6fs"]["status"] not in (0, None)], say)
    return doc


def compare(dir_a, dir_b, out_path=None):
    """Write one page that shows two saved runs together, such as a buggy and a fixed build."""
    docs = []
    for d in (dir_a, dir_b):
        with open(os.path.join(d, "results.json")) as f:
            docs.append(judge_doc(json.load(f)))
    if out_path is None:
        out_path = os.path.join(os.path.dirname(dir_a.rstrip("/")),
                                "compare-%s-and-%s.html" % tuple(
                                    os.path.basename(os.path.abspath(d)) for d in (dir_a, dir_b)))
    here = os.path.dirname(os.path.abspath(out_path))
    links = [os.path.relpath(os.path.join(os.path.abspath(d), "report.html"), here)
             for d in (dir_a, dir_b)]
    _write_atomic(out_path, report.render_compare(docs[0], docs[1], dir_a.rstrip("/"),
                                                  dir_b.rstrip("/"), links[0], links[1]))
    return out_path


def check_regression(baseline, candidate):
    """Compare rule and operation identities independently of call positions."""
    def contract(doc):
        scn = doc["scenario"]
        fields = ("workload", "setup", "recover", "retry", "mount", "disk_mib", "acks")
        prov = doc.get("provenance", {})
        return ([scn.get(field) for field in fields], doc.get("target"), scn.get("timeout", 60),
                [prov.get(k) for k in ("checks", "fixtures", "guest")],
                scn.get("retry_statuses", [0]),
                [scenario.Rule.from_json(r).to_json()
                 for r in doc.get("rule_templates", scn["rules"])],
                [scenario.Rule.from_json(r).to_json() for r in scn.get("retry_rules", [])])

    def ack_ids(doc):
        return {(a["name"], a.get("id", "")) for a in doc["acks"]}

    def recovery_coverage(doc):
        def trial_key(cut):
            workload_cut = cut.get("workload_cut", cut.get("state_after", 0))
            operations = tuple(sorted((a["name"], a.get("id", "")) for a in doc["acks"]
                                      if a["after_call"] <= workload_cut))
            return (cut.get("state_after"), workload_cut, operations, cut["recovery_after"],
                    cut["waited_for_timer"], tuple(sorted(cut["rules"])))
        return Counter(trial_key(c) for c in doc.get("recovery_cuts", []) if c["analysed"])

    def identity(f):
        return (f["class"], f.get("rule_template") or f["rule"], f.get("operation_id") or "",
                f["certain"])

    def evidence(doc):
        ordinary = {identity(f) for f in doc["findings"]}
        for cut in doc.get("recovery_cuts", []):
            ordinary.update(("recovery cut", f.get("rule_template") or f["rule"],
                             f.get("operation_id") or "", True) for f in cut["violations"])
        return ordinary

    if contract(baseline) != contract(candidate):
        return 2, ["Scenario contracts differ. Use the same workload, acknowledgment patterns, and checks."]
    if baseline["incomplete"] or baseline["not_analysed"] or candidate["incomplete"] or candidate["not_analysed"]:
        return 3, ["Comparison needs complete evidence from both runs."]
    missing = ack_ids(baseline) - ack_ids(candidate)
    if missing:
        return 3, ["Candidate is missing acknowledgment %s%s." % (name, (" for " + op) if op else "")
                   for name, op in sorted(missing)]
    if recovery_coverage(baseline) - recovery_coverage(candidate):
        return 3, ["Candidate is missing recovery-cut coverage present in the baseline."]
    # A fix can remove the finding entirely. For persisting identities, retain
    # at least the previous confirmation count, capped at the remaining findings.
    def confirmed(doc):
        return Counter(identity(f) for f in doc["findings"]
                       if (f.get("live") or {}).get("status") == "confirmed")

    remaining = Counter(identity(f) for f in candidate["findings"])
    if (confirmed(baseline) & remaining) - confirmed(candidate):
        return 3, ["Candidate dropped live confirmation for a persisting finding. Run confirm."]
    old = evidence(baseline)
    regressions = {(cls, rule, op) for cls, rule, op, certain in evidence(candidate) - old
                   if certain or (cls, rule, op, True) not in old}
    if regressions:
        return 1, ["New %s for %s%s." % (cls, rule, (" [id=%s]" % op) if op else "")
                   for cls, rule, op in sorted(regressions)]
    return 0, ["No new durability findings. Candidate covers the baseline acknowledgments."]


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
    trial = next((cut for cut in doc.get("recovery_cuts", []) if cut["trial"] == which), None)
    if trial:
        sid = which
        base = os.path.join(out_dir, "recovery-cuts", which, "data.raw")
    else:
        sid = by_call.get(int(which)) if which.isdigit() else None
        if sid is None:
            matches = [s for s in doc["states"] if s.startswith(which)]
            if len(matches) != 1:
                raise PipelineError("no single state matches %r; use a call number, state ID or trial ID" % which)
            sid = matches[0]
        base = os.path.join(out_dir, "states", sid + ".raw")

    files = scenario_of(doc, out_dir).files
    root = os.path.join(out_dir, "replay")
    os.makedirs(root, exist_ok=True)
    run_dir = tempfile.mkdtemp(prefix=sid + "-", dir=root)
    overlay = os.path.join(run_dir, "state.qcow2")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b",
                    base, "-F", "raw", overlay], check=True)
    say("replay: booting QNX 8.0 on state %s" % sid)
    guest = Guest(run_dir, image, plain_disk(overlay, "qcow2")).start()
    try:
        if files:
            guest.push(files, GUEST_BIN)
        rc, output = guest.run("chmod +x %s/* 2>/dev/null; mount -t qnx6 %s %s"
                               % (GUEST_BIN, disk.GUEST_FS_DEV, _sh_quote(scn["mount"])))
        if rc:
            raise PipelineError("replay could not mount the disk: " + output.decode(errors="replace"))
        say("replay: mounted a disposable copy at %s." % scn["mount"])
        if scn["recover"]:
            say("replay: recovery has NOT been run. The scenario's recovery command is:  %s"
                % scn["recover"])
        if command:
            rc, output = guest.run("cd %s; PATH=%s:$PATH; %s"
                                   % (_sh_quote(scn["mount"]), GUEST_BIN, command))
            print(output.decode("utf-8", "replace"), end="")
            return rc
        say("replay: leave the shell with 'exit'; nothing you do here changes the saved state.")
        guest.shell("cd %s; PATH=%s:$PATH exec sh -l" % (_sh_quote(scn["mount"]), GUEST_BIN))
    finally:
        guest.kill()
        _unlink_quiet(os.path.join(run_dir, "sys.qcow2"))
        _unlink_quiet(overlay)
    return 0


def doctor():
    """Check host prerequisites (QNX SDP, qcc, QEMU, blklogwrites, KVM, guest image, build)."""
    checks = []

    def add(name, ok, detail, fix=""):
        checks.append({"name": name, "ok": ok, "detail": detail, "fix": fix})

    qnx_base = os.environ.get("QNX_BASE") or os.path.expanduser("~/qnx800")
    env_script = os.path.join(qnx_base, "qnxsdp-env.sh")
    has_env = os.path.isfile(env_script)
    add("qnx_sdp", has_env,
        "found at %s" % env_script if has_env else "not found at %s" % qnx_base,
        "" if has_env else "install QNX SDP 8.0 (QNX Everywhere) or set QNX_BASE")

    def run_cmd(args, use_sdp=False):
        if use_sdp and has_env:
            cmd = ". %s >/dev/null 2>&1 && %s" % (_sh_quote(env_script),
                                                  " ".join(_sh_quote(a) for a in args))
            return subprocess.run(["bash", "-c", cmd], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return subprocess.run(args, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    # qcc compile check
    qcc_ok = False
    qcc_detail = "qcc is not on PATH"
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "hello.c")
        out = os.path.join(tmp, "hello")
        with open(src, "w") as f:
            f.write('#include <stdio.h>\nint main(void){puts("ok");return 0;}\n')
        try:
            proc = run_cmd(["qcc", "-Vgcc_ntox86_64", "-o", out, src], use_sdp=True)
            if proc.returncode == 0 and os.path.isfile(out):
                qcc_ok = True
                qcc_detail = "qcc builds for QNX x86_64"
            else:
                qcc_detail = proc.stdout.decode("utf-8", "replace").strip().splitlines()[0] \
                    if proc.stdout else "qcc failed"
        except FileNotFoundError:
            pass
    add("qcc", qcc_ok, qcc_detail,
        "" if qcc_ok else "source %s/qnxsdp-env.sh" % qnx_base)

    # mkqnximage
    mk_proc = run_cmd(["bash", "-c", "command -v mkqnximage"], use_sdp=True)
    mk_ok = mk_proc.returncode == 0 and bool(mk_proc.stdout.strip())
    add("mkqnximage", mk_ok,
        "found" if mk_ok else "not on PATH",
        "" if mk_ok else "included with QNX SDP 8.0; source qnxsdp-env.sh")

    # QEMU + blklogwrites + tools
    qemu = shutil.which("qemu-system-x86_64")
    if qemu:
        ver = run_cmd([qemu, "--version"]).stdout.decode("utf-8", "replace").splitlines()
        add("qemu", True, ver[0] if ver else qemu)
        fmts = run_cmd([qemu, "-drive", "format=help"]).stdout.decode("utf-8", "replace").split()
        has_blw = "blklogwrites" in fmts
        add("blklogwrites", has_blw,
            "supported" if has_blw else "not supported by this QEMU build",
            "" if has_blw else "install QEMU 4.0 or newer with blklogwrites enabled")
    else:
        add("qemu", False, "qemu-system-x86_64 not found",
            "sudo apt-get install -y qemu-system-x86 qemu-utils")
        add("blklogwrites", False, "cannot check without QEMU",
            "install qemu-system-x86")

    for tool in ("qemu-img", "qemu-io"):
        found = shutil.which(tool)
        add(tool, bool(found), "found" if found else "not installed",
            "" if found else "sudo apt-get install -y qemu-utils")

    # KVM
    if not os.path.exists("/dev/kvm"):
        add("kvm", False, "/dev/kvm does not exist", "enable hardware virtualisation")
    elif os.access("/dev/kvm", os.R_OK | os.W_OK):
        add("kvm", True, "/dev/kvm is readable and writable")
    else:
        user = os.environ.get("USER", "")
        try:
            in_group = user in grp.getgrnam("kvm").gr_mem
        except KeyError:
            in_group = False
        if in_group:
            add("kvm", True, "%s is in group kvm (log in again or open a fresh session)" % user)
        else:
            add("kvm", False, "/dev/kvm is not accessible to %s" % (user or "current user"),
                "sudo usermod -aG kvm $USER")

    # Local guest image and target build
    try:
        GuestImage.locate()
        add("guest_image", True, "QNX guest image ready")
    except GuestError as exc:
        add("guest_image", False, str(exc), "./scripts/build-guest.sh")

    build_dir = os.environ.get("BLACKOUT_TARGET_BUILD") or os.path.join(ROOT, "build", "qnx-x86_64")
    built = all(os.path.isfile(os.path.join(build_dir, n))
                for n in ("libblackout.so", "blackout-helper"))
    add("target_build", built,
        "built in %s" % build_dir if built else "missing libblackout.so or blackout-helper",
        "" if built else "source %s/qnxsdp-env.sh && make" % qnx_base)

    for c in checks:
        if c["name"] == "kvm" and not c["ok"]:
            c["optional"] = True
            c["detail"] += ". Falling back to slower emulation."
    return {"ok": all(c["ok"] or c.get("optional", False) for c in checks), "checks": checks}
