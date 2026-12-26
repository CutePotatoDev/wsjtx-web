"""Turn a browser request into a WSJT-X datagram, after checking its values."""
import json
import re

import protocol

BAND_BUTTON = re.compile(r"pb[0-9]{1,3}G?")
LISTS = ("band", "rx")     # Band Activity and Rx Frequency
COLOUR = re.compile(r"#[0-9a-f]{6}")
SETTING = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")
FILTER = re.compile(r"action(Hide|Ignore|Highlight)[A-Za-z0-9_]{1,40}")
FILE_ACTIONS = tuple("action" + name for name in (
    "Open", "Open_next_in_directory", "Decode_remaining_files_in_directory",
    "Delete_all_wav_files_in_SaveDir", "Erase_ALL_TXT", "Erase_wsjtx_log_adi", "Erase_Tx_Log",
    "Erase_Ignore_List", "Erase_WSPR_hashtable", "Erase_list_of_Q65_callers"))
CONFIG_ACTIONS = ("switch", "clone", "rename", "delete")
ACTIONS = ("logQSOButton", "stopButton", "monitorButton", "DecodeButton",
           "readFreq",                              # the radio status lamp
           "ft8Button", "ft4Button", "msk144Button", "q65Button", "jt65Button",
           *(f"txb{n}" for n in range(1, 7)),       # Tx 1-6 "Now"
           *(f"txrb{n}" for n in range(1, 7)))      # and "Next"
LOG_FIELDS = ("call", "grid", "sent", "rcvd", "name", "txPower", "comments")
CHECKS = ("cbCQonly", "cbBypass", "txFirstCheckBox", "cbHoldTxFreq", "cbAutoSeq",
          "cbShMsgs", "cbSWL", "cbFast9", "cbTx6", "cbCQTx",     # some modes only
          "autoButton", "tuneButton",   # Enable Tx and Tune: on or off
          # band hopping, message tab 3
          "pbBandHopping", "cb160m", "cb80m", "cb60m", "cb40m", "cb30m", "cb20m", "cb17m",
          "cb15m", "cb12m", "cb10m", "cb6m", "cb4m", "cb2m", "cb70cm", "cb2mMSK",
          *(f"cb{band}mFT4" for band in (80, 40, 30, 20, 17, 15, 12, 10)),
          *(f"cbQRG{n}" for n in range(1, 9)))
FIELDS = tuple(f"tx{n}" for n in range(1, 7))                       # Tx messages
DOUBLE_CLICKS = ("txb1", "txb4", "txb5", "txrb1", "txrb4", "txrb5")
NUMBERS = tuple(f"sbQRG{n}" for n in range(1, 9))                   # hopping, kHz
SPINS = ("sbTR", "sbSubmode", "sbFtol", "sbMaxDrift", "sbCQTxFreq")   # mode settings
GRAPH = ("start", "nAvg", "binsPerPixel", "split", "timestamp", "palette", "flatten",
         "refSpec", "spectrum", "bars", "freq", "waterfallGain", "waterfallZero",
         "spectrumGain", "spectrumZero", "specPercent", "smooth",
         "rxFreq", "txFreq")
CALL = re.compile(r"[A-Z0-9/]{3,13}")
GRID = re.compile(r"[A-R]{2}[0-9]{2}([A-X]{2})?")
TEXT = re.compile(r"[A-Z0-9 +\-./?]{1,37}")


class Refused(ValueError):
    pass


def _text(request, key, pattern, required=False):
    value = request.get(key, "")
    if not isinstance(value, str):
        raise Refused(f"bad {key}")
    value = value.strip()
    value = value[:4].upper() + value[4:].lower() if key == "dx_grid" else value.upper()
    if not value and not required:
        return ""
    if not pattern.fullmatch(value.upper()):
        raise Refused(f"not a valid {key.replace('_', ' ')}")
    return value


def build(request, client_id):
    """Return the datagram for a request like {"cmd": "halt"}."""
    command = request.get("cmd")
    if command == "halt":
        return protocol.halt_tx(client_id)
    if command == "erase":
        return protocol.clear(client_id)
    if command == "free_text":
        return protocol.free_text(client_id, _text(request, "text", TEXT, True))
    if command == "dx":
        call = _text(request, "dx_call", CALL, True)
        grid = _text(request, "dx_grid", GRID)
        return protocol.configure(client_id, dx_call=call, dx_grid=grid, generate=True)
    if command == "rx_df":
        value = request.get("rx_df")
        if type(value) is not int or not 100 <= value <= 5000:
            raise Refused("Rx frequency out of range")
        return protocol.configure(client_id, rx_df=value)
    if command == "button":
        if request.get("id") not in ACTIONS:
            raise Refused("unknown button")
        return protocol.press(client_id, request["id"])
    if command == "line":
        name, index, text = request.get("list"), request.get("index"), request.get("text")
        keys = {key: request.get(key, False) for key in ("ctrl", "shift", "alt")}
        if name not in LISTS or type(index) is not int or not 0 <= index < 100000:
            raise Refused("bad line")
        if (not isinstance(text, str) or not 0 < len(text) <= 300
                or any(type(v) is not bool for v in keys.values())):
            raise Refused("bad line")
        return protocol.line_click(client_id, json.dumps(
            {"list": LISTS.index(name), "index": index, "text": text, **keys}))
    if command == "settings":
        verb = request.get("verb")
        if verb in ("open", "rig", "ok", "cancel"):
            wanted = {}
        elif verb in ("tab", "answer"):
            index = request.get("index")
            if type(index) is not int or not 0 <= index < 50:
                raise Refused("bad index")
            wanted = {"index": index}
        elif verb == "press":
            name = request.get("name")
            if not isinstance(name, str) or not SETTING.fullmatch(name):
                raise Refused("bad setting name")
            wanted = {"name": name}
        elif verb == "highlight":
            row, item, action = request.get("row"), request.get("item"), request.get("action")
            value = request.get("value", "")
            if (type(row) is not int or not 0 <= row < 100 or not isinstance(item, str)
                    or not 0 < len(item) <= 120):
                raise Refused("bad highlight")
            if action == "check":
                good = type(value) is bool
            elif action in ("fg", "bg"):
                good = isinstance(value, str) and (value == "" or bool(COLOUR.fullmatch(value)))
            else:
                good = action in ("up", "down", "default") and value == ""
            if not good:
                raise Refused("bad highlight")
            wanted = {"row": row, "item": item, "action": action, "value": value}
        elif verb == "set":
            name, value = request.get("name"), request.get("value")
            if not isinstance(name, str) or not SETTING.fullmatch(name):
                raise Refused("bad setting name")
            if not (type(value) is bool or (type(value) in (int, float) and abs(value) < 1e12)
                    or (isinstance(value, str) and len(value) <= 300 and value.isprintable())):
                raise Refused("bad setting value")
            wanted = {"name": name, "value": value}
        else:
            raise Refused("unsupported settings request")
        return protocol.settings(client_id, json.dumps({"verb": verb, **wanted}))
    if command == "file":
        action, recording = request.get("action"), request.get("recording", "")
        if action not in FILE_ACTIONS:
            raise Refused("unsupported File menu entry")
        if action == "actionOpen":
            if (not isinstance(recording, str) or not recording.endswith(".wav")
                    or len(recording) > 200 or not recording.isprintable()
                    or recording.startswith("/") or ".." in recording.split("/")):
                raise Refused("bad recording name")
        elif recording != "":
            raise Refused("unexpected recording")
        return protocol.file_menu(client_id, action, recording)
    if command == "write":
        name, text = request.get("id"), request.get("text")
        if (name not in FIELDS or not isinstance(text, str) or len(text) > 80
                or not text.isprintable()):
            raise Refused("bad message")
        return protocol.write_message(client_id, name, text.upper())
    if command == "double":
        if request.get("id") not in DOUBLE_CLICKS:
            raise Refused("unknown button")
        return protocol.double_click(client_id, request["id"])
    if command == "number":
        name, value = request.get("id"), request.get("value")
        top = {"outAttenuation": 450, **dict.fromkeys(NUMBERS, 99999999)}   # slider, kHz
        if name not in top or type(value) is not int or not 0 <= value <= top[name]:
            raise Refused("bad number")
        return protocol.number_set(client_id, name, value)
    if command == "step":
        name, steps = request.get("id"), request.get("steps")
        if name not in SPINS or type(steps) is not int or steps not in (-1, 1):
            raise Refused("bad mode setting")
        return protocol.step(client_id, name, steps)
    if command == "filter":
        name, value = request.get("id"), request.get("value")
        if not isinstance(name, str) or not FILTER.fullmatch(name) or type(value) is not bool:
            raise Refused("bad filter")
        return protocol.filter_set(client_id, name, value)   # WSJT-X knows its menu
    if command == "config":
        name, action = request.get("name"), request.get("action")
        new_name = request.get("new_name", "")
        if action not in CONFIG_ACTIONS:
            raise Refused("unsupported configuration action")
        if not isinstance(name, str) or not 0 < len(name) <= 100 or not name.isprintable():
            raise Refused("bad configuration name")
        if action == "rename":
            if (not isinstance(new_name, str) or not new_name.strip() or len(new_name) > 60
                    or not new_name.isprintable() or set(new_name) & set("/\\&")):
                raise Refused("bad new name")
        elif new_name != "":
            raise Refused("unexpected new name")
        return protocol.config(client_id, name, action, new_name.strip())
    if command == "cq_row":
        row = request.get("row")
        if type(row) is not int or not 0 <= row < 20:
            raise Refused("bad list entry")
        return protocol.cq_row(client_id, row)
    if command == "log":
        accept, fields = request.get("accept"), request.get("fields", {})
        if type(accept) is not bool or not isinstance(fields, dict):
            raise Refused("bad log answer")
        for key, value in fields.items():
            if (key not in LOG_FIELDS or not isinstance(value, str) or len(value) > 100
                    or not value.isprintable()):
                raise Refused("bad log field")
        if accept and "call" in fields and not CALL.fullmatch(fields["call"].strip().upper()):
            raise Refused("not a valid call")
        return protocol.log_answer(client_id, accept, json.dumps(fields))
    if command == "check":
        name, value = request.get("id"), request.get("value")
        if name not in CHECKS or type(value) is not bool:
            raise Refused("bad checkbox")
        return protocol.check_set(client_id, name, value)
    if command == "band_button":
        name = request.get("id")
        if not isinstance(name, str) or not BAND_BUTTON.fullmatch(name):
            raise Refused("unknown band button")
        return protocol.press(client_id, name)
    if command == "band_row":
        row = request.get("row")
        if type(row) is not int or not 0 <= row < 1000:
            raise Refused("unknown band list entry")
        return protocol.band_row(client_id, row)
    if command == "graph":
        name, value = request.get("name"), request.get("value")
        if name not in GRAPH or type(value) is not int or not -10000 <= value <= 10000:
            raise Refused("bad waterfall setting")
        if name == "spectrum" and value > 3:
            raise Refused("that spectrum mode cannot be shown here")
        return protocol.graph_set(client_id, name, value)  # WSJT-X checks the range
    raise Refused("unknown command")
