"""Frequency choosing on a phone-sized browser with touch, and desktop unchanged.

Needs start.sh with the patched WSJT-X. Restores Rx and Tx.
"""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9339/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9339", "--disable-gpu",
        f"--user-data-dir={tmpdir.profile()}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            targets = []
            for _ in range(60):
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
                number, errors = 0, []

                async def call(method, **params):
                    nonlocal number
                    number += 1
                    await ws.send_json({"id": number, "method": method, "params": params})
                    while True:
                        m = await ws.receive_json(timeout=60)
                        if m.get("method") == "Runtime.exceptionThrown":
                            errors.append(str(m["params"])[:300])
                        if m.get("id") == number:
                            return m.get("result", m.get("error"))

                async def run(expression):
                    r = await call("Runtime.evaluate", returnByValue=True, expression=expression)
                    if "exceptionDetails" in r:
                        errors.append(str(r["exceptionDetails"])[:300])
                    return r["result"].get("value")

                async def values():
                    return await run("[status.rx_df, status.tx_df]")

                async def shot(file):
                    r = await call("Page.captureScreenshot")
                    (OUT / file).write_bytes(base64.b64decode(r["data"]))

                async def centre(selector):
                    return await run(f"(() => {{ const e = document.querySelector({json.dumps(selector)});"
                                     " e.scrollIntoView({block: 'center'});"
                                     " const b = e.getBoundingClientRect();"
                                     " return [b.left + b.width / 2, b.top + b.height / 2]; })()")

                async def point(hz):
                    return await run("(() => { scrollTo(0, 0); const b = document.querySelector"
                                     "('.plot').getBoundingClientRect(); return [b.left + b.width"
                                     f" * {hz} / 3105.5, b.top + b.height / 2]; }})()")

                async def touch(kind, x=None, y=None):
                    points = [] if x is None else [{"x": x, "y": y}]
                    await call("Input.dispatchTouchEvent", type=kind, touchPoints=points)

                async def tap(selector, hold=0.05):
                    x, y = await centre(selector)
                    await touch("touchStart", x, y)
                    await asyncio.sleep(hold)
                    await touch("touchEnd")

                async def settle(wanted, what, tolerance=0):
                    for _ in range(40):
                        got = await values()
                        if all(abs(g - w) <= tolerance for g, w in zip(got, wanted)):
                            print("ok  ", what, got)
                            return
                        await asyncio.sleep(0.25)
                    raise AssertionError((what, await values(), wanted))

                async def drag(from_hz, to_hz, shot_name=None):
                    x0, y = await point(from_hz)
                    x1, _ = await point(to_hz)
                    before = await values()
                    await touch("touchStart", x0, y)
                    for i in range(1, 11):
                        await touch("touchMove", x0 + (x1 - x0) * i / 10, y)
                        await asyncio.sleep(0.05)
                    await asyncio.sleep(0.5)
                    text = await run("document.getElementById('pick-readout').hidden ? null : "
                                     "document.getElementById('pick-readout').textContent")
                    bars = await run("document.querySelectorAll('.plot .bar.hover:not([hidden])').length")
                    assert await values() == before, "set before the finger lifted"
                    assert text and bars == 2, (text, bars)
                    if shot_name:
                        await shot(shot_name)
                    await touch("touchEnd")
                    print("     readout while dragging:", text)

                await call("Runtime.enable")
                await call("Emulation.setDeviceMetricsOverride", width=390, height=844,
                           deviceScaleFactor=1, mobile=True)
                await call("Emulation.setTouchEmulationEnabled", enabled=True)
                await waits.load(call, "http://127.0.0.1:8073/")
                original = await values()
                folded = ("[document.getElementById('tune').offsetHeight,"
                          " document.getElementById('graph-controls').offsetHeight,"
                          " document.getElementById('tune-toggle').getAttribute('aria-expanded'),"
                          " document.getElementById('graph-toggle').getAttribute('aria-expanded')]")
                assert await run(folded) == [0, 0, "false", "false"], await run(folded)
                print("ok   both panels folded after loading")
                await tap("#tune-toggle")
                await asyncio.sleep(0.5)
                rx, tx = 1000, 2000
                await run(f"tune.status; send('graph', {{name:'rxFreq', value:{rx}}});"
                          f" send('graph', {{name:'txFreq', value:{tx}}})")
                await settle([rx, tx], "start values")

                await tap("[data-tune=rx][data-by='1']")
                await settle([1001, tx], "Rx +1")
                await tap("[data-tune=rx][data-by='-50']")
                await settle([951, tx], "Rx -50")
                await tap("[data-tune=tx][data-by='50']")
                await settle([951, 2050], "Tx +50")
                for _ in range(5):                      # quick taps must all count
                    await tap("[data-tune=tx][data-by='-1']", 0.02)
                    await asyncio.sleep(0.08)
                await settle([951, 2045], "five quick taps on Tx -1")
                await tap("[data-tune=rx][data-by='1']", 1.5)
                await asyncio.sleep(0.8)
                held = (await values())[0]
                await asyncio.sleep(1)
                assert 955 <= held <= 965 and (await values())[0] == held, (held, await values())
                print("ok   holding +1 for 1.5 s repeats, then stops:", held)
                await tap("#tx-from-rx")
                await settle([held, held], "Tx = Rx")
                await tap("[data-tune=tx][data-by='50']")
                await settle([held, held + 50], "Tx +50 again")
                await tap("#rx-from-tx")
                await settle([held + 50, held + 50], "Rx = Tx")
                await run("(() => { const e = document.getElementById('tune-rx'); e.focus();"
                          " e.value = 1234; e.dispatchEvent(new Event('change')); })()")
                await settle([1234, held + 50], "typed Rx")

                async def on_strip(name, fraction):
                    return await run(f"(() => {{ const e = document.querySelector"
                                     f"('canvas[data-zoom={name}]'); e.scrollIntoView({{block: 'center'}});"
                                     " const b = e.getBoundingClientRect();"
                                     f" return [b.left + b.width * {fraction}, b.top + b.height / 2]; }})()")

                async def green(name):       # share of the strip that is drawn, not black
                    return await run(
                        f"(() => {{ const c = document.querySelector('canvas[data-zoom={name}]');"
                        " const d = c.getContext('2d').getImageData(0, 0, c.width, 40).data; let n = 0;"
                        " for (let i = 0; i < d.length; i += 4) if (d[i] + d[i+1] + d[i+2] > 30) n++;"
                        " return n / (d.length / 4); })()")

                await asyncio.sleep(1)
                print("     strips drawn:", await run(
                    "[...document.querySelectorAll('canvas.zoom')].map(c => c.width + 'x' + c.height)"),
                    "filled", round(await green("rx"), 2), round(await green("tx"), 2))
                assert await green("rx") > 0.05
                rx, tx = await values()
                x, y = await on_strip("rx", 0.75)       # +75 Hz from the centre
                await touch("touchStart", x, y)
                await asyncio.sleep(0.05)
                await touch("touchEnd")
                await settle([rx + 22 - 150 + 225, tx], "tap on the Rx strip", 3)
                rx, tx = await values()
                x0, y = await on_strip("tx", 0.5)
                x1, _ = await on_strip("tx", 0.2)
                await touch("touchStart", x0, y)
                for i in range(1, 11):
                    await touch("touchMove", x0 + (x1 - x0) * i / 10, y)
                    await asyncio.sleep(0.1)
                await asyncio.sleep(1.5)                  # rows arrive meanwhile
                text = await run("document.getElementById('pick-readout').textContent")
                assert await values() == [rx, tx], "set before the finger lifted"
                await shot("tune-zoom-drag.png")
                await touch("touchEnd")
                await settle([rx, tx + 22 - 150 + 60], "slide on the Tx strip (view held still)", 3)
                print("     readout:", text)

                held_tx = (await values())[1]
                await drag(600, 2400, "tune-drag.png")
                await settle([2400, held_tx], "drag sets Rx on lifting", 10)
                rx = (await values())[0]
                await tap("[data-pick=tx]")
                await drag(2000, 700)
                await settle([rx, 700], "drag sets Tx", 10)
                await tap("[data-pick=both]")
                x, y = await point(1500)                # hold still, then lift
                await touch("touchStart", x, y)
                await asyncio.sleep(0.7)
                assert not await run("document.getElementById('pick-readout').hidden")
                await touch("touchEnd")
                await settle([1500, 1500], "hold and lift sets both", 10)

                before = await values()
                x, y = await point(800)
                await touch("touchStart", x, y)          # a normal swipe
                for i in range(1, 11):
                    await touch("touchMove", x, y - 20 * i)
                    await asyncio.sleep(0.06)
                await touch("touchEnd")
                await asyncio.sleep(0.8)
                assert await values() == before and await run("scrollY") > 100, (
                    await values(), before, await run("scrollY"))
                print("ok   vertical swipe on the waterfall scrolls and sets nothing")
                x, y = await point(800)                  # one the browser does not take over
                await call("Input.synthesizeScrollGesture", x=x, y=y, yDistance=-250,
                           gestureSourceType="touch")
                await asyncio.sleep(0.8)
                assert await values() == before, (await values(), before)
                print("ok   vertical movement without a scroll sets nothing either")
                await run("scrollTo(0, 0)")
                await shot("tune-phone.png")
                print("phone page width", await run("document.documentElement.scrollWidth"))
                print("     lines:", await run(
                    "(() => { const z = +document.getElementById('app').style.zoom, b = band,"
                    " d = [...b.children]; return { font: getComputedStyle(b).fontSize,"
                    " screenPx: +(15 * z).toFixed(1), height: d[0] && Math.round(d[0].offsetHeight),"
                    " visible: Math.floor(b.clientHeight / d[0].offsetHeight), longest:"
                    " Math.max(...d.map(e => e.textContent.length)), sideways: b.scrollWidth > b.clientWidth }; })()"))
                await tap("#tune-toggle")
                assert await run("document.getElementById('tune').offsetHeight") == 0
                assert await run("document.querySelector('.drag-sets').offsetHeight") == 0
                assert await run("document.getElementById('tune-toggle').textContent") == "Tune"
                print("ok   Tune folds away, Drag sets with it")
                shown = ("[document.getElementById('tune').offsetHeight > 0,"
                         " document.getElementById('graph-controls').offsetHeight > 0,"
                         " ...['tune-toggle', 'graph-toggle'].map(i =>"
                         " document.getElementById(i).getAttribute('aria-expanded'))]")
                for button, wanted in (
                        ("#graph-toggle", [False, True, "false", "true"]),
                        ("#tune-toggle", [True, False, "true", "false"]),
                        ("#graph-toggle", [False, True, "false", "true"]),
                        ("#graph-toggle", [False, False, "false", "false"]),
                        ("#tune-toggle", [True, False, "true", "false"])):
                    await tap(button)
                    await asyncio.sleep(0.5)
                    got = await run(shown)
                    assert got == wanted, (button, got, wanted)
                assert await run("(() => { const a = document.getElementById('tune-toggle')"
                                 ".getBoundingClientRect(), b = document.getElementById('graph-toggle')"
                                 ".getBoundingClientRect(); return a.left > b.left && a.top === b.top })()")
                assert await green("rx") > 0.05
                print("ok   only one panel open at a time; Tune on the right")
                gap = ("(() => { const z = +document.getElementById('app').style.zoom,"
                       " box = (s) => document.querySelector(s).getBoundingClientRect(),"
                       " t = box('.toggles'); return [t.top - box('#spectrum').bottom,"
                       " box('.widegraph').bottom - t.bottom].map(v => Math.round(v / z)); })()")
                await tap("#tune-toggle")
                await asyncio.sleep(0.5)
                above, below = await run(gap)
                assert above == 6 and below == above + 1, (above, below)   # + 1 px divider
                print("ok   folded: space above", above, "px, below", above, "px")
                await shot("tune-folded.png")
                await tap("#tune-toggle")

                await run(f"send('graph', {{name:'rxFreq', value:{original[0]}}});"
                          f" send('graph', {{name:'txFreq', value:{original[1]}}})")
                await settle(original, "restored")
                await call("Emulation.setTouchEmulationEnabled", enabled=False)
                await call("Emulation.setDeviceMetricsOverride", width=1280, height=900,
                           deviceScaleFactor=1, mobile=False)
                await waits.load(call, "http://127.0.0.1:8073/")
                assert await run("getComputedStyle(document.querySelector('.pick')).display") == "none"
                print("ok   desktop has no tuning bar")
                print("errors:", errors or "none")
                assert not errors
                print("PASSED")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
