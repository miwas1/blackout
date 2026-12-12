# Blackout

Entry for the QNX Global Hackathon (Developer Tooling & Host Tools). A host tool that
answers: if power is cut at any moment, does a program storing data on QNX come back correct?

**Read [docs/BRIEF.md](docs/BRIEF.md) first.** It is the kickoff brief, saved verbatim: the
model, the pipeline, the phases, the gates and the demos. Do not work from memory of it.
Then read [docs/DESIGN.md](docs/DESIGN.md): how the tool works as built, and the map of every
other document.

Deadlines: submission closes 15 Dec 2026 20:00 Lagos (14:00 ET). Feature freeze noon 14 Dec.

Where things go:

- `docs/BRIEF.md`: the brief. `docs/DESIGN.md`: the design as built. `docs/QNX_USAGE.md`: the QNX mechanism map.
- `docs/VALIDATION.md`: how Blackout itself is tested; its results table is written by `scripts/validate.py --update`.
- `demos/expected.json`: what Blackout should report for every scenario. Write the expectation before the first run of a new scenario.
- `oss/`: real open-source projects to test Blackout on. `oss/fetch.sh` downloads them at pinned commits into `oss/vendor/` (not committed), `oss/build.sh` builds them for QNX, `oss/run.sh <project>` runs their scenarios. `oss/README.md` holds the predictions, `oss/expected.json` the same per rule, `oss/RESULTS.md` what was reported (written by `oss/check.py --markdown`).
- `docs/ROADMAP.md`: the plan for the gaps in Blackout and the features still missing.
- `docs/HACKATHON.md`: what the hackathon's rules and licence say, and the submission checklist.
- `docs/plan/`: the owner's implementation plan and backlog, for a different design; the code follows the brief.
- `NOTES/gates.md`: Phase 1 evidence (commands and raw output).
- `NOTES/decisions.md`: any choice that differs from the brief, with the reason.
- `NOTES/anomalies.md`: recovered states that contradict the model or that chkqnx6fs complains about.
- `spikes/`: throwaway code.

Commands (QNX SDP at `~/qnx800`, guest image in `guest/`, both outside git):

- `source ~/qnx800/qnxsdp-env.sh && make` builds the target side with qcc into `build/qnx-x86_64/`.
- `./bin/blackout run <scenario.yml>` runs a scenario on real QNX guests; results go to `runs/<name>/`.
- `./bin/blackout report runs/<name>` re-judges a saved run and rewrites its reports, no guest needed.
- `./bin/blackout cut runs/<name> --after K [--wait]` really cuts the power after call K; `confirm runs/<name>` does it for every finding that has a cut.
- `./bin/blackout compare runs/<a> runs/<b>` writes one page showing two runs.
- `make sqlite` builds the optional SQLite demo (run `demos/sqlite/fetch.sh` first).
- `./scripts/run-demos.sh` runs all seven demo scenarios with their real power cuts; the README's numbers come from it.
- `./scripts/validate.sh [demos/<dir> ...]` runs every scenario with its real power cuts and compares the result with `demos/expected.json`; `python3 scripts/validate.py --runs "$ROOT" --codes "$ROOT/validate.codes"` checks the directory printed by the validation script without a guest.
- `python3 scripts/sweep.py [--timer] runs/<name> ...` makes a real power cut after every call of saved runs and checks each outcome against the model.
- `make test` runs the Linux-only unit tests of the host logic.

Layout: `blackout/` host engine (Python, stdlib only), `target/` interposer and helper (C),
`demos/` the demo programs and their scenarios: meter, gateway config, app update, diagnostic
log, telemetry queue, alarm audit (build rules for the last four in `demos/usecases.mk`) and
the optional SQLite ledger.
`NOTES/gates.md` is deliberately untracked (see `.gitignore`).
Commit one functional piece at a time, naming files explicitly. When behaviour changes, update
`docs/DESIGN.md`, `docs/QNX_USAGE.md` and the README in the same piece of work.

## Rules (repeated from the brief)

* Real QNX or nothing. If a step does not work on the guest, stop and tell me. Do not swap in a Linux filesystem, a simulated disk or a mock and carry on. Linux-only unit tests are fine for pure host logic (log parser, model) and must be labelled as such.
* Findings are about the program under test, never about QNX. The hackathon licence bars publishing functional or performance evaluations of QNX-provided software and comparisons with other operating systems. Print no timing for QNX components. If chkqnx6fs complains or a recovered state contradicts the model, mark that state "not analysed", write it up in NOTES/anomalies.md and tell me. Do not call it a filesystem defect anywhere.
* Every number in the README or report comes from a real run that a command in the repo reproduces. No illustrative figures.
* Never commit QNX binaries, headers, system images or licence files. The repo says how to obtain them.
* Host side: Python 3 with minimal dependencies. Target side: C built with qcc for QNX 8.0 x86_64.
* Apache-2.0 licence. The README names the QNX version, target and toolchain. docs/QNX_USAGE.md maps each QNX-specific mechanism to its file and function.
* Not now: disk-full and write-error models, any server or database, AI features. An optional `blackout explain` comes last if time allows.
* Commit small and often. Keep NOTES/decisions.md for choices that differ from this brief, with the reason.
