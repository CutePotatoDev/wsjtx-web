"use strict";

// The Filters menu. The entries and their ticks are WSJT-X's own; a choice is
// passed back, and the tick changes once WSJT-X has taken it.
const filtersMenu = (() => {
  const opener = byId("filters-menu");
  const menu = byId("filters-list");
  let entries = [];
  let shown = "";           // what the menu was built from

  const dropdown = dropDown(opener, menu, () => {
    shown = "";
    render();
  }, () => {});

  function render() {
    opener.disabled = !entries.length;
    if (!entries.length && !menu.hidden) dropdown.close();
    const wanted = JSON.stringify(entries);
    if (menu.hidden || wanted === shown) return;
    shown = wanted;
    menu.replaceChildren(...entries.map((e) => {
      if (e.separator) return document.createElement("hr");
      // stays open, so several can be ticked
      const entry = menuEntry(`${e.checked ? "\u2713" : "\u2003"} ${e.text}`, "check", "",
        e.enabled && (() => send("filter", { id: e.id, value: !e.checked })));
      entry.setAttribute("role", "menuitemcheckbox");
      entry.setAttribute("aria-checked", e.checked);
      return entry;
    }));
  }

  return {
    update(main, live) {
      entries = (live && main && main.filters) || [];
      render();
    },
  };
})();
