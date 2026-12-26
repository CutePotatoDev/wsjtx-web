"use strict";

// The settings of the mode (T/R period, submode ...): those WSJT-X shows, with
// its texts. The arrows step them in WSJT-X.
const modeBar = (() => {
  const bar = byId("modebar");
  let shown = "";           // the controls the bar was built for
  let elements = [];        // one for each control

  function spin(c) {
    const box = document.createElement("div");
    box.className = "modespin";
    const arrow = (steps, label) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.dataset.steps = steps;
      button.setAttribute("aria-label", `${c.id} ${steps > 0 ? "up" : "down"}`);
      button.onclick = () => send("step", { id: c.id, steps });
      return button;
    };
    box.append(arrow(-1, "\u2212"), document.createElement("span"), arrow(1, "+"));
    return box;
  }

  function check(c) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.onchange = () => send("check", { id: c.id, value: box.checked });
    if (!c.text) box.setAttribute("aria-label", c.id);   // "Tx CQ" has no text
    label.append(box, c.text);
    return label;
  }

  return {
    update(main, live) {
      const controls = (main && main.modeControls) || [];
      bar.hidden = !controls.length;
      // built again only when the mode changes which there are
      const wanted = controls.map((c) => c.id).join();
      if (wanted !== shown) {
        shown = wanted;
        elements = controls.map((c) => {
          const element = "checked" in c ? check(c) : spin(c);
          element.dataset.mode = c.id;
          return element;
        });
        bar.replaceChildren(...elements);
        // the "Tx CQ" tick has no text of its own: keep it beside its frequency
        const [tick, frequency] = ["cbCQTx", "sbCQTxFreq"].map((id) => elements.find((e) => e.dataset.mode === id));
        if (tick && frequency) {
          const pair = document.createElement("div");
          pair.className = "modepair";
          tick.before(pair);
          pair.append(tick, frequency);
        }
      }
      controls.forEach((c, i) => {
        const element = elements[i];
        const usable = live && c.enabled;
        for (const input of element.querySelectorAll("input, button")) input.disabled = !usable;
        if ("checked" in c) element.querySelector("input").checked = c.checked;
        else setText(element.querySelector("span"), c.text);
      });
    },
  };
})();
