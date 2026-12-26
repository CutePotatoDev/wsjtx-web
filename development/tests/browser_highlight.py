"""Decode highlighting on the web "Colors" tab, desktop and phone: tick, pick a
colour, move, reset; ends with Cancel, so nothing is kept."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9356/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9356", "--disable-gpu",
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

                listed = ("[...document.querySelectorAll('#settings-page .highlight .sample')]"
                          ".map(e => e.textContent.split(' [')[0])")
                part = "document.querySelector('#settings-page [data-id={}]')"

                async def colours():
                    await open_settings()
                    await run("[...document.querySelectorAll('#settings-tabs button')]"
                              ".find(b => b.textContent === 'Colors').click()")
                    await wait(f"{listed}.length > 10", "  highlight list shown")
                    await asyncio.sleep(0.8)

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await colours()
                    before = await run(listed)
                    fit = await run("(() => { const p = byId('settings-page'); return [p.scrollWidth - p.clientWidth,"
                                    " document.querySelector('#settings-dialog .box').getBoundingClientRect().right] })()")
                    assert fit[0] <= 0 and fit[1] <= width, fit
                    await shot(f"highlight-{name}.png")
                    row = before.index("CQ in message")
                    box = part.format(f"highlight-check-{row}")
                    had = await run(box + ".checked")
                    await run(box + ".scrollIntoView({block: 'center'})")
                    await press(f"#settings-page [data-id=highlight-check-{row}]")
                    await wait(box + f".checked === {json.dumps(not had)}", f"{name}: tick changed")
                    await run(f"(() => {{ const e = {part.format(f'highlight-bg-{row}')}; e.value = '#336699';"
                              " e.dispatchEvent(new Event('change')) })()")
                    sample = f"document.querySelectorAll('#settings-page .highlight .sample')[{row}]"
                    await wait(sample + ".style.backgroundColor === 'rgb(51, 102, 153)'", f"{name}: colour shown")
                    await run(f"document.querySelectorAll('#settings-page .highlight button.up')[{row}].click()")
                    await wait(f"{listed}.indexOf('CQ in message') === {row - 1}", f"{name}: moved up")
                    assert await run("document.querySelectorAll('#settings-page .highlight button.up')[0].disabled")
                    await run(f"document.querySelectorAll('#settings-page .highlight button.default')[{row - 1}].click()")
                    await wait(f"document.querySelectorAll('#settings-page .highlight .sample')[{row - 1}]"
                               ".style.backgroundColor === 'rgb(102, 255, 102)'", f"{name}: item reset")
                    await run("[...document.querySelectorAll('#settings-page button')]"
                              ".find(b => b.textContent.includes('Default 1')).click()")
                    await wait("!byId('settings-message').hidden", f"{name}: reset asks first")
                    await run("[...document.querySelectorAll('#settings-message button')]"
                              ".find(b => b.textContent.includes('No')).click()")
                    await wait("byId('settings-message').hidden", f"{name}: answered No")
                    await press("#settings-cancel")
                    await wait("byId('settings-dialog').hidden", f"{name}: Cancel closes")
                    await colours()
                    assert await run(listed) == before and await run(box + ".checked") == had
                    print("ok  ", name, "nothing kept after Cancel")
                    await press("#settings-cancel")
                    await wait("byId('settings-dialog').hidden", f"{name}: closed")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
