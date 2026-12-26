#!/bin/bash
cd "$(dirname "$0")"
pkill -f "^python3 -u tools/virtual_band.py"
# A normal close lets WSJT-X save its settings; it is killed only if that fails.
python3 tools/close_wsjtx.py || pkill -TERM -x 'wsjtx(\..*)?'
pkill -x jt9; pkill -f "^python3 server/app.py"; pkill -x rigctld; pkill -x Xvfb; true
