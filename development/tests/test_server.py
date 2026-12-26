"""The real web application over HTTP, without WSJT-X."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import app  # noqa: E402

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402


class ServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_page_that_sent_a_command_closes_cleanly(self):
        application = app.create_app(udp_port=0)
        async with TestClient(TestServer(application)) as client:
            ws = await client.ws_connect("/ws")
            self.assertEqual((await ws.receive_json())["event"], "snapshot")
            with self.assertNoLogs("aiohttp.server", "ERROR"):
                await ws.send_json({"cmd": "erase"})
                self.assertEqual((await ws.receive_json())["event"], "notice")
                await ws.close()
                await asyncio.sleep(0.2)
            self.assertEqual(application["relay"].clients, {})

    async def test_log_file_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "own.adi"
            application = app.create_app(udp_port=0, log_file=path)
            async with TestClient(TestServer(application)) as client:
                self.assertEqual((await client.get("/log.adi")).status, 404)
                path.write_bytes(b"<call:5>N1SIM <eor>\n")
                answer = await client.get("/log.adi")
                self.assertEqual(await answer.read(), b"<call:5>N1SIM <eor>\n")
                self.assertEqual(answer.content_type, "application/octet-stream")
                self.assertIn('filename="wsjtx_log.adi"', answer.headers["Content-Disposition"])
                chosen = app.logbook.ident(b"<call:5>N1SIM <eor>")
                answer = await client.post("/log.adi", json={"ids": [chosen]})
                self.assertEqual(await answer.read(), b"<call:5>N1SIM <eor>\n")
                self.assertIn("wsjtx_log_selected.adi", answer.headers["Content-Disposition"])
                self.assertEqual((await client.post("/log.adi", json={"ids": []})).status, 404)
                self.assertEqual((await client.post("/log.adi", data=b"x")).status, 400)


if __name__ == "__main__":
    unittest.main()
