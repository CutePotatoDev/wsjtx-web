"""Does the page leak memory or CPU? Measures a live page for a while.

    python3 tests/browser_soak.py [seconds of quiet watching, default 240]

Needs a running server with something to show. Reports the page's memory after
garbage collection, DOM nodes, listeners, CPU share, and the server's memory and CPU.
Three parts: watching, then reconnecting and using the page's controls many times,
then watching again. Memory that keeps growing, or does not fall back, is a leak.
"""
import asyncio
import subprocess
import sys
import time
from pathlib import Path

import aiohttp

import tmpdir
import waits

DEBUG = "http://127.0.0.1:9359/json/list"
WATCH = int(sys.argv[1]) if len(sys.argv) > 1 else 240


def server():
    """Resident MB and CPU seconds of the relay."""
    pid = subprocess.run(["pgrep", "-f", "^python3 server/app.py"], capture_output=True,
                         text=True).stdout.split()[0]
    rss = int(subprocess.run(["ps", "-o", "rss=", "-p", pid], capture_output=True,
                             text=True).stdout) / 1024
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return rss, (int(stat[11]) + int(stat[12])) / 100


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9359", "--disable-gpu",
        "--js-flags=--expose-gc", f"--user-data-dir={tmpdir.profile()}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            targets = []
            for _ in range(120):
                try:
                    async with session.get(DEBUG) as r:
                        targets = [t for t in await r.json() if t["type"] == "page"]
                except aiohttp.ClientError:
                    pass
                if targets:
                    break
                await asyncio.sleep(0.5)
            async with session.ws_connect(targets[0]["webSocketDebuggerUrl"],
                                          max_msg_size=0) as ws:
                number = 0

                async def call(method, **params):
                    nonlocal number
                    number += 1
                    await ws.send_json({"id": number, "method": method, "params": params})
                    while True:
                        m = await ws.receive_json(timeout=120)
                        if m.get("id") == number:
                            return m.get("result", m.get("error"))

                async def run(expression):
                    r = await call("Runtime.evaluate", returnByValue=True, awaitPromise=True,
                                   expression=expression)
                    assert "exceptionDetails" not in r, r
                    return r["result"].get("value")

                await call("Performance.enable")
                await call("Emulation.setDeviceMetricsOverride", width=1280, height=900,
                           deviceScaleFactor=1, mobile=False)
                await waits.load(call, "http://127.0.0.1:8073/")
                last = {"at": time.monotonic(), "task": 0, "srv": server()[1]}

                async def sample(label):
                    await call("HeapProfiler.collectGarbage")
                    metrics = {m["name"]: m["value"] for m in (await call("Performance.getMetrics"))["metrics"]}
                    now = time.monotonic()
                    cpu = (metrics["TaskDuration"] - last["task"]) / (now - last["at"]) * 100
                    rss, seconds = server()
                    print(f"{label:<14} heap {metrics['JSHeapUsedSize'] / 1e6:6.2f} MB"
                          f"  nodes {int(metrics['Nodes']):6}  listeners {int(metrics['JSEventListeners']):5}"
                          f"  page cpu {cpu:5.1f}%  | server {rss:5.1f} MB"
                          f" cpu {(seconds - last['srv']) / (now - last['at']) * 100:4.1f}%", flush=True)
                    last.update(at=now, task=metrics["TaskDuration"], srv=seconds)
                    return metrics["JSHeapUsedSize"], metrics["Nodes"], metrics["JSEventListeners"]

                async def watch(seconds, label):
                    results = []
                    for i in range(max(1, seconds // 30)):
                        await asyncio.sleep(30)
                        results.append(await sample(f"{label} {i + 1}"))
                    return results

                await asyncio.sleep(5)
                await sample("start")
                before = await watch(WATCH, "watching")

                for _ in range(20):          # connection lost and found again
                    await run("socket.close()")
                    await waits.until(call, "document.getElementById('link').className === 'good'"
                                      " && socket.readyState === 1", 30, "the link back")
                    await asyncio.sleep(0.5)
                await sample("20 reconnects")
                for _ in range(150):         # menus, panels, search, looks, sizes
                    await run("""(() => {
                        for (const id of ['file-menu', 'config-menu', 'filters-menu', 'uicfg', 'log-toggle', 'look']) byId(id).click();
                        for (const id of ['file-menu', 'config-menu', 'filters-menu', 'uicfg', 'log-toggle', 'look']) byId(id).click();
                        const s = byId('log-search'); s.value = 'ft8 20m'; s.dispatchEvent(new Event('input'));
                        s.value = ''; s.dispatchEvent(new Event('input'));
                    })()""")
                await sample("150 uses")
                for width in (390, 1280) * 10:
                    await call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                               deviceScaleFactor=1, mobile=width < 500)
                    await asyncio.sleep(0.2)
                await sample("20 resizes")
                after = await watch(WATCH, "watching again")

                grow = lambda rows, n: (rows[-1][n] - rows[0][n]) / max(1, len(rows) - 1)
                print(f"\nwhile watching: heap {grow(before, 0) / 1e3:+.1f} KB, nodes {grow(before, 1):+.1f},"
                      f" listeners {grow(before, 2):+.1f} per 30 s")
                print(f"watching again: heap {grow(after, 0) / 1e3:+.1f} KB, nodes {grow(after, 1):+.1f},"
                      f" listeners {grow(after, 2):+.1f} per 30 s")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
