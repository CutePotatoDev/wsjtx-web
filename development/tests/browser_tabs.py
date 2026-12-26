"""Message tabs 1 and 3 in a browser, desktop and phone: writing a message, double
taps, the saved Tx 5 list, band hopping ticks, frequencies and button."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9362/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9362", "--disable-gpu",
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

                tx4 = "byId('tx4').value"

                async def type_into(ident, text):
                    await run(f"byId('{ident}').scrollIntoView({{block: 'center'}}); byId('{ident}').focus();"
                              f" byId('{ident}').select()")
                    await call("Input.insertText", text=text)
                    for kind in ("keyDown", "keyUp"):
                        await call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                                   windowsVirtualKeyCode=13, text="\r" if kind == "keyDown" else "")

                async def fresh(url="http://127.0.0.1:8073/"):
                    await waits.load(call, url)

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await fresh()
                    await run("byId('dx_call').value = 'LY2QAA'; byId('dx_grid').value = 'KO24'")
                    await wait("!byId('generate').disabled", f"{name}: ready", 60)
                    await press("#generate")
                    await wait("byId('tx1').value.startsWith('LY2QAA') && !byId('tx3').disabled",
                               f"{name}: standard messages")
                    await type_into("tx3", "ly2qaa n0tst hello")
                    await wait("byId('tx3').value === 'LY2QAA N0TST HELLO'", f"{name}: Tx 3 written")
                    await press("#generate")
                    await wait("!byId('tx3').value.includes('HELLO')", f"{name}: generated again")
                    await asyncio.sleep(1.5)
                    was = await run(tx4)
                    await press('[data-action="txb4"]')
                    await asyncio.sleep(0.1)
                    await press('[data-action="txb4"]')
                    await wait(f"{tx4} !== {json.dumps(was)}", f"{name}: double tap Tx 4 from {was}")
                    print("     now", await run(tx4))
                    await asyncio.sleep(1)
                    await press('[data-action="txrb4"]')
                    await asyncio.sleep(0.1)
                    await press('[data-action="txrb4"]')
                    await wait(f"{tx4} === {json.dumps(was)}", f"{name}: double tap Next 4, back")
                    await wait("!byId('tx5-list').disabled", "  saved messages")
                    saved = await run("byId('tx5-list').options[0].value")
                    await run("byId('tx5-list').value = byId('tx5-list').options[0].value;"
                              " byId('tx5-list').dispatchEvent(new Event('change'))")
                    await wait(f"byId('tx5').value === {json.dumps(saved)}", f"{name}: Tx 5 from the list: {saved}")
                    await run("byId('tx1').scrollIntoView({block: 'center'})")
                    await shot(f"tab1-{name}.png")

                    assert await run("byId('tab3').hidden")
                    await press('.tab[data-tab="tab3"]')
                    await wait("!byId('tab3').hidden && byId('tab1').hidden", f"{name}: tab 3")
                    inside = await run("(() => { const pane = document.querySelector('.block.right .pane')"
                        ".getBoundingClientRect(); return [...byId('tab3').querySelectorAll('label, button, input')]"
                        ".filter(e => { const r = e.getBoundingClientRect(); return r.left < pane.left - 1 ||"
                        " r.right > pane.right + 1 || r.top < pane.top - 1 || r.bottom > pane.bottom + 1 })"
                        ".map(e => e.outerHTML.slice(0, 80)) })()")
                    assert not inside, inside
                    for check in ("cb40m", "cb20mFT4", "cbQRG1"):
                        box = f"document.querySelector('[data-check={check}]')"
                        await wait(f"!{box}.disabled && !{box}.checked", f"  {check} usable")
                        await press(f"[data-check={check}]")
                        await asyncio.sleep(1)
                        assert await run(f"{box}.checked"), check
                        await press(f"[data-check={check}]")
                        await wait(f"!{box}.checked", f"{name}: {check} on and off")
                    kept = await run("byId('sbQRG2').value")
                    await type_into("sbQRG2", "7077")
                    await asyncio.sleep(1.5)
                    await fresh()
                    await wait("byId('sbQRG2').value === '7077'", f"{name}: frequency kept by WSJT-X")
                    await press('.tab[data-tab="tab3"]')
                    await type_into("sbQRG2", kept)
                    await asyncio.sleep(1)
                    await wait("!byId('band-hopping').disabled", "  Band Hopping usable")
                    await press("#band-hopping")
                    await wait("byId('band-hopping').classList.contains('on')", f"{name}: hopping on, red")
                    await run("byId('band-hopping').scrollIntoView({block: 'center'})")
                    await shot(f"tab3-{name}.png")
                    await press("#band-hopping")
                    await wait("!byId('band-hopping').classList.contains('on')", f"{name}: and off")
                    await press('.tab[data-tab="tab1"]')
                    await wait("!byId('tab1').hidden && byId('tab3').hidden", f"{name}: tab 1 again")
                    assert await run("document.documentElement.scrollWidth") <= width
                print("errors:", errors or "none")
                assert not errors
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
