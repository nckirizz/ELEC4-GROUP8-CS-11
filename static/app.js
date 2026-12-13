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
  select.addEventListener("change", () => { state.col = Number(select.value); apply(); });
  dirBtn.addEventListener("click", () => { state.dir = -state.dir; apply(); });
  apply();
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

/* ---- CSV download (opens in Excel) -----------------------------------------------------------
   downloadCSV("collections", ["Date", "kg"], [["2026-11-02", 55], ...]) saves collections-2026-12-13.csv.
   Values with commas, quotes or line breaks are quoted; the BOM at the start makes Excel read ñ correctly.
   A value that starts with = + - or @ gets a ' in front, so Excel never runs it as a formula. */
function csvCell(value) {
  let s = String(value ?? "");
  if (/^[=+\-@]/.test(s) && isNaN(Number(s))) s = "'" + s;
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function downloadCSV(name, header, rows, dated = true) {
  const text = "﻿" + [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n";
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  link.download = dated ? `${name}-${todayISO()}.csv` : `${name}.csv`;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
