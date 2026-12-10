#!/bin/sh
# Setup: write a lease file with 120 leases that are valid until 2033 and, if asked, one
# that expired long ago, in dnsmasq's own format:
#   <expiry> <mac> <address> <hostname> <client-id>
#
#   make-leases.sh <file> [expired]
i=1
: > "$1"
while [ $i -le 120 ]; do
    printf '2000000000 02:00:00:00:00:%02x 10.0.2.%d host%03d 01:02:00:00:00:00:%02x\n' $i $((i + 50)) $i $i >> "$1"
    i=$((i + 1))
done
[ "$2" = expired ] && echo '1000 02:00:00:00:01:01 10.0.2.190 longgone 01:02:00:00:00:01:01' >> "$1"
exit 0
