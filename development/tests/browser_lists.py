"""Long decode lists (older lines load on scrolling up) and packed waterfall
history painted the same as unpacked rows. Desktop and phone."""
import asyncio
import base64
import json
import random
import sys
from pathlib import Path

import aiohttp

import tmpdir
import waits

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import app  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "logs"
DEBUG = "http://127.0.0.1:9346/json/list"


async def main():
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9346", "--disable-gpu",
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

                colours = [(random.randrange(256), random.randrange(256), 9) for _ in range(200)]
                rows = [{"seq": 0, "start": 0.0, "step": 2.9296875, "spectrum": "", "label": "",
                         "rgb": base64.b64encode(bytes(v for _ in range(1060)
                                for v in random.choice(colours))).decode()} for _ in range(40)]
                packed, palette = app.pack_rows(rows)
                assert all("idx" in r for r in packed)
                names = ("[...byId('band').children].map(e => e.textContent.trim().split(' ').pop())")
                info = ("(() => { const b = byId('band'); return [b.childElementCount, history.band.length,"
                        " b.follow, b.scrollHeight - b.scrollTop - b.clientHeight < 30] })()")

                for load in range(6):          # every load must end at the newest line
                    width = 1280 if load % 2 == 0 else 1000
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=900 - 40 * load, deviceScaleFactor=1, mobile=False)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    follows = await run("['band', 'rx'].map(i => [byId(i).follow, byId(i).scrollHeight"
                                        " - byId(i).scrollTop - byId(i).clientHeight < 30])")
                    assert follows == [[True, True], [True, True]], (load, follows)
                print("ok   six loads at different sizes: both lists at the newest line")
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    got = await run(info)
                    print(name, "after load [on screen, kept, following, at bottom]:", got)
                    assert got[0] <= 400 and got[2] and got[3], got
                    # Pictures: stop live rows, paint both forms and compare.
                    same = await run(
                        "(() => { const live = waterfall.add; const c = byId('fall');"
                        " const shot = (r, p) => { waterfall.reset(); live(r, p);"
                        " return c.getContext('2d').getImageData(0, 0, c.width, 40).data.join() };"
                        f" const a = shot({json.dumps(rows)}); const b = shot({json.dumps(packed)}, '{palette}');"
                        " return [a === b, a.length > 1000] })()")
                    assert same == [True, True], same
                    print("ok   packed history paints the same pixels")
                    # Lines of different lengths: scrolled sideways, each colour still
                    # reaches the far end.
                    await run("(() => { window.live = splice; window.splice = () => {};"
                              " setList('band', [{t: 'short', b: '#66ff66'}, {t: 'x'.repeat(120), b: '#ff0063'},"
                              " {t: '', b: '#ffff00'}, {t: 'last', b: '#66ff66'}], false) })()")
                    await asyncio.sleep(0.5)
                    wide = await run("(() => { const b = byId('band'); b.scrollLeft = 1e9;"
                                     " const edge = b.getBoundingClientRect().right;"
                                     " const r = [...b.children].map(e => e.getBoundingClientRect());"
                                     " return [b.scrollWidth - b.clientWidth, r.map(x => Math.round(x.width)),"
                                     " Math.round(edge - r[0].right), r.map(x => Math.round(x.height))] })()")
                    print("     [sideways scroll, widths, gap at right, heights]", wide)
                    assert len(set(wide[1])) == 1 and wide[2] <= 8 and len(set(wide[3])) == 1, wide
                    assert wide[0] > 0 or width > 500, wide
                    await shot(f"lines-wide-{name}.png")
                    await run("byId('band').scrollLeft = 0; window.splice = live")
                    print("ok  ", name, "every line is as wide as the longest")
                    # Our own 3000 lines; live changes are kept away meanwhile.
                    await run("(() => { window.live = splice; window.splice = () => {};"
                              " setList('band', Array.from({length: 3000}, (_, i) => ({t: 'line N' + i})), false) })()")
                    await asyncio.sleep(1)
                    got = await run(info)
                    assert got[0] == 400 and 3000 <= got[1] < 3100 and got[2:] == [True, True], got
                    print("ok   3000 lines: 400 on screen, following")
                    # Scroll to the top again and again: older lines appear in place.
                    jumps = []
                    for _ in range(4):
                        before = await run("(() => { const b = byId('band'); b.scrollTop = 150;"
                                           " const top = b.getBoundingClientRect().top;"
                                           " const e = [...b.children].find(x => x.getBoundingClientRect().top >= top);"
                                           " window.mark = e; return e.getBoundingClientRect().top })()")
                        await asyncio.sleep(0.6)
                        jumps.append(abs(await run("mark.getBoundingClientRect().top") - before))
                    shown = await run(names)
                    mine = [int(n[1:]) for n in shown if n.startswith("N")]
                    assert len(mine) >= 1000 and mine == list(range(mine[0], mine[0] + len(mine))), len(mine)
                    assert max(jumps) < 3, jumps
                    print("ok   scrolling up: lines on screen", len(shown), "in order, view held",
                          [round(j, 1) for j in jumps])
                    for _ in range(25):
                        await run("byId('band').scrollTop = 0")
                        await asyncio.sleep(0.15)
                    shown = await run(names)
                    assert shown[0] == "N0", shown[:3]
                    print("ok   oldest line reached;", len(shown), "on screen")
                    await run("byId('band').scrollTop = 1e9")
                    await asyncio.sleep(1)
                    got = await run(info)
                    assert got[0] == 400 and got[2] and got[3], got
                    print("ok   back at the bottom: 400 on screen, following", got)
                    # appended and, in the other order, put at the top: both followed
                    add = ("(() => { for (let i = 0; i < 40; i++) live({list: 'band', at: history.band.length,"
                           " remove: 0, lines: [{t: 'line A' + i}], top: false}) })()")
                    await run(add)
                    await asyncio.sleep(0.5)
                    got, shown = await run(info), await run(names)
                    assert got[0] == 400 and got[3] and shown[-1] == "A39", (got, shown[-3:])
                    print("ok   new lines keep arriving at the bottom", got)
                    await run("(() => { for (let i = 0; i < 3; i++) live({list: 'band', at: 0, remove: 0,"
                              " lines: Array.from({length: 20}, (_, j) => ({t: 'line T' + i + '_' + j})), top: true}) })()")
                    await asyncio.sleep(0.5)
                    at_top = "(() => { const b = byId('band'); return [b.childElementCount, history.band.length, b.follow, b.scrollTop < 30] })()"
                    got, shown = await run(at_top), await run(names)
                    assert got[0] == 400 and got[2] and got[3] and shown[0] == "T2_0" and shown[20] == "T1_0", (got, shown[:3])
                    print("ok   newest at the top: followed there", got)
                    await run("byId('band').scrollTop = 600")
                    await asyncio.sleep(0.5)
                    where = ("(() => { const b = byId('band'); const t = b.getBoundingClientRect().top;"
                             " const e = [...b.children].find(x => x.getBoundingClientRect().top >= t);"
                             " window.mark = e; return e.getBoundingClientRect().top })()")
                    before = await run(where)
                    await run("live({list: 'band', at: 0, remove: 0, lines: [{t: 'line LATE'}], top: true})")
                    await asyncio.sleep(0.5)
                    assert abs(await run("mark.getBoundingClientRect().top") - before) < 3
                    assert (await run(at_top))[2] is False
                    print("ok   reading further down: view held while lines arrive above")
                    for _ in range(30):
                        await run("byId('band').scrollTop = 1e9")
                        await asyncio.sleep(0.15)
                    assert (await run(names))[-1] == (await run("history.band.at(-1).t.split(' ').pop()"))
                    print("ok   oldest line reached at the bottom")
                print("errors:", errors or "none")
    finally:
        browser.terminate()
        await browser.wait()


asyncio.run(main())
