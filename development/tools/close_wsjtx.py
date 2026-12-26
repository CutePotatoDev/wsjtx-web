#!/usr/bin/env python3
"""Close WSJT-X the normal way, so it saves its settings, and wait for it.

Exit status 1 if it did not exit (needs "Accept UDP requests" in WSJT-X).
"""
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import protocol  # noqa: E402


def processes():
    """{pid: UDP port} of running WSJT-X programs, including renamed builds."""
    names = subprocess.run(["pgrep", "-x", r"wsjtx(\..*)?"], capture_output=True, text=True)
    sockets = subprocess.run(["ss", "-lunpH"], capture_output=True, text=True).stdout
    found = {}
    for pid in names.stdout.split():
        ports = [int(re.search(r":(\d+)\s", line).group(1))
                 for line in sockets.splitlines() if f"pid={pid}," in line]
        found[pid] = ports
    return found


def main():
    running = processes()
    if not running:
        return 0
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for ports in running.values():
        for port in ports:
            sender.sendto(protocol.close("WSJT-X"), ("127.0.0.1", port))
    for _ in range(80):
        if not processes():
            print("WSJT-X closed and saved its settings")
            return 0
        time.sleep(0.25)
    print("WSJT-X did not close", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
