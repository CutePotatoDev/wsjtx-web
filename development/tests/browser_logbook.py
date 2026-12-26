"""The logged QSOs in a browser, desktop and phone: the list is the log file,
newest first, and follows it when it changes.

Needs a running server. It adds a QSO to the log file and takes it out again.
LOG_FILE=path uses another file, for a server started with --log-file.
"""
import asyncio
import base64
import os
import sys
from pathlib import Path

import aiohttp

import tmpdir
import waits

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent / "server"))

import logbook  # noqa: E402

LOG = Path(os.environ.get("LOG_FILE", logbook.PATH))
DEBUG = "http://127.0.0.1:9358/json/list"
EXTRA = (b"<call:6>TEST9Q <gridsquare:4>KO24 <mode:3>FT8 <rst_sent:3>-01 <rst_rcvd:3>-02 "
         b"<qso_date:8>20991231 <time_on:6>235900 <band:3>20m <eor>\n")


async def main():
    original = LOG.read_bytes()
    total = len(list(logbook.records(original)))
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9358", "--disable-gpu",
        f"--user-data-dir={tmpdir.profile()}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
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

                async def run(expression):
                    r = await call("Runtime.evaluate", returnByValue=True, awaitPromise=True,
                                   expression=expression)
                    assert "exceptionDetails" not in r, r
                    return r["result"].get("value")

                async def wait(expression, what, seconds=12):
                    for _ in range(int(seconds * 4)):
                        if await run(expression):
                            print("ok  ", what)
                            return
                        await asyncio.sleep(0.25)
                    raise AssertionError(what)

                count = "byId('log-count').textContent"
                first = "byId('logged').rows[0]?.cells[2].textContent"
                for name, width, height in (("desk", 1280, 900), ("phone", 390, 844)):
                    await call("Emulation.setDeviceMetricsOverride", width=width,
                               height=height, deviceScaleFactor=1, mobile=width < 500)
                    await waits.load(call, "http://127.0.0.1:8073/")
                    await wait(f"{count} === '{total}'", f"{name}: {total} QSOs counted")
                    await run("byId('log-toggle').click()")
                    rows = await run("byId('logged').rows.length")
                    assert rows == min(total, 25), rows
                    LOG.write_bytes(original + EXTRA)
                    await wait(f"{count} === '{total + 1}' && {first} === 'TEST9Q'",
                               f"{name}: a new QSO appears on top")
                    cells = await run("[...byId('logged').rows[0].cells].slice(1).map(c => c.textContent)")
                    assert cells == ["2099-12-31 23:59", "TEST9Q", "KO24", "20m", "FT8",
                                     "-01", "-02"], cells
                    assert await run("byId('log-scroll').scrollWidth <= byId('log-scroll').clientWidth"
                                     " && byId('log').scrollWidth <= byId('log').clientWidth"), "too wide"
                    assert await run("document.documentElement.scrollWidth") <= width
                    await run("byId('log').scrollIntoView({block: 'end'})")
                    r = await call("Page.captureScreenshot")
                    (ROOT / f"logs/logbook-{name}.png").write_bytes(base64.b64decode(r["data"]))
                    LOG.write_bytes(original + EXTRA * 250)
                    await wait(f"{count} === '{total + 250}' && !byId('log-older').hidden",
                               f"{name}: long log")
                    await run("byId('log-older').click()")
                    await wait(f"byId('logged').rows.length === {min(total + 250, 50)}",
                               f"{name}: Show older")

                    def search(text):
                        return (f"byId('log-search').value = '{text}';"
                                "byId('log-search').dispatchEvent(new Event('input'))")

                    await run(search("test9q 20M"))
                    await wait("byId('log-found').textContent === '250 found'"
                               " && byId('logged').rows.length === 25", f"{name}: search")
                    await run("byId('log-older').click()")
                    await wait("byId('logged').rows.length === 50", f"{name}: older matches")
                    await run(search("test9q nosuch"))
                    await wait("byId('log-found').textContent === '0 found'"
                               " && !byId('logged').rows.length && byId('log-older').hidden",
                               f"{name}: nothing found")
                    await run(search(""))
                    await wait("byId('log-found').textContent === ''"
                               " && byId('logged').rows.length === 25", f"{name}: search cleared")
                    got = await run("fetch('/log.adi').then(async r => [r.status,"
                                    " r.headers.get('Content-Disposition'), await r.text()])")
                    assert got == [200, 'attachment; filename="wsjtx_log.adi"',
                                   (original + EXTRA * 250).decode()], got[:2]
                    folder = Path(tmpdir.profile())
                    await call("Page.setDownloadBehavior", behavior="allow",
                               downloadPath=str(folder))
                    await run("byId('log-download').click()")
                    saved = folder / "wsjtx_log.adi"
                    for _ in range(40):
                        if saved.exists() and saved.read_bytes() == original + EXTRA * 250:
                            break
                        await asyncio.sleep(0.25)
                    assert saved.read_bytes() == original + EXTRA * 250
                    print("ok  ", f"{name}: Download ADI saves the file")
                    assert await run("location.pathname") == "/"

                    label = "byId('log-download').textContent"
                    everything = original + EXTRA * 250
                    oldest = next(raw for _, raw in logbook.records(everything))
                    first_call = oldest.split()[0].split(b">")[1]
                    await run("byId('logged').rows[0].cells[2].click()")       # the line
                    await run("byId('logged').rows[1].cells[0].firstChild.click()")   # its box
                    # the 250 added records are the same text, so they share one id
                    await wait(f"{label} === 'Download selected (1)'", f"{name}: a QSO ticked")
                    await run("byId('logged').rows[0].cells[2].click()")
                    await wait(f"{label} === 'Download ADI'", f"{name}: and unticked")
                    await run(search(first_call.decode()))
                    await run("byId('log-all').click()")
                    await run(search("test9q"))
                    await run("byId('log-all').click()")
                    await wait(f"{label} === 'Download selected (2)'"
                               " && byId('log-all').checked", f"{name}: all found, twice")
                    await run(search(""))
                    await wait("byId('log-all').indeterminate", f"{name}: part of all ticked")
                    await run("byId('log-download').click()")
                    saved = folder / "wsjtx_log_selected.adi"
                    for _ in range(40):
                        if saved.exists() and saved.stat().st_size:
                            break
                        await asyncio.sleep(0.25)
                    wanted = {logbook.ident(raw) for q, raw in logbook.records(everything)
                              if q["call"] in (first_call.decode(), "TEST9Q")}
                    assert saved.read_bytes() == logbook.export(everything, wanted)
                    print("ok  ", f"{name}: Download selected saves those records")
                    await run("byId('log-all').click(); byId('log-all').click()")
                    await wait(f"{label} === 'Download ADI' && !byId('log-all').checked",
                               f"{name}: all unticked")
                    await run("byId('logged').rows[0].cells[2].click()")
                    r = await call("Page.captureScreenshot")
                    (ROOT / f"logs/logbook-{name}.png").write_bytes(base64.b64decode(r["data"]))
                    LOG.write_bytes(original)
                    await wait(f"{count} === '{total}'", f"{name}: back as the file is")
                print("PASSED")
    finally:
        LOG.write_bytes(original)
        browser.terminate()
        await browser.wait()


asyncio.run(main())
