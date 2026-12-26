"""The "UI cfg" menu, desktop and phone: each choice changes the page, survives a
reload, and Reset puts the defaults back. Nothing is sent to WSJT-X."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9355/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9355", "--disable-gpu",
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

                look = ("JSON.stringify({line: byId('band').firstElementChild?.offsetHeight, list: byId('band').offsetHeight,"
                        " font: getComputedStyle(byId('band')).fontSize, head: getComputedStyle(document.querySelector('.headings')).fontSize,"
                        " fall: document.querySelector('.plot').offsetHeight + byId('spectrum').offsetHeight,"
                        " menu: document.querySelector('.menubar').offsetHeight > 0, waterfall: document.querySelector('.widegraph').offsetHeight > 0,"
                        " bands: byId('bands').offsetHeight > 0, follows: byId('band').scrollHeight - byId('band').scrollTop"
                        " - byId('band').clientHeight < 30})")

                async def state():
                    return json.loads(await run(look))

                async def choose(name, value):
                    await run(f"(() => {{ const e = document.querySelector('#uicfg-panel [name={name}]');"
                              f" e.value = '{value}'; e.dispatchEvent(new Event('change')) }})()")

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await waits.reload(call, "localStorage.removeItem('ui')")
                    before = await state()
                    print("     default:", before)
                    top = await run("(() => { const r = (e) => e.getBoundingClientRect();"
                                    " const w = document.createRange(); w.setStartBefore(document.querySelector('.titlebar').firstChild);"
                                    " w.setEndAfter(byId('version').nextSibling);"
                                    " return [w.getBoundingClientRect().right, r(byId('look')).left, r(byId('uicfg')).right,"
                                    " r(document.querySelector('.titlebar a')).left] })()")
                    print("     title ends, Classic look starts, UI cfg ends, Debug starts:", [round(v) for v in top])
                    assert top[0] <= top[1] and top[2] <= top[3], top
                    await press("#uicfg")
                    await wait("!byId('uicfg-panel').hidden", f"{name}: menu opens")
                    box = await run("(() => { const r = byId('uicfg-panel').getBoundingClientRect();"
                                    " return [r.left, r.right, r.top, r.bottom] })()")
                    assert box[0] >= 0 and box[1] <= width and box[3] <= height, box
                    await shot(f"uicfg-{name}.png")
                    await choose("lines", 20)
                    await choose("font", 17)
                    await choose("fall", 120)
                    await asyncio.sleep(0.5)
                    got = await state()
                    print("     chosen:", got)
                    assert got["font"] == got["head"] == "17px" and got["fall"] == 120 and got["follows"], got
                    if width < 500:
                        assert got["line"] == 23 and got["list"] == 20 * 23 + 6, got
                    for key in ("menu", "waterfall", "bands"):
                        await press(f"#uicfg-panel [name={key}]")
                        await asyncio.sleep(0.4)
                        assert (await state())[key] is False, key
                    print("ok  ", name, "all three can be hidden")
                    await waits.load(call, "http://127.0.0.1:8073/", "!window.__old && document.readyState === \'complete\' && !document.body.classList.contains(\'loading\')")
                    kept = await state()
                    assert (kept["font"], kept["menu"], kept["waterfall"], kept["bands"]) == ("17px", False, False, False), kept
                    print("ok  ", name, "kept after reload:", await run("localStorage.getItem('ui')"))
                    await press("#uicfg")
                    await run("[...document.querySelectorAll('#uicfg-panel button')][0].click()")
                    await asyncio.sleep(0.5)
                    after = await state()
                    for key in ("font", "list", "fall", "menu", "waterfall", "bands"):
                        assert after[key] == before[key], (key, before, after)
                    assert await run("localStorage.getItem('ui')") is None
                    print("ok  ", name, "Reset: as at the start")
                    await press(".titlebar")
                    await wait("byId('uicfg-panel').hidden", f"{name}: a click elsewhere closes it")
                    bad = json.dumps('{"lines": 999, "font": "x"}')
                    await waits.reload(call, f"localStorage.setItem('ui', {bad})")
                    assert (await state())["list"] == before["list"]
                    print("ok  ", name, "damaged storage falls back to defaults")
                    await run("localStorage.removeItem('ui')")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
