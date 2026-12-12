"""Fingerprint public inputs without archiving an SDK, system image or key."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess

from . import __version__
from .guest import ROOT


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def inputs(files):
    return {name: digest(path) for name, path in sorted(files.items())}


def guest_inputs(image, tools):
    return inputs({"ifs": image.kernel, "disk": image.disk, **tools})


def repository():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL,
                                       text=True).strip()
    try:
        return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}


def provenance(scn, image, tools, files):
    # Keep dependencies of check commands separate from a changing application binary.
    commands = [r.check for r in scn.rules + scn.retry_rules]
    words = {os.path.basename(word) for cmd in commands for word in shlex.split(cmd)}
    app = {os.path.basename(word) for word in shlex.split(scn.workload)}
    binaries = inputs(files)
    return {"version": __version__, **repository(),
            "scenario_sha256": digest(scn.source) if os.path.isfile(scn.source) else None,
            "workload": scn.workload, "files": binaries,
            "checks": {k: v for k, v in binaries.items() if k in words},
            "fixtures": {k: v for k, v in binaries.items() if k not in app | words},
            "engine": inputs({p.name: p for p in Path(ROOT, "blackout").glob("*.py")}),
            "guest": guest_inputs(image, tools)}
