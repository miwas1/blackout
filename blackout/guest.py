"""Running real QNX 8.0 guests in QEMU.

The guest image is built once with QNX's mkqnximage (see scripts/build-guest.sh). Every
guest boots on a throwaway overlay of that image, so the image itself never changes.
The data disk under test is attached as the second IDE disk; the image's devb-eide driver
passes the filesystem's flushes through to QEMU.
"""
import atexit
import grp
import os
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUEST_DIR = "/data/blackout"          # on the guest's system disk, never the disk under test
GUEST_BIN = GUEST_DIR + "/bin"
MAC = "52:54:00:b6:2e:2d"

_lock = threading.Lock()
_live = set()
_noted = set()
_used_ports = set()


class GuestError(Exception):
    pass


def _note(text):
    with _lock:
        if text not in _noted:
            _noted.add(text)
            print("blackout: " + text, file=sys.stderr)


@dataclass(frozen=True)
class GuestImage:
    kernel: str   # the image filesystem QEMU boots (ifs.bin)
    disk: str     # the system disk
    key: str      # SSH private key accepted for root

    @classmethod
    def locate(cls):
        base = os.environ.get("BLACKOUT_GUEST") or os.path.join(ROOT, "guest")
        image = cls(os.path.join(base, "base", "output", "ifs.bin"),
                    os.path.join(base, "base", "output", "disk-qemu"),
                    os.path.join(base, "keys", "id_ed25519"))
        for path in (image.kernel, image.disk, image.key):
            if not os.path.exists(path):
                raise GuestError("QNX guest image not found (%s is missing). Build it with "
                                 "scripts/build-guest.sh; it needs QNX SDP 8.0." % path)
        return image


def _acceleration():
    """QEMU CPU arguments and an optional command prefix that gives access to KVM."""
    if os.access("/dev/kvm", os.W_OK):
        return ["-enable-kvm", "-cpu", "host"], []
    wsl = shutil.which("wsl.exe") or "/mnt/c/Windows/System32/wsl.exe"
    distro = os.environ.get("WSL_DISTRO_NAME")
    try:
        member = os.environ.get("USER", "") in grp.getgrnam("kvm").gr_mem
    except KeyError:
        member = False
    if os.path.exists("/dev/kvm") and member and distro and os.path.exists(wsl):
        # The kvm group membership is newer than this shell; a fresh WSL session has it.
        _note("this shell cannot open /dev/kvm yet; starting QEMU through a fresh WSL session")
        return ["-enable-kvm", "-cpu", "host"], [wsl, "-d", distro, "-e"]
    _note("KVM is not available; QEMU will emulate the CPU and guests will be slow")
    return ["-cpu", "max"], []


def _reserve_port():
    """Pick an unused loopback port and reserve it across worker threads until guest exit."""
    with _lock:
        for _ in range(32):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            if port not in _used_ports:
                _used_ports.add(port)
                return port
    raise GuestError("could not find a free local TCP port for QEMU")


def _release_port(port):
    if port is not None:
        with _lock:
            _used_ports.discard(port)


def logged_disk(image_path, log_path):
    """QEMU arguments attaching the data disk through blklogwrites."""
    return ["-blockdev", "driver=file,filename=%s,node-name=dfile" % image_path,
            "-blockdev", "driver=file,filename=%s,node-name=dlog" % log_path,
            "-blockdev", "driver=blklogwrites,node-name=dlogged,file=dfile,log=dlog,"
                         "log-super-update-interval=1",
            "-device", "ide-hd,drive=dlogged,bus=ide.0,unit=1"]


def plain_disk(image_path, fmt="raw"):
    """QEMU arguments attaching a data disk directly."""
    return ["-drive", "file=%s,format=%s,if=none,id=d1" % (image_path, fmt),
            "-device", "ide-hd,drive=d1,bus=ide.0,unit=1"]


class Guest:
    def __init__(self, run_dir, image, disk_args, smp=2, memory="1G"):
        self.run_dir = os.path.abspath(run_dir)
        self.image = image
        self.disk_args = disk_args
        self.smp = smp
        self.memory = memory
        self.port = None
        self.pid = None
        self.pidfile = os.path.join(self.run_dir, "qemu.pid")

    # -- lifecycle --

    def start(self):
        os.makedirs(self.run_dir, exist_ok=True)
        for name in ("qemu.pid", "console.out", "sys.qcow2"):
            try:
                os.remove(os.path.join(self.run_dir, name))
            except FileNotFoundError:
                pass
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", self.image.disk,
                        "-F", "raw", os.path.join(self.run_dir, "sys.qcow2")], check=True)
        cpu, prefix = _acceleration()
        last_err = ""
        for attempt in range(2):
            self.port = _reserve_port()
            self.vm_name = "blackout-" + os.urandom(16).hex()
            args = ["qemu-system-x86_64", "-name", self.vm_name, "-smp", str(self.smp), *cpu, "-m", self.memory,
                    "-drive", "file=sys.qcow2,if=ide,id=drv0",
                    "-netdev", "user,id=net0,hostfwd=tcp:127.0.0.1:%d-:22" % self.port,
                    "-device", "virtio-net-pci,netdev=net0,mac=" + MAC,
                    "-object", "rng-random,filename=/dev/urandom,id=rng0",
                    "-device", "virtio-rng-pci,rng=rng0",
                    "-kernel", self.image.kernel,
                    "-display", "none", "-serial", "file:console.out", "-monitor", "none",
                    "-pidfile", "qemu.pid", "-daemonize", *self.disk_args]
            script = os.path.join(self.run_dir, "start.sh")
            with open(script, "w") as f:
                f.write("#!/bin/bash\ncd %s || exit 1\nexec %s\n"
                        % (_quote(self.run_dir), " ".join(_quote(a) for a in args)))
            os.chmod(script, 0o755)
            pidfile = self.pidfile
            self._launching = True
            with _lock:
                _live.add(self)
            try:
                proc = subprocess.run([*prefix, script], stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                for _ in range(100):
                    if os.path.exists(pidfile) and os.path.getsize(pidfile):
                        break
                    time.sleep(0.05)
                else:
                    last_err = proc.stdout.decode("utf-8", "replace").replace("\0", "").strip()
                    with _lock:
                        _live.discard(self)
                    _release_port(self.port)
                    self.port = None
                    if attempt == 0 and "hostfwd" in last_err.lower():
                        continue
                    raise GuestError("QEMU did not start: %s" % last_err)
                with open(pidfile) as f:
                    self.pid = int(f.read().strip())
                self._launching = False
            except BaseException:
                self.kill()
                raise
            break
        try:
            self._wait_ssh()
        except BaseException:
            self.kill()
            raise
        return self

    def _wait_ssh(self, timeout=60.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.alive():
                raise GuestError("QEMU exited while the guest was booting; see %s/console.out"
                                 % self.run_dir)
            try:
                if subprocess.run(self._ssh(["true"]), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=6).returncode == 0:
                    return
            except subprocess.TimeoutExpired:
                pass
            time.sleep(0.4)
        raise GuestError("the QNX guest did not answer on SSH; see %s/console.out" % self.run_dir)

    def alive(self):
        if self.pid is None:
            return False
        try:
            os.kill(self.pid, 0)
            return True
        except OSError:
            return False

    def kill(self, timeout=10.0):
        """The power cut: QEMU is killed, the guest gets no chance to shut down."""
        with _lock:
            _live.discard(self)
        port, self.port = self.port, None
        pid, self.pid = self.pid, None
        if pid is None and getattr(self, "_launching", False):
            self._launching = False
            try:
                with open(self.pidfile) as f:
                    pid = int(f.read().strip())
            except (ValueError, OSError):
                pass
        # Only clean up a process started in this instance. A leftover
        # pidfile may name an unrelated process after PID reuse.
        pidfd = None
        try:
            if pid is None:
                return
            try:
                if hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
                    pidfd = os.pidfd_open(pid)
                proc = "/proc/%d" % pid
                with open(proc + "/cmdline", "rb") as f:
                    args = f.read().split(b"\0")
                if (os.path.basename(args[0]) != b"qemu-system-x86_64" or
                        args[1:3] != [b"-name", self.vm_name.encode()]):
                    raise GuestError("refusing to stop a process that does not own this guest")
                if pidfd is not None:
                    signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                    ready, _, _ = select.select([pidfd], [], [], timeout)
                    if not ready:
                        raise GuestError("timed out waiting for QEMU to stop")
                    return
                else:
                    os.kill(pid, signal.SIGKILL)
            except (FileNotFoundError, ProcessLookupError):
                return
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return
                time.sleep(0.02)
        finally:
            if pidfd is not None:
                os.close(pidfd)
            if pid is not None:
                try:
                    os.unlink(self.pidfile)
                except FileNotFoundError:
                    pass
            _release_port(port)

    # -- talking to the guest --

    def _ssh_options(self, batch=True):
        options = ["-i", self.image.key, "-o", "StrictHostKeyChecking=no",
                   "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                   "-o", "ConnectTimeout=8"]
        return options + (["-o", "BatchMode=yes"] if batch else [])

    def _ssh(self, command):
        return ["ssh", "-p", str(self.port), *self._ssh_options(), "root@127.0.0.1", *command]

    def run(self, command, timeout=600):
        """Run one shell command line on the guest. Returns (exit status, output bytes)."""
        proc = subprocess.run(self._ssh([command]), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return proc.returncode, proc.stdout

    def run_script(self, name, text, timeout=600):
        """Copy a shell script to the guest and run it with no stdin."""
        local = os.path.join(self.run_dir, name)
        with open(local, "w") as f:
            f.write(text)
        self.push({name: local}, GUEST_DIR)
        return self.run("sh %s/%s" % (GUEST_DIR, name), timeout)

    def start_script(self, name, text):
        """Copy a shell script to the guest and start it in the background.

        Its output goes to <name>.out beside it on the guest.
        """
        local = os.path.join(self.run_dir, name)
        with open(local, "w") as f:
            f.write(text)
        self.push({name: local}, GUEST_DIR)
        rc, out = self.run("cd %s && (sh %s > %s.out 2>&1 < /dev/null &)" % (GUEST_DIR, name, name))
        if rc:
            raise GuestError("could not start %s on the guest: %s" % (name, out.decode(errors="replace")))

    def push(self, files, dest):
        """Copy {name on the guest: path on the host} into the guest directory dest."""
        stage = os.path.join(self.run_dir, "push")
        shutil.rmtree(stage, ignore_errors=True)
        os.makedirs(stage)
        for name, src in files.items():
            shutil.copy(src, os.path.join(stage, name))
        rc, out = self.run("mkdir -p " + _quote(dest))
        if rc:
            raise GuestError("mkdir %s on the guest failed: %s" % (dest, out.decode(errors="replace")))
        srcs = [os.path.join(stage, n) for n in files]
        proc = subprocess.run(["scp", "-q", "-P", str(self.port), *self._ssh_options(), *srcs,
                               "root@127.0.0.1:%s/" % dest], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode:
            raise GuestError("copying files to the guest failed: %s" % proc.stdout.decode(errors="replace"))
        shutil.rmtree(stage, ignore_errors=True)

    def fetch(self, remote, local):
        proc = subprocess.run(["scp", "-q", "-P", str(self.port), *self._ssh_options(),
                               "root@127.0.0.1:" + remote, local], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode:
            raise GuestError("fetching %s from the guest failed: %s"
                             % (remote, proc.stdout.decode(errors="replace")))

    def shell(self, command=None):
        """An interactive session on the guest, attached to this terminal."""
        args = ["ssh", "-t", "-p", str(self.port), *self._ssh_options(batch=False)]
        return subprocess.call([*args, "root@127.0.0.1", *([command] if command else [])])


def _quote(text):
    return "'" + str(text).replace("'", "'\\''") + "'"


@atexit.register
def _kill_leftovers():
    with _lock:
        leftovers = list(_live)
    for guest in leftovers:
        guest.kill()
