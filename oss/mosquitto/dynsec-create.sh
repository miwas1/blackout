#!/bin/sh
# Workload: start the broker with the dynamic-security plugin, create one client through
# mosquitto_ctrl, and stop the broker. The plugin saves its configuration file on the change.
export LD_LIBRARY_PATH=/data/blackout/bin
mosquitto -c /data/blackout/bin/dynsec.conf &
pid=$!
sleep 2
mosquitto_ctrl -h 127.0.0.1 -u admin -P adminpw dynsec createClient sensor1 -p s1pw || { kill -KILL $pid; exit 1; }
echo BLK-CREATED
kill -TERM $pid
wait $pid
exit 0
