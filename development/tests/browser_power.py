"""The power slider in a browser, desktop and phone: dragging it moves WSJT-X's
slider, full power at the top, with the level under it."""
import asyncio
import base64
import subprocess
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9363/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9363", "--disable-gpu",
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
                    await wait("!byId('pwr').disabled", f"{name}: slider usable", 60)
                    start = await run("Number(byId('pwr').value)")      # 450 is full
                    await run("byId('pwr').scrollIntoView({block: 'center'})")
                    left, top, w, h = await run("(() => { const r = byId('pwr').getBoundingClientRect();"
                                                " return [r.left, r.top, r.width, r.height] })()")
                    assert h > 3 * w and left + w <= width, (left, top, w, h)
                    x = left + w / 2
                    for part, low, high in ((0.75, 60, 170), (0.25, 280, 390), (1.0, 0, 10), (0.0, 440, 450)):
                        y = top + 1 + (h - 2) * part
                        await call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
                        await call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
                        await asyncio.sleep(1)
                        value = await run("Number(byId('pwr').value)")
                        assert low <= value <= high, (part, value)
                        level = await run("byId('pwr-level').textContent")
                        assert level == (f"{(value - 450) / 10:.1f}" if value < 450 else "0") + "dB", (value, level)
                        await waits.load(call, "http://127.0.0.1:8073/")     # as WSJT-X has it
                        await wait(f"!byId('pwr').disabled && Number(byId('pwr').value) === {value}",
                                   f"{name}: {part:.2f} of the way down = {value}, kept by WSJT-X")
                        await run("byId('pwr').scrollIntoView({block: 'center'})")
                    # drawn: blue below the knob only
                    async def blue(part):
                        px, py = await run("(() => { const r = byId('pwr').getBoundingClientRect();"
                                           f" return [r.left + r.width / 2, r.top + r.height * {part}] }})()")
                        await shot("pixel.png")             # what is on screen
                        out = subprocess.run(["convert", str(OUT / "pixel.png"), "-format",
                            f"%[fx:int(255*p{{{int(px)},{int(py)}}}.r)] %[fx:int(255*p{{{int(px)},{int(py)}}}.b)]",
                            "info:"], capture_output=True, text=True, check=True).stdout.split()
                        return int(out[1]) - int(out[0]) > 80
                    # really half, so that no report puts it elsewhere meanwhile
                    await run("byId('pwr').value = 225; byId('pwr').dispatchEvent(new Event('change'))")
                    await asyncio.sleep(1.5)
                    assert await run("byId('pwr').value") == "225"
                    await run("byId('pwr').scrollIntoView({block: 'center'})")
                    await asyncio.sleep(0.5)
                    above, below = await blue(0.25), await blue(0.75)
                    await shot(f"power-half-{name}.png")
                    assert below and not above, ("fill", above, below)
                    print(f"ok   {name}: half level is blue below the knob, not above")
                    title = await run("byId('pwr').title")
                    assert title.startswith("Transmit digital gain"), title
                    await run("power.update({ power: { value: 450, max: 450, enabled: true } }, true)")
                    assert await run("byId('pwr-level').textContent") == "-45.0dB"
                    spill = await run("(() => { const l = byId('pwr-level').getBoundingClientRect(),"
                                      " s = byId('pwr').getBoundingClientRect(),"
                                      " b = byId('pwr').parentElement.getBoundingClientRect();"
                                      " return [l.top - s.bottom, b.bottom - l.bottom, byId('pwr-level').scrollWidth - byId('pwr-level').clientWidth] })()")
                    assert spill[0] >= -1 and spill[1] >= -1 and spill[2] <= 0, ("level spills", spill)
                    await run("byId('pwr-level').scrollIntoView({block: 'end'})")
                    await shot(f"power-{name}.png")
                    await run(f"byId('pwr').value = {start}; byId('pwr').dispatchEvent(new Event('change'))")
                    await asyncio.sleep(1)
                    assert await run("document.documentElement.scrollWidth") <= width
                print("errors:", errors or "none")
                assert not errors
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
