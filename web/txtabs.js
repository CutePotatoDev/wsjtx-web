"use strict";

// The message tabs: 1 (the standard messages, which can be written in) and 3
// (band hopping). WSJT-X owns the contents; which tab is shown is this page's.
const txTabs = (() => {
  const fields = [1, 2, 3, 4, 5, 6].map((n) => byId(`tx${n}`));
  const macros = byId("tx5-list");
  const hop = byId("band-hopping");
  const numbers = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => byId(`sbQRG${n}`));
  const DOUBLE = 500;       // ms between the taps of a double click
  let hopping = false;

  const tabs = [...document.querySelectorAll(".tab[data-tab]")];
  function open(tab) {
    for (const other of tabs) {
      other.classList.toggle("on", other === tab);
      other.setAttribute("aria-selected", other === tab);
      byId(other.dataset.tab).hidden = other !== tab;
    }
  }
  for (const tab of tabs) {
    tab.onclick = () => open(tab);
    tab.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") open(tab); };
  }

  // A message goes to WSJT-X on Enter or on leaving the field. Tx 5 keeps its
  // own Enter (free text) and its Tx button, see app.js and bands.js.
  for (const field of fields) {
    field.addEventListener("input", () => { field.dataset.typed = "yes"; });
    field.addEventListener("change", () => {
      send("write", { id: field.id, text: field.value.trim() });
      field.dataset.typed = "";
    });
    if (field.id !== "tx5") {
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") field.blur(); });
    }
  }
  macros.addEventListener("change", () => {
    byId("tx5").dataset.typed = "";
    send("write", { id: "tx5", text: macros.value });
    macros.blur();
  });

  // Two quick taps are a double click, also where the browser sends none. The
  // single clicks go to WSJT-X too, as with a mouse.
  for (const id of ["txb1", "txb4", "txb5", "txrb1", "txrb4", "txrb5"]) {
    let last = -DOUBLE;
    document.querySelector(`[data-action="${id}"]`).addEventListener("click", (e) => {
      if (e.timeStamp - last < DOUBLE) {
        send("double", { id });
        last = -DOUBLE;
      } else last = e.timeStamp;
    });
  }

  hop.onclick = () => send("check", { id: "pbBandHopping", value: !hopping });
  for (const input of numbers) {
    input.addEventListener("change", () => {
      const value = Number(input.value);
      if (input.value !== "" && Number.isInteger(value)) send("number", { id: input.id, value });
    });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") input.blur(); });
  }

  return {
    update(main, live) {
      const texts = main && main.messages;
      fields.forEach((field, i) => {
        field.disabled = !(live && main && main.writable && main.writable[i]);
        if (texts && document.activeElement !== field && !field.dataset.typed) field.value = texts[i];
      });
      const list = (main && main.macros) || [];
      macros.disabled = fields[4].disabled || !list.length;
      if (document.activeElement !== macros) {
        if (macros.dataset.rows !== list.join("\n")) {
          macros.dataset.rows = list.join("\n");
          macros.replaceChildren(...list.map((text) => new Option(text, text)));
        }
        macros.selectedIndex = -1;       // so that any choice is a change
      }
      const button = main && main.checks && main.checks.find((c) => c.id === "pbBandHopping");
      hopping = Boolean(button && button.checked);
      hop.disabled = !(live && button && button.enabled);
      hop.classList.toggle("on", hopping);
      hop.setAttribute("aria-pressed", hopping);
      numbers.forEach((input, i) => {
        input.disabled = !(live && main && main.hopping);
        if (main && main.hopping && document.activeElement !== input) input.value = main.hopping[i];
      });
    },
  };
})();
