"""Band buttons and band list in a real browser, desktop and phone."""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9342/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9342", "--disable-gpu",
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

                state = ("[status.dial_frequency, byId('band-name').textContent,"
                         " [...document.querySelectorAll('#bands button.on')].map(b => b.textContent).join(),"
                         " document.querySelectorAll('#bands button:not(:disabled)').length]")

                async def wait(frequency, name, button):
                    for _ in range(40):
                        got = await run(state)
                        if got[:3] == [frequency, name, button]:
                            return got
                        await asyncio.sleep(0.25)
                    raise AssertionError((await run(state), frequency, name, button))

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    for text, frequency in (("40", 7074000), ("20", 14074000)):
                        x, y = await run("(() => { const b = [...document.querySelectorAll('#bands button')]"
                                         f".find(e => e.textContent === '{text}'); b.scrollIntoView({{block: 'center'}});"
                                         " const r = b.getBoundingClientRect(); return [r.left + r.width / 2,"
                                         " r.top + r.height / 2]; })()")
                        for kind in ("mousePressed", "mouseReleased"):
                            await call("Input.dispatchMouseEvent", type=kind, x=x, y=y,
                                       button="left", clickCount=1)
                        print("ok  ", name, "button", text, await wait(frequency, text + "m", text))
                    await run("(() => { const l = byId('band-list'); l.selectedIndex ="
                              " [...l.options].findIndex(o => o.text.includes('10.136'));"
                              " l.dispatchEvent(new Event('change')); })()")
                    print("ok  ", name, "list 30 m", await wait(10136000, "30m", "30"))
                    await run("document.querySelector('#bands').scrollIntoView({block: 'center'})")
                    await asyncio.sleep(0.3)
                    await shot(f"bands-{name}.png")
                    await run("send('band_button', {id: 'pb20'})")
                    await wait(14074000, "20m", "20")
                    print(name, "page width", await run("document.documentElement.scrollWidth"), "of", width)
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
