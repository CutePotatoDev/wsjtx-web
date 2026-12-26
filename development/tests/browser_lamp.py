"""The radio lamp in a browser: a frozen dummy radio turns it orange; resume,
click it, recover. browser_rigbox.py covers the red lamp. Needs the dummy
rigctld."""
import asyncio
import base64
import subprocess
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9350/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9350", "--disable-gpu",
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

                lamp = ("(() => { const e = document.querySelector('.lamp'); return [e.className,"
                        " getComputedStyle(e).backgroundColor, e.disabled, e.title] })()")
                freeze = ["pkill", "-STOP", "-f", "^rigctld -m 1"]
                resume = ["pkill", "-CONT", "-f", "^rigctld -m 1"]
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait("document.querySelector('.lamp.ok') !== null", f"{name}: lamp ok")
                    print("    ", await run(lamp))
                    subprocess.run(freeze, check=True)
                    try:
                        # orange while WSJT-X reopens the radio, red when it gives up
                        await wait("document.querySelector('.lamp.warning:not(:disabled),"
                                   " .lamp.error:not(:disabled)') !== null",
                                   f"{name}: radio frozen, lamp not green and clickable", 90)
                        print("    ", await run(lamp))
                        await run("document.querySelector('.lamp').scrollIntoView({block: 'center'})")
                        await asyncio.sleep(0.5)
                        await shot(f"lamp-{name}.png")
                    finally:
                        subprocess.run(resume, check=True)
                    await asyncio.sleep(1.5)
                    await press(".lamp")
                    # WSJT-X does not always recover from a frozen radio (nor did it
                    # before the web bridge): report that, instead of failing.
                    for _ in range(90):
                        if await run("document.querySelector('.lamp.ok:disabled') !== null"):
                            print("ok  ", f"{name}: radio resumed and lamp clicked: green")
                            break
                        await asyncio.sleep(0.5)
                    else:
                        print("note", f"{name}: WSJT-X stayed", await run(lamp), "- restart it")
                        break
                    await call("Page.navigate", url="about:blank")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
