# Blackout Devpost submission draft

## Project fields

| Field | Value |
| --- | --- |
| Project name | Blackout |
| Category | Developer Tooling & Host Tools |
| One-line pitch | Reproduce power-loss bugs in QNX applications from a single recorded workload. |
| Source repository | [miwas1/blackout](https://github.com/miwas1/blackout) |
| Licence | [Apache-2.0](../LICENSE) |
| Built with | Python 3, C, QNX SDP 8.0, `qcc` 12.2.0, QEMU, fs-qnx6 |
| Best Codelab / Tutorial | Use the [public tutorial URL](https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md) after publishing this revision. [Local draft](CODELAB.md) |

## Description

Embedded teams depend on a device coming back with usable data after a sudden power loss.
A gateway may save one half of a configuration update, or tell a client that a reading was
stored before the next boot can actually recover it. Those failures are difficult to reproduce
because they depend on the point at which power was lost.

Blackout is a Linux host tool that tests those cases on QNX 8.0. A developer supplies a
workload, the application's startup recovery command, and checks that describe what should
survive. Blackout records the workload, reconstructs possible snapshots of the data disk, and
boots a fresh QNX guest on each distinct state. It reports which application rules failed,
can confirm findings by abruptly stopping QEMU, and provides a replay shell on the saved disk.
Its offline HTML report is shareable, and the JSON and JUnit outputs support regression checks
in development and CI.

### Where to verify QNX use

- **Build and boot.** The Makefile cross-compiles the interposer, helper, and demo programs
  with QNX SDP 8.0 and `qcc -Vgcc_ntox86_64`. The guest script builds the x86_64 QNX image
  with `mkqnximage`. [Build instructions](https://github.com/miwas1/blackout#quick-start) · [Makefile](https://github.com/miwas1/blackout/blob/main/Makefile) · [Guest build](https://github.com/miwas1/blackout/blob/main/scripts/build-guest.sh)
- **QNX Power-Safe snapshots.** The interposer's `settle` function marks fs-qnx6 snapshots
  in the block log. Its `devctl` wrapper tracks `DCMD_FSYS_FILE_FLAGS` and
  `QNX6FS_SNAPSHOT_HOLD`, which the fixed gateway uses to keep a two-file update together.
  [Interposer](https://github.com/miwas1/blackout/blob/main/target/libblackout.c) · [Gateway fix](https://github.com/miwas1/blackout/blob/main/demos/config/cfgupd.c)
- **Recovery and replay on QNX.** The host's `record`, `_recover_script`, `live_cut`,
  and `replay` functions run the workload, check and mount the saved filesystem, and
  inspect what the application recovers on a fresh QNX guest. The gateway demo shows
  an inconsistent configuration in the buggy build and matching files in the fixed build.
  [Pipeline](https://github.com/miwas1/blackout/blob/main/blackout/pipeline.py) · [QNX evidence map](https://github.com/miwas1/blackout/blob/main/docs/QNX_USAGE.md) · [Validation](https://github.com/miwas1/blackout/blob/main/docs/VALIDATION.md)

## Form checks

- Choose **Developer Tooling & Host Tools** and use the English description above. Blackout
  is an original host tool built during the submission window. The upstream applications
  in the test harness serve as workloads.
- Use a public repository revision containing this draft's linked files. Verify the Apache-2.0
  licence and README from a signed-out browser.
- Upload the 1 minute 59 second video at `runs/submission/blackout-demo.mp4` as **Public**
  on YouTube and add the URL to the video field. Verify playback while signed out.
- If entering as a team, use **Manage Team** to confirm acceptance of every invitation and
  the authority of the submitting representative.
- Keep the repository and video accessible through judging. Submit before **15 December
  2026 at 20:00 Lagos time (2:00 p.m. EST)**. [Official rules](https://qnx.devpost.com/rules) · [Organizer checklist](https://qnx.devpost.com/updates/47609-one-week-left-your-submission-checklist)
