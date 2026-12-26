#!/usr/bin/env python3
"""Web relay between WSJT-X (UDP) and browsers (HTTP + WebSocket).

No radio logic: it translates messages and keeps the history, so a page that was
away (locked phone, bad network) catches up on what it missed. Every open page can
control. A page going away changes nothing in WSJT-X: a QSO carries on, limited by
WSJT-X's own Tx watchdog. There is no password, so run it on a trusted home
network only.
"""
import argparse
import asyncio
import base64
import collections
import json
import os
import secrets
import time
import weakref
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

import commands
import logbook
import protocol

WEB = Path(__file__).resolve().parent.parent / "web"
OFFLINE_AFTER = 35  # seconds; WSJT-X sends a heartbeat every 15 s
WATERFALL_LEASE = 10   # seconds WSJT-X keeps sending after a request
WATERFALL_RENEW = 4
RAW_LIMIT = 512        # bytes of a datagram shown on the debug page
CHANGES = 2000         # list changes kept for a returning page,
CHANGED_LINES = 6000   # and the lines in them; older: it gets the whole lists
ROWS = 210             # waterfall rows kept: the tallest the display can be
PING = 5               # seconds; pages reconnect if they hear nothing for longer


class Palette(dict):
    """Colour -> index, numbered as the colours appear; at most 256."""

    def __missing__(self, colour):
        if len(self) >= 256:
            raise OverflowError
        self[colour] = number = len(self)
        return number


def pack_rows(rows):
    """Waterfall history with one byte per pixel instead of three.

    Only the encoding changes. Returns (rows, palette as base64). A row whose
    colours no longer fit the palette is sent as it was.
    """
    palette = Palette()
    packed = []
    for row in reversed(rows):                # newest first: they matter most
        rgb = iter(base64.b64decode(row["rgb"]))
        known = len(palette)
        try:
            index = bytes(map(palette.__getitem__, zip(rgb, rgb, rgb)))
        except OverflowError:
            while len(palette) > known:
                palette.popitem()
            packed.append(row)
            continue
        small = {key: value for key, value in row.items() if key != "rgb"}
        small["idx"] = base64.b64encode(index).decode("ascii")
        packed.append(small)
    colours = bytes(part for colour in palette for part in colour)
    return packed[::-1], base64.b64encode(colours).decode("ascii")


class Relay(asyncio.DatagramProtocol):
    def __init__(self, log_file=logbook.PATH):
        self.transport = None
        self.address = None          # where WSJT-X sends from
        self.client_id = None
        self.last_seen = 0.0
        self.online = False
        self.heartbeat = None
        self.status = None
        # Band Activity and Rx Frequency, copies of the WSJT-X windows.
        self.lists = {name: {"lines": [], "top": False, "at": None} for name in commands.LISTS}
        self.changes = collections.deque()
        self.changed_lines = 0
        self.floor = 0               # a page that saw less than this gets whole lists
        self.asked_again = 0.0
        self.logbook = logbook.Logbook(log_file)
        self.graph = None            # settings below the waterfall, as WSJT-X reports them
        self.main = None             # band buttons, list and checkboxes, from WSJT-X
        self.level = None            # the receive level meter
        self.progress = None         # the period progress bar
        self.rows = collections.deque(maxlen=ROWS)   # recent waterfall rows
        # Changes and rows are numbered so a returning page asks for newer ones only.
        self.epoch = secrets.token_hex(8)   # changes when this server restarts
        self.number = 0
        self.raw = collections.deque(maxlen=300)
        self.sequence = 0
        self.clients = {}            # outgoing queue -> channel ("main"/"debug")

    # ---- UDP side -----------------------------------------------------
    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        try:
            message = protocol.parse(data)
        except protocol.ProtocolError as error:
            self.record("rx", data, None, str(error))
            return
        if message["type"] not in ("Level", "Progress"):   # frequent: would crowd out the rest
            self.record("rx", data, message)
        kind, fields = message["type"], message["fields"]

        # A restarted WSJT-X has a new port. A silence alone keeps the history.
        restarted = message["id"] != self.client_id or address != self.address
        returned = restarted or not self.online
        self.address, self.client_id = address, message["id"]
        self.last_seen = time.monotonic()
        if kind == "Close":
            self.set_online(False)
            return
        if restarted:
            self.rows.clear()
            self.graph = self.main = self.level = self.progress = None
            for name, mirror in self.lists.items():
                mirror["at"] = None
                self.change(name, 0, len(mirror["lines"]), [])
        if returned:
            self.set_online(True)
            self.send(protocol.replay(self.client_id))   # for a Status
            self.request_waterfall()

        if kind == "Heartbeat":
            self.heartbeat = fields
            self.publish({"event": "heartbeat", "data": fields})
        elif kind == "Status":
            changes = ("mode", "sub_mode", "dial_frequency", "dx_call", "tx_enabled",
                       "rx_df", "tx_df", "decoding",
                       "transmitting")        # boxes and buttons change too
            if self.status and any(self.status[k] != fields[k] for k in changes):
                self.request_waterfall()   # bar widths and band buttons depend on these
                # WSJT-X renames the band a moment after the frequency changes.
                asyncio.get_running_loop().call_later(1.0, self.request_waterfall)
            self.status = fields
            self.publish({"event": "status", "data": fields})
        elif kind == "Lines":
            self.update_list(fields["change"])
        elif kind == "Waterfall":
            self.number += 1
            fields["seq"] = self.number
            self.rows.append(fields)
            self.publish({"event": "waterfall", "data": fields})
        elif kind == "GraphState":
            try:
                self.graph = json.loads(fields["controls"])
            except ValueError:
                return
            self.publish({"event": "graph", "data": self.graph})
        elif kind == "Progress":
            self.progress = fields
            self.publish({"event": "progress", "data": fields})
        elif kind == "Level":
            self.level = fields
            self.publish({"event": "level", "data": fields})
        elif kind == "MainState":
            try:
                self.main = json.loads(fields["state"])
            except ValueError:
                return
            self.publish({"event": "main", "data": self.main})

    def request_waterfall(self):
        """Also with no page open, so there is no gap later. Unpatched WSJT-X ignores it."""
        if self.online:
            self.send(protocol.waterfall_request(self.client_id, WATERFALL_LEASE))

    async def keep_waterfall(self):
        while True:
            await asyncio.sleep(WATERFALL_RENEW)
            self.request_waterfall()

    async def ping(self):
        while True:
            await asyncio.sleep(PING)
            for channel in ("main", "debug"):
                self.publish({"event": "ping"}, channel)

    def update_list(self, text):
        """One splice from WSJT-X; ask for everything again if one went missing."""
        try:
            m = json.loads(text)
            name = commands.LISTS[m["list"]]
            mirror = self.lists[name]
            at, remove, lines = m["at"], m["remove"], m["lines"]
            run = (m["epoch"], m["rev"])
            if m["reset"]:
                at, remove = 0, len(mirror["lines"])
            elif mirror["at"] != (run[0], run[1] - 1):
                raise LookupError
            if not (0 <= at <= len(mirror["lines"]) and 0 <= remove <= len(mirror["lines"]) - at
                    and isinstance(lines, list)):
                raise LookupError
        except (ValueError, KeyError, IndexError, TypeError, LookupError):
            mirror = None
        if mirror is None:
            if time.monotonic() - self.asked_again > 1:
                self.asked_again = time.monotonic()
                self.send(protocol.lines_again(self.client_id))
            return
        mirror["at"] = run
        self.change(name, at, remove, lines)

    def change(self, name, at, remove, lines):
        mirror = self.lists[name]
        if not remove and not lines:
            return
        # WSJT-X can put new periods at the top; a page then follows that end.
        before = len(mirror["lines"])
        if lines and not remove and before:
            if at == 0:
                mirror["top"] = True
            elif at == before:
                mirror["top"] = False
        mirror["lines"][at:at + remove] = lines
        self.number += 1
        change = {"seq": self.number, "list": name, "at": at, "remove": remove,
                  "lines": lines, "top": mirror["top"]}
        self.changes.append(change)
        self.changed_lines += len(lines)
        while self.changes and (len(self.changes) > CHANGES or self.changed_lines > CHANGED_LINES):
            old = self.changes.popleft()
            self.changed_lines -= len(old["lines"])
            self.floor = old["seq"]
        self.publish({"event": "lines", "data": change})

    def send(self, data):
        if self.transport and self.address:
            self.transport.sendto(data, self.address)
            self.record("tx", data, protocol.parse(data) if data else None)

    def record(self, direction, data, message, error=None):
        self.sequence += 1
        if message and direction == "tx":
            message["fields"] = None
        elif message and message["type"] == "Waterfall":
            fields = message["fields"]       # pixel data is too long to list
            message = {**message, "fields": {
                **fields, "rgb": f"{len(fields['rgb'])} characters",
                "spectrum": f"{len(fields['spectrum'])} characters"}}
        entry = {"seq": self.sequence, "time": time.time(), "direction": direction,
                 "length": len(data), "hex": data[:RAW_LIMIT].hex(), "message": message,
                 "error": error}
        self.raw.append(entry)
        self.publish({"event": "raw", "data": entry}, "debug")

    def set_online(self, online):
        if online != self.online:
            self.online = online
            self.publish({"event": "online", "data": online})

    # ---- browser side -------------------------------------------------
    def snapshot(self, channel, epoch="", since=0, log=""):
        """Everything a page needs; only newer lines and rows if it can resume."""
        if channel == "debug":
            return {"event": "snapshot", "raw": list(self.raw)}
        resume = epoch == self.epoch and self.floor <= since <= self.number
        since = since if resume else 0
        lines = ({"changes": [c for c in self.changes if c["seq"] > since]} if resume else
                 {"lists": {name: {"lines": mirror["lines"], "top": mirror["top"]}
                            for name, mirror in self.lists.items()}})
        rows, palette = pack_rows([r for r in self.rows if r["seq"] > since])
        book = {} if log == self.logbook.version else {"logbook": self.logbook.data()}
        return {"event": "snapshot", "resume": resume, "epoch": self.epoch,
                "seq": self.number, "online": self.online,
                "heartbeat": self.heartbeat, "status": self.status,
                **lines,
                "waterfall": rows, "palette": palette,
                **book, "graph": self.graph,
                "main": self.main, "level": self.level, "progress": self.progress}

    def publish(self, event, channel="main"):
        for queue, wanted in list(self.clients.items()):
            if wanted != channel:
                continue
            if queue.full():             # browser too slow: drop it, it reconnects
                self.drop(queue)
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
            else:
                queue.put_nowait(event)

    # ---- commands -----------------------------------------------------
    def tell(self, queue, event, data):
        if queue in self.clients and not queue.full():
            queue.put_nowait({"event": event, "data": data})

    def drop(self, queue):
        """Forget a browser. Nothing changes in WSJT-X."""
        self.clients.pop(queue, None)

    def request(self, queue, request):
        """Handle one command from a browser."""
        if not self.online:
            self.tell(queue, "notice", "WSJT-X is offline.")
            return
        try:
            self.send(commands.build(request, self.client_id))
            if request.get("cmd") == "rx_df":
                # WSJT-X sends no Status for this change, so ask for one.
                self.send(protocol.replay(self.client_id))
        except commands.Refused as error:
            self.tell(queue, "notice", str(error).capitalize() + ".")

    async def watch_log(self):
        """Pages show the WSJT-X log file: tell them when it changes."""
        while True:
            if await asyncio.to_thread(self.logbook.refresh):
                self.publish({"event": "logbook", "data": self.logbook.data()})
            await asyncio.sleep(1)

    async def watch(self):
        while True:
            await asyncio.sleep(5)
            if self.online and time.monotonic() - self.last_seen > OFFLINE_AFTER:
                self.set_online(False)


async def websocket(request):
    # Refuse pages from other sites that try to connect through a LAN browser.
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc != request.host:
        raise web.HTTPForbidden(text="cross-origin WebSocket refused")
    channel = "debug" if request.query.get("channel") == "debug" else "main"
    relay = request.app["relay"]
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    sockets = request.app["sockets"]
    sockets.add(ws)
    queue = asyncio.Queue(maxsize=1000)
    try:
        since = int(request.query.get("since", 0))
    except ValueError:
        since = 0
    queue.put_nowait(relay.snapshot(channel, request.query.get("epoch", ""), since,
                                    request.query.get("log", "")))
    relay.clients[queue] = channel

    async def writer():
        while (event := await queue.get()) is not None:
            await ws.send_json(event)
        await ws.close()

    task = asyncio.create_task(writer())
    try:
        async for incoming in ws:
            if incoming.type == WSMsgType.ERROR:
                break
            if incoming.type != WSMsgType.TEXT or channel != "main":
                continue
            try:
                command = json.loads(incoming.data)
            except ValueError:
                continue
            if isinstance(command, dict) and queue in relay.clients:
                relay.request(queue, command)
    finally:
        relay.drop(queue)
        sockets.discard(ws)
        task.cancel()
    return ws


async def screenshot(request):
    """PNG of the whole virtual screen WSJT-X runs on."""
    async with request.app["screenshot_lock"]:
        process = await asyncio.create_subprocess_exec(
            "import", "-window", "root", "png:-",
            env={**os.environ, "DISPLAY": request.app["display"]},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            png, errors = await asyncio.wait_for(process.communicate(), 20)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise web.HTTPGatewayTimeout(text="screenshot timed out")
    if process.returncode != 0:
        raise web.HTTPServiceUnavailable(text=errors.decode(errors="replace"))
    return web.Response(body=png, content_type="image/png",
                        headers={"Cache-Control": "no-store"})


async def download_log(request):
    """The whole WSJT-X log file, as it is."""
    path = request.app["relay"].logbook.path
    if not path.is_file():
        raise web.HTTPNotFound(text="nothing is logged yet")
    return web.FileResponse(path, headers={
        "Content-Type": "application/octet-stream",
        "Content-Disposition": 'attachment; filename="wsjtx_log.adi"',
        "Cache-Control": "no-store"})


async def export_log(request):
    """The QSOs a page chose, as an ADIF file: {"ids": [...]}."""
    try:
        ids = (await request.json())["ids"]
        wanted = {i for i in ids if isinstance(i, str)}
    except (ValueError, KeyError, TypeError):
        raise web.HTTPBadRequest(text="expected a list of ids")
    try:
        data = await asyncio.to_thread(request.app["relay"].logbook.path.read_bytes)
    except FileNotFoundError:
        data = b""
    chosen = await asyncio.to_thread(logbook.export, data, wanted)
    if chosen is None:
        raise web.HTTPNotFound(text="those QSOs are no longer in the log")
    return web.Response(body=chosen, content_type="application/octet-stream", headers={
        "Content-Disposition": 'attachment; filename="wsjtx_log_selected.adi"',
        "Cache-Control": "no-store"})


def page(name):
    async def handler(_request):
        return web.FileResponse(WEB / name, headers={"Cache-Control": "no-cache"})
    return handler


@web.middleware
async def no_cache(request, handler):
    response = await handler(request)
    if request.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


async def background(app):
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: app["relay"], local_addr=("127.0.0.1", app["udp_port"]))
    tasks = [asyncio.create_task(app["relay"].watch()),
             asyncio.create_task(app["relay"].keep_waterfall()),
             asyncio.create_task(app["relay"].watch_log()),
             asyncio.create_task(app["relay"].ping())]
    yield
    for task in tasks:
        task.cancel()
    transport.close()


async def close_pages(app):
    """Let open pages go at once, so the server can restart quickly."""
    for ws in list(app["sockets"]):
        await ws.close(code=1001, message=b"server stopping")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8073)
    parser.add_argument("--udp-port", type=int, default=2237)
    parser.add_argument("--display", default=":99")
    parser.add_argument("--log-file", default=logbook.PATH, help="the WSJT-X wsjtx_log.adi")
    args = parser.parse_args()
    web.run_app(create_app(args.udp_port, args.display, args.log_file), host=args.host, port=args.port,
                shutdown_timeout=2)


def create_app(udp_port=2237, display=":99", log_file=logbook.PATH):
    app = web.Application(middlewares=[no_cache])
    app["relay"] = Relay(log_file)
    app["relay"].logbook.refresh()
    app["udp_port"] = udp_port
    app["display"] = display
    app["screenshot_lock"] = asyncio.Lock()
    app["sockets"] = weakref.WeakSet()
    app.on_shutdown.append(close_pages)
    app.cleanup_ctx.append(background)
    app.add_routes([
        web.get("/", page("index.html")),
        web.get("/debug", page("debug.html")),
        web.get("/debug/screenshot.png", screenshot),
        web.get("/ws", websocket),
        web.get("/log.adi", download_log),
        web.post("/log.adi", export_log),
        web.static("/static", WEB),
    ])
    return app


if __name__ == "__main__":
    main()
