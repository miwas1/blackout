# Blackout: what to enter on the Devpost form

Work down this page with the form open in another tab. Each grey block is text to paste as
it stands. The order follows Devpost's three steps: project overview, project details,
additional info.

The hackathon's own questions on the last step are only visible after signing in, so their
labels here are taken from the [official rules](https://qnx.devpost.com/rules) and the
[organizer checklist](https://qnx.devpost.com/updates/47609-one-week-left-your-submission-checklist).
Match them by meaning. If the form asks something this page does not cover, save the draft
and add the answer here first.

Checked on 10 December 2026 against commit `68f86af`, which is what `main` on GitHub holds.

## Still to do before pressing Submit

| What | Why it blocks | Where it goes |
| --- | --- | --- |
| Upload the video to YouTube as **Public** | The form needs the URL | [Video demo link](#video-demo-link) |
| Tag the submitted commit | So the revision the judges read stays reachable | [Final checks](#final-checks) |
| Decide on the uncommitted engine edits | They change `blackout/` and `target/`. If they are committed before the deadline, the numbers below have to be measured again | [Numbers quoted and where they come from](#numbers-quoted-and-where-they-come-from) |
| Team and eligibility answers | Only the entrant can answer them | [Additional info](#step-3-additional-info) |
| Run `scripts/baseline.py` on the submitted commit | The description has no before-and-after number until this is done. The script is committed now, but its saved run was made before the engine edits were committed in `ca4d4bf` | [Baseline sentence, held back](#baseline-sentence-held-back) |

## Step 1: Project overview

### Project name

```text
Blackout
```

### Elevator pitch

Devpost allows 200 characters. This is 151.

```text
Cut the power at any moment. Blackout shows whether your QNX 8.0 application comes back with correct data, and replays the exact disk when it does not.
```

## Step 2: Project details

### About the project

The field takes Markdown. Paste everything inside the block. It has no tables, because
Devpost's renderer is not certain to draw them. The video timestamps match
`runs/submission/blackout-demo.mp4`. Check them again if the video is edited.

`````markdown
**Blackout is a Linux host tool for engineers who build QNX 8.0 devices that keep data across a power loss: vehicle units, industrial gateways, medical monitors, meters.** Today they test this by pulling the plug on a bench unit or killing a virtual machine at a random moment, which rarely lands on the moment that matters. With Blackout you record one run of your workload. It rebuilds the disks a power cut could leave behind, boots a fresh QNX 8.0 guest on each one, runs your recovery command and checks the rules you wrote.

Tested on QNX SDP 8.0 (QNX OS 8.0.0), target x86_64 in QEMU, target code built with `qcc` 12.2.0 (`-Vgcc_ntox86_64`). Licence: Apache-2.0.

## Inspiration

A prepaid meter loses power halfway through a recharge. A gateway loses it between the two files of a configuration update. A vehicle loses it at ignition-off while a log rotates.

QNX's Power-Safe filesystem (fs-qnx6) brings the disk back as its last stable snapshot, so the filesystem is consistent. That is the platform's part, and it is done. The application's part is to make sure every snapshot holds data it can live with. QNX's documentation says when a snapshot is made: when a program calls `sync()` or `fsync()`, and on a periodic timer ([fs-qnx6.so](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/f/fs-qnx6.so.html)). So a snapshot can fall between two writes the program meant as one update, and the program's own `fsync` can be the call that puts it there. Whether the damage shows depends on the instant power is lost. That is why these bugs turn up once in the field and are hard to see again on the bench.

## Who it is for

The user is the engineer who owns stored data on a QNX device: a firmware or platform developer on a vehicle, industrial, medical or metering team. QNX lists automotive, medical devices, industrial controls, robotics and rail among the industries it serves ([qnx.software](https://qnx.software/en)). Six of the seven demo programs are small versions of what those teams ship: a diagnostic logger for a vehicle ECU, an application updater for an infotainment unit, a telemetry queue and a configuration updater for an industrial gateway, an alarm manager for a patient monitor, and a prepaid electricity meter.

Their usual test is a restart loop: cut the power, boot, and see that the filesystem mounts and the application starts. That test cannot see data that is readable but wrong. A missed case is a customer who paid for credit the meter does not show, or an alarm acknowledgment with no audit entry.

Looking for these cases by hand costs test time, and testing is already where the time goes. In QNX's 2026 survey of 1,100 automotive software developers, debugging and testing was the most cited challenge, named by 44% ([press release](https://www.newswire.com/news/press-release-qnx-research-finds-automotive-developers-spend-more-than-22876192)). The class of bug is well documented in the research literature: a 2014 study of eleven widely used programs, databases and version control systems among them, found 60 places where a crash could break their data ([Pillai et al., OSDI 2014](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/pillai)).

## Why QNX is the right foundation

Teams choose a real-time operating system because its behaviour is specified in advance and holds every time. For storage, QNX carries that through a power loss: a Power-Safe filesystem comes back as its last stable snapshot, and the documentation says when snapshots are made.

That defined behaviour is what makes Blackout possible. A cut can only come back to a snapshot, so the disks it can leave form a short list. The gateway demo makes 8 file-changing calls and leaves 7 distinct disks to check. Blackout boots QNX on every one, so its answer covers the whole recorded run and is not a sample.

The technique has a history: ALICE ([Pillai et al., OSDI 2014](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/pillai)) and CrashMonkey ([Mohan et al., OSDI 2018](https://www.usenix.org/conference/osdi18/presentation/mohan)) record a run and rebuild the states a crash could leave, and neither runs a QNX target. What Blackout adds comes from QNX: its model is the documented Power-Safe snapshot behaviour, and the filesystem itself makes each candidate disk on a real guest, so no crash state is simulated ([prior art in the design](https://github.com/miwas1/blackout/blob/main/docs/DESIGN.md#prior-art-and-what-is-specific-to-qnx)).

QNX also gives the application the means to fix what Blackout finds. The fixed gateway build holds the snapshot across its two writes with `QNX6FS_SNAPSHOT_HOLD`, and the same checks then pass on every disk.

The platform guarantees that the filesystem survives. Blackout lets a developer show, before the device ships, that the application built on it survives too. Blackout does not measure timing. It tests the other promise a product on QNX makes: that it is right at every boot.

## What it does

You write a short scenario file: the QNX executables to install, a setup command, the workload, the recovery command the device runs at boot, the output that counts as an acknowledgment, and your rules. A rule is a command that exits 0 when the recovered data is acceptable.

`./bin/blackout run scenario.yml --confirm` then does six things.

1. **Record.** The workload runs on a QNX 8.0 guest under an `LD_PRELOAD` interposer that traces each file-changing libc call. QEMU logs every block write and flush on the host.
2. **Rebuild.** From that one run Blackout reconstructs each distinct disk a power cut could leave.
3. **Recover.** A fresh QNX guest boots on each disk, runs `chkqnx6fs`, mounts it, runs your recovery command and then every rule.
4. **Judge.** Each failure is named by kind: the program's own sync made a broken state durable (always reproducible), an acknowledged operation did not survive, or only the periodic snapshot could preserve the broken state (intermittent in the field).
5. **Confirm with a live cut.** The workload runs again with nothing forced. Blackout kills the virtual machine at the chosen call and boots a fresh guest to see what came back.
6. **Report.** An offline HTML report, `results.json` and `junit.xml`. Every finding carries the output of the failed check and a one-line replay command.

Around that loop:

- `blackout replay` boots QNX on a saved failing disk and opens a shell there, before your recovery has run.
- `blackout compare` puts a buggy and a fixed build on one page. `blackout gate` fails a CI job on a new finding or on lost evidence.
- `blackout recovery-cut` cuts the power a second time, during recovery itself.
- `blackout doctor` checks the QNX SDP, `qcc`, QEMU, KVM, the guest image and the target build before anything runs.
- Exit status is 0 for no findings, 1 for findings, 2 for a setup error and 3 for incomplete evidence.

## Where to verify the QNX connection

Every verdict comes from a real QNX 8.0 guest. The repository holds no QNX binaries, headers or images: the guest is built from your own SDP install.

- **Builds with the SDP 8.0 toolchain.** [`Makefile`](https://github.com/miwas1/blackout/blob/main/Makefile) compiles the interposer, the helper and the demo programs with `qcc -Vgcc_ntox86_64`. [`scripts/build-guest.sh`](https://github.com/miwas1/blackout/blob/main/scripts/build-guest.sh) builds the guest with `mkqnximage --type=qemu --arch=x86_64`.
- **Runs against a QNX 8.0 target.** In [`blackout/pipeline.py`](https://github.com/miwas1/blackout/blob/main/blackout/pipeline.py), `record` formats the disk with `mkqnx6fs` and runs the workload on the guest, `recover_one` boots one guest per disk state, `live_cut` kills QEMU at a chosen call and `replay` opens the saved disk. In [`blackout/guest.py`](https://github.com/miwas1/blackout/blob/main/blackout/guest.py), `Guest.start` boots the image and `Guest.kill` is the power cut. Video: 0:20 recording on QNX, 0:31 the live cut, 1:02 the replay.
- **Power-Safe snapshot semantics are the model.** [`blackout/model.py`](https://github.com/miwas1/blackout/blob/main/blackout/model.py), `Model` and `judge`, decide which cuts come back to which state and sort the failures into the three kinds.
- **The snapshot hold, traced and used as a fix.** The interposer's `devctl` wrapper in [`target/libblackout.c`](https://github.com/miwas1/blackout/blob/main/target/libblackout.c) follows `DCMD_FSYS_FILE_FLAGS` with `QNX6FS_SNAPSHOT_HOLD` (functions `held` and `released`). The fixed gateway demo takes the hold itself: `snapshot_hold` and `cmd_apply` in [`demos/config/cfgupd.c`](https://github.com/miwas1/blackout/blob/main/demos/config/cfgupd.c). Video: 1:16.
- **Interposing on a QNX process.** `bo_setup` in `target/libblackout.c` resolves the real libc calls with `dlsym(RTLD_NEXT, ...)`, `settle` forces a snapshot after each call, and `write_marker` writes a marker block that the host finds in its write log.
- **Output to look at.** The video shows a finding at 0:46 and the fixed run with the CI gate at 1:29. A sample report is in [`docs/demo-report/`](https://github.com/miwas1/blackout/tree/main/docs/demo-report), with a [screenshot](https://github.com/miwas1/blackout/blob/main/docs/img/report.png).
- **The full map,** mechanism by mechanism, file by function: [`docs/QNX_USAGE.md`](https://github.com/miwas1/blackout/blob/main/docs/QNX_USAGE.md).

## How it is tested

A tool that reports bugs has to be shown to report the right ones. All of this ran on QNX 8.0 guests, and each line names the command that reproduces it.

- **Predictions first.** For 15 scenarios across 7 programs, the expected findings were written to [`demos/expected.json`](https://github.com/miwas1/blackout/blob/main/demos/expected.json) and then compared with real runs. All 15 came out as predicted: 32 findings in total, and none in any fixed build. `./scripts/validate.sh`
- **Live cuts for the findings.** In the saved campaign, 22 live VM cuts confirmed 24 findings. The current `blackout confirm runs/<name>` also supports findings that require waiting for a periodic snapshot and then cutting after a later acknowledgment.
- **A live cut after every call.** 330 live power cuts, one after each call of each scenario and again after waiting for the periodic snapshot. All 330 came back to a state Blackout's model allows for that cut. `python3 scripts/sweep.py --timer runs/<name>`
- **Code we did not write.** One demo is a ledger on upstream SQLite. A separate harness drives FlashDB, Vim, Mosquitto, dnsmasq and dlt-daemon as workloads: 28 scenarios, with 67 of 68 rule-level predictions matching what Blackout reported. The one wrong prediction is kept and marked. `oss/run.sh`
- **Host logic.** 73 unit tests of the parser, the write-log reader, the model and the report. They are Linux-only and labelled as such. `make test`

The tables are in [`docs/VALIDATION.md`](https://github.com/miwas1/blackout/blob/main/docs/VALIDATION.md) and are written by the scripts from saved runs. These results are about Blackout and the programs under test.

## How we built it

- **Host engine:** Python 3, standard library only. It starts and kills QEMU, reads the block write log, rebuilds disk states, applies the model and writes the reports.
- **Target side:** C built with `qcc` for QNX 8.0 x86_64. `libblackout.so` is the interposer. `blackout-helper` gives recovery commands and checks a time limit on the guest.
- **Guest:** a QNX 8.0 image built with `mkqnximage`. The disk under test is attached through QEMU's `blklogwrites` driver, so the host sees every write and flush the guest issues.
- **Demos:** seven small QNX programs in C, most in a buggy and a fixed build: a prepaid meter, a gateway configuration update, an application update, diagnostic log rotation, a telemetry queue, an alarm audit trail and a ledger on SQLite.

## Challenges we ran into

- **Finding "after call k" in the host's write log.** The log has no notion of application calls. The interposer writes a marker block to a small raw partition of the same disk after each call, so the marker lands in the log in order with everything else.
- **One call counted twice.** `creat()` reached the interposer as two calls, and a live cut aimed between them was never reached. A per-thread flag now passes nested calls straight through.
- **"Done" as an exit status.** To cut after the last call, Blackout used to hold the program at exit, so the acknowledgment never appeared. It now lets the workload finish and cuts the moment it returns.
- **A check that never returns.** One recovered disk made a reader loop without end and the whole run stopped. Recovery and every check now have a time limit, and running out of time is a failed check.
- **Staying about the program under test.** Findings describe the application, never QNX. If a rebuilt disk fails the filesystem check or the mount, that state is marked "not analysed" and left out of every verdict.

## Accomplishments that we're proud of

- The expected result of each scenario was written down before its first run, and the wrong prediction was kept in the record.
- Every finding that a single cut can show was reproduced by killing the virtual machine, not only predicted.
- A developer can go from a red line in the report to a shell on the exact failing disk with one copied command.

## What we learned

- A consistent filesystem does not make a consistent application. A snapshot covers the whole filesystem, so syncing one file can make a half-finished change to another file durable.
- An acknowledgment is a promise. The useful question is which disks can still exist after the program has said "done".
- The first program to open the data after a cut often repairs it, so the order of recovery and checks decides what a test can see.

## How a team would adopt it

- **To start:** a Linux machine, QEMU and the free QNX Everywhere licence. No hardware is needed. The program under test is the normal build: the interposer is preloaded at test time and nothing is added to the product.
- **First result:** `blackout doctor` checks the setup, and the bundled gateway scenario ends in a finding with its replay command. The codelab walks through it.
- **To keep using it:** a scenario is a YAML file kept next to the code. `blackout gate` compares a candidate build with a baseline and sets the exit status, and `junit.xml` goes to the CI test viewer.
- **Inside the licence:** QNX Everywhere does not allow QNX guests in a cloud environment, so the guests boot on a local machine or local runner and only the reports are sent on.
- **To show a result again later:** a saved run keeps the recorded calls, every disk, the check output and the command that boots each disk.

## What's next for Blackout

- Scenario keys for environment variables, data files and daemons.
- Keep calls from several processes in order.
- Source file and line in each finding.
- An aarch64 guest.
- Acknowledgments sent by QNX message passing (`MsgReply`) as well as printed lines.

## Scope and limits

Coverage applies to the recorded workload, one Power-Safe data filesystem, and one writer at a time. The interposer traces libc file operations in dynamically linked programs. Memory-mapped writes, statically linked writers, concurrent writers, full disks and write errors are outside it. A run that writes through a shared memory map on the filesystem under test is marked incomplete, so it cannot pass as clean. Only the x86_64 QEMU target has been run.

## Built during the hackathon

Blackout is a new project. Its first commit is dated 9 December 2026. Third-party code used as test workloads (SQLite and the open-source projects) is downloaded at pinned versions by scripts in the repository and is not part of it. The code was written with an AI coding assistant, which the commit trailers record. Blackout itself has no AI features: every verdict comes from a recorded run on QNX.

## Try it

```sh
source ~/qnx800/qnxsdp-env.sh
./scripts/build-guest.sh
make
./bin/blackout doctor
./bin/blackout run demos/config/update-buggy.yml --confirm
```

Step-by-step exercise: [Verify that a two-file update survives power loss on QNX 8.0](https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md).
`````

### Baseline sentence, held back

This is the before-and-after number the description lacks. It is kept out of the block above
because it does not yet meet the rule that every number comes from a run a command in the
repository reproduces: `scripts/baseline.py` is committed now, but its saved run
(`runs/baseline/baseline-results.json`) was made on 10 December, before the engine edits were
committed in `ca4d4bf`.

Once the script has been run on the submitted commit, check the counts
against the new `baseline-results.json` and paste this as the last sentence of the second
paragraph of "Who it is for":

```markdown
We ran that comparison on the 15 bundled scenarios, 8 with a known defect and 7 without. A restart-and-health check reported 0 of the 8. Five power cuts per scenario without Blackout, four at random moments and one right after the workload returned, reported 4. Blackout reported all 8. None of the three raised a finding on the 7 scenarios without a defect. `python3 scripts/baseline.py --group demos`
```

Two limits to respect when it goes in:

- **Counts only.** The script also records wall-clock seconds per scenario. Those include QNX
  guest boots, so they stay out of the description, the README and the video.
- **"Known defect" means predicted.** The 8 and the 7 are the labels in the script, which
  follow the predictions in `demos/expected.json`. Say so if a judge asks how they were chosen.

The same file has a second group for seven open-source scenarios. It stays out for the reason
given under [what the text leaves out](#numbers-quoted-and-where-they-come-from).

### Built with

Devpost takes these as tags. Type each one and press Enter.

```text
python, c, qnx, qcc, qemu, kvm, make, shell, ssh, yaml, html, junit
```

### Try it out links

```text
https://github.com/miwas1/blackout
https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md
https://github.com/miwas1/blackout/blob/main/docs/VALIDATION.md
```

The usage site in `site/` has no public address recorded in the repository. If it is
deployed before the deadline, add its address here as the second link.

### Image gallery

Devpost shows gallery images at a 3:2 ratio and accepts JPG, PNG or GIF up to 5 MB each. The
two screenshots in `docs/img/` are portrait and would be cropped, so seven 1280 x 854 stills
were exported from the demo video into `runs/submission/gallery/`. Upload them in this order.
If the form has a separate thumbnail upload, use `01-title.png`.

| File | Caption to type |
| --- | --- |
| `01-title.png` | Blackout: power-loss testing for QNX 8.0 applications |
| `02-run-on-qnx.png` | One recorded run on QNX 8.0 gives every disk a power cut could leave |
| `03-live-power-cut.png` | The finding is confirmed by killing the virtual machine at that call |
| `04-report-finding.png` | The report names the broken rule and gives the replay command |
| `05-replay-failing-disk.png` | Replay boots QNX on the exact failing disk |
| `06-snapshot-hold-fix.png` | The fix: a Power-Safe snapshot hold around the two writes |
| `07-fixed-run-and-gate.png` | The fixed build passes, and the gate guards later builds |

### Video demo link

The file is `runs/submission/blackout-demo.mp4`: 1 minute 59 seconds, 1280 x 720, captions on
screen and no audio track. Upload it to YouTube with visibility **Public**, then paste the
watch URL into the form.

```text
YouTube URL: (paste after upload)
```

Title for YouTube:

```text
Blackout: power-loss testing for QNX 8.0 applications (QNX Global Hackathon)
```

Description for YouTube:

```text
Blackout is a Linux host tool that tests what a QNX 8.0 application brings back after a sudden power loss. This demo records a two-file gateway configuration update on QNX 8.0 (x86_64 in QEMU), confirms the failure with a live power cut, replays the failing disk, and verifies a fix that uses a Power-Safe snapshot hold.

0:08 The scenario file
0:20 Recording the workload on QNX 8.0
0:31 A live power cut confirms the finding
0:46 The report
1:02 Replaying the failing disk
1:16 The fix: a snapshot hold
1:29 The fixed build and the CI gate

Source (Apache-2.0): https://github.com/miwas1/blackout
```

## Step 3: Additional info

Labels may differ on the form. Each row is one answer.

| Question | Answer |
| --- | --- |
| Category | **Developer Tooling & Host Tools** |
| Public code repository URL | `https://github.com/miwas1/blackout` |
| Codelab or tutorial URL (Best Codelab / Tutorial bonus) | `https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md` |
| Upstream project URL | Leave empty. It applies to Open-Source Contribution & Ports only. |
| Pull request URL | Leave empty, for the same reason. |
| QNX version | QNX SDP 8.0 (QNX OS 8.0.0) |
| Target | x86_64 in QEMU |
| Toolchain | `qcc` 12.2.0 with `-Vgcc_ntox86_64`, from QNX SDP 8.0 |
| Host platform | Linux, with Python 3, GNU Make, an OpenSSH client and QEMU that has the `blklogwrites` driver |
| New or existing project | New. See the block below. |
| Individual, team or organization | The entrant's answer. If a team, every invitation must show as accepted under **Manage Team**. |
| Country, eligibility and rules agreement | The entrant's answers. |

If the form asks how the project was created or updated during the submission period:

```text
Blackout is a new project created during the submission period. The first commit in the public repository is dated 9 December 2026 and all of its history falls inside the period. Third-party programs used as test workloads (SQLite, FlashDB, Vim, Mosquitto, dnsmasq, dlt-daemon) are downloaded at pinned versions by scripts and are not part of the repository.
```

If the form asks where reviewers can verify QNX use, outside the description:

```text
Blackout is a host tool that tests software for QNX 8.0. Target code is built with qcc -Vgcc_ntox86_64 (Makefile). The guest image is built with mkqnximage (scripts/build-guest.sh). Every verdict comes from a QNX 8.0 guest: blackout/pipeline.py (record, recover_one, live_cut, replay) and blackout/guest.py (Guest.start, Guest.kill). QNX-specific mechanisms: Power-Safe snapshot semantics (blackout/model.py), the snapshot-hold devctl DCMD_FSYS_FILE_FLAGS / QNX6FS_SNAPSHOT_HOLD (target/libblackout.c, demos/config/cfgupd.c), mkqnx6fs and chkqnx6fs on every disk. Full map: docs/QNX_USAGE.md. In the video: 0:20 recording on QNX, 0:31 live power cut, 1:02 replay, 1:16 snapshot hold.
```

If the form asks for testing instructions:

```text
Requirements: a Linux host with Python 3, GNU Make, an OpenSSH client and QEMU with the blklogwrites driver (Debian/Ubuntu packages qemu-system-x86 and qemu-utils), plus QNX SDP 8.0 installed through QNX Software Center (free with QNX Everywhere). KVM makes guest boots faster.

From the repository root:

  source ~/qnx800/qnxsdp-env.sh
  ./scripts/build-guest.sh
  make
  ./bin/blackout doctor
  ./bin/blackout run demos/config/update-buggy.yml --confirm
  ./bin/blackout run demos/config/update-fixed.yml

The first run exits 1 with findings and the second exits 0. Each prints the path of its report.html.

Without a QNX install: open docs/demo-report/meter-buggy.html and docs/demo-report/meter-compare.html from a clone of the repository, or run "make test" for the Linux-only unit tests of the host logic.
```

The **Best use of QNX-specific Technologies** bonus has no field of its own. The section
"Where to verify the QNX connection" in the description is what a judge reads for it.

## Numbers quoted and where they come from

Every figure in the text above, with its source. If any commit after `68f86af` touches
`blackout/` or `target/`, run the commands again and correct the text before submitting.

| Figure | Source | Command |
| --- | --- | --- |
| 15 scenarios, 7 programs, all as predicted | [VALIDATION.md](VALIDATION.md), results table | `./scripts/validate.sh` |
| 32 findings, none in a fixed build | same table | same |
| 22 live cuts confirming 24 findings before staged confirmation | same table | same |
| 330 of 330 sweep cuts inside the model | [VALIDATION.md](VALIDATION.md), sweep table | `python3 scripts/sweep.py --timer runs/<name> ...` |
| 28 open-source scenarios, 67 of 68 predictions | [oss/RESULTS.md](../oss/RESULTS.md), results table | `oss/run.sh flashdb vim mosquitto dnsmasq dlt-daemon` |
| 73 unit tests | `make test` on 11 December 2026, on `ca4d4bf` plus document-only commits | `make test` |
| Video length and timestamps | `runs/submission/blackout-demo.mp4`, slide changes at 8, 20, 31, 46, 62, 76, 89 and 103 seconds | `ffprobe runs/submission/blackout-demo.mp4` |
| First commit 9 December 2026 | repository history | `git log --reverse --format=%ad --date=short` |
| Gateway demo: 8 calls, 7 distinct disks | `runs/gateway-config-update/results.json`, and the output quoted in the README | `./bin/blackout run demos/config/update-buggy.yml --confirm` |
| Baseline: 0, 4 and 8 of 8 defective scenarios; no finding on 7 clean ones (held back) | `runs/baseline/baseline-results.json`, group `demos` | `python3 scripts/baseline.py --group demos` |

Figures quoted from outside sources, read on 10 December 2026. They are not measurements of
ours and no command reproduces them.

| Figure | Source |
| --- | --- |
| 1,100 automotive software developers; debugging and testing the most cited challenge, at 44% | QNX press release for the 2026 Under the Hood: SDV Developer Report, 21 October 2026 |
| 11 programs, 60 crash vulnerabilities | Pillai et al., "All File Systems Are Not Created Equal", OSDI 2014, abstract |
| ALICE and CrashMonkey record a run and rebuild crash states (no figure; a claim about prior art) | Pillai et al., OSDI 2014, abstract; Mohan et al., "Finding Crash-Consistency Bugs with Bounded Black-Box Crash Testing", OSDI 2018, abstract. Read on 11 December 2026 |
| A snapshot is made on `sync()` or `fsync()`, or from the periodic timer | QNX SDP 8.0 Utilities Reference, `fs-qnx6.so`, option `snapshot=` |
| Industries QNX serves | "About QNX" on qnx.software |

What the text leaves out on purpose:

- **Individual findings on the open-source projects.** [oss/RESULTS.md](../oss/RESULTS.md)
  says they have not been sent to the maintainers. The description quotes only how many
  predictions matched.
- **Any timing or behaviour figure for QNX itself.** The licence bars publishing evaluations
  of QNX software. [What the licence says](HACKATHON.md#licence-terms-that-constrain-the-repo)

## Final checks

- [ ] `main` on GitHub is the revision to be judged, and this page's numbers match it.
- [ ] The submitted commit is tagged and the tag is pushed.

  ```bash
  git tag -a submission -m "QNX Global Hackathon submission"
  ```

  ```bash
  git push origin submission
  ```

- [ ] In a signed-out browser: the repository opens, the About panel shows **Apache-2.0**,
      and every link in the description opens.
- [ ] In a signed-out browser: the YouTube video plays and is under three minutes.
- [ ] The category on the form reads **Developer Tooling & Host Tools**.
- [ ] The codelab URL is in its own field, not only in the description.
- [ ] If entering as a team, all invitations are accepted.
- [ ] Submitted before **15 December 2026, 20:00 Lagos (2:00 p.m. ET)**. The repository and
      the video stay public until judging ends on 29 January 2027.
