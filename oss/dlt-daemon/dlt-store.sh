#!/bin/sh
# Workload: start dlt-daemon, keep a client registered, raise its log level, and ask the
# daemon to store its runtime configuration (dlt-control -o).
export LD_LIBRARY_PATH=/data/blackout/bin
dlt-daemon -c /data/blackout/bin/dlt.conf > /dev/null 2>&1 &
pid=$!
sleep 2
dlt-example-user -n 200 -d 100 -t 500 hello > /dev/null 2>&1 &
app=$!
sleep 2
dlt-control -u -e ECU1 -a LOG -c TEST -l 6 -t 500 x > /dev/null 2>&1
dlt-control -u -e ECU1 -o -t 500 x > /dev/null 2>&1 || { kill -KILL $app $pid; exit 1; }
sleep 1
echo BLK-STORED
kill -TERM $app; wait $app
kill -TERM $pid; wait $pid
exit 0
