"""Render both pages in headless Chromium, report JS errors and save pictures.

Needs a running server. Output: logs/web-*.png
"""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
BASE = "http://127.0.0.1:8073"


async def main():
    profile = tmpdir.profile()
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9333", "--disable-gpu",
        f"--user-data-dir={profile}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            for _ in range(120):
                try:
                    async with session.get("http://127.0.0.1:9333/json/list") as r:
                        targets = [t for t in await r.json() if t["type"] == "page"]
                    if targets:
                        break
                except aiohttp.ClientError:
                    pass
                await asyncio.sleep(0.5)
            async with session.ws_connect(targets[0]["webSocketDebuggerUrl"],
                                          max_msg_size=0) as ws:
                number, problems = 0, []

                async def call(method, **params):
                    nonlocal number
                    number += 1
                    await ws.send_json({"id": number, "method": method, "params": params})
                    while True:
                        m = await ws.receive_json(timeout=90)
                        if m.get("method") in ("Runtime.exceptionThrown", "Log.entryAdded"):
                            problems.append(str(m["params"])[:300])
                        if m.get("id") == number:
                            return m.get("result", m.get("error"))

                async def run(expression):
                    r = await call("Runtime.evaluate", expression=expression,
                                   awaitPromise=True, returnByValue=True)
                    return r["result"].get("value")

                async def picture(name):
                    r = await call("Page.captureScreenshot", captureBeyondViewport=True)
                    (OUT / name).write_bytes(base64.b64decode(r["data"]))

                await call("Runtime.enable")
                await call("Log.enable")
                for path, name, width, height in (("/", "web-main.png", 880, 900),
                                                  ("/", "web-wide.png", 1400, 900),
                                                  ("/", "web-desk.png", 1920, 1080),
                                                  ("/", "web-phone.png", 400, 850),
                                                  ("/debug", "web-debug.png", 1200, 900),
                                                  ("/debug", "web-debug-phone.png", 400, 850)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, BASE + path,
                                     waits.DEBUG_PAGE if path == "/debug" else waits.MAIN)
                    if path == "/debug":
                        await run("document.getElementById('shoot').click()")
                        await waits.until(call, "document.getElementById('shot').naturalWidth > 0")
                        await run("document.querySelector('#raw tr:last-child').click()")
                        print("screenshot:", await run(
                            "document.getElementById('shot-info').textContent + ' ' + "
                            "document.getElementById('shot').naturalWidth"))
                        print("raw rows:", await run(
                            "document.getElementById('raw').rows.length"))
                        print(name, "page width", await run(
                            "document.documentElement.scrollWidth"), "of", width)
                    else:
                        print(name, await run(
                            "[document.getElementById('link').textContent,"
                            " document.getElementById('frequency').textContent,"
                            " document.getElementById('band').childElementCount,"
                            " document.documentElement.scrollWidth].join(' | ')"))
                    if name == "web-main.png":
                        print("enabled:", await run(
                            "[...document.querySelectorAll('button:not(:disabled), input:not(:disabled)')]"
                            ".map(e => e.id).join(' ')"))
                    await picture(name)
                print("browser problems:", problems or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
