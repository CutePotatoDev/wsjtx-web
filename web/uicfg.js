"use strict";

// "UI cfg": how this page looks, remembered in this browser only. Nothing here
// reaches WSJT-X.
(() => {
  const KEY = "ui";
  const button = byId("uicfg");
  const panel = byId("uicfg-panel");

  // key, label, [value, text] choices; the first choice is the default
  const CHOICES = [
    ["lines", "Decode lines (phone)", [12, 6, 8, 10, 15, 20, 25, 30].sort((a, b) => a - b).map((n) => [n, `${n}`])],
    ["font", "Decode text size", [[0, "Default"], ...[11, 12, 13, 14, 15, 16, 17, 18].map((n) => [n, `${n} px`])]],
    ["fall", "Waterfall height", [[210, "Normal"], [160, "Medium"], [120, "Small"]]],
  ];
  const SHOW = [["menu", "Menu bar"], ["waterfall", "Waterfall and its controls"], ["bands", "Band buttons"]];
  const DEFAULTS = { lines: 12, font: 0, fall: 210, menu: true, waterfall: true, bands: true };

  // Only known keys with allowed values: storage may hold anything.
  function load() {
    const settings = { ...DEFAULTS };
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(KEY)); } catch { /* blocked or damaged */ }
    for (const [key, , options] of CHOICES) {
      if (saved && options.some(([value]) => value === saved[key])) settings[key] = saved[key];
    }
    for (const [key] of SHOW) {
      if (saved && typeof saved[key] === "boolean") settings[key] = saved[key];
    }
    return settings;
  }

  let settings = load();

  function apply() {
    const root = document.documentElement.style;
    root.setProperty("--ui-lines", settings.lines);
    if (settings.font) {
      root.setProperty("--ui-font", `${settings.font}px`);
      root.setProperty("--ui-line", `${settings.font + 6}px`);
    } else {
      root.removeProperty("--ui-font");
      root.removeProperty("--ui-line");
    }
    for (const [key] of SHOW) document.body.classList.toggle(`ui-no-${key}`, !settings[key]);
    waterfall.setHeight(settings.fall);
    // a list following its newest line stays there when its lines change size
    for (const id of ["band", "rx"]) follow(byId(id));
  }

  function change(key, value) {
    settings = { ...settings, [key]: value };
    try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch { /* not kept */ }
    apply();
  }

  function render() {
    const rows = CHOICES.map(([key, text, options]) => {
      const label = document.createElement("label");
      const select = document.createElement("select");
      select.name = key;
      select.append(...options.map(([value, name]) => new Option(name, value)));
      select.value = settings[key];
      select.onchange = () => change(key, Number(select.value));
      label.append(text, select);
      return label;
    });
    const boxes = SHOW.map(([key, text]) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.name = key;
      box.checked = settings[key];
      box.onchange = () => change(key, box.checked);
      label.append(`Show: ${text}`, box);
      return label;
    });
    const reset = document.createElement("button");
    reset.type = "button";
    reset.textContent = "Reset to defaults";
    reset.onclick = () => {
      settings = { ...DEFAULTS };
      try { localStorage.removeItem(KEY); } catch { /* ignore */ }
      apply();
      render();
    };
    const note = document.createElement("small");
    note.textContent = "Kept in this browser only.";
    panel.replaceChildren(...rows, ...boxes, reset, note);
  }

  function show(open) {
    if (open) render();
    panel.hidden = !open;
    button.setAttribute("aria-expanded", open);
  }
  button.onclick = () => show(panel.hidden);
  document.addEventListener("click", (e) => {
    const path = e.composedPath();
    if (!panel.hidden && !path.includes(panel) && !path.includes(button)) show(false);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") show(false); });
  // another tab of this page changed them
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    settings = load();
    apply();
    if (!panel.hidden) render();
  });

  apply();
})();
