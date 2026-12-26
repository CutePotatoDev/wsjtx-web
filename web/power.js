"use strict";

// The power slider beside the messages: WSJT-X's transmit digital gain, full at
// the top, with the level under it. WSJT-X counts attenuation (0 is full); the
// page's slider counts the other way, so its fill grows with the level.
const power = (() => {
  const slider = byId("pwr");
  const level = byId("pwr-level");
  const EVERY = 150;        // ms between values sent while dragging
  let timer = null;
  let holding = false;      // the user is on the slider

  const decibels = (value) => (value ? (-value / 10).toFixed(1) : "0");   // as WSJT-X
  const attenuation = () => Number(slider.max) - Number(slider.value);
  function describe() {
    const value = decibels(attenuation());
    slider.title = `Transmit digital gain ${value} dB`;
    slider.setAttribute("aria-valuetext", slider.title);
    level.replaceChildren(value, document.createElement("br"), "dB");
  }
  function tell() {
    clearTimeout(timer);
    timer = null;
    send("number", { id: "outAttenuation", value: attenuation() });
  }
  slider.addEventListener("input", () => {
    holding = true;
    describe();
    if (!timer) timer = setTimeout(tell, EVERY);
  });
  slider.addEventListener("change", () => {
    tell();
    holding = false;
    slider.blur();
  });
  for (const end of ["pointerup", "pointercancel", "blur"]) {
    slider.addEventListener(end, () => { holding = false; });
  }

  return {
    update(main, live) {
      const now = main && main.power;
      slider.disabled = !(live && now && now.enabled);
      if (now && !holding) {
        slider.max = now.max;
        slider.value = now.max - now.value;
        describe();
      }
    },
  };
})();
