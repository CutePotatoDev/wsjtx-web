"""The Settings window in a browser, desktop and phone: open it from the File
menu, browse every tab, type, tick, Cancel; the web settings are locked."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9354/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9354", "--disable-gpu",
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

                shown = "getComputedStyle(byId('settings-dialog')).display !== 'none'"
                field = "document.querySelector('#settings-page [data-id={}]')"

                async def tab(label):
                    await run("[...document.querySelectorAll('#settings-tabs button')]"
                              f".find(b => b.textContent === {json.dumps(label)}).click()")
                    await wait("document.querySelector('#settings-tabs button.on')?.textContent === "
                               + json.dumps(label), f"  tab {label}")
                    await asyncio.sleep(0.8)

                async def open_settings():
                    # WSJT-X refuses Settings for a moment when its decoder starts
                    for _ in range(4):
                        await wait("!byId('file-menu').disabled", "  menu usable")
                        if await run("byId('file-list').hidden"):
                            await press("#file-menu")
                        await wait("[...document.querySelectorAll('#file-list button')].some(b => "
                                   "b.textContent === 'Settings...' && !b.disabled)", "  Settings... usable")
                        await run("[...document.querySelectorAll('#file-list button')]"
                                  ".find(b => b.textContent === 'Settings...').click()")
                        try:
                            await waits.until(call, shown, 4)
                            break
                        except AssertionError:
                            print("     refused, trying again")
                    await wait(shown, "  Settings window shown")

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await open_settings()
                    tabs = await run("[...document.querySelectorAll('#settings-tabs button')]"
                                     ".map(b => b.textContent)")
                    for label in tabs:
                        await tab(label)
                        fit = await run("(() => { const p = byId('settings-page'), r = document.querySelector("
                                        "'#settings-dialog .box').getBoundingClientRect(); return [r.left, r.right,"
                                        " r.bottom, p.scrollWidth - p.clientWidth, p.querySelectorAll('input,select').length] })()")
                        print("     ", label, "[left, right, bottom, sideways scroll, fields]", fit)
                        assert fit[0] >= 0 and fit[1] <= width and fit[2] <= height, fit
                        await shot(f"settings-{name}-{label.split()[0].lower()}.png")
                    await tab("General")
                    old = await run(field.format("grid_line_edit") + ".value")
                    await run(f"(() => {{ const e = {field.format('grid_line_edit')}; e.focus();"
                              " e.value = 'KO24XX' })()")
                    await asyncio.sleep(4.5)                       # updates must not take it away
                    assert await run("document.activeElement.value") == "KO24XX"
                    await run("document.activeElement.blur()")
                    await asyncio.sleep(0.8)
                    assert await run(field.format("grid_line_edit") + ".value") == "KO24XX"
                    print("ok  ", name, "typing kept and sent")
                    ticked = await run(field.format("miles_check_box") + ".checked")
                    await run(field.format("miles_check_box") + ".scrollIntoView({block: 'center'})")
                    await press("#settings-page [data-id=miles_check_box]")
                    await wait(field.format("miles_check_box") + f".checked === {json.dumps(not ticked)}",
                               f"{name}: box clicked")
                    await tab("Reporting")
                    assert await run(field.format("udp_server_line_edit") + ".disabled")
                    await tab("Radio")
                    await wait(field.format("rig_combo_box") + ".options.length > 100", f"{name}: rigs listed")
                    await press("#settings-cancel")
                    await wait("byId('settings-dialog').hidden", f"{name}: Cancel closes")
                    await open_settings()
                    await tab("General")
                    assert await run(field.format("grid_line_edit") + ".value") == old
                    assert await run(field.format("miles_check_box") + ".checked") == ticked
                    print("ok  ", name, "nothing kept after Cancel")
                    await press("#settings-ok")
                    await wait("byId('settings-dialog').hidden", f"{name}: OK closes")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
