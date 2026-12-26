"""How soon a page is live again after a phone is unlocked.

A proxy plays the network: silent while the phone is locked and for a while
after (Wi-Fi waking up), then working. Silent means connections hang. Measures
from the moment the network works again. Needs a running server and chromium.
"""
import asyncio
import time

import aiohttp

import tmpdir
import waits

PROXY, DEBUG = 8075, "http://127.0.0.1:9341/json/list"


class Proxy:
    def __init__(self):
        self.up, self.generation = True, 0

    def cut(self):
        self.up, self.generation = False, self.generation + 1

    async def serve(self, reader, writer):
        born = self.generation
        if not self.up:                       # accept, then say nothing for ever
            while await reader.read(65536):
                pass
            writer.close()
            return
        up_reader, up_writer = await asyncio.open_connection("127.0.0.1", 8073)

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
        "chromium", "--headless=new", "--remote-debugging-port=9341", "--disable-gpu",
        f"--user-data-dir={tmpdir.profile()}", "about:blank",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            targets = []
            for _ in range(60):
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
                        m = await ws.receive_json(timeout=60)
                        if m.get("id") == number:
                            return m.get("result", m.get("error"))

                async def run(expression):
                    r = await call("Runtime.evaluate", returnByValue=True, expression=expression)
                    return r["result"].get("value")

                async def visibility(state):
                    await run("Object.defineProperty(document, 'visibilityState', "
                              f"{{configurable: true, get: () => '{state}'}});"
                              "document.dispatchEvent(new Event('visibilitychange'))")

                await waits.load(call, f"http://127.0.0.1:{PROXY}/")
                results = []
                # (locked for, network still asleep after unlocking)
                for locked, waking in ((14, 0), (14, 5), (35, 9), (8, 3)):
                    await visibility("hidden")
                    proxy.cut()
                    await asyncio.sleep(locked)
                    await visibility("visible")
                    await asyncio.sleep(waking)
                    proxy.up = True
                    back = time.time()
                    while await run("document.getElementById('link').className") != "good":
                        assert time.time() - back < 60, "never reconnected"
                        await asyncio.sleep(0.2)
                    # "online" may be stale: wait for a new message as well
                    last = await run("seen.seq")
                    while await run("seen.seq") == last and time.time() - back < 60:
                        if await run("document.getElementById('link').className") == "good":
                            if await run("seen.seq") != last:
                                break
                        await asyncio.sleep(0.2)
                    took = time.time() - back
                    results.append(took)
                    print(f"locked {locked:2} s, network back {waking} s after unlock: "
                          f"live again {took:4.1f} s after the network", flush=True)
                    await asyncio.sleep(1.5)
                print("worst:", round(max(results), 1), "s")
    finally:
        browser.terminate()
        await browser.wait()
        server.close()


asyncio.run(main())
