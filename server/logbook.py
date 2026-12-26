"""The QSOs in the WSJT-X log file (wsjtx_log.adi), read whenever it changes.

Only reading: WSJT-X alone writes the file.
"""
import hashlib
import re
from pathlib import Path

PATH = Path.home() / ".local/share/WSJT-X/wsjtx_log.adi"
SHOWN = 5000           # the newest QSOs sent to a page
TAG = re.compile(rb"<([A-Za-z0-9_]+)(?::(\d+)(?::[A-Za-z])?)?>")


def records(data):
    """The records of an ADIF file, each as ({field: text}, its bytes in the file).

    A part-written last one is left out.
    """
    # a header, if there is one, ends with <eoh>
    end = re.search(rb"<eoh>", data, re.IGNORECASE)
    position, fields, start = end.end() if end else 0, {}, None
    while tag := TAG.search(data, position):
        name, position = tag.group(1).decode().lower(), tag.end()
        if start is None:
            start = tag.start()
        if name == "eor":
            yield fields, data[start:position]
            fields, start = {}, None
        elif tag.group(2) is not None:
            length = int(tag.group(2))
            fields[name] = data[position:position + length].decode("utf-8", "replace").strip()
            position += length


def ident(raw):
    """A name for a record that stays the same when others are added or removed."""
    return hashlib.sha1(raw).hexdigest()[:16]


def export(data, wanted):
    """An ADIF file with the file's header and the wanted records, unchanged; None if none."""
    chosen = [raw for _, raw in records(data) if ident(raw) in wanted]
    if not chosen:
        return None
    header = re.search(rb".*?<eoh>", data, re.IGNORECASE | re.DOTALL)
    return b"\n".join(([header.group()] if header else []) + chosen) + b"\n"


def row(q):
    """[time off, call, grid, band, mode, sent, received], as the page shows it."""
    date = q.get("qso_date_off") or q.get("qso_date", "")
    time = q.get("time_off") or q.get("time_on", "")
    when = ""
    if len(date) == 8 and len(time) >= 4:
        when = f"{date[:4]}-{date[4:6]}-{date[6:]} {time[:2]}:{time[2:4]}"
    return [when, q.get("call", ""), q.get("gridsquare", ""), q.get("band", ""),
            q.get("submode") or q.get("mode", ""), q.get("rst_sent", ""), q.get("rst_rcvd", "")]


class Logbook:
    def __init__(self, path=PATH):
        self.path = Path(path)
        self.version = None          # changes with the file
        self.total = 0
        self.rows = []               # oldest first, as in the file

    def refresh(self):
        """Read the file if it changed; true if there is something new to show."""
        try:
            info = self.path.stat()
            version = f"{info.st_mtime_ns}-{info.st_size}"
            if version == self.version:
                return False
            data = self.path.read_bytes()
        except FileNotFoundError:    # nothing logged yet, or erased
            version, data = "none", b""
            if version == self.version:
                return False
        except OSError:
            return False             # try again later
        rows = [row(q) + [ident(raw)] for q, raw in records(data)]
        self.total, self.rows, self.version = len(rows), rows[-SHOWN:], version
        return True

    def data(self):
        return {"version": self.version, "total": self.total, "qsos": self.rows}
