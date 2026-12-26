#!/usr/bin/env python3
"""Run the browser tests against the running stack, as fast as is safe.

    python3 tests/run_browser.py                  all of them
    python3 tests/run_browser.py graph pick       only these
    python3 tests/run_browser.py --jobs 1         one at a time

Tests that only look at the page run side by side. Those that operate WSJT-X run
one after another. The stack is restarted before and after, and WSJT-X's
settings and logs are put back as they were. Output: logs/tests/<name>.log
"""
import argparse
import asyncio
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs/tests"
KEPT = LOGS / "kept"          # the user's files while tests run
INI = Path.home() / ".config/WSJT-X.ini"
DATA = Path.home() / ".local/share/WSJT-X"
FILES = [INI, DATA / "ALL.TXT", DATA / "wsjtx.log", DATA / "wsjtx_log.adi"]
DIAL = 14074000
LINES = 8                     # decode lines before the tests begin
LIMIT = 300                   # s for one test

# These change nothing in WSJT-X, so they can share it. Longest first.
LOOKING = ("wake", "resume", "uicfg", "lists", "check", "meter", "load")
OPERATING = ("graph", "pick", "tune", "bands", "checks", "buttons", "txmsgs", "txtune",
             "logbook", "filemenu", "filters", "modes", "progress", "tabs", "power", "settings", "highlight", "configs", "lamp", "rigbox")
# These can leave WSJT-X or its dummy radio in an odd state.
RESTART_AFTER = {"lamp", "rigbox"}


def run(*command):
    subprocess.run(command, cwd=ROOT, check=False, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)


def running(pattern):
    return subprocess.run(["pgrep", "-f", pattern], capture_output=True).returncode == 0


def stop():
    run("./stop.sh")
    for _ in range(80):
        if not running(r"^python3 server/app.py|^Xvfb :99|^rigctld|wsjtx-prefix/bin/wsjtx$"):
            return
        time.sleep(0.25)


async def ready(history):
    """Until WSJT-X answers through the server, on the 20 m dial frequency."""
    end = time.monotonic() + 120
    asked = False
    while time.monotonic() < end:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
                    m = await ws.receive_json(timeout=5)
                    status, main = m["status"], m["main"]
                    if m["online"] and status and main and main.get("actions"):
                        # the page tests also need some history: a decoded period
                        enough = (len(m["waterfall"]) >= 40
                                  and len(m["lists"]["band"]["lines"]) >= LINES)
                        if status["dial_frequency"] == DIAL and (enough or not history):
                            return
                        if not asked:
                            run("./band.sh", "20")
                            asked = True
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(0.5)
    raise SystemExit("the stack did not get ready: see logs/start.log")


def restore():
    for path in FILES:
        if (KEPT / path.name).exists():
            shutil.copy2(KEPT / path.name, path)


async def start(history=False):
    run("./start.sh")
    await ready(history)


async def one(name, results):
    began = time.monotonic()
    with open(LOGS / f"{name}.log", "wb") as log:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-u", f"tests/browser_{name}.py", cwd=ROOT,
            stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log)
        try:
            code = await asyncio.wait_for(process.wait(), LIMIT)
        except asyncio.TimeoutError:
            process.terminate()
            await process.wait()
            code = "timeout"
    took = time.monotonic() - began
    results[name] = (code, took)
    last = (LOGS / f"{name}.log").read_text(errors="replace").strip().splitlines()
    why = "" if code == 0 else "  " + (last[-1][:140] if last else "")
    print(f"{'ok  ' if code == 0 else 'FAIL'} {name:10} {took:5.1f} s{why}", flush=True)


async def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="name", help=" ".join(LOOKING + OPERATING))
    parser.add_argument("--jobs", type=int, default=4, help="side by side (default 4)")
    args = parser.parse_args()
    unknown = set(args.names) - set(LOOKING + OPERATING)
    if unknown:
        parser.error(f"unknown test: {' '.join(sorted(unknown))}")
    wanted = set(args.names) or set(LOOKING + OPERATING)
    LOGS.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(KEPT, ignore_errors=True)
    results, began = {}, time.monotonic()
    stop()                                     # WSJT-X saves its settings now
    KEPT.mkdir()
    for path in FILES:
        if path.exists():
            shutil.copy2(path, KEPT / path.name)
    try:
        await start(history=bool(wanted & set(LOOKING)))
        slots = asyncio.Semaphore(max(1, args.jobs))

        async def shared(name):
            async with slots:
                await one(name, results)

        await asyncio.gather(*(shared(n) for n in LOOKING if n in wanted))
        todo = [n for n in OPERATING if n in wanted]
        for index, name in enumerate(todo):
            await one(name, results)
            if name in RESTART_AFTER and index < len(todo) - 1:
                stop()
                restore()
                await start()
    finally:
        stop()
        restore()
        await start()
    failed = [n for n, (code, _) in results.items() if code != 0]
    print(f"{len(results) - len(failed)} of {len(results)} passed in "
          f"{time.monotonic() - began:.0f} s" + (f"; failed: {' '.join(failed)}" if failed else ""))
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)    # restores files too
    asyncio.run(main())
