"""WSJT-X sends waterfall rows only while its configured server asks for them.

Needs start.sh. Stops the web server and takes its UDP
port for the test; run start.sh afterwards.
"""
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import protocol  # noqa: E402


def receive(sock, seconds):
    """Count waterfall rows; also return where WSJT-X sends from."""
    rows, address, end = 0, None, time.time() + seconds
    while time.time() < end:
        sock.settimeout(max(0.1, end - time.time()))
        try:
            data, address_now = sock.recvfrom(65535)
        except socket.timeout:
            break
        address = address_now
        rows += protocol.parse(data)["type"] == "Waterfall"
    return rows, address


subprocess.run(["pkill", "-f", "^python3 server/app.py"])
time.sleep(3)
server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server.bind(("127.0.0.1", 2237))
receive(server, 12)                                  # let the last request expire
rows, address = receive(server, 17)                  # a heartbeat comes every 15 s
print("no request:", rows, "rows")
assert rows == 0 and address
request = protocol.waterfall_request("WSJT-X", 6)
socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(request, ("127.0.0.1", address[1]))
rows, _ = receive(server, 6)
print("request from another port:", rows, "rows")
assert rows == 0
server.sendto(request, address)
rows, _ = receive(server, 5)
print("request from the server:", rows, "rows")
assert rows > 1
receive(server, 3)
rows, _ = receive(server, 5)
print("after it expired:", rows, "rows")
assert rows == 0
print("PASSED")
