"""Tx 1-6, Next, free text and the CQ list used in a browser (nothing transmits)."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9349/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9349", "--disable-gpu",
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

                checked = "document.querySelector('[data-action=txrb{}]').checked"
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    texts = ("[1,2,3,4,5,6].map(n => n === 5 ? byId('tx5').value : byId('tx' + n).textContent)")
                    await wait("byId('tx1').value.includes('N0TST')", f"{name}: messages shown")
                    print("    ", await run(texts))
                    for n in (1, 2, 3, 4, 6):
                        await press(f"[data-action=txb{n}]")
                        await wait(checked.format(n), f"{name}: Tx {n} clicked")
                    for n in (2, 6):
                        await press(f"[data-action=txrb{n}]")
                        await wait(checked.format(n), f"{name}: Next {n} clicked")
                    old = await run("byId('tx5').value")
                    await run("(() => { const e = byId('tx5'); e.focus(); e.value = 'WEB TEXT';"
                              " e.dispatchEvent(new Event('input')) })()")
                    await asyncio.sleep(4.5)
                    assert await run("byId('tx5').value") == "WEB TEXT", "typing overwritten"
                    await press("[data-action=txb5]")
                    await wait(checked.format(5),
                               f"{name}: typed text sent with Tx 5")
                    await asyncio.sleep(1)
                    assert await run("byId('tx5').value") == "WEB TEXT"
                    await run(f"send('free_text', {{ text: {json.dumps(old or 'TNX 73 GL')} }})")
                    await asyncio.sleep(0.8)
                    await press("[data-action=txb6]")
                    await wait(checked.format(6), f"{name}: back on Tx 6")
                    for row in (2, 0):
                        await run(f"(() => {{ const e = byId('cq-list'); e.value = '{row}';"
                                  " e.dispatchEvent(new Event('change')) })()")
                        await wait(f"byId('cq-list').selectedIndex === {row} && byId('cq-name')"
                                   f".textContent === byId('cq-list').options[{row}].text",
                                   f"{name}: CQ list row {row}")
                    assert await run("!status.tx_enabled && !status.transmitting")
                    await run("byId('tx3').scrollIntoView({block: 'center'})")
                    await asyncio.sleep(1)
                    await shot(f"txmsgs-{name}.png")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
