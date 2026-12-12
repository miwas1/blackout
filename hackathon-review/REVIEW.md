# Blackout | QNX Global Hackathon review

**11 December 2026 · Developer Tooling & Host Tools · Strict assessment**

**72/100. Strong technical fit. Hold the current submission for corrections.** I would pass the project's QNX relevance and viability screen. I would challenge the correctness of its clean verdict before recommending a category prize. The distinction matters because a release engineer acts on a green result.

The most compelling demonstration is already in the tool. The gateway reports success after replacing two configuration files. The filesystem mounts and application recovery succeeds. The files can still come back at incompatible versions. Blackout reproduced that failure, let me inspect the disk on QNX 8.0, and distinguished the fixed build from the buggy one in both directions.

The most serious defect is also specific to this design. **A writer can exit holding a snapshot after changing only one file. Blackout passed that run twice. Both times, a VM cut after waiting for a periodic snapshot recovered mismatched versions.** The [initial verdict](evidence/exit-before.json) and [subsequent live result](evidence/exit-after.json) show why the tool needs a third answer when capture is incomplete.

| Criterion | Score | Main reason |
|---|---:|---|
| Technological Implementation | **20/25** | Genuine QNX build, target orchestration, reconstruction and live confirmation. One demonstrated false pass and weak validation safeguards. |
| Design | **18/25** | A coherent path from scenario to replay and CI. The report overstates certainty, and one auxiliary script can erase evidence. |
| Potential Impact | **15/25** | Credible user and concrete consequences. The draft lacks a defensible paired result and independent use evidence. |
| Innovation & AI Creativity | **19/25** | Snapshot-aware application testing, staged cuts, and retry checks are distinctive. The closest alternative needs a stronger comparison. |
| **Total** | **72/100** | **Engineering merits assessed separately from required submission items.** |

This independent score measures readiness. It does not predict placement. The [official rules, §§4 and 6](https://qnx.devpost.com/rules) establish a viability screen, four equal criteria and the listed tie order, starting with implementation. The 20 checks below use the structure of the local rehearsal rubric with independent evidence. Each earns 0–5. A 3 needs a working example, 4 needs a meaningful variation or comparison, and 5 needs unusually convincing verification of that particular capability. A material false pass or avoidable data loss blocks my recommendation regardless of the sum.

[Verification](#1-what-i-verified) · [QNX evidence](#2-eligibility-and-qnx-evidence) · [Findings](#3-findings-in-priority-order) · [Rubric](#4-detailed-scoring) · [Impact](#5-make-the-impact-and-novelty-claims-defensible) · [Devpost and video](#6-submission-and-video-review) · [Action plan](#7-what-to-do-before-15-december)

## 1. What I verified

I treated the public revision as the deliverable. I also reviewed local changes and private evidence to distinguish fixes in progress from what a judge sees.

- **Public source.** The anonymous GitHub API reported public, non-fork, Apache-2.0, default branch `main` at [ca4d4bf](https://github.com/miwas1/blackout/tree/ca4d4bfb8c8bbe4f918addf354659e3d5a1f63d9). The repository, [codelab](https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md), [documentation site](https://blackout-docs.amplify.app/) and [comparison](https://blackout-docs.amplify.app/reports/meter-compare.html) opened anonymously. I checked site interactivity using a local build.
- **Local source.** `ee92e66` was three documentation commits ahead. There were also 13 modified tracked files and untracked issue templates before this review. The pending engine changes concern guest lifecycle and interruption handling. The hold logic, model and core pipeline implicated below are shared. I made no changes to the application's implementation, its submission text, Git configuration or publication state.
- **Fresh execution.** I exported the public Git tree to a new directory, used the host's existing SDP installation, built a new guest with `mkqnximage` and compiled with `qcc -Vgcc_ntox86_64`. The target executable referenced `ldqnx-64.so.2`. Local QEMU 10.2.1 with KVM and all ten `doctor` checks passed. Replay printed QNX 8.0.0 x86_64. The restricted shell initially blocked the SDK licence lock and guest connections. These checks succeeded on the local host. The machine already had the SDK installed.
- **Host and interface.** All 73 tests passed on the public tree and the working copy. The documentation built. At 1360 and 390 pixels, Chromium showed no page-wide horizontal overflow on the pages sampled. Search returned results. Selecting a report column and pressing the right arrow updated the call hash and active column. I inspected the local MP4 and its scene changes offline. I did not verify a public YouTube upload or the signed-in form.
- **Existing evidence.** I checked the stored 15-scenario validation campaign, archived 330-cut sweep, 28 open-source cases and baseline records. I re-evaluated the 15 and 28 saved sets with the host logic. I did not rerun all of those guests. The full sweep is an earlier campaign. Private runs should earn public credit only after their provenance and relevant results are made reviewable.

### Fresh results from the public build

| Check | Observed | What it establishes |
|---|---|---|
| Buggy gateway with `--confirm` | Exit 1, 8 calls, 9 snapshot positions, 7 distinct images, 19 reachable pairs | Three findings in two problem groups. All three had matching live outcomes. |
| Replay of call 7 | QNX 8.0.0, network v2, credentials v1, consistency check exit 1 | A developer can inspect the mixed configuration directly, before recovery. |
| Cut after call 8, immediately vs waiting | Immediate cut matched call 7 and broke both rules. Waited cut matched call 8, both v2, exit 0. Both saw the acknowledgment. | Same application boundary, different permitted results. This is the clearest explanation of the model. |
| Fixed gateway and replay of call 5 | Exit 0, 5 calls, 2 distinct images. Both version checks passed on replay. | The tested update protocol changes the result. |
| CI comparison | Buggy → fixed 0, fixed → buggy 1, incompatible scenarios 2 | The ordinary regression path works. |
| Shared writable mapping challenge | Exit 3 with a JUnit error | Supported detection of a known blind spot prevents a clean verdict. |
| Reused nonempty output path | Exit 2, prior `results.json` SHA-256 unchanged | The main CLI protects a previous run. |
| New process-exit scenario, tested twice | Initial 0, waited cut 1 each time. Re-report after the cut returned 3. | A supported single writer can produce a false pass before manual confirmation. |

[Gateway transcript](evidence/gateway.txt) · [Buggy result](evidence/gateway-buggy.json) · [Fixed result](evidence/gateway-fixed.json) · [Process-exit transcript](evidence/exit-hold.txt). The transcript omits a synthetic key value. These are application observations. The review bundle contains no guest image, private key, target executable or raw disk.

## 2. Eligibility and QNX evidence

**Provisional Stage One pass.** The reusable deliverable is a Linux tool for QNX application developers. Remove all seven demos and the scenario format, guest controller, tracer, reconstruction, recovery, checker, replay and gate remain useful. The [event description](https://qnx.devpost.com/) and [organizer updates](https://qnx.devpost.com/updates) explicitly accommodate host tools and interpreted code. No physical board, driver, upstream pull request, AI feature or additional category is necessary.

| Evidence a reviewer can inspect | Why it matters |
|---|---|
| [Makefile](../Makefile) and [scripts/build-guest.sh](../scripts/build-guest.sh) | Cross-build target C and construct the actual x86_64 guest from the developer's SDP. |
| [blackout/guest.py](../blackout/guest.py), `Guest.start`, `logged_disk`, `Guest.kill` and [blackout/disk.py](../blackout/disk.py) | Boot an IFS, use an isolated overlay, attach the data and marker partitions, log block operations, terminate the VM without guest shutdown. |
| [target/libblackout.c](../target/libblackout.c), `bo_setup_impl`, `settle`, `write_marker`, `devctl` and `released` | Map observed calls to block-log positions and model when Power-Safe holds suppress snapshots. |
| [target/blackout-helper.c](../target/blackout-helper.c), `wait_snapshot` | Poll `DCMD_FSYS_FILE_FLAGS` and `FS_FLAGS_DIRTY` so an earlier commit can precede a later acknowledgment and cut. |
| [blackout/wlog.py](../blackout/wlog.py), `Rebuilder` and [blackout/model.py](../blackout/model.py), `Model` and `judge` | Recover candidate images, deduplicate them and attach rule obligations to reachable states. |
| [blackout/pipeline.py](../blackout/pipeline.py), `record`, `_recover_state`, `live_cut`, `link_live`, `replay` | Format, check and mount the disk, run the actual app and distinguish reconstructed evidence from subsequent live checks. |
| [demos/config/cfgupd.c](../demos/config/cfgupd.c), lines 80–107 and 113–135 | Both the faulty protocol and a working QNX-specific fix are inspectable. The hold is material to the design. |

The [QNX 8.0 snapshot guide](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.user_guide/topic/fsystems_QNX6_snapshots.html) supports the filesystem-wide snapshot mechanism and automatic release on termination. The [filesystem reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/f/fs-qnx6.so.html) documents the timer and permissions. The guide does not establish complete coverage of all application executions. Treat call atomicity, one writer, the supported libc surface and the handling of `fdatasync` as explicit model assumptions with dedicated tests.

### Submission readiness

| Item | Assessment |
|---|---|
| Public repository and detectable licence | Verified. First local commit 9 December 2026. Public repository created 10 December. No QNX images or SDK artifacts apparent among the tracked files checked. |
| Platform and build instructions | Core build verified. Specify Linux, Python 3.9+ as a minimum for [`ElementTree.indent`](https://docs.python.org/3/library/xml.etree.elementtree.html#xml.etree.ElementTree.indent), tested Python version, OpenSSH client, QEMU utilities and SDP. `doctor` currently fails without KVM while the runtime offers emulation. Document the tested KVM configuration and distinguish a warning from a hard prerequisite. |
| Description and category | [Submission draft](../docs/SUBMISSION.md) has a strong evidence map, with stale totals and overstated certainty. Select Developer Tooling & Host Tools only. Form state unverified. |
| Public demo | **Unverified required item.** Local file is 119 seconds, 1280×720, captions, no audio track. The draft contains a placeholder. Confirm a public YouTube watch URL in Devpost and signed-out playback. English captions are useful. Review third-party rights before upload. |
| Entrant and rights | Personal eligibility, team acceptance, representation, support or licence conflicts and ownership require entrant confirmation. The [non-commercial licence](https://www.qnx.com/download/feature.html?programid=51624) includes restrictions on publishing evaluations of QNX software and conditions for cloud use. Describe the local configuration used. Keep claims about Blackout and application outcomes. Avoid categorical statements covering every licence arrangement. |
| Bonuses | Strong case for QNX-specific technologies. The public codelab is eligible in subject matter. Enter its URL in the dedicated field if competing. The [official rules, §§6 and 8](https://qnx.devpost.com/rules) permit only one bonus award per project. |
| Deadlines | Submit before **15 December 2026 at 20:00 Lagos time**. Keep evaluation access free and available through **29 January 2027 at 23:00 Lagos time**. The immutable revision link is a useful safeguard. A Git tag is optional. |

## 3. Findings in priority order

“Critical” means a plausible wrong release decision or loss of existing work. “High” means evidence can be overstated or an advertised comparison can miss a material change. The fixes below are recommendations. The review scripts are separate from the product.

### Critical · A snapshot hold released by process exit is invisible

**Reproduced twice on the public build.** I used the existing gateway setup, recovery and consistency check. A dynamically linked, single-process variant took a hold, overwrote `network.conf` and returned success without explicitly releasing the hold or closing its directory descriptor. There was no concurrent writer, memory mapping or failed write. The single rule was unconditional and required no acknowledgment.

The trace recorded a hold followed by an open and a write. The open and write had `under_hold=true` and no state. Only the setup disk was checked, yet the result showed three checked pairs, no missing evidence and no findings. [JUnit passed](evidence/exit-before.xml). A separate `cut --after 2 --wait` recovered network v2 and credentials v1. Blackout then flagged a model mismatch and [JUnit reported an error](evidence/exit-after.xml). This is a capture bug in Blackout.

- [target/libblackout.c](../target/libblackout.c) lines 352–389 and 805–913 track pending writes and release through intercepted operations. Process termination can release a hold without a matching wrapper event.
- [blackout/pipeline.py](../blackout/pipeline.py) lines 227–245 skip held calls without a release marker. Lines 806–831 treat those absent states as normal. [blackout/cli.py](../blackout/cli.py) lines 296–299 only auto-confirm findings. A false green does not invoke confirmation.
- **Minimum safe change.** Preserve process identity for holds and associated writes. If a writer ends with a pending held mutation and the release boundary cannot be located, mark that interval incomplete. Return 3 on an otherwise clean run, emit a JUnit error, and make `gate` reject the evidence. Preserve legitimate interior hold gaps in the fixed gateway. A stronger solution captures a verified post-exit boundary before another writer can start.
- **Acceptance.** The [reproducer](reproduce_hold.py) must return 0 as a regression test, meaning Blackout has stopped reporting the initial false pass and the live control still shows the mismatch. Test explicit release, last close, normal termination, abnormal termination and nested holds. The ordinary fixed build must remain green.

### Critical · The auxiliary workload runner can delete unrelated results

**Source inspection.** [oss/run.sh](../oss/run.sh) lines 14–22 derive `name` with `sed`, then recursively remove the resulting path before the CLI validates the file. An unmatched project glob, unreadable file or missing top-level name can leave the name empty. The removal then targets `runs/`. This checkout stores its sole visible video, gallery, sweeps and validation records there. I did not execute this deletion path.

**Fix before running the harness again.** Use a fresh campaign directory as in `scripts/validate.sh`. Reject missing inputs and invalid names, resolve all destinations below that directory, and give `oss/check.py` that same run root. Remove automatic deletion. Check confirmation status before printing success. Test missing and malformed input against a disposable directory with a sentinel file and an unrelated run. Both must survive.

### High · The sweep can silently certify an old or empty campaign

**Reproduced on the host.** [scripts/sweep.py](../scripts/sweep.py) lines 31–57 and 128–158 use the input directory basename as the cache identity. A complete eight-call gateway sweep was reused when a five-call fixed trace replaced the source under the same basename. It returned the old 18 cuts. Reporting an empty stored sweep printed `PASS` and returned 0. The summary also does not reject differing acknowledgments when a recovered result matches.

Record a run identifier and a digest of the source trace, scenario, guest/build provenance, and archived file hashes. Resume only on an exact match. Require one result per requested boundary and wait mode, including zero, without missing or duplicate cuts. Count acknowledgment differences as unresolved. A partial run should say how much remains. [Host checks and output](evidence/host-probes.txt) exercise the cache decision in isolation.

### High · The validation scripts can turn incomplete evidence into agreement

[scripts/validate.py](../scripts/validate.py) lines 35–49 and 125–130 derive exit 1 whenever findings exist. They check unanalysed states separately but lose other incomplete reasons in that case. Adding an incomplete reason to a copy of the real buggy result still produced `PASS` and 0. [oss/check.py](../oss/check.py) lines 33–50 and 69–81 accept absence of a finding for a predicted-clean rule and iterate only the rules present. They do not require complete capture or the full expected rule set.

Reject incomplete and unanalysed evidence independently of finding counts. Check both directions of the rule set, required operation identities, scenario provenance, expected statuses and required confirmations. Include the state or offending call and rule in a smaller set of reference assertions. Two displaced failures can preserve class totals. The observed archived 15- and 28-scenario result sets did not show those incomplete flags.

### High · CI can accept a smaller or weaker test

**Reproduced with copies of gateway results.** [blackout/pipeline.py](../blackout/pipeline.py) lines 930–975 omit `timeout` from the comparison contract, reduce recovery-cut coverage to a set of wait flags and rule names, and omit ordinary live confirmation coverage. Changing the timeout from 60 to 180, dropping one of two recovery trials with the same rules, and dropping all confirmations from an otherwise identical failing candidate each produced gate exit 0 in separate probes. The live-coverage example concerns unchanged pre-existing findings. Requiring identical cut counts on a genuinely fixed build would be wrong.

Include the check budget in the contract. Give recovery tests stable logical IDs and compare their obligations, including the originating operation and recovery phase. Keep flexibility for changed call numbers. Define whether matching live evidence is required for persisting failures and expose a strict option if necessary. Document how the gate groups failures by identity across intervals. Preserve the valid 8-call to 5-call fix.

### High · A matching check outcome is presented as proof of a specific disk

[blackout/pipeline.py](../blackout/pipeline.py) lines 569–639 compares check verdicts and recovery/check text. Its fallback accepts matching pass/fail values even when text differs. [tests/test_live.py](../tests/test_live.py) lines 68–73 deliberately preserves this behavior. [blackout/explain.py](../blackout/explain.py) lines 47–76 and 94–116 then speak of the guest coming back to a particular state. [The sweep audit](evidence/sweep.txt) found **97 of 330 cuts** whose exact outputs matched multiple distinct reconstructed images.

Keep separate labels for a reproduced rule violation, an exact output match, multiple compatible states and byte identity. `replay` boots a preserved reconstructed candidate. That is useful even when the live disk's byte identity was never established. Use “can recover to the call 7 state before a later snapshot” in the headline, CLI and JUnit. The fresh call 8 pair proves the missing qualification matters. The detail panel already contains a better explanation.

### High · Results and reproduction instructions refer to different campaigns

| Source | What it says or does |
|---|---|
| Public `ca4d4bf` | Validation and draft give 32 findings, 22 VM cuts and 24 confirmations. The draft says 70 tests. The public build ran 73. Its expected file already encodes the newer outcomes. |
| Local [validation](../docs/VALIDATION.md) and guide | The table and guide show 38 findings, 25 cuts and 32 confirmations. The surrounding text still places the table before staged confirmation. |
| Local [submission draft](../docs/SUBMISSION.md), lines 13–22, 117–121 and 340–352 | Retains the old result totals, an obsolete public revision and outdated publication tasks. The draft also says the site has no public address. |
| Local saved runs | [Explicit validation root](evidence/validation.txt) matches 15/15. Default `python3 scripts/validate.py` reads other folders here and matches 10/15. These discrepancies come from reading a different campaign. |
| Sweep | `runs/sweep-2026-12-10` contains the complete 330-cut archive. At review time `runs/sweep` held 175 cuts in 10 folders, with seven complete scenarios. Do not combine the two. |

[scripts/validate.sh](../scripts/validate.sh) lines 14–26 creates a unique subdirectory and skips three SQLite cases when the source is absent. The bare command in the draft cannot establish the 15-scenario claim from a fresh checkout. The next instructions in [docs/VALIDATION.md](../docs/VALIDATION.md) lines 111–121 point at the old paths. Use the printed run root for every later command. The public meter sample shows five findings, while the updated example shows eleven after retry checks were added.

Use a single final commit, record which campaigns belong to it and generate all counts from that evidence. Preserve the earlier sweep as explicitly historical unless repeated. Qualify “predictions first” to the cases where the history supports it. `9bc2913` precedes the four later demo programs. Expectations for the revised retry and confirmation behavior changed with the implementation.

### Other issues worth addressing

- **Silent empty capture.** [target/libblackout.c](../target/libblackout.c) lines 170–185 can leave tracing disabled. [blackout/pipeline.py](../blackout/pipeline.py) lines 218–245 and 869–905 require the helper's initial marker but no positive writer handshake. A host probe with only setup, a passing plain rule and no captured calls returned 0. A legitimate no-op is possible. Require capture evidence or an explicit no-op policy. Unsupported static writers should get a diagnostic when identifiable.
- **Binding a cut to a rerun.** [blackout/pipeline.py](../blackout/pipeline.py) lines 483–550 check the number of calls and pause events. A different sequence of the same length can pass that test. Compare normalized operation type, target path, successful write size and hold transitions through the boundary. Flag divergent traces before attaching a confirmation.
- **Cleanup in the working copy.** [blackout/guest.py](../blackout/guest.py) lines 210–238 can reread a leftover PID file after `self.pid` has been cleared. A second cleanup could signal an unrelated process if that PID has been reused. I found this risk by inspection. Make cleanup idempotent, verify process ownership and retire the file on exit.
- **Reproducibility and handoff.** [blackout/pipeline.py](../blackout/pipeline.py) lines 887–903 assign the target label as a constant. Save the actual guest identity, tool version, scenario and binary digests, guest image fingerprint, command, commit and dirty status. Record hashes of the checker and fixtures separately from the changing application. Avoid shipping SDK material. Explain that raw output and disk copies may contain customer data.
- **Smaller friction.** The report copy handler in [blackout/report.py](../blackout/report.py) lines 308–312 displays success without awaiting the clipboard result. Use the documentation site's fallback. The [rehearsal guide](../docs/REHEARSAL.md) links to a rubric ignored by Git. The draft lists `oss/run.sh` without project arguments, which selects no workloads. Correct those links and instructions.

## 4. Detailed scoring

These scores reflect the reviewed project and evidence available before this review. My new analyses describe opportunities to improve the submission. I have not awarded points for proposed work or assumed a second operator, customer trial or public submission.

### Technological Implementation · 20/25

| Test | Points | Reason |
|---|---:|---|
| T1 · QNX 8.0 integration | 5 | Cross-build, fresh guest, target-side code and OS identity verified. The fixed protocol materially changes eligible snapshots. |
| T2 · Engineering depth | 5 | The saved app updater at cut 11 matches call 6 when cut directly and call 7 when staged. The same final acknowledgment tests different obligations. A focused staged-cut unit test covers this distinction and a missing acknowledgment. |
| T3 · Verdict correctness | 3 | Both gateway controls behaved as expected. The process-exit variation invalidates confidence in a clean result. |
| T4 · Containment | 3 | CLI isolation and refusal to overwrite worked. The sweep cache and unsafe workload runner prevent a higher score. |
| T5 · Reproduction | 4 | Fresh main workflow, live checks, replay, negative control and 73 tests. Complete campaign instructions still need correction. Existing SDP and operator environment. |

### Design · 18/25

| Test | Points | Reason |
|---|---:|---|
| D1 · First use | 4 | Quick start, actionable prerequisite checks and expected output. No documented second newcomer result. |
| D2 · Developer workflow | 4 | YAML → record → failed check → replay → corrected build → regression gate is complete. First-party demo remains the easiest path. |
| D3 · Interpretation | 3 | Timeline, grouping, deep links and accessible text are strong. Certain statements in the summary conflict with the conditional model. |
| D4 · Recovering from mistakes | 3 | Core CLI preserved results on output reuse. The auxiliary workflow violates that expectation. |
| D5 · Daily integration | 4 | Offline HTML, JSON, JUnit, replay and a meaningful reverse-gate test. Lost coverage can evade the gate. |

### Potential Impact · 15/25

| Test | Points | Reason |
|---|---:|---|
| P1 · User and problem | 4 | A platform team responsible for paired gateway configuration has an identifiable failure and release decision. No measured field frequency or support cost. |
| P2 · Why this platform | 4 | The Power-Safe snapshot boundary changes which application state survives. The draft's general claims about real-time determinism exceed the evidence. |
| P3 · Fair alternative | 2 | A plausible health check and random-cut script exist. The random trial method does not establish useful sampling across the operation. |
| P4 · Demonstrated improvement | 2 | Measures and labels exist. The public draft withholds the paired comparison. The archived prediction agreement measures something different. |
| P5 · Adoption | 3 | Third-party workloads and CI outputs demonstrate transfer. The rehearsal table is blank, with no independent team or repeated use documented. |

### Innovation & AI Creativity · 19/25

| Test | Points | Reason |
|---|---:|---|
| I1 · Difference from alternatives | 3 | Clear technical distinction after inspecting the design and prior work. No strong head-to-head implementation comparison. |
| I2 · Non-obvious QNX use | 5 | A snapshot hold changes the reachability model and is also a developer remedy. Timer-only and staged cases go beyond testing explicit syncs. |
| I3 · Domain understanding | 4 | The paired cases distinguish independent file correctness, cross-file consistency, acknowledgment and retry. Hold termination is an unresolved boundary. |
| I4 · Evidence for the mechanism | 3 | Direct and staged cuts on a common workload show why the distinction matters. Ambiguous observations need a more careful fallback. |
| I5 · Transfer | 4 | The same engine handles queues, updates, ledgers and existing applications without embedding their expected answers. The new exit case limits generalization. |

The official creativity question evaluates originality and understanding. **No AI feature is required.** Keep the assistance disclosure accurate. A model-generated verdict would weaken the project's strongest property, which is that a developer can inspect how the answer was obtained.

## 5. Make the impact and novelty claims defensible

### The strongest available comparison

I re-counted the complete earlier sweep, per individual live VM cut. For the same boot, I compared the success of filesystem check, mount and recovery with the result after adding applicable application rules. Acknowledgment rules counted only when the corresponding name and operation ID were observed by that cut. Each cut counts once even if several rules failed. Retry trials were excluded.

| On the same 330 archived cuts | Count |
|---|---:|
| Successful check, mount and application recovery | 330 |
| At least one unconditional rule failed | 39 |
| Only an applicable acknowledgment rule failed | 10 |
| Total apparently healthy boots with an application failure | **49 across 8 of 15 scenarios** |
| Cuts with no applicable rule failure | 281 |
| Outputs compatible with at least one permitted reconstructed state | 330 |
| Outputs compatible with several distinct reconstructed states | 97 |

[Per-scenario accounting](evidence/sweep.txt) · [Read-only audit](audit_sweep.py). The script independently checks the complete immediate/waited grid, recorded versus live acknowledgment identities, rule results and compatible state outputs. It rejects omitted cuts, duplicated cuts and an incomplete run in negative tests. It cannot authenticate historical build provenance.

**Suggested public wording after publishing the method alongside the appropriate campaign.** “We rechecked 330 controlled VM interruptions across 15 scenarios. All 330 passed the filesystem, mount and recovery checks. On the same boots, application rules found 49 failures that those checks missed. Ten were visible only because the workload had already reported success.”

That establishes the value of the application checks. It does not measure how often devices fail in the field, the number of unique defects, random sampling efficiency, time saved or a false-negative rate. Several scenarios deliberately contain faults. A conventional rig with identical rules could detect the same failed boots. The next question is how Blackout reaches and replays the interesting points.

### Why the held-back baseline should stay out

[scripts/baseline.py](../scripts/baseline.py) lines 137–159 time a synchronous script transfer and execution, then use asynchronous launch, delay, another SSH operation to read the output and only then VM termination. Lines 282–311 use the measured window to choose delays. The code ignores some command statuses, tolerates output capture errors and can count unavailable evidence as a detected problem.

The older saved demo records give 0/8, 4/8 and 8/8 detected for the three approaches, with no alerts among seven controls. **All five trials had the same acknowledgment count within every one of the 15 scenarios.** Each demo's application-rule result was either 0/5 or 5/5. That is compatible with missing short vulnerable windows. It does not prove when the VM was cut. Simply rerunning the script at the final commit would leave the confound in place.

A stronger experiment predefines the rules, tracks the actual phase reached independently of the delay, keeps transport and capture failures separate, compares the same workload and check budget, and reports how many trials actually interrupted the workload. For the deadline, prefer the matched sweep result and a within-trace comparison.

### What is genuinely new here

[ALICE](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/pillai) already studied application update protocols. [CrashMonkey and Ace](https://www.usenix.org/conference/osdi18/presentation/mohan) established systematic crash testing of filesystems. Claim the narrower contribution. Blackout has the target produce candidate Power-Safe snapshots, links them to application calls with markers, tracks holds and acknowledged operations, and checks the resulting obligations through fresh QNX boots. It can then pause for an earlier commit, resume through an acknowledgment, and terminate the VM.

A useful check on that claim came from the saved results. Filtering findings to those marked `certain` still leaves all eight affected bundled scenarios with at least one finding. **The demos alone do not show that timer modeling finds more affected programs.** In the 28 external scenarios, 24 had some finding and only 17 retained one under that filter. Seven scenarios had only timer gaps, covering ten findings with recorded live confirmations. These were DLT rotation, two dnsmasq cases and four Vim cases. This retrospective filter only measures how the classification changes. [The external campaign](../oss/RESULTS.md) lists 67/68 matching rule predictions and one contrary FlashDB result. Seven LMDB scenarios were excluded. Agreement with author predictions is not detection accuracy, and a violated test rule need not be an upstream bug.

For a market argument, lead with one engineer maintaining a gateway that must reconnect without a service visit. A device can boot and still have incompatible settings and credentials. The release decision is whether to ship that updater. QNX matters because the tool exercises the target's actual storage and recovery contract. It measures no scheduler deadlines, hardware power circuitry or safety certification. [QNX's survey](https://qnx.software/en/press-release/2026/qnx-research-finds-automotive-developers-spend-more-than-a-third-of-their-time-on-software-plumbing) supports the general burden of testing. It does not measure demand for this specific tool.

## 6. Submission and video review

### The public story

The draft plus the local video answer three of four important questions well. A judge can identify the platform, explain what the developer does after a failure and locate the QNX-specific mechanism. The weakest answer is the measured improvement over current practice. The publishable portion of the local draft is about 2,500 words. Aim for a much shorter first screen with the failure, consequence, result and evidence links. Move the architecture tour and challenges below those facts.

**Suggested pitch**

> Blackout tests QNX 8.0 apps after abrupt VM shutdowns. It finds updates that survive half-finished, checks what the app promised, and replays the failing state.

**Suggested first paragraph**

> A gateway said “CONFIG APPLIED.” After reboot, its network settings were version 2 and its credentials were version 1. The disk mounted. Recovery succeeded. Our consistency check failed. Blackout turned one recorded update into seven distinct candidate disks on QNX 8.0. We reproduced the mismatch by stopping QEMU, replayed the failing state, then tested a fix that holds Power-Safe snapshots across both writes. The fixed workload passed its checks on both reconstructed states.

**Suggested evidence paragraph**

> The Linux host builds the target helper and interposer with `qcc -Vgcc_ntox86_64` and boots a locally built QNX 8.0 x86_64 image in QEMU. See `scripts/build-guest.sh`, `target/libblackout.c` (`settle`, `write_marker`, `devctl`), `blackout/pipeline.py` (`record`, `live_cut`, `replay`) and `demos/config/cfgupd.c` (`snapshot_hold`). Replay call 7 to inspect the two versions. Coverage is bounded to supported calls in a recorded single-writer workload on one Power-Safe data filesystem.

The current fixed build also changes the write protocol and the final sync placement. Avoid suggesting the paired demo isolates the hold as the only change. An extra control using the same two overwrites and final `fsync` without a hold would establish the hold's contribution directly.

### Demo critique and recommended cut

The [local demo](../runs/submission/blackout-demo.mp4) is legible, consistent, and comfortably under three minutes. The gateway is a good choice. The visible material mostly consists of title cards, terminal excerpts and a report still. The actual target identity is harder to see than the host's own labels. Silence is acceptable, but the static sections cost attention. I would keep the captions and capture a few operations continuously.

| Existing point | What I would show |
|---|---|
| 0:00–0:20 | Start with the success acknowledgment next to v2/v1. State the consequence for a gateway. Then show the two checks. |
| 0:20–0:46 | Keep the actual command visible as it runs. Label cuts as VM termination. Display the three confirmed rule failures and two problem groups. Mark any skipped waits. |
| 0:46–1:02 | Select call 7, point out the sync on the second temporary file and the already-renamed first file. Then show the acknowledgment at 8. |
| 1:02–1:16 | Run replay on screen. Show `uname -sr` and the version lines from both files. Run `cfgcheck consistent`. Omit credential contents. |
| 1:16–1:43 | Show `QNX6FS_SNAPSHOT_HOLD` and the actual `devctl` line. Contrast the held interval with the buggy timeline. Show 0 on the fixed run and 1 on the reverse gate. |
| 1:43–1:59 | Replace most of the closing card with the immediate and waited call 8 outcomes, or the matched 49/330 observation with its scope. End on the repository and codelab. |

The current [codelab](../docs/CODELAB.md) has a concrete objective. Improve it with a prediction before revealing the failure, expected version lines, a snapshot-permission note, a deliberately incomplete run and the **reverse** gate. A forward gate alone can pass unchanged failures. Ask readers to explain why the second file's sync can preserve the first rename. Keep all instructions together and link the same gateway report shown in the video.

## 7. What to do before 15 December

1. **Immediately protect the evidence.** Keep a separate copy of the submission media and measurements outside `runs/`. Replace the auxiliary runner's deletion logic. The local Git remote also contained a plaintext access token that appeared in diagnostic output. Revoke or rotate it, move authentication to a credential manager and inspect account activity using [GitHub's remediation guidance](https://docs.github.com/en/code-security/tutorials/remediate-leaked-secrets/remediating-a-leaked-secret). Pattern checks of tracked files and local Git history found no matching token or private-key marker. That does not establish where else it may have been logged. I did not use the token, change credentials or send anything to a maintainer.
2. **Fix the trust failures.** Guard unresolved holds, strengthen the empty-capture path, correct “always” language, reject stale and incomplete validation, and define CI coverage precisely. Add the demonstrated cases to regression tests. Prioritize evidence integrity over adding hosts, AI or new demos.
3. **Freeze a reviewable revision.** Rebuild from a clean tree. Rerun validation with SQLite. Keep the previous full sweep explicitly dated or use a fresh isolated sweep root. Publish a small sanitized manifest, checks, sample result and aggregate counts alongside the correct revision. Use 38 findings, 25 live VM cuts, 32 confirmed findings and six retry findings only if the selected campaign supports them. Cuts can confirm several findings. Use the new totals if any rerun differs.
4. **Finish the entry.** Align the README, submission, validation, hosted site, screenshots and demo. Verify public playback and repository access signed out. Enter the codelab URL separately, complete the required fields and save confirmation before the deadline. Account details and release decisions remain with the entrant.

### Reproduction notes

Run from the repository root. The first two commands are host-only. The sweep command needs the existing archived data. The stored [audit output](evidence/sweep.txt) remains readable without those files.

```sh
python3 hackathon-review/host_probes.py
python3 hackathon-review/audit_sweep.py runs/sweep-2026-12-10
```

After building the project and guest locally with the SDP environment sourced, run the isolated QNX regression case. It returns 1 when it reproduces the false pass, 0 when the initial verdict is no longer clean and the live control still fails, and 2 on an inconclusive control or setup error. It preserves evidence under a new temporary directory.

```sh
python3 hackathon-review/reproduce_hold.py
```

For a new campaign, use a clean checkout with no prior sweep cache. Build the guest once, include SQLite, and replace `RUN_ROOT` below with the exact directory printed by validation. A scenario with findings is expected to exit 1. The validator itself should return 0 when the expected suite matches. The sweep is optional for reproducing the gateway lesson.

```sh
source ~/qnx800/qnxsdp-env.sh
./scripts/build-guest.sh
make
make test
./bin/blackout doctor
./demos/sqlite/fetch.sh
./scripts/validate.sh
RUN_ROOT=runs/validation-REPLACE_WITH_PRINTED_SUFFIX
python3 scripts/validate.py --runs "$RUN_ROOT" --codes "$RUN_ROOT/validate.codes"
python3 scripts/sweep.py --timer "$RUN_ROOT"/*/
```

**Decision after fixes.** I would reconsider the recommendation when the held-exit case cannot turn green, the runner protects unrelated work, a fresh campaign produces matching public evidence, and a judge can verify the real QNX loop from the video alone. The project already has enough scope for this category.

