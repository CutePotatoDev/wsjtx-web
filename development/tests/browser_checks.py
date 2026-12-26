"""The five checkboxes clicked in a real browser, desktop and phone."""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9343/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9343", "--disable-gpu",
        "--window-size=1100,860", f"--user-data-dir={tmpdir.profile()}",
        "http://127.0.0.1:8073/", stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL)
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

                errors = []

                async def run(expression):
                    r = await call("Runtime.evaluate", returnByValue=True, awaitPromise=True,
                                   expression=expression)
                    if "exceptionDetails" in r:
                        errors.append(str(r["exceptionDetails"])[:300])
                    return r["result"].get("value")

                async def shot(file):
                    r = await call("Page.captureScreenshot")
                    (OUT / file).write_bytes(base64.b64decode(r["data"]))

                async def checked():
                    return await run("Object.fromEntries([...document.querySelectorAll('[data-check]')]"
                                     ".filter(e => e.offsetParent)"      # tab 3 has its own test
                                     ".map(e => [e.dataset.check, [e.checked, e.disabled]]))")

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    before = await checked()
                    print(name, "state [checked, disabled]:", before)
                    for ident in before:
                        for wanted in (not before[ident][0], before[ident][0]):
                            x, y = await run(f"(() => {{ const e = document.querySelector('[data-check={ident}]');"
                                             " e.scrollIntoView({block: 'center'});"
                                             " const r = e.getBoundingClientRect();"
                                             " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
                            for kind in ("mousePressed", "mouseReleased"):
                                await call("Input.dispatchMouseEvent", type=kind, x=x, y=y,
                                           button="left", clickCount=1)
                            await asyncio.sleep(0.8)
                            assert (await checked())[ident][0] == wanted, (ident, await checked())
                        print("ok  ", name, ident)
                    await shot(f"checks-{name}.png")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
