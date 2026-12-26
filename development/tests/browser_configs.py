"""The Configurations menu in a browser: clone, rename, switch there and back,
delete. Desktop and phone; ends with the configurations it started with."""
import asyncio
import base64
import json
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9352/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9352", "--disable-gpu",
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

                def item(label, head=False):
                    kind = "config" if head else "sub"
                    return (f"[...document.querySelectorAll('#config-list button.{kind}')]"
                            f".find(b => b.textContent.includes({json.dumps(label)}))")

                async def tap(label, head=False):
                    await wait(f"!!{item(label, head)}", f"  entry '{label}'")
                    await run(f"{item(label, head)}.id = 'target'")
                    await press("#target")
                    await run("document.getElementById('target')?.removeAttribute('id')")

                names = "[...document.querySelectorAll('#config-list button.config')].map(b => b.textContent.slice(2, -2))"
                current = ("[...document.querySelectorAll('#config-list button.config')]"
                           ".find(b => b.textContent.startsWith('\\u2713'))?.textContent.slice(2, -2)")

                async def open_menu():
                    await wait("!byId('config-menu').disabled", "  menu usable", 60)
                    if await run("byId('config-list').hidden"):
                        await press("#config-menu")
                    await wait("!byId('config-list').hidden", "  menu open")

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await run("window.asked = []; window.confirm = (t) => { asked.push(t); return true };"
                              " window.prompt = () => 'Web test'; window.alert = (t) => asked.push(t)")
                    await open_menu()
                    assert await run(names) == ["Default"], await run(names)
                    await tap("Default", True)
                    entries = await run("[...document.querySelectorAll('#config-list button.sub')]"
                                        ".map(b => b.textContent + (b.disabled ? ' (off)' : ''))")
                    print("     current:", entries)
                    await tap("Clone")
                    await open_menu()
                    await wait(f"{names}.includes('Default - Copy')", f"{name}: cloned")
                    await tap("Default - Copy", True)
                    await tap("Rename")
                    await open_menu()
                    await wait(f"{names}.includes('Web test')", f"{name}: renamed")
                    await tap("Web test", True)
                    box = await run("(() => { const r = byId('config-list').getBoundingClientRect();"
                                    " return [r.left, r.right, r.top, r.bottom] })()")
                    assert box[0] >= 0 and box[1] <= width, box
                    await shot(f"configs-{name}.png")
                    await tap("Switch To")
                    await wait("byId('link').className !== 'good'", f"{name}: WSJT-X restarting", 30)
                    await open_menu()
                    await wait(f"{current} === 'Web test'", f"{name}: switched", 60)
                    await tap("Default", True)
                    await tap("Switch To")
                    await wait("byId('link').className !== 'good'", f"{name}: restarting", 30)
                    await open_menu()
                    await wait(f"{current} === 'Default'", f"{name}: switched back", 60)
                    await tap("Web test", True)
                    await tap("Delete")
                    await open_menu()
                    await wait(f"JSON.stringify({names}) === '[\\\"Default\\\"]'", f"{name}: deleted")
                    print("     asked:", await run("asked"))
                    await press("#halt")
                    await wait("byId('config-list').hidden", f"{name}: a click elsewhere closes it")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
