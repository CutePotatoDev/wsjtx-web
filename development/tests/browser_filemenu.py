"""The File menu in a browser, desktop and phone: open a recording; deleting
entries ask first (answered "no" here, so nothing is erased)."""
import asyncio
import base64
import json
import sys
from pathlib import Path

import aiohttp

import tmpdir
import waits

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import station  # noqa: E402
import wave  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9353/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9353", "--disable-gpu",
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

                data = Path.home() / ".local/share/WSJT-X"
                recording = data / "save/261130_101500.wav"
                assert not recording.exists()
                with wave.open(str(recording), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(12000)
                    w.writeframes(station.synthesize("CQ K1WEB FN42", 1300, 0.3).tobytes())
                files = ("ALL.TXT", "wsjtx.log", "wsjtx_log.adi")
                sizes = [(data / f).stat().st_size for f in files]

                def item(label):
                    return ("[...document.querySelectorAll('#file-list button')]"
                            f".find(b => b.textContent.startsWith({json.dumps(label)}))")

                async def tap(label):
                    await wait(f"{item(label)} && !{item(label)}.disabled", f"  '{label}' usable", 40)
                    await run(f"{item(label)}.id = 'target'")
                    await press("#target")
                    await run("document.getElementById('target')?.removeAttribute('id')")

                async def open_menu():
                    await wait("!byId('file-menu').disabled", "  menu usable")
                    if await run("byId('file-list').hidden"):
                        await press("#file-menu")
                    await wait("!byId('file-list').hidden", "  menu open")

                try:
                    for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                        await call("Emulation.setDeviceMetricsOverride", width=width,
                                   height=height, deviceScaleFactor=1, mobile=width < 500)
                        await waits.load(call, "http://127.0.0.1:8073/")
                        await run("window.asked = []; window.confirm = (t) => { asked.push(t); return false }")
                        await open_menu()
                        print("     entries:", await run("[...document.querySelectorAll('#file-list button')]"
                              ".map(b => b.textContent + (b.disabled ? ' (off)' : ''))"))
                        box = await run("(() => { const r = byId('file-list').getBoundingClientRect();"
                                        " return [r.left, r.right, r.top, r.bottom] })()")
                        assert box[0] >= 0 and box[1] <= width and box[3] <= height, box
                        await tap("Erase ALL.TXT")
                        await tap("Erase wsjtx_log.adi")
                        await asyncio.sleep(1)
                        assert len(await run("asked")) == 2
                        assert all((data / f).stat().st_size >= n for f, n in zip(files, sizes))
                        print("ok  ", name, "asked, answered no, nothing erased:", await run("asked"))
                        await open_menu()
                        await tap("Open \u25b8")
                        await wait(f"!!{item('261130_101500.wav')}", f"{name}: recordings listed")
                        await shot(f"filemenu-{name}.png")
                        # a line more than before: an earlier pass leaves its own
                        count = "history.band.filter(d => d.t.includes('K1WEB')).length"
                        had = await run(count)
                        await tap("261130_101500.wav")
                        await wait(f"byId('file-list').hidden && {count} > {had}",
                                   f"{name}: recording decoded", 30)
                        await open_menu()
                        await run("byId('halt').click()")
                        await wait("byId('file-list').hidden", f"{name}: a click elsewhere closes it")
                        await press("[data-action=monitorButton]")
                        await wait("document.querySelector('[data-action=monitorButton]').classList.contains('on')",
                                   f"{name}: Monitor on again")
                        await run("byId('config-menu').click()")
                        await run("byId('file-menu').click()")
                        await wait("byId('config-list').hidden && !byId('file-list').hidden",
                                   f"{name}: one menu at a time")
                finally:
                    recording.unlink(missing_ok=True)
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
