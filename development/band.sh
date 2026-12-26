#!/bin/bash
# The virtual bands with made-up stations (start.sh starts them too).
#   band.sh start [--stations N] [--seed X] | stop | status | calls
#   band.sh 40        tune the virtual radio to 40 m (160 80 60 40 30 20 17 15 12 10 6 2)
cd "$(dirname "$0")"; mkdir -p logs
PROCESS='^python3 -u tools/virtual_band.py'
running() { pgrep -f "$PROCESS" >/dev/null; }
tune() { rigctl -m 2 -r 127.0.0.1:4532 F "$1" >/dev/null 2>&1 && echo "tuned to $1 Hz"; }
case "${1:-status}" in
  start)  shift
          running && { echo "already running"; exit 0; }
          setsid nohup python3 -u tools/virtual_band.py "$@" > logs/band.log 2>&1 &
          echo "virtual bands started; log: logs/band.log" ;;
  stop)   pkill -f "$PROCESS" || { echo "not running"; exit 0; }
          for _ in $(seq 80); do running || break; timeout 0.25 tail -f /dev/null; done
          running && { echo "still stopping"; exit 1; }
          echo stopped ;;
  status) running && echo running || echo "not running"; tail -n 5 logs/band.log 2>/dev/null ;;
  calls)  grep ' stations: ' logs/band.log ;;
  160) tune 1840000 ;;  80) tune 3573000 ;;  60) tune 5357000 ;;  40) tune 7074000 ;;
  30) tune 10136000 ;;  20) tune 14074000 ;; 17) tune 18100000 ;; 15) tune 21074000 ;;
  12) tune 24915000 ;;  10) tune 28074000 ;; 6) tune 50313000 ;;  2) tune 144174000 ;;
  *)      sed -n '2,4s/^# //p' "$0"; exit 2 ;;
esac
