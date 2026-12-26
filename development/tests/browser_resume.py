"""A real browser loses its network and comes back: nothing may be missing.

The page is loaded through a small proxy that then goes silent without closing
anything, like a phone that is locked or out of range. Needs start.sh and
decodes arriving (the virtual bands), and chromium.
"""
import asyncio
import time

import aiohttp

import tmpdir
import waits

PROXY = 8074
OUTAGE = 32   # s: longer than two 15 s periods, so lines are certainly missed


class Proxy:
    def __init__(self):
        self.up = True
        self.generation = 0
        self.connections = 0

    def cut(self):
        self.up = False
        self.generation += 1          # old connections stay silent for ever

    async def serve(self, reader, writer):
        if not self.up:
            writer.close()
            return
        born = self.generation
        up_reader, up_writer = await asyncio.open_connection("127.0.0.1", 8073)
        self.connections += 1

        async def copy(source, target):
            try:
                while data := await source.read(65536):
                    if born == self.generation:
                        target.write(data)
                        await target.drain()
            except OSError:
                pass
            target.close()

        await asyncio.gather(copy(reader, up_writer), copy(up_reader, writer))


async def main():
    proxy = Proxy()
    server = await asyncio.start_server(proxy.serve, "127.0.0.1", PROXY)
    browser = await asyncio.create_subprocess_exec(
        "chromium", "--headless=new", "--remote-debugging-port=9335", "--disable-gpu",
        f"--user-data-dir={tmpdir.profile()}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            targets = []
            for _ in range(60):
                try:
                    async with session.get("http://127.0.0.1:9335/json/list") as r:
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

                async def page(expression):
                    r = await call("Runtime.evaluate", returnByValue=True,
                                   expression=expression)
                    return r["result"].get("value")

                lines = ("[...document.getElementById('band').children]"
                         ".map(e => e.textContent)")
                state = "document.getElementById('link').textContent"
                await call("Runtime.enable")
                await waits.load(call, f"http://127.0.0.1:{PROXY}/")
                before = await page(lines)
                await page("window.sameDocument = true")
                print("before the outage:", len(before), "lines,", await page(state))
                proxy.cut()
                cut_at = time.monotonic()
                await waits.until(call, f"{state} === 'Server disconnected'", 25)
                print("during the outage:", await page(state))
                assert await page("document.getElementById('traffic').textContent") == ""
                assert await page(state) == "Server disconnected"
                await asyncio.sleep(max(0, OUTAGE - (time.monotonic() - cut_at)))
                kept_seq = await page("seen.seq")
                proxy.up = True
                await waits.until(call, f"document.getElementById('link').className === 'good' && seen.seq > {kept_seq}", 40)
                await asyncio.sleep(2.5)       # the first figures
                shown = await page("document.getElementById('traffic').textContent")
                assert shown.startswith("\u2193 ") and shown.endswith(" KB/s"), shown
                print("traffic:", shown)
                after = await page(lines)
                print("after:", len(after), "lines,", await page(state))
                async with session.ws_connect("http://127.0.0.1:8073/ws",
                                              max_msg_size=0) as direct:
                    snapshot = await direct.receive_json()
                after = await page(lines)
                expected = [d["t"] or "\u00a0" for d in snapshot["lists"]["band"]["lines"]]
                # The server's lines from the first one on screen, in order.
                missing = [i for i, (a, b) in enumerate(zip(after, expected[-len(after):])) if a != b]
                print("compared with the server:", len(after), "lines,", len(missing), "differ")
                assert await page("window.sameDocument === true"), "page was reloaded"
                # A full list (5000 lines) drops its oldest ones as new ones arrive.
                print("lines before", len(before), "after", len(after))
                # what was shown before is still there, followed by what was missed
                kept = max(i for i in range(len(after)) if after[i] == before[-1]) + 1
                assert after[:kept] == before[-kept:], "earlier lines changed"
                assert len(after) > kept and not missing, (kept, len(after), missing[:5])
                assert not errors, errors
                print("connections used:", proxy.connections, "\nPASSED")
    finally:
        browser.terminate()
        await browser.wait()
        server.close()


asyncio.run(main())
