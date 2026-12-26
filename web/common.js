"use strict";

// WebSocket that survives locked phones and bad networks. The server pings every
// 5 s: silence means the connection is dead, even if the browser still thinks it
// is open. query() adds parameters, so a new connection can resume.
//
// After unlocking, the phone's Wi-Fi needs a moment. An attempt made too early
// can hang for a long time, so attempts are short and quickly repeated.
function connect(channel, onEvent, onState, onSocket, query) {
  const CONNECT = 2500;  // ms to open a connection before trying a new one
  const FIRST = 30000;   // ms for the first message: the history may be large
  const SILENT = 12000;  // ms without a message, pings included
  const EAGER = 30000;   // ms after waking during which retries come quickly
  let ws = null;
  let heard = 0;         // last sign of life, or the start of this attempt
  let received = false;
  let retry = null;
  let eager = 0;

  function open() {
    clearTimeout(retry);
    retry = null;
    heard = Date.now();
    received = false;
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${scheme}://${location.host}/ws?channel=${channel}${query ? query() : ""}`);
    ws.onopen = () => {
      heard = Date.now();
      onState(true);
    };
    ws.onmessage = (e) => {
      heard = Date.now();
      received = true;
      traffic.received += e.data.length;
      const m = JSON.parse(e.data);
      if (m.event !== "ping") onEvent(m);
    };
    ws.onclose = () => lost(Date.now() < eager ? 500 : 2000);
    if (onSocket) onSocket(ws);
  }

  // Abandon the socket (closing a dead one can take minutes) and try again.
  function lost(delay) {
    ws.onopen = ws.onmessage = ws.onclose = null;
    ws.close();
    onState(false);
    clearTimeout(retry);
    retry = setTimeout(open, delay);
  }

  // Back in view or back online: do not wait for the timers.
  function wake() {
    if (document.visibilityState === "hidden") return;
    eager = Date.now() + EAGER;
    const quiet = Date.now() - heard;
    if (retry) open();
    else if (ws.readyState === WebSocket.CONNECTING) {
      if (quiet > 1000) lost(0);          // may have started while asleep
    } else if (quiet > 6000) lost(0);     // a ping is overdue
  }

  setInterval(() => {
    if (retry) return;
    const limit = ws.readyState === WebSocket.CONNECTING ? CONNECT
      : received ? SILENT : FIRST;
    if (Date.now() - heard > limit) lost(0);
  }, 500);
  document.addEventListener("visibilitychange", wake);
  for (const name of ["online", "pageshow", "focus", "resume"]) {
    (name === "resume" ? document : window).addEventListener(name, wake);
  }
  open();
}

// Characters through the page's connection (about the bytes before compression),
// counted since it opened.
const traffic = { received: 0, sent: 0 };

// Table row from plain values. textContent only: decoded text comes off air.
function row(values) {
  const tr = document.createElement("tr");
  for (const value of values) {
    const td = document.createElement("td");
    td.textContent = value;
    tr.appendChild(td);
  }
  return tr;
}

const byId = (id) => document.getElementById(id);

// Writing the text that is already there still repaints the element. Updates
// arrive many times a second, so write only what changed.
function setText(el, text) {
  text = String(text);
  if (el.textContent !== text) el.textContent = text;
}
