# Verify that a two-file update survives power loss on QNX 8.0

A gateway stores its network and credentials configuration in separate files. A bootable
configuration needs both files to agree on a version. In this exercise, reproduce an
interrupted update, inspect the two files after the cut, and verify a fix using a QNX
Power-Safe snapshot hold.

## Set up the QNX guest

Build Blackout's x86_64 QNX 8.0 QEMU image and cross-compile its demos with
`qcc -Vgcc_ntox86_64`. Run the commands below from the repository root.
[Setup instructions](../README.md#quick-start)

## Reproduce the failure

```sh
./bin/blackout run demos/config/update-buggy.yml --confirm --out runs/codelab-config-buggy
```

The command exits with status `1` when it finds a broken rule. Use a new output path if you
repeat the exercise. Open `runs/codelab-config-buggy/report.html` and find the failure for
the rule that requires matching versions. The workload writes each file through a temporary
file, syncs it, and renames it into place. The sync for the second file can make the first
file's rename durable while the live name of the second file still points to the old version.

## Read the saved files on QNX

Copy the replay command from the finding. It boots a fresh QNX guest on that disk with a
shell in the data filesystem. Run these commands in the guest.

```sh
cat network.conf credentials.conf
cfgcheck consistent
exit
```

The check prints the two mismatched versions. In a real application, this check could
exercise the component that reads both files when the device starts.

## Keep the update together

Inspect `snapshot_hold` and `cmd_apply` in the demo source. The fixed build takes a
Power-Safe snapshot hold through `devctl` using `DCMD_FSYS_FILE_FLAGS`. It applies
both changes, releases the hold, syncs, and reports success. [Gateway source](../demos/config/cfgupd.c)

```sh
./bin/blackout run demos/config/update-fixed.yml --out runs/codelab-config-fixed
./bin/blackout compare runs/codelab-config-buggy runs/codelab-config-fixed
./bin/blackout gate runs/codelab-config-buggy runs/codelab-config-fixed
```

The fixed run should pass. The comparison shows which failure disappeared, and the gate
checks for new failures on the same workload. For your own program, start by writing down
which files form one update and what must be true after the program says it is complete.
[Scenario guide](../README.md#test-your-own-application)
