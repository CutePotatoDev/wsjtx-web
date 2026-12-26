"use strict";

// The Settings window. WSJT-X describes the tab it is showing; this draws it and
// passes every change back. Nothing is kept until OK, as in WSJT-X.
const settingsDialog = (() => {
  const overlay = byId("settings-dialog");
  const tabs = byId("settings-tabs");
  const page = byId("settings-page");
  const message = byId("settings-message");
  let state = null;
  let online = false;
  let shown = "";

  const set = (name, value) => send("settings", { verb: "set", name, value });

  function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function control(item) {
    const usable = online && item.on && !item.locked;
    if (item.k === "label") return element("span", "name", item.text);
    if (item.k === "note") return element("em", "note", item.text);
    if (item.k === "group") {
      const box = element("fieldset");
      const legend = element("legend");
      if (item.checkable) {
        legend.append(control({ ...item, k: "check", checkable: false }));
      } else legend.textContent = item.text;
      if (legend.textContent) box.append(legend);
      box.append(...item.rows.map(row));
      return box;
    }
    if (item.k === "check" || item.k === "radio") {
      const label = element("label", "choice");
      const input = element("input");
      input.type = item.k === "radio" ? "radio" : "checkbox";
      input.checked = item.value;
      input.disabled = !usable;
      input.dataset.id = item.id;
      input.onchange = () => set(item.id, input.checked);
      label.title = item.locked || "";
      label.append(input, item.text);
      return label;
    }
    if (item.k === "button") {
      const button = element("button", "", item.text);
      button.type = "button";
      button.disabled = !(item.press && online && item.on);
      button.title = item.press ? "" : "Only in WSJT-X";
      button.dataset.id = item.id;
      button.onclick = () => send("settings", { verb: "press", name: item.id });
      return button;
    }
    if (item.k === "highlight") return highlighting(item, usable);
    let input;
    if (item.k === "combo" && !item.editable) {
      input = element("select");
      input.append(...item.options.map((text, i) => new Option(text, i)));
      input.selectedIndex = item.value;
      input.onchange = () => {
        const index = input.selectedIndex;
        input.blur();
        set(item.id, index);
      };
    } else {
      input = element("input");
      if (item.k === "number") {
        input.type = "number";
        Object.assign(input, { min: item.min, max: item.max, step: item.step });
        input.value = item.value;
        input.onchange = () => {
          if (input.value !== "" && input.checkValidity()) set(item.id, Number(input.value));
        };
      } else {
        input.type = "text";
        input.maxLength = 300;
        input.value = item.k === "combo" ? item.text : item.value;
        input.placeholder = item.locked === "Secret" ? "hidden" : item.hint || "";
        input.onchange = () => set(item.id, input.value);
        if (item.k === "combo") {
          const list = element("datalist");
          list.id = `list-${item.id}`;
          list.append(...item.options.map((text) => new Option(text)));
          input.setAttribute("list", list.id);
          queueMicrotask(() => input.after(list));
        }
      }
      input.onkeydown = (e) => { if (e.key === "Enter") input.blur(); };
    }
    input.disabled = !usable;
    input.dataset.id = item.id;
    input.title = item.locked || "";
    input.setAttribute("aria-label", item.id.replaceAll("_", " "));
    if (!item.before && !item.after) return input;
    const wrap = element("span", "unit", item.before);
    wrap.append(input, item.after);
    return wrap;
  }

  // Decode highlighting, highest priority first: each kind with its tick, colours
  // (the sample shows them), place in the order, and its defaults.
  function highlighting(item, usable) {
    const table = element("div", "highlights");
    table.append(...item.entries.map((entry, row) => {
      const change = (action, value = "") => send("settings",
        { verb: "highlight", row, item: entry.text, action, value });
      const line = element("div", "highlight");
      const label = element("label");
      const box = element("input");
      box.type = "checkbox";
      box.checked = entry.checked;
      box.disabled = !usable;
      box.dataset.id = `highlight-check-${row}`;
      box.onchange = () => change("check", box.checked);
      const sample = element("span", "sample", entry.text);
      sample.style.color = entry.fg;
      sample.style.backgroundColor = entry.bg;
      label.append(box, sample);
      const tools = element("span", "tools");
      for (const [key, name] of [["fg", "Text"], ["bg", "Back"]]) {
        const pick = element("label", "colour", name);
        const input = element("input", entry[key] ? "" : "unset");
        input.type = "color";
        input.value = entry[key] || (key === "fg" ? "#000000" : "#ffffff");
        input.disabled = !usable;
        input.dataset.id = `highlight-${key}-${row}`;
        input.setAttribute("aria-label", `${entry.text}: ${name} colour`);
        input.onchange = () => {
          input.blur();
          change(key, input.value);
        };
        const unset = element("button", "unset", "\u00d7");
        unset.type = "button";
        unset.title = `No ${name.toLowerCase()} colour`;
        unset.setAttribute("aria-label", `${entry.text}: no ${name.toLowerCase()} colour`);
        unset.disabled = !usable || !entry[key];
        unset.onclick = () => change(key);
        pick.append(input);
        tools.append(pick, unset);
      }
      for (const [action, sign, name, possible] of [
        ["up", "\u25b2", "Higher priority", row > 0],
        ["down", "\u25bc", "Lower priority", row < item.entries.length - 1],
        ["default", "\u21ba", "Reset to default", true]]) {
        const button = element("button", action, sign);
        button.type = "button";
        button.title = name;
        button.setAttribute("aria-label", `${entry.text}: ${name}`);
        button.disabled = !usable || !possible;
        button.onclick = () => change(action);
        tools.append(button);
      }
      line.append(label, tools);
      return line;
    }));
    return table;
  }

  function row(items) {
    const line = element("div", "row");
    line.append(...items.map(control));
    return line;
  }

  function renderMessage(m) {
    message.hidden = !m;
    if (!m) return;
    const [text, info] = message.querySelectorAll("p");
    message.querySelector("h3").textContent = m.title;
    text.textContent = m.text;
    info.textContent = m.info;
    message.querySelector(".answer").replaceChildren(...m.buttons.map((label, index) => {
      const button = element("button", "", label);
      button.type = "button";
      button.disabled = !online;
      button.onclick = () => send("settings", { verb: "answer", index });
      return button;
    }));
  }

  // Redrawing would take away a field being typed in or an open list.
  function typing() {
    const el = document.activeElement;
    return page.contains(el) && el.matches("select, input[type=text], input[type=number], input[type=color]");
  }

  function render() {
    overlay.hidden = !state;
    if (!state) {
      shown = "";
      return;
    }
    byId("settings-ok").disabled = byId("settings-cancel").disabled = !online || Boolean(state.message);
    renderMessage(state.message);
    const wanted = JSON.stringify([state.tabs, state.tab, state.rows, online]);
    if (wanted === shown || typing()) return;
    shown = wanted;
    tabs.replaceChildren(...state.tabs.map((name, index) => {
      const button = element("button", index === state.tab ? "on" : "", name);
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", index === state.tab);
      button.disabled = !online;
      button.onclick = () => send("settings", { verb: "tab", index });
      return button;
    }));
    const focused = document.activeElement && document.activeElement.dataset.id;
    const top = page.dataset.tab === String(state.tab) ? page.scrollTop : 0;
    page.dataset.tab = state.tab;
    page.replaceChildren(...state.rows.map(row));
    page.scrollTop = top;
    if (focused) page.querySelector(`[data-id="${focused}"]`)?.focus({ preventScroll: true });
  }

  // draw what arrived while a field had the focus
  page.addEventListener("focusout", () => setTimeout(() => state && render(), 300));
  byId("settings-ok").onclick = () => send("settings", { verb: "ok" });
  byId("settings-cancel").onclick = () => send("settings", { verb: "cancel" });

  return {
    update(value, live) {
      // While the page cannot reach WSJT-X, keep what is shown but disable it.
      if (live) state = value || null;
      online = live;
      render();
    },
  };
})();
