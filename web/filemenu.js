"use strict";

// The File menu: WSJT-X's own entries; those the web may use are passed back.
const fileMenu = (() => {
  const opener = byId("file-menu");
  const list = byId("file-list");
  let state = null;
  let online = false;
  let transmitting = false;
  let expanded = false;     // the recordings under "Open"
  let shown = "";
  const menu = dropDown(opener, list, () => {
    shown = "";
    render();
  }, () => { expanded = false; });

  // What to ask before these; the rest run at once.
  const ASK = {
    actionDelete_all_wav_files_in_SaveDir: "Delete all recordings (*.wav and *.c2) in the save directory?",
    actionErase_ALL_TXT: "Erase the file ALL.TXT?",
    actionErase_wsjtx_log_adi: "Erase wsjtx_log.adi, your log of contacts? This cannot be undone.",
    actionErase_Tx_Log: "Erase the Tx log (wsjtx.log)? This cannot be undone.",
    actionErase_Ignore_List: "Erase the Ignore List?",
    actionErase_WSPR_hashtable: "Erase the WSPR hashtable?",
    actionErase_list_of_Q65_callers: "Erase the list of Q65 callers?",
  };

  function choose(action, extra = {}) {
    if (action === "actionSettings") send("settings", { verb: "open" });
    else send("file", { action, ...extra });
    menu.close();
  }

  function entries(e) {
    if (e.separator) {
      return [document.createElement("hr")];
    }
    const receiving = /^action(Open|Decode|Settings)/.test(e.id);
    const why = !e.allowed ? "Only in WSJT-X"
      : !e.enabled ? "Not available now"
      : receiving && (transmitting || state.transmitControl) ? "Turn off Enable Tx and Tune first" : "";
    if (e.id !== "actionOpen") {
      return [menuEntry(e.text, "item", why, !why && (() => {
        if (!ASK[e.id] || confirm(ASK[e.id])) choose(e.id);
      }))];
    }
    const head = menuEntry(`${e.text} ${expanded ? "\u25BE" : "\u25B8"}`, "item", why, !why && (() => {
      expanded = !expanded;
      render();
    }));
    head.setAttribute("aria-expanded", expanded);
    if (!expanded || why) return [head];
    const files = state.file.recordings;
    return [head, ...(files.length
      ? files.map((name) => menuEntry(name, "sub", "", () => choose(e.id, { recording: name })))
      : [menuEntry("No recordings saved", "sub", "WSJT-X saves them as set in its Save menu", null)])];
  }

  function render() {
    const file = online && state && state.file;
    opener.disabled = !file;
    if (!file) {
      if (!list.hidden) menu.close();
      return;
    }
    const wanted = JSON.stringify([file, expanded, transmitting, state.transmitControl]);
    if (list.hidden || wanted === shown) return;
    shown = wanted;
    list.replaceChildren(...file.entries.flatMap(entries));
  }

  return {
    update(main, live) {
      state = main;
      online = live;
      render();
    },
    transmitting(value) {
      transmitting = value;
      render();
    },
  };
})();
