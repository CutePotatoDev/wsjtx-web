"use strict";

// The QSOs in the WSJT-X log file, newest first.
const logList = (() => {
  const STEP = 25;           // rows drawn at first, and added by "Show older"
  let book = { version: "", total: 0, qsos: [] };
  let shown = STEP;
  let found = [];            // the QSOs the search leaves
  const selected = new Set();  // ids of the ticked QSOs, found or not
  const ID = 7;              // where a QSO carries its id, after the shown columns

  // QSOs with every searched word somewhere in their line.
  function matching(words) {
    return book.qsos.filter((qso) => {
      const line = qso.slice(0, ID).join(" ").toLowerCase();
      return words.every((word) => line.includes(word));
    });
  }

  function line(qso) {
    const tr = row(qso.slice(0, ID));
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = selected.has(qso[ID]);
    box.setAttribute("aria-label", `Select ${qso[1]} ${qso[0]}`);
    tr.insertCell(0).append(box);
    tr.classList.toggle("selected", box.checked);
    tr.onclick = (event) => {     // anywhere on the line ticks it
      if (event.target !== box) box.checked = !box.checked;
      select([qso], box.checked);
      tr.classList.toggle("selected", box.checked);
    };
    return tr;
  }

  function select(qsos, on) {
    for (const qso of qsos) selected[on ? "add" : "delete"](qso[ID]);
    showSelection();
  }

  function showSelection() {
    const ticked = found.filter((qso) => selected.has(qso[ID])).length;
    const all = byId("log-all");
    all.checked = ticked > 0 && ticked === found.length;
    all.indeterminate = ticked > 0 && ticked < found.length;
    all.disabled = !found.length;
    const button = byId("log-download");
    button.disabled = !book.total;
    button.textContent = selected.size ? `Download selected (${selected.size})` : "Download ADI";
    button.title = selected.size ? "The ticked QSOs" : "The whole wsjtx_log.adi file";
  }

  function save(url, name) {
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
  }

  async function exportSelected() {
    try {
      const answer = await fetch("/log.adi", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: [...selected] }) });
      if (!answer.ok) throw new Error(answer.status);
      const url = URL.createObjectURL(await answer.blob());
      save(url, "wsjtx_log_selected.adi");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch {
      notice("The selected QSOs could not be downloaded.");
    }
  }

  function render() {
    const words = byId("log-search").value.toLowerCase().split(/\s+/).filter(Boolean);
    found = words.length ? matching(words) : book.qsos;
    const newest = found.slice(-shown).reverse();
    byId("logged").replaceChildren(...newest.map(line));
    byId("log-count").textContent = book.total;
    // the page holds only the newest QSOs of a very long log
    const part = book.total > book.qsos.length ? ` in the newest ${book.qsos.length}` : "";
    byId("log-found").textContent = words.length ? `${found.length} found${part}` : "";
    const older = found.length - newest.length;
    byId("log-older").hidden = !older;
    byId("log-older").textContent = `Show older (${older} more)`;
    showSelection();
  }
  byId("log-all").onchange = (event) => {
    select(found, event.target.checked);
    render();
  };
  byId("log-older").onclick = () => {
    shown += STEP;
    render();
  };
  byId("log-search").oninput = () => {
    shown = STEP;
    byId("log-scroll").scrollTop = 0;
    render();
  };
  byId("log-download").onclick = () => {
    if (selected.size) exportSelected();
    else save("/log.adi", "wsjtx_log.adi");
  };

  return {
    update(data) {
      book = data;
      const kept = new Set(book.qsos.map((qso) => qso[ID]));
      for (const id of selected) if (!kept.has(id)) selected.delete(id);
      render();
    },
    version: () => book.version || "",
  };
})();
