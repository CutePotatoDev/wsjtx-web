#!/bin/bash
# Start test stack: dummy radio (rigctld), virtual display (Xvfb), WSJT-X.
cd "$(dirname "$0")"; mkdir -p logs
export DISPLAY=:99
WSJTX=${WSJTX:-$HOME/wsjtx-prefix/bin/wsjtx}
pgrep -x rigctld >/dev/null || { setsid nohup rigctld -m 1 -P RIG -T 127.0.0.1 -t 4532 > logs/rigctld.log 2>&1 & }
pgrep -x Xvfb >/dev/null || { setsid nohup Xvfb :99 -screen 0 1600x1000x24 -nolisten tcp > logs/xvfb.log 2>&1 & }
for _ in $(seq 20); do xdpyinfo >/dev/null 2>&1 && break; timeout 0.5 tail -f /dev/null; done
# After an abrupt stop, leftover lock and shared memory files stop WSJT-X
# from starting ("Unable to create shared memory segment").
pgrep -x 'wsjtx(\..*)?' >/dev/null || rm -f /tmp/WSJT-X.lock /tmp/qipc_*
pgrep -x 'wsjtx(\..*)?' >/dev/null || { setsid nohup "$WSJTX" > logs/wsjtx.log 2>&1 & }
# Place the waterfall below the main window so screenshots show both.
for _ in $(seq 60); do
  graph=$(xdotool search --name 'Wide Graph' 2>/dev/null | tail -1); [ -n "$graph" ] && break
  timeout 1 tail -f /dev/null
done
[ -n "${graph:-}" ] && { timeout 3 tail -f /dev/null; xdotool windowsize "$graph" 1060 285 windowmove "$graph" 0 712; }
# the relay lives one folder up and runs from there
pgrep -f '^python3 server/app.py' >/dev/null || { (cd .. && setsid nohup python3 server/app.py > development/logs/server.log 2>&1 &) }
# Made-up stations on the virtual bands.
./band.sh start >/dev/null
