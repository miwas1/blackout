Blackout: kickoff brief
You are building Blackout, my entry for the QNX Global Hackathon (category: Developer Tooling & Host Tools). Submission closes 15 Dec 2026 at 20:00 Lagos time (14:00 ET). Today is 9 Dec. Freeze features at noon on 14 Dec.
Judges score technical implementation, design, potential impact and innovation equally, and may judge from the README and a 3-minute video alone. A clear report page and a clean README matter as much as the engine.
Before anything else, save this brief verbatim as docs/BRIEF.md and write a short CLAUDE.md that points to it and repeats the "Rules" section, so later sessions and subagents start from the same facts.
What Blackout is
A host tool that answers one question about any program that stores data on a QNX device: if power is cut at any moment, does the program come back correct?
It records a real run on QNX 8.0 in QEMU, rebuilds the disk as it would be after a power cut at every point that matters, boots real QNX on each rebuilt disk, runs the program's own recovery, and checks rules the developer wrote. The result is a report of which cut points break which rule, each with a one-command replay.
The model (this is what makes it QNX-specific, so get it right)
QNX's Power-Safe filesystem (fs-qnx6) is copy-on-write. After a power cut the disk comes back as the last stable snapshot. Per the QNX 8.0 fs-qnx6.so documentation, a snapshot is taken on a periodic timer (mount option snapshot=, default 10 seconds) and whenever sync() or fsync() is called.
So a program never wakes up with half a write. It wakes up in a snapshot, and that snapshot can sit between two writes the program meant to be atomic. The timer can fire in any gap, which is why these bugs are rare and unrepeatable in the field.
Number the program's file-changing calls 1..N.

* D(k) is the disk with calls 1..k durable and nothing after.
* A cut after call t recovers to D(k) for some k between s(t) and t, where s(t) is the last sync the program itself issued at or before t.
* Anything the program told the outside world before the cut (an "ack") has already happened.

Blackout produces D(k) for every k and checks every reachable (k, t) pair. Findings fall into three classes, and the report names the class:

1. Own-sync gap: the program's own sync commits a half-finished transaction. Always reproducible.
2. Acknowledged but not durable: an ack went out at t, and some reachable k lacks the data it promised.
3. Timer gap: only the periodic snapshot can land there. Intermittent in the field.

Pipeline

1. Record. Boot QNX 8.0 x86_64 in QEMU with a small separate data disk attached through QEMU's blklogwrites block driver, so every write and flush the guest issues is logged on the host. Format the data disk as fs-qnx6 in the guest. Run the scenario's workload under an LD_PRELOAD interposer (libblackout.so, C, built with qcc) that traces each file-changing call (creating or truncating open, write, pwrite, writev, ftruncate, rename, unlink, mkdir, link, fsync, fdatasync, sync), notes which syncs were the program's own, forces a snapshot after each call that is not already a sync so one run yields every D(k), and records ack events.
2. Rebuild. Parse the log and materialise the disk at each snapshot point (sparse raw or qcow2 overlay). De-duplicate identical states by hash.
3. Recover. For each distinct state, boot a fresh QNX guest on it, run chkqnx6fs, mount, run the scenario's recovery command, then each rule's check command. Run states in parallel.
4. Judge. Apply the model above.
5. Report. A self-contained HTML timeline (calls along the axis, the program's own syncs marked, failing positions highlighted, click for the surrounding calls and the broken rule), results.json, JUnit XML, and a non-zero exit on any finding. `blackout replay <state>` boots QNX on that exact disk and drops me into a shell.

Facts I have verified:

* blklogwrites writes the dm-log-writes format: a header sector (magic 0x6a736677736872, version, nr_entries, sectorsize), then per entry one sector holding {sector, nr_sectors, flags, data_len} followed by the data. Flags: FLUSH 1, FUA 2, DISCARD 4.
* Its options are log-append, log-sector-size and log-super-update-interval. The header's entry count is refreshed only on a flush or every 4096 writes by default; set the interval to 1. Pre-create the log as a large sparse file.
* It has no marker support, so you must map "after call k" to a log position yourself. Candidates: pause the VM over QMP at each marker and read the entry count, or write marker blocks to a reserved raw partition on the logged disk. Choose by experiment.
* QNX 8.0's runtime linker honours LD_PRELOAD.

Not verified, so test before relying on them:

* Whether sync() waits for the snapshot. POSIX lets it return early; fsync on a descriptor in that filesystem may be the reliable way to force one.
* Which guest block driver (devb-virtio, devb-ahci, devb-eide) passes flushes through to QEMU.
* The devctl that lets a program hold off snapshots (the hold= mount option governs who may). Wanted for the fixed demo; read the docs first.

Work in this order
Phase 0, environment. Find the QNX SDP 8.0 install (usually ~/qnx800, source qnxsdp-env.sh). Confirm qcc builds for x86_64, QEMU is installed with blklogwrites among its supported formats, and KVM is usable. Get a QNX 8.0 guest booting and reachable (mkqnximage, or the Quick Start Target Image if that is what is here). If anything needs me (licence, download, enabling virtualisation), stop and list exactly what.
Phase 1, three gates. Throwaway code in spikes/, evidence in NOTES/gates.md (commands and raw output).

* Gate 1, capture: the log shows the guest's writes, and flush entries when the guest fsyncs. An image rebuilt from a log prefix mounts in a fresh guest and holds the expected files.
* Gate 2, semantics: (a) write file A, write file B, fsync A only, kill QEMU, reboot. Is B there? The model assumes yes: the whole filesystem moves together. (b) Write, kill at once: normally absent (repeat, the timer can land by chance). (c) Write, wait past the snapshot period, kill: present.
* Gate 3, forcing: the interposer forces a snapshot after a chosen call and you can find that point in the log.

Then stop and report to me. If gate 1 fails after trying the other disk buses, the fallback is to pause the VM at each marker and copy the disk image, which keeps the model intact. If gate 2(a) says no, the model must become per-file: tell me before designing around it.
Phase 2, one vertical slice end to end on the hero demo before any breadth.
Phase 3, product layer: HTML report, replay, JUnit, second demo, README, docs/QNX_USAGE.md. Once the slice passes you may split independent pieces across subagents; keep the engine in one thread.
Scenario file
Keep it small. Something like:

```
name: prepaid-meter-recharge  
disk_size: 64M  
setup:    /data/meterd init  
workload: /data/meterd recharge --token 4417-0092-5530 --amount 50000  
recover:  /data/meterd recover  
acks:  
  recharge-ok: 'RECHARGE OK'        # regex on the program's output  
rules:  
  - name: token used implies balance credited  
    check: /data/meterctl verify  
  - name: an acknowledged recharge survives  
    after_ack: recharge-ok  
    check: /data/meterctl has-credit 50000
```

A rule is a command run on the recovered guest; exit 0 means it holds. A rule with after_ack must hold on every D(k) with k >= s(t_ack).
Demos

* Hero: meterd, a prepaid electricity meter daemon in C. The buggy build writes and fsyncs the used-token record, then writes the new balance, prints the ack, then fsyncs the balance. Blackout should find all three classes. The fixed build writes one commit record carrying both, makes it durable, then acks. Blackout should report zero findings.
* Second: an all-or-nothing configuration update.
* Optional, last: upstream SQLite compiled by us from the amalgamation (not any QNX-shipped copy), passing with safe settings and failing with synchronous=OFF.

Rules

* Real QNX or nothing. If a step does not work on the guest, stop and tell me. Do not swap in a Linux filesystem, a simulated disk or a mock and carry on. Linux-only unit tests are fine for pure host logic (log parser, model) and must be labelled as such.
* Findings are about the program under test, never about QNX. The hackathon licence bars publishing functional or performance evaluations of QNX-provided software and comparisons with other operating systems. Print no timing for QNX components. If chkqnx6fs complains or a recovered state contradicts the model, mark that state "not analysed", write it up in NOTES/anomalies.md and tell me. Do not call it a filesystem defect anywhere.
* Every number in the README or report comes from a real run that a command in the repo reproduces. No illustrative figures.
* Never commit QNX binaries, headers, system images or licence files. The repo says how to obtain them.
* Host side: Python 3 with minimal dependencies. Target side: C built with qcc for QNX 8.0 x86_64.
* Apache-2.0 licence. The README names the QNX version, target and toolchain. docs/QNX_USAGE.md maps each QNX-specific mechanism to its file and function.
* Not now: disk-full and write-error models, any server or database, AI features. An optional `blackout explain` comes last if time allows.
* Commit small and often. Keep NOTES/decisions.md for choices that differ from this brief, with the reason.

Start with Phase 0.
before building expore the rules and resources available https://qnx.devpost.com/resources, https://qnx.devpost.com/rules, https://qnx.devpost.com/
