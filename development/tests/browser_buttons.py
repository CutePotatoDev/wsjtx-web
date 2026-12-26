"""Monitor, Stop, Decode and the Log QSO dialog clicked in a browser (Cancel only)."""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9347/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9347", "--disable-gpu",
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

                on = "document.querySelector('[data-action=monitorButton]').classList.contains('on')"
                shown = "!byId('log-dialog').hidden"
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait(on, f"{name}: Monitor lit")
                    await press("[data-action=stopButton]")
                    await wait("!" + on, f"{name}: Stop clicked, Monitor off")
                    await press("[data-action=monitorButton]")
                    await wait(on, f"{name}: Monitor clicked, on")
                    count = await run("history.band.length")
                    await wait(f"history.band.length > {count} && !status.decoding",
                               f"{name}: a period decoded, decoder idle", 50)
                    # A repeat decode can finish in a fraction of a second: watch closely.
                    await run("window.ran = false; window.watch = setInterval(() => { if (status.decoding"
                              " || document.querySelector('[data-action=DecodeButton]').classList"
                              ".contains('on')) ran = true; }, 10)")
                    await press("[data-action=DecodeButton]")
                    await wait("ran", f"{name}: Decode clicked, decoder ran")
                    await run("clearInterval(watch)")
                    await press("[data-action=logQSOButton]")
                    await wait(shown, f"{name}: Log QSO dialog shown")
                    await run("byId('log-dialog').querySelector('[name=name]').value = 'typing'")
                    await asyncio.sleep(4.5)                    # state updates must not overwrite
                    print("     fields:", await run("Object.fromEntries([...byId('log-dialog')"
                          ".querySelectorAll('input')].map(e => [e.name, e.value]))"))
                    assert await run("byId('log-dialog').querySelector('[name=name]').value") == "typing"
                    box = await run("(() => { const r = byId('log-dialog').querySelector('form')"
                                    ".getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] })()")
                    assert box[0] >= 0 and box[1] <= width and box[3] <= height, box
                    await shot(f"logdialog-{name}.png")
                    await press("#log-cancel")
                    await wait("byId('log-dialog').hidden", f"{name}: Cancel closes the dialog")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
