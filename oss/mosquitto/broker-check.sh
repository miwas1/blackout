#!/bin/sh
# Rule checks that need a running broker. The broker is started on the recovered disk and
# killed afterwards without letting it save, so the check does not change the disk.
#
#   broker-check.sh starts                       the broker comes up
#   broker-check.sh retained <topic> <value>     a new subscriber gets that retained message
#   broker-check.sh session <client> <topic> <value>   that persistent session gets the message
export LD_LIBRARY_PATH=/data/blackout/bin
mosquitto -c /data/blackout/bin/persist.conf > /dev/null 2>&1 &
pid=$!
sleep 2
status=1
case "$1" in
starts)
    if kill -0 $pid 2>/dev/null; then echo "OK: the broker starts"; status=0
    else echo "FAIL: the broker does not start"; fi ;;
retained)
    got=$(mosquitto_sub -h 127.0.0.1 -t "$2" -C 1 -W 3 2>/dev/null)
    if [ "$got" = "$3" ]; then echo "OK: the retained message on $2 is '$got'"; status=0
    else echo "FAIL: a new subscriber to $2 gets '$got', not '$3'"; fi ;;
session)
    got=$(mosquitto_sub -h 127.0.0.1 -c -i "$2" -q 2 -t "$3" -C 1 -W 3 2>/dev/null)
    if [ "$got" = "$4" ]; then echo "OK: session $2 receives '$got'"; status=0
    else echo "FAIL: session $2 receives '$got', not '$4'"; fi ;;
esac
kill -KILL $pid 2>/dev/null
wait $pid 2>/dev/null
exit $status
