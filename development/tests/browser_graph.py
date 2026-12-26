"""Operate the waterfall settings in a real browser, on a desktop and a phone."""
import asyncio
import base64
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9337/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9337", "--disable-gpu",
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

                get = ("Object.fromEntries([...document.querySelectorAll('[data-graph]')]"
                       ".map(e => [e.dataset.graph, e.type === 'checkbox' ? +e.checked : +e.value]))")
                geometry = ("[document.querySelector('.plot').offsetHeight,"
                            " document.getElementById('spectrum').offsetHeight,"
                            " document.querySelectorAll('.bar.rx:not([hidden])').length,"
                            " document.querySelector('.scale').innerText.replace(/\\s+/g, ' ')]")

                async def set_value(name, value):
                    await run(f"(() => {{ const e = document.querySelector('[data-graph={name}]');"
                              f" if (e.type === 'checkbox') e.checked = !!{value}; else e.value = {value};"
                              " e.dispatchEvent(new Event('change')); })()")
                    await asyncio.sleep(0.7)

                async def shot(file):
                    r = await call("Page.captureScreenshot")
                    (OUT / file).write_bytes(base64.b64decode(r["data"]))

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    original = await run(get)
                    print(name, "values:", original)
                    print(name, "enabled:", await run(
                        "[...document.querySelectorAll('[data-graph]')].filter(e => !e.disabled).length"),
                        "| before:", await run(geometry))
                    if name == "desk":
                        for key, value in (("specPercent", 60), ("start", 500), ("bars", 1)):
                            await set_value(key, value)
                        await asyncio.sleep(1.5)
                        print(name, "after:", await run(geometry))
                        await shot("graph-desk.png")
                        for key in ("specPercent", "start", "bars"):
                            await set_value(key, original[key])
                    else:
                        await run("document.getElementById('graph-toggle').click()")
                        step = "document.querySelector('[data-for=nAvg][data-step=\"%d\"]').click()"
                        await run(step % 1)
                        await asyncio.sleep(0.8)
                        print(name, "N Avg after +:", (await run(get))["nAvg"])
                        await shot("graph-phone.png")
                        await run(step % -1)
                        await asyncio.sleep(0.8)
                        gain = ("document.querySelector('.pair [data-for=waterfallGain]"
                                "[data-step=\\\"%d\\\"]').click()")
                        await run(gain % 1)
                        await asyncio.sleep(0.8)
                        print(name, "gain after +:", (await run(get))["waterfallGain"],
                              "| sliders shown:", await run(
                              "[...document.querySelectorAll('#graph-controls .range')]"
                              ".filter(e => e.offsetHeight).length"))
                        await shot("graph-phone.png")
                        await run(gain % -1)
                        await asyncio.sleep(0.8)
                    final = await run(get)
                    print(name, "restored:", final == original, "| page width",
                          await run("document.documentElement.scrollWidth"), "of", width)
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
