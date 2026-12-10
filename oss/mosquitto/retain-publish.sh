#!/bin/sh
# Workload: start the broker with persistence, publish one retained QoS 1 message, and shut
# the broker down cleanly.
export LD_LIBRARY_PATH=/data/blackout/bin
mosquitto -c /data/blackout/bin/persist.conf &
pid=$!
sleep 2
mosquitto_pub -h 127.0.0.1 -q 1 -r -t status/door -m open || { kill -KILL $pid; exit 1; }
echo BLK-PUBLISHED
kill -TERM $pid
wait $pid
echo BLK-STOPPED
exit 0
