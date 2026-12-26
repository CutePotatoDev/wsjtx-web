"use strict";

// The Configurations menu. The list is WSJT-X's own; a choice is passed back and
// WSJT-X carries it out.
const configs = (() => {
  const opener = byId("config-menu");
  const menu = byId("config-list");
  let state = null;
  let online = false;
  let transmitting = false;
  let expanded = "";        // the configuration whose entries are shown
  let shown = "";           // what the menu was built from

  const text = (name) => name.replaceAll("&&", "&");
  const dropdown = dropDown(opener, menu, () => {
    shown = "";
    render();
  }, () => { expanded = ""; });

  function choose(name, action, extra = {}) {
    send("config", { name, action, ...extra });
    dropdown.close();
  }

  function actions(c) {
    const busy = transmitting || state.transmitControl;
    const list = [];
    if (!c.current) {
      const why = !c.usable ? "The web page would lose WSJT-X: this configuration lacks a call sign or the same UDP settings"
        : busy ? "Turn off Enable Tx and Tune first" : "";
      list.push(menuEntry("Switch To", "sub", why, !why && (() => {
        if (confirm(`Switch to "${text(c.name)}"? WSJT-X restarts its window and the lists are cleared.`)) {
          choose(c.name, "switch");
        }
      })));
    }
    list.push(menuEntry("Clone", "sub", "", () => choose(c.name, "clone")));
    list.push(menuEntry("Clone Into ...", "sub", "Only in WSJT-X", null));
    list.push(menuEntry("Reset", "sub", "Only in WSJT-X", null));
    list.push(menuEntry("Rename ...", "sub", "", () => {
      const name = (prompt(`New name for "${text(c.name)}"`, text(c.name)) || "").trim();
      if (!name || name === c.name) return;
      if (/[\/\\&]/.test(name) || name.length > 60) alert("Use at most 60 characters, without / \\ &");
      else if (state.configs.some((other) => other.name === name)) alert("That name is already used");
      else choose(c.name, "rename", { new_name: name });
    }));
    if (!c.current) {
      list.push(menuEntry("Delete", "sub", "", () => {
        if (confirm(`Delete configuration "${text(c.name)}"?`)) choose(c.name, "delete");
      }));
    }
    return list;
  }

  function render() {
    const list = (online && state && state.configs) || [];
    opener.disabled = !list.length;
    if (!list.length && !menu.hidden) dropdown.close();
    const wanted = JSON.stringify([list, expanded, transmitting, state && state.transmitControl]);
    if (menu.hidden || wanted === shown) return;
    shown = wanted;
    menu.replaceChildren(...list.flatMap((c) => {
      const open = c.name === expanded;
      const head = menuEntry(`${c.current ? "\u2713" : "\u2003"} ${text(c.name)} ${open ? "\u25BE" : "\u25B8"}`,
        "config", "", () => {
          expanded = open ? "" : c.name;
          render();
        });
      head.setAttribute("aria-expanded", open);
      return open ? [head, ...actions(c)] : [head];
    }));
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
