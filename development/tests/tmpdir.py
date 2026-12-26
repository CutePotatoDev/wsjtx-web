"""A browser profile that does not outlive its test: /tmp is a small RAM disk.

profile() gives the directory to use and removes it, with everything Chromium
puts in the temporary directory, when the test ends: passed, failed, interrupted
or stopped by "timeout". A test killed outright is cleared up by the next one.
"""
import atexit
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PREFIX = "wsjtx-web-test-"


def _in_use(path):
    return subprocess.run(["pgrep", "-f", "--", f"{path}/profile"],
                          capture_output=True).returncode == 0


def _remove(path):
    # the browser first, or it writes the files again
    subprocess.run(["pkill", "-KILL", "-f", "--", f"{path}/profile"], capture_output=True)
    for _ in range(20):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.1)
    print("could not remove", path, file=sys.stderr)


def profile():
    root = Path(tempfile.gettempdir())
    for old in root.glob(PREFIX + "*"):
        # an hour's grace: another test may be about to start its browser
        if not _in_use(old) and time.time() - old.stat().st_mtime > 3600:
            _remove(str(old))
    path = tempfile.mkdtemp(prefix=PREFIX)
    atexit.register(_remove, path)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # lets atexit run
    os.environ["TMPDIR"] = path          # for the browser started next
    return f"{path}/profile"
