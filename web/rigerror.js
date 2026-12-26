"use strict";

// WSJT-X's "Rig Control Error" box. It is open here while it is open there. Only
// Retry is passed on: the other answers open settings or close WSJT-X.
const rigDialog = (() => {
  const overlay = byId("rig-dialog");
  const details = byId("rig-details");
  const more = byId("rig-more");
  let error = null;
  let hidden = "";           // the details of an error the user put away

  function expand(on) {
    details.hidden = !on;
    more.setAttribute("aria-expanded", on);
    more.textContent = on ? "Hide Details..." : "Show Details...";
  }

  function render() {
    const show = Boolean(error) && error.details !== hidden;
    if (show && overlay.hidden) expand(false);
    overlay.hidden = !show;
    if (!error) return;
    byId("rig-text").textContent = error.text;
    byId("rig-question").textContent = error.question;
    details.textContent = error.details;
  }

  more.onclick = () => expand(details.hidden);
  byId("rig-hide").onclick = () => {
    hidden = error ? error.details : "";
    render();
  };
  byId("rig-retry").onclick = () => send("button", { id: "readFreq" });
  byId("rig-ok").onclick = () => send("settings", { verb: "rig" });

  return {
    update(value, online) {
      // While the page cannot reach WSJT-X, keep what is shown but disable it.
      byId("rig-retry").disabled = byId("rig-ok").disabled = !online;
      error = value || null;
      if (!error) hidden = "";
      render();
    },
    // Show a box that was put away. False when there is none.
    reopen() {
      if (!error) return false;
      hidden = "";
      render();
      return true;
    },
  };
})();
