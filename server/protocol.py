"""WSJT-X UDP message encoding and decoding (see Network/NetworkMessage.hpp).

Only translation lives here. Fields added by newer WSJT-X versions at the end of
a message are ignored, and unknown message types are reported but not parsed.
"""
import base64
import struct

MAGIC = 0xADBCCBDA
SCHEMA = 2

TYPE_NAMES = (
    "Heartbeat", "Status", "Decode", "Clear", "Reply", "QSOLogged", "Close",
    "Replay", "HaltTx", "FreeText", "WSPRDecode", "Location", "LoggedADIF",
    "HighlightCallsign", "SwitchConfiguration", "Configure", "AnnotationInfo",
)

NOT_APPLICABLE = 0xFFFFFFFF

# Our patch to WSJT-X adds one message type; see Network/NetworkMessage.hpp.
EXTENSION = 128
EXTENSION_VERSION = 1
WATERFALL_REQUEST, WATERFALL_ROW, GRAPH_SET, GRAPH_STATE = 1, 2, 3, 4
PRESS, MAIN_STATE, BAND_ROW, CHECK_SET = 5, 6, 7, 8
LEVEL = 10
LOG_ANSWER = 11
CQ_ROW = 12
CONFIG = 13
FILE_MENU = 14
SETTINGS = 15
LINES, LINES_AGAIN, LINE_CLICK = 16, 17, 18
FILTER = 19
STEP = 20
PROGRESS = 21
WRITE, DOUBLE_CLICK, NUMBER = 22, 23, 24


class ProtocolError(ValueError):
    pass


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def remaining(self):
        return len(self.data) - self.pos

    def _unpack(self, fmt):
        size = struct.calcsize(fmt)
        if self.remaining() < size:
            raise ProtocolError("message too short")
        value = struct.unpack_from(fmt, self.data, self.pos)[0]
        self.pos += size
        return value

    def u8(self):
        return self._unpack(">B")

    def boolean(self):
        return self._unpack(">?")

    def u32(self):
        return self._unpack(">I")

    def i32(self):
        return self._unpack(">i")

    def u64(self):
        return self._unpack(">Q")

    def i64(self):
        return self._unpack(">q")

    def double(self):
        return self._unpack(">d")

    def raw(self):
        length = self.u32()
        if length == 0xFFFFFFFF:  # null array or string
            return b""
        if self.remaining() < length:
            raise ProtocolError("string exceeds message")
        value = self.data[self.pos:self.pos + length]
        self.pos += length
        return value

    def text(self):
        return self.raw().decode("utf-8", "replace")

    def base64(self):
        return base64.b64encode(self.raw()).decode("ascii")

    def datetime(self):
        """QDateTime as an ISO-like string."""
        julian_day, ms, spec = self.i64(), self.u32(), self.u8()
        offset = self.i32() if spec == 2 else 0
        if spec == 3:
            raise ProtocolError("time zone QDateTime not supported")
        # Julian day number to Gregorian date
        a = julian_day + 32044
        b = (4 * a + 3) // 146097
        c = a - 146097 * b // 4
        d = (4 * c + 3) // 1461
        e = c - 1461 * d // 4
        m = (5 * e + 2) // 153
        day = e - (153 * m + 2) // 5 + 1
        month = m + 3 - 12 * (m // 10)
        year = 100 * b + d - 4800 + m // 10
        suffix = "Z" if spec == 1 else (f"{offset:+d}s" if spec == 2 else "")
        return f"{year:04}-{month:02}-{day:02}T{clock(ms)}{suffix}"


def clock(ms):
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}"


# Field order for each message sent by WSJT-X: (name, Reader method)
FIELDS = {
    "Heartbeat": (("max_schema", "u32"), ("version", "text"), ("revision", "text")),
    "Status": (
        ("dial_frequency", "u64"), ("mode", "text"), ("dx_call", "text"),
        ("report", "text"), ("tx_mode", "text"), ("tx_enabled", "boolean"),
        ("transmitting", "boolean"), ("decoding", "boolean"), ("rx_df", "u32"),
        ("tx_df", "u32"), ("de_call", "text"), ("de_grid", "text"),
        ("dx_grid", "text"), ("tx_watchdog", "boolean"), ("sub_mode", "text"),
        ("fast_mode", "boolean"), ("special_op_mode", "u8"),
        ("frequency_tolerance", "u32"), ("tr_period", "u32"),
        ("configuration", "text"), ("tx_message", "text"),
    ),
    "Decode": (
        ("new", "boolean"), ("time_ms", "u32"), ("snr", "i32"), ("dt", "double"),
        ("df", "u32"), ("mode", "text"), ("message", "text"),
        ("low_confidence", "boolean"), ("off_air", "boolean"),
    ),
    "Clear": (),
    "QSOLogged": (
        ("time_off", "datetime"), ("dx_call", "text"), ("dx_grid", "text"),
        ("tx_frequency", "u64"), ("mode", "text"), ("report_sent", "text"),
        ("report_received", "text"), ("tx_power", "text"), ("comments", "text"),
        ("name", "text"), ("time_on", "datetime"),
    ),
    "Close": (),
    "WSPRDecode": (
        ("new", "boolean"), ("time_ms", "u32"), ("snr", "i32"), ("dt", "double"),
        ("frequency", "u64"), ("drift", "i32"), ("callsign", "text"),
        ("grid", "text"), ("power", "i32"), ("off_air", "boolean"),
    ),
    "LoggedADIF": (("adif", "text"),),
    "GraphState": (("controls", "text"),),
    "MainState": (("state", "text"),),
    "Level": (("bar", "u8"), ("peak", "u8"), ("reading", "u8"), ("rgb", "u32")),
    "Lines": (("change", "text"),),
    "Progress": (("value", "i32"), ("maximum", "i32"), ("text", "text"), ("rgb", "u32")),
    "Waterfall": (("start", "double"), ("step", "double"), ("rgb", "base64"),
                  ("spectrum", "base64"), ("label", "text")),
}


def parse(datagram):
    """Return {"type", "type_id", "id", "schema", "fields"} for one datagram.

    "fields" is None for message types we do not parse.
    """
    r = Reader(datagram)
    if r.u32() != MAGIC:
        raise ProtocolError("bad magic number")
    schema, type_id, client_id = r.u32(), r.u32(), r.text()
    name = TYPE_NAMES[type_id] if type_id < len(TYPE_NAMES) else f"Unknown({type_id})"
    fields = None
    if type_id == EXTENSION:
        name = "Extension"
        if r.remaining() >= 2 and r.u8() == EXTENSION_VERSION:
            name = {WATERFALL_ROW: "Waterfall", GRAPH_STATE: "GraphState",
                    MAIN_STATE: "MainState", LINES: "Lines",
                    LEVEL: "Level", PROGRESS: "Progress"}.get(r.u8(), name)
    if name in FIELDS:
        fields = {key: getattr(r, kind)() for key, kind in FIELDS[name]}
        if "time_ms" in fields:
            fields["time"] = clock(fields["time_ms"])
    return {"type": name, "type_id": type_id, "id": client_id, "schema": schema,
            "fields": fields}


def _text(value):
    raw = value.encode("utf-8")
    return struct.pack(">I", len(raw)) + raw


def _command(name, client_id, body=b""):
    return (struct.pack(">III", MAGIC, SCHEMA, TYPE_NAMES.index(name))
            + _text(client_id) + body)


def replay(client_id):
    """Ask for a Status; WSJT-X sends its current decodes before it."""
    return _command("Replay", client_id)


def halt_tx(client_id):
    """Stop transmitting now."""
    return _command("HaltTx", client_id, struct.pack(">?", False))   # not just Auto Tx


def free_text(client_id, text):
    """Set the free text message and select it for sending."""
    return _command("FreeText", client_id, _text(text) + struct.pack(">?", True))


def clear(client_id):
    """Erase Band Activity and Rx Frequency."""
    return _command("Clear", client_id, struct.pack(">B", 2))


def configure(client_id, rx_df=None, dx_call="", dx_grid="", generate=False):
    """Empty strings and None mean "leave unchanged"."""
    unchanged = NOT_APPLICABLE
    body = (_text("") + struct.pack(">I", unchanged) + _text("")     # mode, tolerance, submode
            + struct.pack(">?II", False, unchanged, unchanged if rx_df is None else rx_df)
            + _text(dx_call) + _text(dx_grid) + struct.pack(">?", generate))
    return _command("Configure", client_id, body)


def waterfall_request(client_id, seconds):
    """Ask the patched WSJT-X to send waterfall rows for this long."""
    return (struct.pack(">III", MAGIC, SCHEMA, EXTENSION) + _text(client_id)
            + struct.pack(">BBI", EXTENSION_VERSION, WATERFALL_REQUEST, seconds))


def graph_set(client_id, name, value):
    """Change one of the settings below the waterfall (patched WSJT-X)."""
    return (struct.pack(">III", MAGIC, SCHEMA, EXTENSION) + _text(client_id)
            + struct.pack(">BB", EXTENSION_VERSION, GRAPH_SET) + _text(name)
            + struct.pack(">i", value))


def close(client_id):
    """Ask WSJT-X to exit normally, which saves its settings."""
    return _command("Close", client_id)


def _extension(client_id, subtype, body):
    return (struct.pack(">III", MAGIC, SCHEMA, EXTENSION) + _text(client_id)
            + struct.pack(">BB", EXTENSION_VERSION, subtype) + body)


def press(client_id, button):
    """Press a WSJT-X band button by its name (patched WSJT-X)."""
    return _extension(client_id, PRESS, _text(button))


def band_row(client_id, row):
    """Choose an entry of the WSJT-X band list (patched WSJT-X)."""
    return _extension(client_id, BAND_ROW, struct.pack(">i", row))


def check_set(client_id, checkbox, checked):
    """Tick or clear a WSJT-X checkbox by its name (patched WSJT-X)."""
    return _extension(client_id, CHECK_SET, _text(checkbox) + struct.pack(">?", checked))


def log_answer(client_id, accept, fields_json):
    """Answer the open Log QSO dialog: OK with edited fields, or Cancel."""
    return _extension(client_id, LOG_ANSWER, struct.pack(">?", accept) + _text(fields_json))


def cq_row(client_id, row):
    """Choose an entry of the WSJT-X "CQ:" list (patched WSJT-X)."""
    return _extension(client_id, CQ_ROW, struct.pack(">i", row))


def config(client_id, name, action, new_name=""):
    """Use the WSJT-X Configurations menu (patched WSJT-X)."""
    return _extension(client_id, CONFIG, _text(name) + _text(action) + _text(new_name))


def file_menu(client_id, action, recording=""):
    """Use the WSJT-X File menu (patched WSJT-X)."""
    return _extension(client_id, FILE_MENU, _text(action) + _text(recording))


def settings(client_id, request_json):
    """Use the WSJT-X Settings window (patched WSJT-X)."""
    return _extension(client_id, SETTINGS, _text(request_json))


def lines_again(client_id):
    """Ask for both decode lists from the start (patched WSJT-X)."""
    return _extension(client_id, LINES_AGAIN, b"")


def line_click(client_id, request_json):
    """Double click a line of a decode list (patched WSJT-X)."""
    return _extension(client_id, LINE_CLICK, _text(request_json))


def filter_set(client_id, action, checked):
    """Tick or clear a WSJT-X Filters menu entry (patched WSJT-X)."""
    return _extension(client_id, FILTER, _text(action) + struct.pack(">?", checked))


def step(client_id, control, steps):
    """Step a WSJT-X mode setting like its arrows (patched WSJT-X)."""
    return _extension(client_id, STEP, _text(control) + struct.pack(">i", steps))


def write_message(client_id, field, text):
    """Write a WSJT-X Tx message field (patched WSJT-X)."""
    return _extension(client_id, WRITE, _text(field) + _text(text))


def double_click(client_id, button):
    """Double click a Tx button or "Next" mark (patched WSJT-X)."""
    return _extension(client_id, DOUBLE_CLICK, _text(button))


def number_set(client_id, control, value):
    """Set a band hopping frequency (patched WSJT-X)."""
    return _extension(client_id, NUMBER, _text(control) + struct.pack(">i", value))
