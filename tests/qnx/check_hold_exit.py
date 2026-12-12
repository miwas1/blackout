"""Exercise a process-exit boundary in a disposable checkout with real local QNX guests.

Run with a sourced QNX SDP environment after building the project and guest.
Takes a repository path, defaulting to the current directory. Keeps its new
temporary work directory, including the evidence before and after the live cut.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", type=Path, default=Path.cwd())
    repo = parser.parse_args().repository.resolve()
    build = repo / "build" / "qnx-x86_64"
    if not shutil.which("qcc") or not (build / "cfgupd-hold").is_file():
        parser.error("Source qnxsdp-env.sh and run make in the repository first.")
    if not (repo / "guest/base/output/ifs.bin").is_file():
        parser.error("Build the local QNX image with scripts/build-guest.sh first.")
    work = Path(tempfile.mkdtemp(prefix="blackout-hold-review-"))
    print("Evidence directory", work, flush=True)
    for directory in ("bin", "blackout"):
        shutil.copytree(repo / directory, work / directory,
                        ignore=shutil.ignore_patterns("__pycache__"))
    (work / "NOTES").mkdir()
    dest = work / "build/qnx-x86_64"
    dest.mkdir(parents=True)
    for binary in ("cfgupd-hold", "cfgcheck"):
        shutil.copy2(build / binary, dest / binary)
    env = dict(os.environ, BLACKOUT_TARGET_BUILD=str(build), BLACKOUT_GUEST=str(repo / "guest"))
    # Leave cmd_init and cmd_recover unchanged. The writer succeeds immediately
    # after just the first overwrite, with its hold still open at normal exit.
    config = repo / "demos/config"
    source = (config / "cfgupd.c").read_text()
    start = source.index('    overwrite("credentials.conf", version);')
    end = source.index("    return 0;", start)
    source = source[:start] + '    /* End of this process releases its snapshot hold. */\n' + source[end:]
    (work / "demo-exit.c").write_text(source)
    subprocess.run(["qcc", "-Vgcc_ntox86_64", "-DCFG_HOLD", "-I" + str(config),
                    "-o", str(dest / "demo-exit"), "demo-exit.c"], cwd=work, env=env, check=True)
    (work / "exit.yml").write_text("""name: review-exit
mount: /cfg
files:
  cfgupd: build/qnx-x86_64/cfgupd-hold
  cfgcheck: build/qnx-x86_64/cfgcheck
  updater: build/qnx-x86_64/demo-exit
setup: cfgupd init
workload: updater apply 2
recover: cfgupd recover
rules:
  - name: network and credentials are the same version
    check: cfgcheck consistent
""")

    def blackout(*args):
        return subprocess.run(["./bin/blackout", *args], cwd=work, env=env).returncode

    status = blackout("run", "exit.yml", "--out", "runs/exit", "-v")
    if status not in (0, 1, 3):
        return 2
    out = work / "runs/exit"
    for name in ("results.json", "junit.xml", "report.html"):
        shutil.copy2(out / name, work / ("before-" + name))
    doc = json.loads((out / "results.json").read_text())
    if [c["name"] for c in doc["calls"]] != ["open", "write"] or doc["workload_status"] != 0:
        print("Inconclusive. Inspect the new trace and workload status.")
        return 2
    live = blackout("cut", "runs/exit", "--after", "2", "--wait")
    print("Initial run", status, "  Live cut", live)
    if live != 1:
        print("Inconclusive. The control did not show the expected mixed versions.")
        return 2
    result = json.loads((out / "results.json").read_text())["live_cuts"][-1]
    if not result["analysed"] or "network.conf version 2, credentials.conf version 1" not in result["recover"]["output"]:
        return 2
    if status == 0:
        print("False pass reproduced. The initial check missed a live mixed configuration.")
        return 1
    junit = ET.parse(work / "before-junit.xml").getroot()
    if status != 3 or not int(junit.get("errors", "0")) or not doc.get("incomplete"):
        print("Expected incomplete evidence, exit 3 and a JUnit error.")
        return 1
    print("PASS: unresolved held write blocked a clean verdict before the live cut.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
