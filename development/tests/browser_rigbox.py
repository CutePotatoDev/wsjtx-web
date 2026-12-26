"""The "Rig Control Error" window in a browser: stop the dummy radio, look at the
window, Retry while still down, hide, reopen with the lamp, then Retry with the
radio back. Leaves a dummy rigctld running."""
import asyncio
import base64
import json
import subprocess
from pathlib import Path

import aiohttp

import tmpdir
import waits

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9351/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9351", "--disable-gpu",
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

                shown = "getComputedStyle(byId('rig-dialog')).display !== 'none'"
                gone = "getComputedStyle(byId('rig-dialog')).display === 'none'"
                ok = "document.querySelector('.lamp.ok') !== null"

                def radio(up):
                    if up:
                        # holding none of this test's pipes, or "test | tail" never ends
                        subprocess.Popen("rigctld -m 1 -P RIG -T 127.0.0.1 -t 4532".split(),
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
                    else:
                        subprocess.run(["pkill", "-f", "^rigctld -m 1"], check=True)

                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait(ok + " && " + gone, f"{name}: radio ok, no window")
                    radio(False)
                    try:
                        await wait(shown, f"{name}: radio stopped, window shown", 90)
                        await wait("document.querySelector('.lamp.error') !== null",
                                   f"{name}: lamp red")
                        texts = "[byId('rig-text').textContent, byId('rig-question').textContent]"
                        print("    ", await run(texts))
                        assert await run("byId('rig-details').hidden")
                        await press("#rig-more")
                        await wait("!byId('rig-details').hidden && byId('rig-details').textContent.length > 20",
                                   f"{name}: details shown")
                        print("     details end:", repr(await run("byId('rig-details').textContent.slice(-120)")))
                        box = await run("(() => { const r = document.querySelector('#rig-dialog .box')"
                                        ".getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] })()")
                        assert box[0] >= 0 and box[1] <= width, box
                        await shot(f"rigbox-{name}.png")
                        first = await run("byId('rig-details').textContent")
                        await press("#rig-retry")
                        await wait(shown + f" && byId('rig-details').textContent !== {json.dumps(first)}",
                                   f"{name}: Retry with radio down: a new error appears", 90)
                        await press("#rig-hide")
                        await asyncio.sleep(4.5)                 # stays away through updates
                        assert await run(gone)
                        print("ok  ", name, "Hide keeps it away")
                        await press(".lamp")
                        await wait(shown, f"{name}: lamp shows it again")
                    finally:
                        radio(True)
                    await asyncio.sleep(1.5)
                    await press("#rig-retry")
                    await wait(gone + " && " + ok, f"{name}: radio back, Retry: window gone, lamp green", 60)
                    await asyncio.sleep(5)
                    assert await run(gone + " && " + ok), "stays recovered"
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
