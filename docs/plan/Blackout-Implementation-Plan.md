> **Archived pre-build draft (9 December 2026).** This document captures an earlier, larger architecture proposal (NBD disk service, FastAPI server, React UI, AI diagnosis) that was **not built**. Five ideas from this draft were adopted into the shipped engine; see [../DESIGN.md](../DESIGN.md) for the actual system as built and [../../NOTES/decisions.md](../../NOTES/decisions.md) for what was taken and omitted.

# Blackout

**Implementation plan for a QNX 8.0 power-loss testing platform**

Engineering draft 1.0  /  9 December 2026  /  Developer Tooling & Host Tools

**Product question**  
When a device says “success” and loses power a moment later, can the customer still use what they paid for?

**Start here**  
Build one small, reproducible counterexample on a real QNX 8.0 guest. Preserve the customer's receipt on the host. Restore the same virtual disk state, read the recovered balance, retry the same request and explain any mismatch. Then run the corrected implementation through the same test policy.

**How to use this plan**  
Sections 01-05 define scope and ownership. Sections 06-18 specify the rig and its evidence. Sections 19-25 cover the product. Sections 26-31 cover verification and delivery. Section 32 links the technical references. The section numbers are stable handoff IDs for parallel contributors. The companion Blackout-Agent-Backlog.csv lists each task, owner, dependencies and acceptance check.

All commands under the proposed `blackout` CLI are implementation targets. Example traces, balances and expectations are fixtures. The design still needs target qualification. Dates and times use Lagos time (WAT).

## 01 / The product and its acceptance test

Blackout is a local developer tool. It runs an application in QEMU on QNX 8.0, constructs a bounded set of interrupted storage states, starts a clean recovery guest for each state, and compares the recovered result with promises witnessed outside the guest.

### Who uses it

- **Application developer.** Reproduce a complaint, see the shortest verified failure and keep it as a regression case.
- **Release engineer.** Run the same policy against a candidate build, collect a machine-readable result and stop a release if evidence is incomplete.
- **Reviewer.** Trace any red result back to an input, an observed acknowledgement, a particular disk state and a recovered business record.

### First acceptance test

| Step | Required observation |
|---|---|
| Start | A synthetic meter contains NGN 10,000. Token T42 has never been used. |
| Request | Apply a single NGN 50,000 recharge. An external client records success. |
| Interrupt | Cut after the success receipt reaches the host and before the vulnerable application persists the updated balance. |
| Recover | A clean guest reads the token as used and the balance as NGN 10,000. The checker reports the missing credit. |
| Repair | Save the entire transaction durably before confirming it. Repeat the scenario and retry T42. |
| Verify | The corrected run retains NGN 60,000 and exactly one credit. A new request with the same token cannot add credit again. |

### Start the parallel build

Open the companion task backlog. BO-01 through BO-05 can start immediately. Assign those five rows to separate owners and start dependent rows only after their required handoffs pass. Use the evidence column for a command output, artifact path or review link.

**Release condition.** A second person can regenerate the failure and the passing repair from documented source on a licensed host. An offline report must still explain both runs.

## 02 / Scope, priorities and promises

### Three delivery levels

| Level | Build | Required evidence |
|---|---|---|
| P0 - working submission | Linux CLI, real QNX guest, isolated data disk, witnessed success, marked cuts, meter pair, retry, comparison, HTML and JSON reports. | One reproducible confirmed failure, a corrected run, a healthy control and an intentionally incomplete run. |
| P1 - competition target | Logged block traffic, bounded enumeration, second and third applications, reduced reproducer, interactive timeline, CI export and codelab. | A reviewer can change the workload, inspect coverage and rerun a named case without editing the engine. |
| P2 - extensions | Selected partial writes, limited reorderings, controlled I/O errors, recovery interruptions, AI-assisted explanations and hardware cross-checks. | Separate model names, fixtures and validation results for each enabled extension. |

### Exact claim allowed by the design

Report how many selected cuts were exercised for a specified build, input, storage profile and fault policy. “All selected cases passed” requires a complete evidence chain for every selected case. A finite workload cannot establish universal power-loss safety.

Use three origin labels throughout the product: **observed VM interruption**, **reconstructed disk state**, and **illustrative fixture**. An observed interruption may also be reconstructed for replay. Keep both origins in the record.

### Explicit boundaries

The initial target is a single writer using a dedicated data volume. The host remains healthy. Other devices, real meter protocols, physical flash wear and unobserved external side effects fall outside this model. Add them only through named adapters with their own checks.

**Decision for the team.** Protect the complete P0 flow. A P1 or P2 feature enters the demo only after its negative controls pass.

## 03 / Architecture and trust boundaries

### One host controls two independent observations

| Component | Input | Output and responsibility |
|---|---|---|
| Local runner | Scenario, build, seed | Creates a run directory, allocates one worker and directs each phase. |
| QNX workload | Synthetic request | Calls the service under test and sends a receipt over a separate host channel. |
| Disk service | Virtual reads, writes and flushes | Supplies guest-visible bytes and records changes to persistent state. |
| Event sequencer | Disk operations and client observations | Assigns one host order, freezes a cut and seals its inputs. |
| Recovery worker | Immutable cut image and fresh boot copy | Mounts a disposable clone, runs recovery, exports state and performs a retry. |
| Independent checker | Scenario, witnessed promises, recovered facts | Decides each rule. It has no access to the implementation's expected verdict. |
| Report reader | Sealed evidence and checks | Renders timeline, state changes, confidence limits and reproduction instructions. |

### One iteration

1. Create a fresh boot copy and a writable branch of the read-only data baseline.
2. Start the sequencer and disk service, then start QEMU. Wait for guest identity and a verified data mount.
3. Send the request. Record data operations and host-observed receipts in the same ordered stream.
4. Freeze at an agreed marker or complete a recording for bounded reconstruction. Seal the selected state before any cleanup.
5. Boot a new guest with a clone of that state. Observe recovery before permitting a retry. Run the checker on both observations.
6. Publish evidence atomically. Keep the original cut immutable for reproduction.

**Trust boundary.** Guest debug logs explain what the application attempted. The external client establishes the promise. An independently decoded recovery record establishes the result. A source annotation can never create a passing verdict.

## 04 / Parallel ownership and repository

Use one integration owner for shared types, release claims and merge order. Each workstream delivers a small fixture, a negative test and a command that its consumer can run independently.

| Agent | Owned paths | First handoff |
|---|---|---|
| A01 | `contracts/`, `examples/fixtures/` | Versioned schemas, valid and invalid examples, golden verdicts |
| A02 | `qnx/image/`, `qnx/probe/` | Repeatable build and QNX identity, mount and flush probe |
| A03 | `host/blackout/vm/` | Launch, control, kill, reap and restart one disposable guest |
| A04 | `host/blackout/disk/` | NBD adapter, reference disks, verified durability model |
| A05 | `host/blackout/trace/` | Sequencer, receipt journal and cut sealing |
| A06 | `host/blackout/explore/` | Candidate generation, reconstruction and coverage |
| A07 | `qnx/agent/`, `qnx/common/` | Guest protocol, native messages and workload adapter ABI |
| A08 | `qnx/apps/meter/` | Vulnerable and repaired transaction implementations |
| A09 | `qnx/apps/scale/` | Weighbridge workload and controls |
| A10 | `qnx/apps/config/` | Configuration pair and recovery records |
| A11 | `host/blackout/checks/` | Independent decoders, rules and pass/fail tests |
| A12 | `host/blackout/runner/`, `cli/` | Scheduler, commands, retries and exit codes |
| A13 | `host/blackout/replay/` | Reproducer packaging, replay and reduction |
| A14 | `web/`, `host/blackout/report/` | Timeline, static export and optional diagnosis |
| A15 | `tests/system/`, `ci/` | Independent truth tables, mutations and clean checkout tests |
| A16 | `docs/`, `demo/` | Setup, walkthrough, video, claims and submission materials |

The integrator owns root build files and dependency locks. Assign each contract change a version, producer test and consumer test. Merge fixtures first so the UI and checker can proceed while the QNX rig is being qualified.

## 05 / Critical path and handoff gates

### Order of integration

| Gate | Owners and dependency | Evidence required to close |
|---|---|---|
| G0 - contract | A01, A07, A11, A12 | Every parser accepts the same fixture and rejects an unknown version. Expected outcomes are written before implementation. |
| G1 - real disk | A02-A04 after host setup | Fresh QNX 8 boot, expected disk identity, mandatory sync mount, real data write, observed storage boundary and clean remount. |
| G2 - live failure | A03-A05, A07-A08, A11 after G0/G1 | External success, frozen cut, fresh boot, missing credit and matching independent decode in three fresh attempts. |
| G3 - repair | A08, A11-A12 after G2 | Corrected workload passes the same marker policy. A lost reply followed by retry yields one credit. Missing evidence remains inconclusive. |
| G4 - explorer | A04-A06, A13 after G2 | Rebuilding a sealed state reproduces its byte hash. Recorded and repeated recovery outcomes match. |
| G5 - product | A09-A10, A12-A16 after G3 | A new operator reproduces the pair and exports the report. A second workload passes through the same runner. |
| G6 - release | Integration owner and A15-A16 | Clean tag, public-safe evidence, licensed rebuild instructions, English description, demo and codelab checked against the rules. |

### Merge discipline

- Pin a single target profile and one dependency lock per language. Stamp fixtures with their schema, origin and producer commit.
- Implement the CLI against fixture data immediately. Keep fixture and live runs in separate directories. Only verified live or reconstructed evidence can qualify a release.
- At each gate publish a short handoff containing commit, command, input hashes, output path, failing control and remaining uncertainty. The consuming owner reruns the check.
- If G1 stalls, continue contract, UI and model work with fixtures. If G4 stalls, release only the qualified marked-cut profile and display its true coverage.

## 06 / Host setup and first boot

**Reference build.** Use an x86-64 Ubuntu 24.04 host, QNX SDP 8.0, an x86-64 QEMU guest and a local filesystem with sufficient space for disposable copies. A Windows workstation can control this machine over SSH. Prefer a Linux host with KVM. Keep a slower QEMU software-emulation profile and record which one ran.

### Provision once

1. Obtain the QNX Everywhere non-commercial licence and install QNX Software Center, SDP 8.0 and the x86-64 target packages. Verify the installation using the QNX quick start [3-5].
2. Install QEMU system x86, QEMU utilities, nbdkit with its Python plugin, Git, Make, a C compiler, Python 3.12, a Python environment manager and a supported Node LTS for the report build. Capture exact package versions after the first clean run.
3. Use Python for orchestration and offline checks, C for target programs, SQLite for the local run index, and TypeScript with React and Vite for the report. Start with plain full copies and a single worker. Add parallelism after G3.
4. Add a `doctor` probe for binary paths, actual compiler invocation, QEMU features, NBD callbacks, available disk space, temporary socket access and virtualization. Never print licence secrets.

### Initial engineering commands

~~~bash
# Adjust the SDP location to the actual installation.
source "$HOME/qnx800/qnxsdp-env.sh"
qcc -V
qemu-system-x86_64 --version
nbdkit --version
mkqnximage --type=qemu --arch=x86_64 --options
mkqnximage --type=qemu --arch=x86_64 --build
~~~

Run image commands in a new, dedicated build directory. Use the installed `mkqnximage --help` and generated launch procedure to check the profile. First boot it unmodified. Capture a guest `uname -a` result, boot identifier and successful execution of a tiny compiled marker program. Preserve the generated launch arguments locally as the basis for the isolated rig [4].

## 07 / Build the isolated test machine

### Boot disk versus application data

Keep the boot image immutable at rest. Give each guest a fresh writable copy of every boot-related disk. Put the guest runner, service executables and recovery reader in that image. Direct the application to a separate QNX6 volume at `/blackout/data`. Keep logs and temporary files off that volume.

Create the data baseline with the host's `mkqnx6fsimg` from the same SDP release. Generate a local staging tree containing a unique volume marker and the initial application files. The following buildfile fragment uses the documented default 512-byte sectors [5-7].

~~~text
[num_sectors=256k]
/absolute/path/to/generated/staging
~~~

~~~bash
mkqnx6fsimg data.bld baseline.img
sha256sum baseline.img
~~~

Check for 134,217,728 bytes and verify the marker after mounting. The script must expand the actual staging path. Do a clean seed boot and unmount if guest initialization is needed, then freeze and hash the resulting baseline.

### Attach a private second disk

Use a unique short Unix-socket directory per worker. Append a data drive to the working QEMU profile. These are proposed argument fragments for capability testing [8-10].

~~~text
-drive if=none,id=bo,file=nbd+unix://?socket=/tmp/bo-W/d.sock,format=raw,cache=writeback
-device virtio-blk-pci,drive=bo,serial=BO-DATA-W
-qmp unix:/tmp/bo-W/qmp.sock,server=on,wait=off
~~~

Replace W with the worker ID. The runner builds an argument array and checks the installed device properties. Preserve the boot order. Include `devb-virtio`, its dependencies, `fs-qnx6.so`, mount utilities and the required PCI services. Discover the correct VirtIO instance on the selected image. Confirm identity through the marker and expected geometry before workload access. Never format an inferred guest disk.

## 08 / Qualify the storage path first

The entire design depends on what the selected guest driver and QEMU configuration actually send to the storage service. The documented QNX6 default requires synchronization support for a writable mount. Its stable state can advance through explicit or periodic snapshots [6, 7].

### Run this qualification matrix

| Probe | How to run it | Gate |
|---|---|---|
| Identity | Match build ID, marker, baseline hash, expected geometry and a fresh boot nonce. | An ambiguous disk stops the case before writes. |
| Mount | Mount the verified data volume as `qnx6` with `sync=mandatory`. Log effective options. | Any read-only fallback stops write tests. |
| Positive control | Write a unique value to a pre-existing file, call `fsync`, check its return, cut, then read from a fresh boot. | Value survives. The trace explains the durability boundary. |
| Volatile control | At the disk-service unit layer, write a new sector without a flush and cut. Repeat with a flush. | First restore returns old bytes. Second returns new bytes. |
| Wrong disk | Deliberately substitute a different fixture marker. | The runner refuses the workload. |
| Clean recovery | Boot the baseline twice using independent clones, with no workload. | Identical business facts and unchanged source hash. |

### Decisions from the probes

If the write-back path lacks observable barriers, inspect the device cache mode, guest driver, QEMU negotiation and trace completeness. Try an emulated AHCI disk with the matching QNX driver, or explicitly validate a strict write-through backend. A write-through profile persists every completed write and must receive its own model ID. Keep mandatory synchronization enabled.

If a writable mount or its durability contract cannot be qualified, classify the rig as unsupported. Continue with the last verified profile. A cut before an application calls `fsync` can still include updated data through other snapshots. Use the observed disk stream, never elapsed time, to decide.

## 09 / Guest agent and application contract

Use a small C agent, a workload client and a service under test. The client talks to the service through native QNX message passing. The agent bridges the client and an external host observer over a private guest-to-host channel. Use a second serial channel when available, otherwise a dedicated guest TCP endpoint forwarded to loopback.

### Guest lifecycle

1. Wait for the verified mount. Send `HELLO` with protocol version, boot nonce, guest release, build ID, mode and marker. The host echoes a new run nonce. Reject mismatches.
2. In workload mode, start the service, wait for readiness and submit the requested operation. Publish the actual service reply as a receipt. In recovery mode, invoke the selected recovery routine before starting ordinary workload traffic.
3. Register a local endpoint with `name_attach`. Connect with `name_open`. Validate type, version, received length and operation ID before processing. Handle connection messages and disconnect pulses. Reply exactly once to ordinary requests. Close and detach on shutdown [11].
4. The workload uses `MsgSend`. The service receives and replies through `MsgReceive` and `MsgReply`. Implement timeouts and shutdown supervision. Keep the event channel able to progress independently of a blocked client.

### Adapter interface

| Operation | Required behaviour |
|---|---|
| `seed` | Prepare canonical initial records and expected file list for the host build. |
| `apply` | Execute one request and return a real client-visible success or error. |
| `recover` | Run normal application recovery on a disposable clone. Report status and data before retry. |
| `export` | Return raw domain records plus a typed view for independent validation. |
| `retry` | Reissue precisely the original operation ID and payload and return the resulting state. |

For the instrumented demo, let the service pause after replying until the host releases it. The client must be able to forward the receipt while the service waits. An external timeout marks the experiment inconclusive. Uninstrumented adapters support fewer precise cut markers.

## 10 / Receipts, ordering and the cut latch

**One ordering authority.** All disk callbacks and client events go to a per-worker sequencer outside QEMU. A single event loop serializes mutations and assigns a strictly increasing sequence number. Timestamps help inspect delays. Only the sequence establishes the model's order.

### Event framing

Use UTF-8 JSON lines for the control plane, capped at 64 KiB per line. Use fixed-length binary payloads with length and SHA-256 checks for disk data and larger exports. Each control event carries the run nonce, boot nonce, sender, sender sequence, logical operation ID and type.

~~~json
{"v":1,"run":"r1","boot":"b1","sender":"client","seq":7,
 "op":"T42","type":"RECEIPT","status":"OK","balance_kobo":6000000}
~~~

The formatted example represents a single wire line. Use the first 4 bytes of a binary frame for an unsigned big-endian JSON header length, then the header with payload length and SHA-256, followed by exactly that many payload bytes. Reject a short read or trailing bytes within a declared frame. The host wraps it with its own `event_seq` and records the raw frame hash. A receipt exists only after the external observer has accepted and persisted that frame. Host acknowledgement of a test marker is separate from customer success.

### Live-cut algorithm

1. Arm one selector such as `client.RECEIPT(T42,OK)#1` before dispatch. Validate its occurrence index and guest phase.
2. On a match, journal the event, close admission to later operations within the same serialized action, pin stable and volatile map versions, and record the cut frontier. Never wait for a QEMU stop response while holding a disk callback.
3. Signal the external supervisor. Terminate only the owned QEMU child abruptly and reap it. Reject late operations against the frozen branch, including close-time flushes. Seal the trace and explicitly tag any incomplete callbacks.
4. If the marker never occurs, preserve a missing-marker result. Do not silently move the cut to another event.

Duplicate frames with the same sender sequence and hash receive the original acknowledgement. Gaps, conflicting duplicates or stale boot IDs invalidate the affected evidence. A receipt lost in transit is an unknown client outcome. Test that case through retry.

## 11 / The virtual disk service

**Design choice.** Start with nbdkit's Python API v2 as the QEMU Network Block Device (NBD) adapter. Keep the persistence model in a separate Python module with no QEMU dependency. The adapter exchanges framed requests with the same sequencer that observes customer receipts [8-10].

### Implement the callbacks

| Callback or event | Required action |
|---|---|
| `open`, `get_size` | Bind one private connection to the run. Return the immutable baseline length. Disable multi-connection mode. |
| `pread` | Fill the supplied buffer from the latest visible bytes. Overlay pending sectors on stable sectors, then the baseline. |
| `pwrite` | Validate offset, length and flags. Copy the callback buffer before returning. Journal old and new versions and apply the selected persistence policy. |
| `flush` | Commit all earlier successful pending writes in the serialized stream. Make the model transition recoverable before reporting success. |
| Force Unit Access (FUA) | In v1 request emulation through a flush. Record the resulting barrier as observed. Native FUA requires its own tested semantics. |
| Trim and zero | Disable trim and fast zero in the first profile. Support explicit zero writes through ordinary recorded writes. Reject unsupported operations visibly. |

### Model representation

Store a read-only baseline, a stable sector map S, a volatile map V and immutable content-addressed payloads. Use 512-byte model sectors for the initial profile. Validate alignment at the boundary. Reject unsupported geometry or implement tested read-modify-write normalization.

Serialize all requests for v1. Maintain an operation journal with intent, committed transition or error, and a response-dispatch marker. Keep the model's data separate from the host files that preserve it. A host `fsync` protecting the experiment log does not make a guest write durable in the model.

**Why an NBD adapter?** A write log alone records requests. The external adapter lets the runner define the persistence policy, seal a cut before cleanup and order actual receipts against storage changes. QEMU block logging remains an optional independent comparison trace.

**G1 evidence.** Demonstrate read-after-write, overwrite, flush, unflushed loss, immutable cuts, disk-full handling and teardown. Save negotiated features and actual callback order with each run.

## 12 / Storage model and reconstruction

### Reference semantics

Let B be the immutable baseline. For each sector, read the newest value present in V, then S, then B. Every mutation receives an ordered event. A cut refers to a precise frontier after the selected completed transition.

~~~text
WRITE(data)  store changed sectors in V
FLUSH        copy all pending versions into S, then clear V
CUT          freeze B and S, drop V for the strict loss case
RESTORE      materialize B overlaid with the frozen S
~~~

For write-through, update S on every successful write. If the system implements FUA through an explicit flush, retain both observed operations. A native FUA alternative must persist the written range, supersede older pending versions of that range and preserve unrelated pending state according to its contract [10].

### Mandatory golden trace

| Event | Guest reads A, B | Strict-loss restore A, B |
|---|---|---|
| Baseline | 0, 0 | 0, 0 |
| Write A=1 | 1, 0 | 0, 0 |
| Flush | 1, 0 | 1, 0 |
| Write A=2 and B=3 | 2, 3 | 1, 0 |
| Observe client success | 2, 3 | 1, 0 with an external promise |
| Flush | 2, 3 | 2, 3 |

### Reconstruction procedure

Verify the baseline digest. Apply eligible deltas by ascending event and sector offset to an ordinary private file. Check every byte range and payload hash. Synchronize the file, atomically rename it, hash the complete image and record its digest. Boot a new copy of that file.

Initially compare two implementations: a full byte array for small test disks and the sparse overlay used by workers. Generate random traces with repeated writes to the same sector and compare every frontier. The guest-visible, durable and host-journalled states must remain distinguishable.

## 13 / Enumerate cuts and report coverage

### Generate the candidate set

1. Run one clean workload to completion with tracing. Mark the interval from the first valid request through final observed completion and the chosen settle marker. Include a pre-request baseline control.
2. Add a frontier after each model write and flush in the interval, each external receipt and the selected application markers. Include any validated in-flight variants separately. Treat a marker as an ordering aid, never as proof of persistence.
3. Replay the trace from B to each frontier under the named profile. Record the request prefix, host receipt prefix, pending writes and eligible persistent versions.
4. Group equivalent recovery jobs by image hash, recovery build, adapter, retry inputs and recovery settings. Reuse recovered facts only when those inputs match and the adapter is deterministic. Evaluate each distinct promise history separately.
5. Freeze a candidate manifest before executing jobs. Include omitted candidates and reason codes when the configured budget truncates the set.

### Report the denominator

| Metric | Definition |
|---|---|
| Generated | All candidate IDs produced by the selected, bounded generator. |
| Selected | Candidate IDs accepted after explicit budgets and deterministic sampling. |
| Unique recoveries | Materialized recovery jobs after safe reuse. |
| Evaluated | Selected cases that have a final pass or fail. |
| Inconclusive | Selected cases whose evidence cannot establish an outcome. |
| Outstanding | Queued, running, cancelled or interrupted cases without a final classification. |

Selected must equal passed plus failed plus inconclusive plus outstanding. Report omitted counts separately. Deduplication saves VM boots without shrinking the case count. A candidate that differs only in whether the customer saw success may have the same disk image and a different verdict.

**Claim boundary.** “Every selected event boundary of trace H under profile M” is a testable statement. Retain seed, bounds, profile and generator version. Reconstructed variants represent possible storage states under that model. Other workloads and thread schedules require separate recordings.

## 14 / Advanced fault profiles

Implement each profile behind a capability flag. Keep outcomes in separate report groups. Expand one dimension at a time before testing combinations.

| Model | Construction | Guard or control |
|---|---|---|
| `loss-v1` | Drop every pending sector at the frontier. Include completed barriers and witnessed receipts. | Stable map matches the golden trace. |
| `persist-prefix-v1` | Preserve the first k pending write operations since the last flush for each allowed k. | Include k=0 and k=all. Resolve overlaps in order. |
| `reorder-v1` | Explore subsets of independent pending writes up to a configured bound. | Preserve completed barriers and same-sector dependencies. Expose sampled subsets. |
| `torn-v1` | Select one in-flight multi-sector write. Persist chosen complete sectors from that request and retain earlier bytes elsewhere. | Label the assumed atomic unit. Do not split a completed barrier or silently damage unrelated sectors. |
| `io-error-v1` | Return a controlled error on the selected write or flush during a new live run. Log whether the guest retries. | A failed flush leaves earlier stable data intact. Specify which pending data remains. |
| `capacity-v1` | Prepare a deliberately constrained QNX6 fixture and attempt a real allocation. | Distinguish guest ENOSPC from an exhausted host evidence drive. |
| `recovery-cut-v1` | Run recovery on a disposable branch and interrupt it at one named marker. Recover again from the second cut. | Save both parent IDs. Limit recursion to one additional interruption initially. |

**Limits for the first sweep.** Start with one operation, one writer, one interruption, a maximum of eight independent pending requests per reorder window and 256 selected variants per trace. Publish the actual budget and omissions. Increase only after exact enumeration is checked against tiny hand-calculated cases.

An error or unexpected acknowledgement can alter future application behaviour. Generate a fresh live trace for that branch. Applying a hypothetical error and then replaying later successful writes from the original run would create an invalid history.

## 15 / Prepaid meter workload

Use a fictional single-token meter. All values are signed 64-bit integer kobo with checked arithmetic. The fixture uses token T42 and one logical operation. A successful credit is NGN 50,000, or 5,000,000 kobo. Opening balance is 1,000,000 kobo. Expected final balance is 6,000,000 kobo.

### Deliberately vulnerable service

1. Validate amount and token. Reject invalid input before mutation. An existing token returns the recorded result or a duplicate indication.
2. Save the consumed-token record to a pre-existing file. Require a successful full write and `fsync`. Emit `TOKEN_STORED`.
3. Calculate the new balance in memory and reply success through QNX IPC. The independent client relays this result to the host.
4. Hold the service before its next write using a test-only barrier. The host selects either an interruption or a continue instruction. With no interruption, write and synchronize the balance and credit record and finish normally.

### Why two checks are necessary

| Cut | External observation | Allowed recovery |
|---|---|---|
| Before mutation | No success | Opening state. |
| After token save, before reply | Outcome uncertain | Either fully old or fully committed. A spent token with no credit violates atomicity. |
| After witnessed success | Success | Exactly one persistent credit and matching token. |
| After full completion | Success | Correct balance, one credit, original operation ID. |
| After commit but reply lost | No receipt | A retry with T42 must result in exactly one credit. |

The pause purposely widens a scheduling window. Disclose this fixture design in the demo. Run a second capture without the pause to demonstrate ordinary operation. The test data describes a hypothetical device and carries no real token material.

**Negative control.** A service that rejects every request cannot qualify. The scenario requires a healthy success path, a duplicate retry and a separate invalid-input rejection.

## 16 / Corrected persistence and other workloads

### Corrected meter

Keep two pre-allocated 4 KiB slots in one pre-existing file. Encode the full logical state in each slot. Use little-endian fields and explicit offsets. One example layout follows. Each slot is independently readable.

| Byte offsets | Content |
|---|---|
| 0-7 | Four-byte magic, unsigned 16-bit schema version and unsigned 16-bit record length. |
| 8-23 | Unsigned 64-bit generation and signed 64-bit balance in kobo. |
| 24-55 | 16-byte operation ID, signed 64-bit credited amount, unsigned 32-bit credit count and 32-bit flags including token use. |
| 56-4091 | Reserved, zero-filled. Use the canonical padded T42 identifier for this single-token fixture. |
| 4092-4095 | CRC-32/ISO-HDLC over bytes 0-4091. The ASCII vector 123456789 must yield 0xCBF43926 in C and Python. |

Write the complete next generation to the inactive slot using an offset-aware full-write loop. Handle interruptions and short writes. Check `fsync` before replying. On uncertain write or sync error, withhold success, stop further mutation and reload through recovery. Choose the highest valid generation, reject conflicting equal generations, and preserve the prior slot. An identical retry returns the recorded result. Reject a conflicting amount for the same ID. A larger token set needs a durable idempotency ledger.

### Two independent reuse tests

- **Weighbridge.** Seed ticket 1041. A broken version issues receipt 1042 before its weight entry is durable. The fixed version commits ticket ID, truck reference and weight together before acknowledging. Verify one matching 18,400 kg record after retry, and verify ticket 1041 remains intact.
- **Configuration update.** Seed generation 7. A broken version publishes generation 8 metadata separately from its payload. The fixed version synchronizes a complete checksummed candidate before switching the active generation. Verify a coherent old or new pair before success and generation 8 after success.

Each adapter owns its state format. Reuse the exact same run, restore, coverage and export pipeline. An adapter-specific conditional in the disk engine fails the integration review.

## 17 / Scenario format and data contracts

Publish JSON Schema 2020-12 documents for scenarios, events, run manifests, cuts, recovery observations, verdicts and reports. Parse YAML with a safe loader, reject duplicate keys and validate before launching any process. Reject unknown keys unless a versioned extensions object allows them.

~~~yaml
schema: blackout.scenario/v1
id: meter-recharge
adapter: meter-v1
seed: 42
target: qnx8-x86_64
initial:
  balance_kobo: 1000000
  credit_count: 0
  token_used: false
request:
  op: T42
  amount_kobo: 5000000
profiles: [loss-v1]
selectors:
  - {type: BEFORE_REQUEST, occurrence: 1}
  - {type: RECEIPT, status: OK, occurrence: 1}
  - {type: COMPLETE, occurrence: 1}
checks: [atomic_pair, acknowledged_credit, exactly_once, retry_safe]
retry: {same_request: true, count: 1}
limits: {max_cases: 256, workers: 1, boot_seconds: 120}
~~~

### Shared conventions

- `scenario_id` names a human-readable policy. Compute `scenario_hash` from canonical JSON after validation and default expansion. Hash the application build and run settings separately.
- Use deterministic ordering of keys, UTF-8, fixed integers, explicit units, stable enums and SHA-256 digests. Encode any 64-bit number outside the browser's exact integer range as a validated decimal string in the report boundary.
- Match recorded events by run, boot, phase, participant and occurrence. Bind every cut to its parent trace, frontier, model version and selected variant. A new scenario is invalid if a requested adapter or check has no registered implementation.
- Allow named rule functions in v1. Do not evaluate user-provided Python or shell text. New application checks register an explicit input schema, deterministic predicate and human-readable failure message.

## 18 / Recovery and independent verdicts

### Recovery sequence

1. Verify the cut image, manifest and recovery executable hashes. Create fresh boot and data clones and give them a new nonce. Keep the data seed routine disabled in recovery mode.
2. Capture mount success, volume identity and the pre-recovery files when readable. Preserve the original image. Let the application's own recovery run on the clone, then collect raw records before any retry.
3. Decode those records independently on the host. Check version, lengths, generation, CRC, integer ranges and operation identity. Report disagreements with the guest's typed export.
4. Send the same request once, collect the external reply, and export a second observation. For a persistence claim, cold-boot the resulting state once more and verify the final balance.
5. Compare the evidence against the policy. Store rule ID, applicability, expected facts, actual facts and event references.

### Meter predicates

- **Atomic pair.** Accept only the opening tuple or the credited tuple. A used token with opening balance fails, even when success was never witnessed.
- **Acknowledged credit.** If the host witnessed success for T42, require the credited tuple before retry. A retry cannot retroactively repair this check.
- **Exactly once.** Count credits for T42 and independently compare the balance delta with the amount. Duplicate credit, changed identity or an extra debit fails.
- **Retry safe.** After retry, require one credit, consumed token and final balance of 6,000,000 kobo. Confirm all previously committed records survive.
- **Healthy control.** A clean run must accept the valid request. Require meaningful checks in each phase so vacuous success is impossible.

**Decision order.** Verify evidence integrity first. A valid, directly witnessed business violation is FAIL. Missing essential evidence, a broken rig or an ambiguous decode is INCONCLUSIVE. A domain-defined corrupt record can be FAIL when the bytes and decoder are verified. PASS requires every applicable mandatory check to succeed. Record skipped conditional checks explicitly.

## 19 / Evidence store and run lifecycle

Keep a local directory per run with machine-readable files. SQLite indexes immutable artifacts and scheduling state. A report can be regenerated without the database.

| Relative path | Required fields or payload |
|---|---|
| `manifest.json` | Schema, run ID, commit, dirty flag, tool versions, resolved settings, baseline and guest hashes, target, origin, seed and start time. |
| `scenario.json` | Expanded validated inputs, policy hash, explicit limits and selected rule versions. |
| `trace/events.jsonl` | Host sequence, phase, event type, original sender sequence, operation, range, flags, status and blob reference. |
| `blobs/sha256/` | Immutable payloads and snapshots named by verified digest. Enforce a per-run storage quota. |
| `cuts/index.json` | Candidate list, selector, frontier, model, selection reason, omission count and recovery job mapping. |
| `cases/ID/` | Cut recipe, receipt prefix, input digest, boot observations, raw exports, retry facts, rule outcomes and attempt history. |
| `report/` | Self-contained HTML, summary JSON, JUnit XML and signed-off or hashed evidence inventory. |

### State changes and durability

Use the lifecycle `NEW > VALIDATED > RECORDING > SEALED > EXPLORING > REPORTING > DONE`. Track cancellation, interruption and infrastructure errors separately from application verdicts. Each attempt moves from queued to leased to running to completed or abandoned.

Write artifact bytes to a private temporary file, flush and synchronize them, rename atomically, synchronize the containing directory, then commit the index reference. Use one database writer, unique case and attempt keys and compare-and-set lease ownership. An expired lease cannot publish over a current attempt.

A restart scans sealed manifests, validates hashes and resumes only missing jobs. Quarantine truncated records. Preserve all failed attempts and disagreeing reruns. A new successful attempt must never erase an earlier failure. The report shows both the first failure and the repeatability assessment.

## 20 / Reproduction and failure reduction

### Two replay commands with distinct meanings

**Replay a frozen cut.** Starting from the same verified seed, reconstruct one state using its ordered deltas. Require the recorded image digest before boot. Invoke the same recovery build, export the same facts and check the same rule. Return a comparison against the original result.

**Rerun the workload.** Start the original application from baseline and exercise the same input and selector. This is a fresh execution with new event IDs. Compare business facts, witness state and failure signatures. Disk byte equality is unnecessary across fresh runs that include timestamps.

### Reduce the failing input

1. Define the failure signature using adapter, rule, operation, receipt status and normalized factual difference. A timeout cannot replace a lost-credit failure.
2. Find the first observed failing frontier in trace order. Scan candidate outcomes because later flushes can repair an earlier mismatch. Use binary search only where monotonicity has been proven.
3. For multi-operation scenarios try deleting chunks of the input sequence. Retain prerequisites and identifiers. Rerun on QNX and keep a deletion only when it reproduces the same violation.
4. Minimize the permitted fault variant and marker set with the same test. Never delete arbitrary filesystem writes to manufacture a shorter trace.
5. Stop at 32 reduction attempts by default, or after a full unsuccessful pass. State the smallest reproducer found and the search budget. Rerun it three times and expose disagreements.

### Replay acceptance

On hash mismatch, abort before boot and identify the first inconsistent input. If the image matches but the recovered facts differ, report a reproducibility failure and retain both outcomes. A different guest build requires a new comparison run.

### Portable handoff

The private replay package contains manifests, recipes, allowed payloads, expected hashes and the compatible recovery build reference. The public package contains original application source, input fixtures, build scripts, cleared application evidence and expected rule outcomes. Regenerate licensed software and images locally. A recipient without the SDK can still inspect an offline report.

## 21 / CLI and automation contract

Developers should be able to reach the first meaningful failure from one documented entry point. Use the following as the acceptance interface for the planned CLI.

~~~bash
blackout doctor --target qnx8-x86_64
blackout build --target qnx8-x86_64 --app meter
blackout run scenarios/meter.yaml --build vulnerable --mode marked
blackout run scenarios/meter.yaml --build fixed --mode marked
blackout run scenarios/meter.yaml --build fixed --mode sweep
blackout inspect RUN_ID --case CASE_ID
blackout replay RUN_ID --case CASE_ID --repeat 3
blackout rerun RUN_ID --case CASE_ID
blackout reduce RUN_ID --case CASE_ID --budget 32
blackout compare OLD_RUN NEW_RUN --out comparison.html
blackout export RUN_ID --format html,json,junit --public
blackout resume RUN_ID
~~~

`build` creates both local application variants plus the target profile. `run` returns a run ID even on an application failure. Capture stdout as JSON using `--json`, send progress and human diagnostics to stderr, and exit only after evidence publication. All paths printed by the CLI are relative to the run root where practical.

| Exit | Meaning | CI action |
|---|---|---|
| 0 | Complete passing run or successful utility operation | Allow the selected policy to pass. |
| 1 | Confirmed application failure | Stop release. Preserve replay recipe. |
| 2 | Invalid scenario, arguments or missing prerequisite | Correct configuration and rerun. |
| 3 | Inconclusive, incomplete, corrupt evidence or infrastructure failure | Stop release and identify the missing evidence. |
| 130 | User interruption | Preserve progress and show resume command. |

If confirmed failures and incomplete cases coexist, return 1 and flag incomplete coverage in JSON. A report command can succeed while rendering a failed test. A gate consumes the test verdict, not the rendering exit code. In the demo verifier, explicitly assert the vulnerable run returns 1 for the intended rule.

## 22 / Interactive report and dashboard

Start with a self-contained HTML report. Build a local live view on the same data contract after offline rendering works. No cloud service should be necessary to inspect the evidence.

### Main screen

1. **Outcome.** Lead with “T42 was accepted. After restart, NGN 50,000 was missing.” Show origin, build, target and the affected rule. If evidence is incomplete, replace the conclusion with the precise reason.
2. **Customer and device.** Show the external receipt and the independently decoded recovered state side by side. Include the initial balance, promised amount, actual amount, token state and retry outcome.
3. **Timeline.** Align three lanes by host sequence: client messages, storage changes and recovered outcomes. Mark delayed writes, completed barriers and the selected cut with distinct shapes and text.
4. **Evidence drawer.** Selecting a marker shows operation ID, ordered event, affected sectors, observed flags, chosen assumption, before/after facts and hashes. Separate application markers from inferred associations.
5. **Comparison.** Align versions by scenario, logical operation, named selector and model. Show the original failure beside the equivalent corrected case. Surface missing counterparts and different policies.
6. **Coverage.** Display all denominators from section 13, omitted bounds, inconclusive cases, repeated attempts and the run seed.

### Interaction acceptance

- Keyboard arrows move between actual cases. Clicking a gap labels it untested. A slider must never invent results for untested positions.
- Link to a specific case with a URL fragment. “Copy replay command” copies the CLI invocation. “Run locally” is available only with a connected authorized runner.
- Provide text and icons alongside colour. Test at 360, 768 and 1440 pixels, with keyboard-only navigation and at 200% zoom.
- Escape all application strings, embed local assets and test the export with networking disabled. A static export cannot execute guest code.

## 23 / Local service and optional AI analysis

### Local service contract

Use one small FastAPI process for the live view. It reads the same SQLite index and calls the same runner interfaces as the CLI. The web server never owns the only copy of a test result.

| Endpoint | Behaviour |
|---|---|
| `POST /v1/runs` | Accept registered scenario ID, build ID, mode and an idempotency key. Return 202 and a run ID. Reusing the key with different inputs returns 409. |
| `GET /v1/runs/{id}` | Return state, target, origin, progress, coverage, verdict and export links. |
| `GET /v1/runs/{id}/cases` | Filter by model, verdict and rule. Cursor-page in deterministic event order. |
| `GET /v1/cases/{id}` | Return one cut, linked evidence, rules, retry facts and replay instructions. |
| `POST /v1/cases/{id}/replay` | Queue a child run from an already verified case. Never accept a command string. |
| `POST /v1/runs/{id}/cancel` | Request cancellation idempotently, stop new leases and preserve completed evidence. |

Use polling first. Bind to loopback, validate origin and use a per-session token for mutations. Enforce the same quotas in CLI and UI. Compare like-for-like builds only when scenario, adapter contract and model are compatible.

### Optional diagnosis

Start with deterministic explanations that cite specific event IDs. Then offer an opt-in model the minimum approved evidence: failed rule, expected and recovered records, selected events and explicitly selected source snippets. Validate structured output containing hypothesis, evidence IDs, confidence limits, suggested change and proposed regression.

Reject unknown event IDs. Display model output as a hypothesis alongside the underlying facts. Treat logs and source comments as data. Apply edits only in a separate review branch and verify them through a fresh run. AI cannot mark a case passed, suppress a failure or change the policy. The demo remains complete with model access disabled.

## 24 / Worker isolation and operational limits

### One workspace per worker

Create a private short socket directory, lock file, worker UUID, boot clone, independent data branch, QMP endpoint and guest channel. Restrict file permissions to the runner account. Use a non-root process, regular files and local sockets. Reject block devices, symlinks escaping the workspace and any operation that targets the original seed.

After receiving the QMP greeting, negotiate `qmp_capabilities`. Match replies by request ID and process asynchronous events separately. Record the child PID and creation identity or use a process handle. Explicitly target the owned child for abrupt termination after the cut latch. Use graceful shutdown only for clean controls and ordinary cleanup [9].

### Starting limits to tune on the reference host

| Resource | Initial setting | Behaviour at the boundary |
|---|---|---|
| Guest allocation | 2 virtual CPUs and 2 GiB RAM if the image qualifies | Start one worker. Raise memory or boot deadline after measurement. |
| Concurrency | One, then two, then four | Require matching golden verdicts at each level. Reserve memory for the host. |
| Deadlines | Boot 120 s, request 15 s, recovery 60 s, reap 10 s | Record phase and stop the owned worker. Longer TCG profiles get explicit limits. |
| Storage | 128 MiB baseline plus boot copy and evidence per worker | Preflight worst-case full-copy space and reserve 20% free. Stop new leases at the watermark. |
| Logs | 64 KiB control frames, 1 MiB transfer chunks | Reject oversized frames. Bound diagnostic logs and preserve mandatory evidence. |

No global process-kill patterns or shared writable boot images. Disable guest external networking unless the test requires it. Reject arbitrary host mounts and public control sockets. Clean only directories carrying the matching ownership marker. Recheck immutable seed digests at campaign end.

For cancellation, cancel admissions, mark leases, seal complete evidence, terminate owned children, reap them, close sockets and retain an interruption manifest. On startup, reconcile stale leases before starting replacements.

## 25 / CI, reproducibility and public evidence

### Test pipeline

| Stage | Environment | Assertion |
|---|---|---|
| Pull request | Ordinary Linux runner | Run schema, unit, golden trace, checker, HTML rendering and package validation with synthetic fixtures. |
| Target build | Licensed private runner | Compile both QNX variants with matching target flags and regenerate the local image. Capture version and source hashes. |
| Live smoke | Isolated QEMU process | Clean control succeeds. Broken meter fails the intended rule. Repaired meter and duplicate retry pass. |
| Scheduled sweep | Licensed reference rig | Execute the selected bounded policies. Preserve failure history and coverage across comparable builds. |
| Release | Separate clean checkout | Rebuild from instructions, replay the counterexample and inspect the public export with networking disabled. |

### JUnit and comparison rules

Use one test case per logical cut and rule. Use failure for a confirmed violation, error for missing evidence and skipped only for truly inapplicable conditional checks. Include model and case ID in names. Fail the gate separately if selected coverage is incomplete. Assert the expected negative control in its own integration test.

A comparison joins by domain operation and selector. Comparing write number 37 between two programs is meaningless if the fix changes their write order. Display each build's independent cut count and a shared set of business milestones.

### Publication

Public output is allowlisted: original source, synthetic examples, scenario definitions, rule-level facts, reproducible recipes, selected application results, documentation and licence notices. Keep private SDK files, credentials, local image copies, machine-specific paths and raw disk payloads out of exports. Verify the final public archive by extracting it in a clean directory and checking its inventory.

The organiser's forum clarification permits results about entrants' own software [2]. Report application correctness and coverage. Keep QNX platform evaluations outside the public submission. Preserve the commands and target description needed to reproduce application results.

## 26 / Verification matrix

A15 owns these tests independently of the subsystem authors. Retain the smallest failing fixture with every correction. Mark live-only rows pending until they have a real guest run.

| ID | Exercise | Expected evidence |
|---|---|---|
| T01 | Schema typo, negative amount, overflow, duplicate YAML key | Rejected before a guest starts. |
| T02 | Random read, write, overlap and flush sequences | Sparse model and byte-array oracle agree at every boundary. |
| T03 | Write, flush, overwrite, discard volatile state | First durable bytes survive. No later version leaks through. |
| T04 | One block spanning several sectors, partial variant | Only selected sectors differ. Adjacent data remains unchanged. |
| T05 | Duplicate marker, conflicting duplicate, stale boot | Idempotent duplicate handling. Conflicts and stale identities rejected. |
| T06 | Two equal images with different receipt prefixes | One recovery may be reused. Each promise has an independent verdict. |
| T07 | Receipt arrives while service waits at test barrier | Host records it before the cut. No service write slips past the latch. |
| T08 | Vulnerable meter after success | Missing credit proved by raw record and witnessed receipt. FAIL. |
| T09 | Repaired meter after success | Credited amount survives, one retry and a second cold boot. PASS. |
| T10 | Durable credit with a deliberately suppressed reply | Retry recovers exactly one credit. No invented receipt. |
| T11 | Missing export, bad payload hash or boot timeout | INCONCLUSIVE with the affected evidence ID. |
| T12 | Service rejects every request | Healthy control catches the invalid workload. |
| T13 | Weighbridge and configuration update | Each broken variant fails its own rule. Each fix passes the same policy. |
| T14 | Replay after worker crash and resume | Original evidence preserved. No duplicate publication or mixed branches. |
| T15 | Untrusted label, offline HTML, missing counterpart | Escaped text, no external requests, unmatched cases clearly shown. |
| T16 | Tampered seed or wrong volume | Refusal before mutation. Original hash unchanged. |

### Independent review

Introduce deliberate mutations: ignore a flush, accept a duplicate credit, drop a receipt, reuse a verdict across different promises and allow a stale worker to publish. Each mutation must make a specific test fail. Save the mutation-to-test mapping.

## 27 / Failure triage and fallback decisions

| Symptom | Investigation | Decision |
|---|---|---|
| Guest boots without the volume | Check QEMU device graph, PCI instance, driver loading, device enumeration and marker. | Try the qualified alternate controller. Stop on ambiguous identity. |
| Writable mount fails | Inspect synchronization negotiation and driver messages privately. | Retain mandatory sync. Select a validated storage path. |
| No flush appears | Run a direct backend flush probe, then a guest write and sync. Compare where the event disappears. | Use strict write-through only if independently verified. |
| Broken fixture always passes | Confirm service stops before the balance write, external receipt precedes the cut and recovery uses the correct clone. | Fail the negative control. Keep the demo blocked. |
| Corrected fixture fails | Inspect generation, return values, retry key, barrier handling and initial data. | Reproduce with one worker and compare full-image and sparse results. |
| Unreadable filesystem | Check baseline, attachment, model assumptions and matching clean control. | Preserve raw evidence. Main application verdict stays inconclusive until attributable. |
| Different outcomes on replay | Compare image hashes, guest version, clock, random inputs, hidden data and retry order. | Flag the case as unstable. Retain every attempt. |
| Too many states | Group equivalent recoveries, cap a named dimension and show omission counts. | Publish bounded coverage and the exact seed. |
| Host disk fills | Suspend new work. Seal existing evidence when possible. | Mark affected cases incomplete. Never report guest ENOSPC from host exhaustion. |
| AI or web component unavailable | Use local rule explanations and offline HTML. | Core recovery verdict remains reproducible. |

**Escalation rule.** Any instrumentation defect that changes the evidence invalidates dependent runs. Fix the defect, version the model or adapter, and rerun the relevant controls and workloads. Keep old evidence clearly tagged as superseded.

**Fallback demonstration.** If broad exploration is unqualified, show one real guest interruption at a named application boundary, independent recovery, a corrected rerun and the explicit tested scope.

## 28 / Delivery calendar and integration rhythm

The submission deadline is Tuesday 15 December 2026 at 20:00 WAT. The target is to submit on 14 December. Use 15 December for contingency and verification. These are planning checkpoints for parallel work, not estimates of measured build speed [1].

| Lagos date | Integration goal | Exit evidence |
|---|---|---|
| Wed 9 Dec | Freeze G0, begin G1. Start host, guest, checker, UI and workload tracks in parallel. | Shared fixture validated. A QNX guest boots. The disk path has a named owner and an active probe. |
| Thu 10 Dec | Close G1 and G2. Prioritize a witnessed lost credit. | Three independently initialized failing runs plus a clean control. |
| Fri 11 Dec | Close G3. Integrate the CLI, recovery export and retry policy. | Corrected case passes. Deliberately missing evidence blocks release. First standalone report opens. |
| Sat 12 Dec | Close G4. Sweep bounded frontiers, compare state hashes, integrate additional applications. | One replay bundle reproduces precisely. Selected counts reconcile. |
| Sun 13 Dec | Close G5. Run independent tests, reduction, offline report, accessibility and second-host setup. | A fresh operator reproduces the result. Select only verified demonstrations. |
| Mon 14 Dec | Freeze features, tag a candidate, film actual runs, publish eligible materials and submit by 18:00 WAT. | Public links work while signed out. Submission receipt saved. |
| Tue 15 Dec | Verify the submitted entry by 14:00 WAT. Reserve the remaining time for recoverable submission issues. | Final link and video checks before 20:00 WAT. |

### Daily protocol

At the start of a work session, each owner claims one gate output and identifies the exact input contract. At integration, merge the smallest runnable slice. The downstream owner repeats the command from a fresh directory. At close, record achieved gates, artifacts, first failing test and the next unblocker.

If a critical gate slips, drop optional AI, extra fault variants and visual embellishments first. Preserve real execution, independent evidence, the repair and the reproduction path.

## 29 / The demonstration and its proof

### A 170-second video

| Time | Screen and narration |
|---|---|
| 0-15 s | Show an opening balance of NGN 10,000. The user applies NGN 50,000. A receipt confirms NGN 60,000. Cut the guest. |
| 15-32 s | The guest reboots. The balance is still NGN 10,000 and the token is spent. Show the external receipt beside the recovered record. Identify the deliberately vulnerable test application. |
| 32-52 s | Show the actual QNX 8.0 target identity, host runner, separate test disk and independent client. Explain why the host can remember what the guest forgot. |
| 52-80 s | Run the selected sweep. Reveal measured pass, fail, inconclusive and omitted counts. Select a failing point and show the token persisted ahead of the balance. |
| 80-105 s | Replay that cut. Show the worked counterexample and the rule that fails. Label edited waits or prerecorded output. |
| 105-132 s | Show the corrected transaction record and confirmation order. Rerun the same business selector. Balance is NGN 60,000 after reboot and after a duplicate request. |
| 132-154 s | Show another adapter using the same engine. Open a CI result and identify its exact replay command. |
| 154-170 s | State the tested model, point viewers to the repository and codelab, and close with what a developer can reproduce. |

### Recording checklist

- Use synthetic data and actual accepted runs. Capture an unedited private recording first. Keep its run IDs and source tag.
- Use a stable font size and a single selected transaction. Show the sender, receipt, restart and recovered amount together for the central moment.
- Film from the candidate tag. Replace all mock counts with measured application results. Treat any optional feature that lacks evidence as future work.
- Keep the final public English video under three minutes. Check its visibility, legibility and third-party permissions. Review the endpoint links from a signed-out browser [1].

## 30 / Submission and codelab checklist

### Repository contents

- [ ] Root README with one-sentence problem, short demo, screenshot, limitations and quick start. Include an open-source licence detectable by the hosting service and third-party notices.
- [ ] Application and host sources, guest buildfiles, dependency locks, reproducible image-generation steps, test fixtures and a documented target profile.
- [ ] A table pointing to QNX-native files and functions, compiled target, QNX6 recovery procedure and independently observed evidence.
- [ ] Setup commands checked on a clean licensed machine. Include a no-SDK path for inspecting the exported report. Mark illustrative fixtures visibly.
- [ ] Tests for the broken application, corrected application and missing-evidence case. Publish the supported fault-model list and actual measured scope.
- [ ] Public export reviewed for credentials, proprietary materials, external assets, fabricated results and broken links. Record the release tag and commit.

### Codelab exercise

Teach a reader to reproduce a lost acknowledgement or lost credit in a QNX application. Start with a prepared synthetic request. Have the reader predict which states are valid, induce one cut, interpret the independent evidence, repair the persistence order, rerun and add a new invariant. Include expected observations, reset instructions and troubleshooting. Submit the public tutorial URL in the designated bonus field [1, 12].

### Devpost

- [ ] Select Developer Tooling & Host Tools. Explain the customer impact, the real QNX 8.0 execution path, the storage model and the evidence needed to rerun the case.
- [ ] Include public repository URL, English description, build/run instructions with toolchain and target, and public YouTube demo. Verify the latest submission fields and eligibility before submitting.
- [ ] Confirm any prior work and substantial changes are accurately described. Record original work and authorised dependencies. Keep the project freely available through judging.
- [ ] Verify public access and save the receipt. The project owner controls publication and submission.

**Evaluation alignment.** Implementation is demonstrated by real recovery. Design is demonstrated by a single inspectable failure path. Impact comes from a lost acknowledged transaction. Innovation comes from linking external receipts to alternative disk states and replayable checks.

## 31 / First work session and agent handoff

### Begin with these six tasks

1. **Integration owner.** Publish the directory layout and exact schema filenames. Use the companion CSV as the initial queue. Mark a task ready once its dependencies pass. Give each integration failure one owner.
2. **Contracts and QA.** Commit three synthetic examples before the UI exists: a witnessed missing credit, a corrected retry and a missing recovery export. Include their expected verdicts in test-only files.
3. **Rig team.** Boot QNX, create the separate data volume and prove a synced sentinel survives a fresh guest. Publish the launch recipe and the observed persistence events.
4. **Workload team.** Implement one service reply and the application barrier. Verify that a host observer sees the reply while the service remains paused. Include a clean continuation path.
5. **Disk team.** Implement the tiny golden trace in section 12 before attaching QEMU. Show that a cut excludes later writes even if the client connection performs cleanup.
6. **Report team.** Ship the three fixture views and a self-contained export. Make the origin label unavoidable. Use the same parser later for actual runs.

### Pasteable task brief

~~~text
Own the paths assigned to your workstream in section 04.
Read the gate in section 05 and its technical sections.
State your input schema, produced artifact and blocking dependency.
Implement the smallest end-to-end command your consumer can run.
Include one expected failure and one missing-evidence case.
Keep fixture data separate from live execution evidence.
Document the exact rerun command, commit, hashes and unresolved risks.
Request a contract change before editing another owner's interface.
Return the evidence path and the next downstream verification step.
~~~

### Decision log to maintain

For each integration decision record date, owner, competing approaches, observed evidence, selected behaviour and requalification trigger. Start with virtual controller choice, write-back versus write-through, guest communication transport, direct versus reconstructed cuts, and the highest fault profile accepted for the public build.

**First milestone to review.** A host receipt says NGN 60,000. A fresh QNX guest reports NGN 10,000. The same request, after the repair and a retry, reports NGN 60,000. Every number can be traced to an artifact.

## 32 / Technical references and decisions to verify

These references support the design. Pin the exact installed tool versions during G1. The storage adapter, command names, scenarios, limits and report formats are proposed Blackout interfaces.

### Competition and setup

- **[1]** [QNX Global Hackathon rules](https://qnx.devpost.com/rules) and [resources](https://qnx.devpost.com/resources). Eligibility, target, submission, judging, prizes and dates.
- **[2]** [Organiser discussion on reporting measurements](https://qnx.devpost.com/forum_topics/45882-can-hackathon-entries-publish-latency-measurements-made-on-qnx-8-0). Scope of published application results.
- **[3]** [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere) and [SDP 8.0 quick start](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.quickstart/topic/about.html). Licensing and first program.
- **[4]** [mkqnximage](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnximage.html) and [QEMU quick start](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html). VM profile and boot path.

### QNX storage and control

- **[5]** [mkqnx6fsimg](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnx6fsimg.html) and [devb-virtio](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/devb-virtio.html). Image geometry and guest block driver.
- **[6]** [fs-qnx6.so](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/f/fs-qnx6.so.html). Mount options and required device properties.
- **[7]** [Power-Safe snapshots](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.user_guide/topic/fsystems_QNX6_snapshots.html) and [copy-on-write](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/fsys_COW_filesystem.html). Commit and recovery semantics.

### Host implementation and further reading

- **[8]** [QEMU block drivers](https://www.qemu.org/docs/master/system/qemu-block-drivers.html) and [invocation](https://www.qemu.org/docs/master/system/invocation.html). NBD transport, cache and device parameters.
- **[9]** [QMP specification](https://www.qemu.org/docs/master/interop/qmp-spec.html). Control channel negotiation and event handling.
- **[10]** [nbdkit Python API](https://libguestfs.org/nbdkit-python-plugin.3.html), [plugin model](https://libguestfs.org/nbdkit-plugin.3.html) and [NBD protocol](https://github.com/NetworkBlockDevice/nbd/blob/master/doc/proto.md). Callbacks, writes, flushes and FUA.
- **[11]** [QNX name_attach](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/n/name_attach.html) and [channels and connections](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ipc_Channels.html). Native messaging and lifecycle.
- **[12]** [QNX codelab authoring guide](https://qnx.github.io/codelabs/codelab-to-create-codelab/index.html), [bounded crash-testing research](https://www.usenix.org/conference/osdi18/presentation/mohan) and [Ambre's explorer](https://tradoooo.github.io/ambre/explorer.html). Tutorial format and prior work.

**Open until tested.** Confirm guest driver and controller pairing, real barrier visibility, ABI of the installed Python plugin, observer ordering, repeatability under concurrent workers and the final number of reproducible cases.
