"""The period progress bar in a browser: in the status bar on a desktop, a thin
strip under Rx Frequency on a phone; it follows WSJT-X, red while transmitting."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9360/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9360", "--disable-gpu",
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

                async def press(selector):
                    x, y = await run(f"(() => {{ const e = document.querySelector('{selector}');"
                                     " e.scrollIntoView({block: 'center'});"
                                     " const r = e.getBoundingClientRect();"
                                     " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
                    for kind in ("mousePressed", "mouseReleased"):
                        await call("Input.dispatchMouseEvent", type=kind, x=x, y=y,
                                   button="left", clickCount=1)

                async def wait(expression, what, seconds=12):
                    for _ in range(int(seconds * 4)):
                        if await run(expression):
                            print("ok  ", what)
                            return
                        await asyncio.sleep(0.25)
                    raise AssertionError(what)

                text = "byId('progress').querySelector('span').textContent"
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait(f"/^\\d+\\/15$/.test({text})", f"{name}: {await run(text)} s of 15", 30)
                    seen = set()
                    for _ in range(40):
                        seen.add(await run(text))
                        await asyncio.sleep(0.5)
                    print("     seen:", sorted(seen, key=lambda t: int(t.split("/")[0])))
                    assert len(seen) >= 13, seen
                    shown = "[...document.querySelectorAll('.progress')].filter(e => e.offsetParent)"
                    assert await run(f"{shown}.length") == 1
                    box = await run(f"(() => {{ const e = {shown}[0], r = e.getBoundingClientRect(),"
                                    " rx = byId('rx').getBoundingClientRect();"
                                    " return {cls: e.className, w: r.width, h: r.height, below: r.top - rx.bottom,"
                                    " rxw: rx.width, bar: !!e.closest('.statusbar')} })()")
                    print("    ", box)
                    if name == "desk":
                        assert box["bar"] and box["w"] >= 150, box
                    else:
                        assert (not box["bar"] and box["h"] <= 6 and 0 <= box["below"] <= 4
                                and abs(box["w"] - box["rxw"]) < 2), box
                    wide = f"{shown}[0].querySelector('i').getBoundingClientRect().width"
                    await wait(f"{wide} > {box['w']} * 0.5", f"{name}: more than half full", 20)
                    assert await run("document.documentElement.scrollWidth") <= width
                    await run(f"{shown}[0].scrollIntoView({{block: 'center'}})")
                    await shot(f"progress-{name}.png")
                    colour = f"getComputedStyle({shown}[0].querySelector('i')).backgroundColor"
                    receiving = await run(colour)
                    await wait("!byId('enable-tx').disabled", "  Enable Tx usable")
                    await press("#enable-tx")
                    await wait(f"{colour} === 'rgb(255, 65, 65)'", f"{name}: red while transmitting", 45)
                    await shot(f"progress-tx-{name}.png")
                    await press("#halt")
                    await wait(f"{colour} === {json.dumps(receiving)}", f"{name}: {receiving} again")
                print("errors:", errors or "none")
                assert not errors
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
