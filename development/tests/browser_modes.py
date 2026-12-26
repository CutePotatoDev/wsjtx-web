"""The mode buttons in a browser, desktop and phone: each mode, its settings row,
and back to FT8 on 20 m."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9359/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9359", "--disable-gpu",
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

                on = "[...document.querySelectorAll('button.mode.on')].map(b => b.id).join()"
                bar = "[...byId('modebar').children].map(e => e.dataset.mode)"
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait("!byId('m-MSK144').disabled", f"{name}: mode buttons usable", 60)
                    assert await run("byId('modebar').hidden"), "row shown in FT8"
                    for mode, has in (("MSK144", "sbTR"), ("Q65", "sbSubmode"), ("JT65", None)):
                        await wait(f"!byId('m-{mode}').disabled", f"  {mode} button")
                        await press(f"#m-{mode}")
                        await wait(f"{on} === 'm-{mode}'", f"{name}: {mode} lit")
                        if has:
                            await wait(f"{bar}.includes('{has}') && !byId('modebar').hidden",
                                       f"{name}: settings of {mode}")
                        else:
                            await wait("byId('modebar').hidden", f"{name}: no settings row")
                        await asyncio.sleep(2)
                        print("     row:", await run("byId('modebar').innerText.replaceAll('\\n', ' ')"))
                        assert await run("byId('fast-note').hidden") == (mode != "MSK144")
                        assert await run("document.documentElement.scrollWidth") <= width
                        if has:
                            text = f"document.querySelector('[data-mode={has}] span').textContent"
                            was = await run(text)
                            first, back = ("-1", "1") if mode == "MSK144" else ("1", "-1")
                            await press(f'[data-mode={has}] button[data-steps="{first}"]')
                            await wait(f"{text} !== {json.dumps(was)}", f"{name}: stepped from '{was}'")
                            await asyncio.sleep(1)
                            await press(f'[data-mode={has}] button[data-steps="{back}"]')
                            await wait(f"{text} === {json.dumps(was)}", f"{name}: and back")
                        await run("window.scrollTo(0, 0)")
                        await shot(f"mode-{mode}-{name}.png")
                    await press("#m-FT8")
                    await wait(f"{on} === 'm-FT8' && byId('modebar').hidden", f"{name}: FT8 again")
                    await asyncio.sleep(2)
                    await run("[...document.querySelectorAll('[data-band]')]"
                              ".find(b => b.textContent === '20').click()")
                    await wait("byId('frequency').textContent.startsWith('14.074')", f"{name}: 20 m")
                print("errors:", errors or "none")
                assert not errors
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
