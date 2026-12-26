"""The Filters menu in a browser, desktop and phone: it opens inside the page,
ticks follow WSJT-X, and it ends with the ticks it started with."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9357/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9357", "--disable-gpu",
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

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait("!byId('filters-menu').disabled", f"{name}: menu usable", 60)
                    await press("#filters-menu")
                    await wait("!byId('filters-list').hidden", f"{name}: open")
                    box = await run("(() => { const r = byId('filters-list').getBoundingClientRect();"
                                    " return [r.left, r.right, r.bottom] })()")
                    assert box[0] >= 0 and box[1] <= width and box[2] <= height, box
                    assert await run("document.documentElement.scrollWidth") <= width
                    print("ok   inside the page", box)
                    count = "document.querySelectorAll('#filters-list [role=menuitemcheckbox]').length"
                    assert await run(count) >= 25, await run(count)
                    for label in ("Hide stations from Ignore List", "Highlight Whitelist entries"):
                        item = ("[...document.querySelectorAll('#filters-list button')]"
                                f".find(b => b.textContent.includes({json.dumps(label)}))")
                        was = await run(f"{item}.getAttribute('aria-checked')")
                        other = "false" if was == "true" else "true"
                        for want in (other, was):
                            await run(f"{item}.id = 'target'")
                            await press("#target")
                            await wait(f"{item}.getAttribute('aria-checked') === '{want}'",
                                       f"{name}: '{label}' ticked {want}, menu still open")
                            assert not await run("byId('filters-list').hidden")
                    await run("byId('filters-list').scrollTop = 0")
                    await shot(f"filters-{name}.png")
                    await press("#halt")
                    await wait("byId('filters-list').hidden", f"{name}: a click elsewhere closes it")
                print("errors:", errors or "none")
                assert not errors
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
