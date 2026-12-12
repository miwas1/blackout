# Blackout | Devpost submission copy

**Category**  Developer Tooling & Host Tools

**Pitch**  Blackout tests what survives a power cut on QNX 8.0. Reproduce a failed update, inspect the files on a fresh guest and block the regression in CI.

## About the project

A field gateway reports a successful remote update. Power fails. The device boots and its recovery command completes, yet it has a new server address and an old key. It may take a site visit to reconnect it. The team that owns the updater needs to catch this before shipping.

Blackout is a Linux host tool for testing QNX 8.0 applications. Give it a workload, recovery command and rules for the data customers depend on. It records file operations on a QNX guest, reconstructs candidate disks, boots a fresh guest for each distinct image and runs your recovery and checks. The offline report shows the affected calls. Replay opens a disposable copy on QNX. JUnit and a regression gate support release decisions.

### What the demonstration shows

Our gateway replaces each file using a temporary file, sync and rename. The second sync can make the first rename durable before the second rename happens. The two files can each be valid while their versions disagree.

The report groups three findings into two broken promises. At 1:11 we boot the reconstructed disk for call 7 and run the checker on QNX 8.0.0. At 1:24 and 1:35 we terminate two live VMs after the same success message at call 8. One recovers versions 2 and 1. The other waits for a periodic snapshot and recovers 2 and 2. Both outcomes are possible.

At 1:47 we put both writes inside a QNX Power-Safe snapshot hold. We release it, sync the directory and acknowledge the update. Blackout now sees two distinct images and both rules pass. The CI gate accepts the change and blocks a rollback. A separate process-exit test shows how Blackout reports missing evidence.

### Why QNX matters

A real-time gateway must resume useful service after an interruption. A boot check alone cannot tell whether it can reconnect. Here the storage contract determines what a reboot can expose. Blackout exercises the target's actual filesystem, recovery program and synchronization operations. It tests data durability. It makes no scheduling or certification claim.

- [Makefile](https://github.com/miwas1/blackout/blob/main/Makefile) cross-compiles with QNX SDP 8.0 and `qcc -Vgcc_ntox86_64`. [build-guest.sh](https://github.com/miwas1/blackout/blob/main/scripts/build-guest.sh) builds an x86_64 QEMU image with `mkqnximage`.
- [libblackout.c](https://github.com/miwas1/blackout/blob/main/target/libblackout.c) runs inside QNX. `record`, `settle` and `write_marker` connect traced calls to the host block log. The `devctl` wrapper tracks snapshot holds. [blackout-helper.c](https://github.com/miwas1/blackout/blob/main/target/blackout-helper.c) checks filesystem flags in `wait_snapshot`.
- [pipeline.py](https://github.com/miwas1/blackout/blob/main/blackout/pipeline.py) rebuilds the candidates and runs recovery. `live_cut` terminates a QEMU guest with forced snapshots disabled. `link_live` compares observed checks with permitted outcomes. `replay` boots a saved candidate.
- [cfgupd.c](https://github.com/miwas1/blackout/blob/main/demos/config/cfgupd.c) implements both protocols. Inspect `snapshot_hold`, `QNX6FS_SNAPSHOT_HOLD` and the two versions of `cmd_apply`.

### How we tested it

In an archived sweep across 15 controlled scenarios, each scenario's recovery command succeeded on all 330 VM interruptions. On those same boots, application rules exposed 49 failures across eight scenarios. Ten became failures only because the application had already reported success. These counts include repeated cuts and deliberately faulty programs. They measure the difference between two checks on identical boots. They cannot estimate a field failure rate.

Our separate scenario suite includes a prepaid meter, an application installer, diagnostic logging, telemetry, an alarm audit trail, gateway configuration and a ledger built with upstream SQLite. All 15 scenarios matched the published expectations. Across 672 reachable pairs, the suite reported 38 findings. Twenty-five live VM cuts confirmed 32 of those findings. The other six exercise retry behavior across another reboot. [Methods, results and reproducible commands](https://github.com/miwas1/blackout/blob/main/docs/VALIDATION.md)

### What was difficult

A live reboot can match several reconstructed images. We distinguish exact check output from agreement on verdicts alone. We also learned that a process can exit with writes under a hold. Without a captured release the earlier tool could check only the setup disk. Blackout now flags that gap as incomplete. The next useful extension is tracing more ways a writer can change data.

### Scope and development

The project was built during the hackathon in December 2026. The current model covers one recorded workload, one writer at a time, one Power-Safe data filesystem and supported calls in dynamically linked programs. The rules are supplied by the developer. VM termination models sudden power loss. Physical storage faults and concurrent writers require other tests.

**AI assistance.** We used AI coding assistants, including Claude Code and OpenAI Codex, to help write and review the code, tests, documentation, the guide's translations and the demo video. The narration voice is generated with ElevenLabs. Every number and every output shown comes from a real run on QNX 8.0 that a command in the repository reproduces.

## Form links and build instructions

- **Public repository** [miwas1/blackout](https://github.com/miwas1/blackout) · Apache-2.0
- **Tutorial bonus field** [Gateway codelab](https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md)
- **Developer guide** [Blackout Docs](https://blackout-docs.amplify.app/)
- **Build and run** [Linux setup and quick start](https://github.com/miwas1/blackout#quick-start)
- **Built with** Linux, Python, C, QNX SDP 8.0, QEMU, Power-Safe, qcc, mkqnximage, OpenSSH.

On Linux with Python 3.9+, GNU Make, OpenSSH, QEMU with blklogwrites and QNX SDP 8.0 installed, run the following from the repository root. The first workload intentionally returns 1. The fixed workload returns 0.

```sh
source "${QNX_BASE:-$HOME/qnx800}/qnxsdp-env.sh"
./scripts/build-guest.sh
make
./bin/blackout doctor
./bin/blackout run demos/config/update-buggy.yml --out runs/before --confirm
./bin/blackout run demos/config/update-fixed.yml --out runs/after
./bin/blackout gate runs/before runs/after
```

## Optional form fields

**New project.** Blackout was created in the submission period. The first local commit is dated 9 December 2026. The project includes the target interposer, Linux reconstruction and replay engine, test workloads, offline reports and codelab.

**Evidence of QNX use.** Our Linux host tests applications inside QNX 8.0.0. The Makefile cross-builds target C with `qcc -Vgcc_ntox86_64`. The guest is built with `mkqnximage`. See `target/libblackout.c` for the snapshot hold and release handling, `target/blackout-helper.c` for the filesystem-flag checks, and `blackout/pipeline.py` for live VM cuts and replay. At 1:17 in the video the guest prints its OS version and the checker detects mismatched versions.

**Try without an SDK.** Clone the repository and open `docs/demo-report/gateway-buggy.html` and `gateway-compare.html` in a browser. Select call 7 on the timeline. Run `make test` for host-only tests.

**Local media.** The upload file is `submission/Blackout-QNX-8.mp4`. The same folder contains a caption file, thumbnail, suggested YouTube description and numbered gallery frames. Use the new gallery in order to keep screenshots consistent with the video.

## Entrant checklist

Checked against the [official rules](https://qnx.devpost.com/rules) on 11 December 2026. Field names may vary in the authenticated form.

- Publish the reviewed revision and verify anonymous access to the code, Apache-2.0 license, codelab and build instructions. Check sample report links after deployment.
- Upload the new English demo to **public YouTube**. Verify playback signed out and put its watch link in the video field. The English captions are also burned in. A local file or repository link cannot complete this field.
- Enter the tutorial link separately. Select one category. Confirm team membership, authority, ownership, third-party permissions, eligibility and any required disclosures. The demo's narration is synthetic, generated with ElevenLabs, and it has no music.
- Submit before **15 December 2026 at 20:00 Lagos time**. Keep the tested project freely accessible through **29 January 2027 at 23:00 Lagos time**.
