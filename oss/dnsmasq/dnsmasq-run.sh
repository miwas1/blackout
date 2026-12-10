#!/bin/sh
# Start dnsmasq as a DHCP server in the foreground with its lease file, pid file and (when
# asked) packet dump on the filesystem under test, leave it running for three seconds, and
# stop it. With no DHCP client around, the lease file is rewritten only if start-up finds an
# expired lease in it.
#
#   dnsmasq-run.sh term|kill [extra dnsmasq options]    how to stop it: SIGTERM or SIGKILL
how=$1; shift
dnsmasq -k -C /dev/null --port=0 --no-ping --user=root --dhcp-range=10.0.2.50,10.0.2.199 \
    --dhcp-leasefile=/dq/leases --pid-file=/dq/dnsmasq.pid --log-facility=- "$@" &
pid=$!
sleep 3
if ! kill -0 $pid 2>/dev/null; then echo "dnsmasq did not stay up"; exit 1; fi
echo BLK-RUNNING
if [ "$how" = kill ]; then kill -KILL $pid; else kill -TERM $pid; fi
wait $pid 2>/dev/null
echo BLK-STOPPED
exit 0
