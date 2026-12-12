# Blackout | Power-loss testing for QNX 8.0

A gateway says its update succeeded. After power loss, it boots with a new server address and the old credentials. Watch Blackout reproduce the mismatch, replay it on QNX 8.0.0, then verify a snapshot-hold fix.

Blackout is a Linux host tool for QNX developers. This demo uses a local x86_64 QEMU guest and synthetic gateway data. The terminal recordings are edited for time. Each live cut terminates the VM without a guest shutdown. The 330-cut comparison comes from a separate controlled experiment on 10 December 2026. Several of its scenarios contain deliberately seeded faults.

00:00 What happens after success?
00:11 How the tool works
00:22 Two application rules
00:32 Record and confirm on QNX
00:54 Inspect the report
01:12 Replay the failed update
01:25 Cut immediately after success
01:36 Wait for a periodic snapshot
01:49 Fix and verify the commit protocol
02:09 Catch a rollback in CI
02:23 What a clean recovery missed
02:39 Try the gateway codelab

Source and setup — https://github.com/miwas1/blackout
Tutorial — https://github.com/miwas1/blackout/blob/main/docs/CODELAB.md
Validation — https://github.com/miwas1/blackout/blob/main/docs/VALIDATION.md

QNX Global Hackathon · Developer Tooling & Host Tools
English narration synthesized locally using Piper and the LJ Speech voice. No music.
