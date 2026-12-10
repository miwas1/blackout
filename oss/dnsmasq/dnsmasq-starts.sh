#!/bin/sh
# Rule check: dnsmasq comes up on the recovered disk. It is killed without a chance to tidy up.
dnsmasq -k -C /dev/null --port=0 --no-ping --user=root --dhcp-range=10.0.2.50,10.0.2.199 \
    --dhcp-leasefile=/dq/leases --pid-file=/dq/dnsmasq.pid --log-facility=- "$@" > /dev/null 2>&1 &
pid=$!
sleep 2
if kill -0 $pid 2>/dev/null; then echo "OK: dnsmasq starts"; status=0
else echo "FAIL: dnsmasq does not start"; status=1; fi
kill -KILL $pid 2>/dev/null
wait $pid 2>/dev/null
exit $status
