"""The two decode lists as a page would hold them, for the end to end tests."""
import re

# time, report, DT, audio frequency, mode mark, message (then perhaps the country)
DECODE = re.compile(r"^\d{4,6}\s+-?\d+\s+-?\d+\.\d\s+(\d+)\s+\S\s+(.+?)(?:\s{2,}.*)?$")


class Lists:
    def __init__(self):
        self.band, self.rx = [], []
        self.new = []        # (list name, text) of lines since the last clear()
        self.decodes = []    # {"list", "text", "df", "message"} of the new decoded lines

    def feed(self, event):
        """Take a snapshot or a "lines" event."""
        if event["event"] == "snapshot":
            for name, held in event.get("lists", {}).items():
                getattr(self, name)[:] = [d["t"] for d in held["lines"]]
            changes = event.get("changes", [])
        elif event["event"] == "lines":
            changes = [event["data"]]
        else:
            return
        for c in changes:
            lines = [d["t"] for d in c["lines"]]
            getattr(self, c["list"])[c["at"]:c["at"] + c["remove"]] = lines
            self.new += [(c["list"], text) for text in lines]
            for text in lines:
                if found := DECODE.match(text):
                    self.decodes.append({"list": c["list"], "text": text, "df": int(found[1]),
                                         "message": found[2].strip()})

    def double_click(self, decode):
        """The command that double clicks the line of a decode."""
        held = getattr(self, decode["list"])
        index = max(i for i, text in enumerate(held) if text == decode["text"])
        return {"cmd": "line", "list": decode["list"], "index": index, "text": decode["text"]}
