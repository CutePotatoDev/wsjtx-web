"use strict";

// Switch between the modern and the classic look; remembered in this browser.
(() => {
  const sheet = document.getElementById("modern");
  const button = document.getElementById("look");
  const apply = (classic) => {
    sheet.disabled = classic;
    button.textContent = classic ? "Modern look" : "Classic look";
  };
  let classic = false;
  try { classic = localStorage.getItem("look") === "classic"; } catch { /* storage blocked */ }
  apply(classic);
  button.onclick = () => {
    classic = !classic;
    try { localStorage.setItem("look", classic ? "classic" : "modern"); } catch { /* ignore */ }
    apply(classic);
  };
})();
