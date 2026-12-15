/* Shared helpers for every page: escaping, fetch wrappers, area dropdowns, table sorting. */
const $ = (id) => document.getElementById(id);

function esc(text) {
  const d = document.createElement("div");
  d.textContent = String(text ?? "");
  return d.innerHTML;
}

async function call(method, url, body) {
  const res = await fetch(url, { method, headers: { "Content-Type": "application/json" },
                                 body: body ? JSON.stringify(body) : undefined });
  if (res.status === 401) { window.location = "/login"; return { ok: false, data: {} }; }
  let data = null;
  try { data = await res.json(); } catch (e) { data = {}; }
  return { ok: res.ok, status: res.status, data };
}
const getJSON = async (url) => (await call("GET", url)).data;
const sendJSON = (url, body) => call("POST", url, body);
const sendMethod = (method, url, body) => call(method, url, body);

function report(el, result, okText) {
  el.className = "msg " + (result.ok ? "ok" : "err");
  el.textContent = result.ok ? okText : (result.data.error || "Something went wrong.");
}

/* ---- areas: barangay then purok -------------------------------------------------------------
   Lingayen has 32 barangays. Only some have puroks (and data) so far, so every barangay dropdown
   lists those first, then the other barangays in a second group. */
let PUROKS = [], BARANGAYS = [];

async function loadAreas(mineOnly) {
  [PUROKS, BARANGAYS] = await Promise.all([getJSON("/api/puroks" + (mineOnly ? "?mine=1" : "")), getJSON("/api/barangays")]);
  if (mineOnly) {                       // a collector only gets his own barangays and puroks
    const names = new Set(PUROKS.map((p) => p.barangay));
    BARANGAYS = BARANGAYS.filter((b) => names.has(b.name))
      .map((b) => ({ ...b, puroks: PUROKS.filter((p) => p.barangay === b.name).length }));
  }
}

function barangayOptions(includeAll) {
  const withData = BARANGAYS.filter((b) => b.puroks > 0), others = BARANGAYS.filter((b) => b.puroks === 0);
  const opt = (b) => `<option>${esc(b.name)}</option>`;
  return (includeAll ? '<option value="">All barangays</option>' : "")
    + `<optgroup label="Barangays with puroks">${withData.map(opt).join("")}</optgroup>`
    + (others.length ? `<optgroup label="Other barangays of Lingayen (no puroks yet)">${others.map(opt).join("")}</optgroup>` : "");
}

function fillBarangays(selectId, includeAll) {
  $(selectId).innerHTML = barangayOptions(includeAll);
  if (includeAll) $(selectId).value = "";            // start on "All barangays" (browsers can restore an old choice)
}

// Fill a barangay dropdown and the purok dropdown that depends on it.
function linkAreaSelects(bId, pId, chosenBarangay, chosenPurok, includeAllPuroks) {
  const b = $(bId), p = $(pId);
  b.innerHTML = barangayOptions(false);
  if (chosenBarangay) b.value = chosenBarangay;
  const fillPuroks = (pick) => {
    const list = PUROKS.filter((x) => x.barangay === b.value);
    p.innerHTML = (includeAllPuroks ? '<option value="">All puroks</option>' : "")
      + (list.length ? list.map((x) => `<option>${esc(x.name)}</option>`).join("")
                     : (includeAllPuroks ? "" : '<option value="">No puroks yet</option>'));
    if (pick) p.value = pick;
  };
  b.onchange = () => fillPuroks();
  fillPuroks(chosenPurok);
}

/* ---- sorting --------------------------------------------------------------------------------
   enableSort(table) makes every header clickable and adds a "Sort by" box above the table.
   It re-applies the chosen sort whenever the table body is redrawn. */
function cellValue(row, col) {
  const text = (row.children[col] ? row.children[col].textContent : "").trim();
  const num = parseFloat(text.replace(/,/g, ""));
  return /^-?[\d,.]+\s*(kg|%)?$/i.test(text) && !isNaN(num) ? num : text.toLowerCase();
}

function enableSort(table, defaults) {
  const heads = [...table.tHead.rows[0].cells];
  const body = table.tBodies[0];
  const state = { col: defaults ? defaults.col : -1, dir: defaults ? defaults.dir : 1 };

  const box = document.createElement("div");
  box.className = "sortbox no-print";
  const options = heads.map((h, i) => h.textContent.trim() && !h.classList.contains("nosort")
    ? `<option value="${i}">${esc(h.textContent.trim())}</option>` : "").join("");
  box.innerHTML = `<label>Sort by <select aria-label="Sort by">${'<option value="-1">(original order)</option>' + options}</select></label>
    <button type="button" class="small sortdir" aria-label="Change sort direction">A to Z</button>`;
  const wrap = table.closest(".scroll") || table;
  wrap.parentNode.insertBefore(box, wrap);
  const select = box.querySelector("select"), dirBtn = box.querySelector(".sortdir");

  // The watcher below re-sorts when the page redraws the table body. It must be switched off while
  // we move rows ourselves, otherwise our own moves trigger it again and the page freezes.
  const watcher = new MutationObserver(() => apply());
  const watch = () => watcher.observe(body, { childList: true });

  function apply() {
    watcher.disconnect();
    if (state.col >= 0) {
      const rows = [...body.rows].filter((r) => r.cells.length === heads.length);
      rows.sort((a, b) => {
        const x = cellValue(a, state.col), y = cellValue(b, state.col);
        const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
        return c * state.dir;
      });
      rows.forEach((r) => body.appendChild(r));
    }
    heads.forEach((h, i) => {
      h.setAttribute("aria-sort", i === state.col ? (state.dir > 0 ? "ascending" : "descending") : "none");
    });
    select.value = String(state.col);
    dirBtn.textContent = state.dir > 0 ? "A to Z (low to high)" : "Z to A (high to low)";
    if (table._pager) table._pager.render();
    watch();
  }

  heads.forEach((h, i) => {
    if (!h.textContent.trim() || h.classList.contains("nosort")) return;
    h.classList.add("sortable");
    h.tabIndex = 0;
    const go = () => { state.dir = state.col === i ? -state.dir : 1; state.col = i; apply(); };
    h.addEventListener("click", go);
    h.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
  select.addEventListener("change", () => { state.col = Number(select.value); pager.first(); apply(); });
  dirBtn.addEventListener("click", () => { state.dir = -state.dir; pager.first(); apply(); });
  heads.forEach((h) => h.addEventListener("click", () => pager.first(), true));
  const pager = paginate(table);
  apply();
}

/* ---- pages of 10 ----------------------------------------------------------------------------
   paginate(table) shows 10 rows at a time with Previous / page numbers / Next under the table.
   Rows are only hidden (the class pg-off), never removed, so sorting, filters and the Excel
   download still see every record. A row with the class pg-child (an expandable details row)
   stays with the row above it. When the page redraws the rows, the pager starts again at page 1
   if the number of rows changed. Printing shows every row. The table's box keeps the height of
   a full page, so a short last page does not make the page buttons jump up. */
const PAGE_SIZE = 10;

function paginate(table, size) {
  if (table._pager) return table._pager;
  size = size || PAGE_SIZE;
  const body = table.tBodies[0];
  const bar = document.createElement("nav");
  bar.className = "pager no-print";
  bar.setAttribute("aria-label", "Table pages");
  (table.closest(".scroll") || table).after(bar);
  const st = { page: 1, count: -1, full: 0 };
  const box = table.closest(".scroll");
  const mains = () => [...body.rows].filter((r) => !r.classList.contains("pg-child"));

  function render() {
    const rows = mains(), total = rows.length, pages = Math.max(1, Math.ceil(total / size));
    if (total !== st.count) { if (st.count !== -1) st.page = 1; st.count = total; st.full = 0; }
    st.page = Math.min(Math.max(1, st.page), pages);
    const start = (st.page - 1) * size, end = start + size;
    let off = false, i = -1;
    [...body.rows].forEach((r) => {
      if (!r.classList.contains("pg-child")) { i += 1; off = total > size && (i < start || i >= end); }
      r.classList.toggle("pg-off", off);
    });
    if (box) {
      // Remember how tall a full page is and keep the box at least that tall on every page.
      box.style.minHeight = "";
      if (total > size && Math.min(size, total - start) === size && box.offsetHeight) {
        st.full = Math.max(st.full, box.offsetHeight);
      }
      if (total > size && st.full) box.style.minHeight = st.full + "px";
    }
    if (total <= size) { bar.hidden = true; bar.innerHTML = ""; return; }
    bar.hidden = false;
    const nums = [];
    for (let n = 1; n <= pages; n++) {
      if (n === 1 || n === pages || Math.abs(n - st.page) <= 1) nums.push(n);
      else if (nums[nums.length - 1] !== "...") nums.push("...");
    }
    bar.innerHTML = `<span class="pg-info">Showing ${start + 1}&ndash;${Math.min(end, total)} of ${total}</span>
      <button type="button" class="small" data-pg="${st.page - 1}" ${st.page === 1 ? "disabled" : ""}>&lsaquo; Previous</button>
      ${nums.map((n) => n === "..." ? '<span class="pg-gap">&hellip;</span>'
        : `<button type="button" class="small pg-num${n === st.page ? " on" : ""}" data-pg="${n}" ${n === st.page ? 'aria-current="page"' : ""}>${n}</button>`).join("")}
      <button type="button" class="small" data-pg="${st.page + 1}" ${st.page === pages ? "disabled" : ""}>Next &rsaquo;</button>`;
  }

  bar.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-pg]");
    if (!b || b.disabled) return;
    st.page = Number(b.dataset.pg);
    render();
    const wrap = table.closest(".scroll");
    if (wrap) wrap.scrollTop = 0;
    if (bar.getBoundingClientRect().top < 0 || table.getBoundingClientRect().top < 0) table.scrollIntoView({ block: "start" });
  });
  new MutationObserver(render).observe(body, { childList: true });
  table._pager = { render, first: () => { st.page = 1; } };
  render();
  return table._pager;
}

/* ---- small things ---------------------------------------------------------------------------- */
// <span class="qtip" data-tip="..."></span> becomes a "?" that explains itself on hover, focus or tap.
// The text floats in one box on top of the page (so a card's edges can never cut it off) and is
// kept inside the screen.
document.addEventListener("DOMContentLoaded", () => {
  const box = document.createElement("div");
  box.id = "qtip-box"; box.setAttribute("role", "tooltip");
  document.body.appendChild(box);
  let current = null;
  const show = (h) => {
    current = h; box.textContent = h.dataset.tip; box.classList.add("show");
    const r = h.getBoundingClientRect(), w = box.offsetWidth, ht = box.offsetHeight;
    let left = r.left + r.width / 2 - w / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
    let top = r.bottom + 8;
    if (top + ht > window.innerHeight - 8) top = r.top - ht - 8;      // no room below: show it above
    box.style.left = left + "px"; box.style.top = top + "px";
  };
  const hide = () => { current = null; box.classList.remove("show"); };
  document.querySelectorAll(".qtip").forEach((h) => {
    h.textContent = "?"; h.tabIndex = 0; h.setAttribute("aria-label", h.dataset.tip);
    h.addEventListener("mouseenter", () => show(h));
    h.addEventListener("mouseleave", hide);
    h.addEventListener("focus", () => show(h));
    h.addEventListener("blur", hide);
    h.addEventListener("click", (e) => { e.stopPropagation(); current === h ? hide() : show(h); });
  });
  document.addEventListener("click", hide);
  window.addEventListener("scroll", hide, { passive: true });
});

// Today's date as YYYY-MM-DD in the visitor's own time zone (for date inputs).
function todayISO() {
  return new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

/* ---- Import (the other half of Download Excel) ----------------------------------------------
   setupImport("import-btn", "/api/collections/import", "Date, Barangay, Purok, Waste type, Weight", reload)
   opens a small window to choose an .xlsx or .csv file, sends it, and lists any rejected rows. */
function setupImport(buttonId, url, columns, onDone) {
  const btn = $(buttonId);
  if (!btn) return;
  const dlg = document.createElement("dialog");
  dlg.className = "import-dlg";
  dlg.innerHTML = `<h2>Import from Excel or CSV</h2>
    <p class="sub">Choose an <b>.xlsx</b> or <b>.csv</b> file with the columns <b>${esc(columns)}</b>.
      The easiest way: click <b>Download Excel</b>, add or change rows in Excel, save, then import it here.
      Rows that are already saved are skipped, and every row is checked the same way as the form.</p>
    <label for="${buttonId}-file">File</label>
    <input type="file" id="${buttonId}-file" accept=".xlsx,.csv">
    <div class="msg" role="status"></div>
    <div class="imp-result"></div>
    <div class="row"><button type="button" class="primary imp-go">Import file</button><button type="button" class="small imp-close">Close</button></div>`;
  document.body.appendChild(dlg);
  const input = dlg.querySelector("input"), msg = dlg.querySelector(".msg"), out = dlg.querySelector(".imp-result"), go = dlg.querySelector(".imp-go");
  btn.addEventListener("click", () => { input.value = ""; msg.textContent = ""; out.innerHTML = ""; dlg.showModal(); });
  dlg.querySelector(".imp-close").addEventListener("click", () => dlg.close());
  go.addEventListener("click", async () => {
    const file = input.files[0];
    out.innerHTML = "";
    if (!file) { msg.className = "msg err"; msg.textContent = "Choose a file first."; return; }
    const form = new FormData();
    form.append("file", file);
    msg.className = "msg"; msg.textContent = "Importing...";
    go.disabled = true;
    let res, data = {};
    try { res = await fetch(url, { method: "POST", body: form }); data = await res.json(); }
    catch (e) { res = { ok: false }; data = { error: "The import could not be sent. Check your connection." }; }
    go.disabled = false;
    if (res.status === 401) { window.location = "/login"; return; }
    if (!res.ok) { msg.className = "msg err"; msg.textContent = data.error || "The file could not be imported."; return; }
    msg.className = "msg " + (data.saved || !data.rejected_total ? "ok" : "err");
    msg.textContent = `${data.saved} new row(s) saved from ${data.file} (${data.rows} rows in the file).`
      + (data.already_saved ? ` ${data.already_saved} were already saved, so they were skipped.` : "")
      + (data.rejected_total ? ` ${data.rejected_total} had a problem:` : " No problems found.");
    if (data.rejected_total) {
      out.innerHTML = `<div class="scroll"><table><thead><tr><th>Row in file</th><th>Problem</th></tr></thead><tbody>${
        data.rejected.map((r) => `<tr><td>${r.row ?? "-"}</td><td>${esc(r.reason)}</td></tr>`).join("")}</tbody></table></div>`;
      paginate(out.querySelector("table"));
    }
    if (data.saved && onDone) onDone();
  });
}

/* The chat bubble used next to "Message" links and buttons (an emoji looks broken on Windows). */
const CHAT_ICON = '<svg class="ico" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/></svg>';
