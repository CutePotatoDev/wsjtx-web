"""Real clicks on the waterfall in a browser, desktop and phone, and the bars."""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9338/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9338", "--disable-gpu",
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

                async def set_graph(name, value):
                    await run(f"send('graph', {{name: '{name}', value: {value}}})")

                async def values():
                    return await run("[status.rx_df, status.tx_df]")

                async def point(selector, hz):
                    return await run(
                        f"(() => {{ const b = document.querySelector('{selector}').getBoundingClientRect();"
                        f" return [b.left + b.width * {hz} / 3105.5, b.top + b.height / 2]; }})()")

                async def mouse(selector, hz, button="left", modifiers=0):
                    px, py = await point(selector, hz)
                    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                        await call("Input.dispatchMouseEvent", type=kind, x=px, y=py,
                                   button=button, clickCount=1, modifiers=modifiers)
                    await asyncio.sleep(0.7)

                def near(got, wanted):
                    return all(abs(g - w) <= 4 for g, w in zip(got, wanted))

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    before = await values()
                    bars_on = await run("document.querySelector('[data-graph=bars]').checked")
                    if not bars_on:
                        await set_graph("bars", 1)
                    if name == "desk":
                        await mouse(".plot", 800)
                        assert near(await values(), [800, before[1]]), await values()
                        print("ok   click sets Rx", await values())
                        await mouse(".plot", 1600, modifiers=8)
                        assert near(await values(), [800, 1600]), await values()
                        print("ok   shift click sets Tx", await values())
                        await mouse("#spectrum", 2000, button="right")
                        assert near(await values(), [800, 2000]), await values()
                        print("ok   right click sets Tx", await values())
                        await mouse(".scale", 1200, modifiers=2)
                        assert near(await values(), [1200, 1200]), await values()
                        print("ok   ctrl click sets both", await values())
                        await mouse(".plot", 700)
                        await mouse(".plot", 2200, modifiers=8)
                        px, py = await point(".plot", 1500)
                        await call("Input.dispatchMouseEvent", type="mouseMoved", x=px, y=py)
                        await asyncio.sleep(1)
                        print("bars px:", await run(
                            "[...document.querySelectorAll('.plot .bar:not([hidden])')].map("
                            "b => b.className.slice(4) + ' ' + Math.round(b.offsetLeft))"),
                            "| goal posts:", await run(
                            "['rx','tx'].map(n => document.getElementById(n + '-mark').offsetWidth)"))
                        await shot("bars-desk.png")
                    else:
                        await call("Emulation.setTouchEmulationEnabled", enabled=True)
                        for mode, hz, wanted in (("tx", 1900, [None, 1900]),
                                                 ("rx", 900, [900, 1900]),
                                                 ("both", 1400, [1400, 1400])):
                            await run(f"document.querySelector('[data-pick={mode}]').click()")
                            px, py = await point(".plot", hz)
                            await call("Input.dispatchTouchEvent", type="touchStart",
                                       touchPoints=[{"x": px, "y": py}])
                            await call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
                            await asyncio.sleep(0.8)
                            got = await values()
                            wanted = [w if w is not None else before[0] for w in wanted]
                            assert all(abs(g - w) <= 9 for g, w in zip(got, wanted)), (mode, got, wanted)
                            print("ok   tap with", mode, "selected", got)
                        await run("document.querySelector('[data-pick=tx]').click()")
                        await asyncio.sleep(1)
                        await shot("bars-phone.png")
                    if not bars_on:
                        await set_graph("bars", 0)
                    await set_graph("rxFreq", before[0])
                    await set_graph("txFreq", before[1])
                    await asyncio.sleep(0.7)
                    print(name, "restored:", await values() == before, "| page width",
                          await run("document.documentElement.scrollWidth"), "of", width)
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
