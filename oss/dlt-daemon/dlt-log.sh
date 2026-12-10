#!/bin/sh
# Workload: start dlt-daemon, log messages from a client (five unless a count is given), and
# stop the daemon cleanly.
export LD_LIBRARY_PATH=/data/blackout/bin
dlt-daemon -c /data/blackout/bin/dlt.conf > /dev/null 2>&1 &
pid=$!
sleep 2
dlt-example-user -n ${1:-5} -d 100 -t 500 hello > /dev/null 2>&1 || { kill -KILL $pid; exit 1; }
sleep 1
echo BLK-LOGGED
kill -TERM $pid
wait $pid
echo BLK-EXITED
exit 0
