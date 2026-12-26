"""How long a page load takes, desktop and phone: size and time of the history.

Needs a running server. --slow N throttles the browser's CPU N times.
"""
import asyncio
import json
import sys
import time

import aiohttp

import tmpdir
import waits

DEBUG = "http://127.0.0.1:9340/json/list"
SLOW = int(sys.argv[sys.argv.index("--slow") + 1]) if "--slow" in sys.argv else 1
# Records when the page first shows lines and a waterfall.
PROBE = """
window.timing = {};
new MutationObserver(() => {
  const now = Math.round(performance.now());
  const band = document.getElementById('band');
  if (band && band.childElementCount && !timing.firstLines) timing.firstLines = now;
  const fall = document.getElementById('fall');
  if (fall && !fall.hidden && !timing.waterfall) timing.waterfall = now;
}).observe(document, { subtree: true, childList: true, attributes: true });
new PerformanceObserver((list) => {
  for (const e of list.getEntries()) {
    timing.busy = (timing.busy || 0) + Math.round(e.duration);
    timing.longest = Math.max(timing.longest || 0, Math.round(e.duration));
  }
}).observe({ type: 'longtask', buffered: true });
"""


async def main():
    async with aiohttp.ClientSession() as session:
        start = time.time()
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            text = await ws.receive_str()
        snapshot = json.loads(text)
        part = {k: len(json.dumps(v)) // 1024 for k, v in snapshot.items()
                if k in ("lists", "waterfall", "logbook", "graph")}
        print(f"history: {len(text) // 1024} KB in {time.time() - start:.2f} s;",
              sum(len(v["lines"]) for v in snapshot["lists"].values()), "lines,", len(snapshot["waterfall"]), "rows; KB", part)
        browser = await asyncio.create_subprocess_exec(
            "chromium", "--headless=new", "--remote-debugging-port=9340", "--disable-gpu",
            f"--user-data-dir={tmpdir.profile()}", "about:blank",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            for _ in range(60):
                try:
                    async with session.get(DEBUG) as r:
                        targets = [t for t in await r.json() if t["type"] == "page"]
                    if targets:
                        break
                except aiohttp.ClientError:
                    pass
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

                await call("Page.enable")
                await call("Page.addScriptToEvaluateOnNewDocument", source=PROBE)
                await call("Emulation.setCPUThrottlingRate", rate=SLOW)
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    for _ in range(60):
                        r = await call("Runtime.evaluate", returnByValue=True, expression=
                                       "JSON.stringify({...timing, lines: document.getElementById"
                                       "('band').childElementCount})")
                        got = json.loads(r["result"]["value"])
                        if got.get("firstLines"):
                            break
                        await asyncio.sleep(0.5)
                    count = -1
                    while count != got["lines"]:         # older lines still arriving
                        count = got["lines"]
                        await asyncio.sleep(0.5)
                        r = await call("Runtime.evaluate", returnByValue=True, expression=
                                       "JSON.stringify({lines: band.childElementCount, ordered: "
                                       "[...band.children].every((e, i, a) => !i || "
                                       "a[i - 1].textContent.slice(0, 6) <= e.textContent.slice(0, 6)),"
                                       " atBottom: band.scrollHeight - band.scrollTop - band.clientHeight < 30, follow: band.follow,"
                                       " box: [Math.round(band.scrollTop), band.scrollHeight, band.clientHeight, innerHeight, document.documentElement.scrollHeight]})")
                        end = json.loads(r["result"]["value"])
                        got["lines"] = end["lines"]
                        if end["lines"] - count < 100:
                            break
                    print(f"{name} (CPU x{SLOW} slower): ms", got, end)
                    r = await call("Runtime.evaluate", returnByValue=True, awaitPromise=True,
                                   expression="""new Promise((done) => {
                        const wait = () => new Promise((r) => setTimeout(r, 400));
                        (async () => {
                          band.scrollTop -= 500; await wait();
                          const up = band.scrollTop;
                          splice({list: 'band', at: history.band.length, remove: 0, top: false,
                                  lines: [{t: 'TEST ONE'}]}); await wait();
                          const held = Math.abs(band.scrollTop - up) < 3;
                          band.scrollTop = band.scrollHeight; await wait();
                          splice({list: 'band', at: history.band.length, remove: 0, top: false,
                                  lines: [{t: 'TEST TWO'}]}); await wait();
                          done([held, band.scrollHeight - band.scrollTop - band.clientHeight < 30]);
                        })();
                      })""")
                    print("   scrolled up stays put, back at bottom follows:",
                          r["result"].get("value"))
        finally:
            browser.terminate()
            await browser.wait()


asyncio.run(main())
