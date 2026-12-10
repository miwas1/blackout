#!/bin/sh
# Workload: start the broker with persistence, let a client with a persistent session
# subscribe at QoS 2 and go away, publish one QoS 2 message for it, and shut down cleanly.
export LD_LIBRARY_PATH=/data/blackout/bin
mosquitto -c /data/blackout/bin/persist.conf &
pid=$!
sleep 2
mosquitto_sub -h 127.0.0.1 -c -i s1 -q 2 -t 'jobs/#' -W 1
echo BLK-SUBSCRIBED
mosquitto_pub -h 127.0.0.1 -q 2 -t jobs/a -m job1 || { kill -KILL $pid; exit 1; }
echo BLK-QUEUED
kill -TERM $pid
wait $pid
echo BLK-STOPPED
exit 0
