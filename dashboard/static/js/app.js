/* ── Asset TCO Tracker — Frontend ────────────────────────────────── */
"use strict";

// ── State ──────────────────────────────────────────────────────────
let _activeDeviceId = null;
let _activeDevice = null;
let _allDevices = [];
let _chart = null;
let _deviceTypeFields = null;   // cached /api/device/types
let _selectedDeviceType = null;
let _referenceData = null;      // cached /api/reference
let _lastResult = null;
let _altTeaserKey = null;
let _jrTeaserKey = null;
let _dirty = false;

const THIS_YEAR = new Date().getFullYear();
const yearOf = (n) => THIS_YEAR + Math.round(n);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// ── Formatting & safety helpers ────────────────────────────────────
const fmt = (n) => "₹" + Math.round(n).toLocaleString("en-IN");

const fmtL = (n) => {
  n = Math.round(n || 0);
  const sign = n < 0 ? "−" : "";
  const a = Math.abs(n);
  if (a >= 10000000) return sign + "₹" + (a / 10000000).toFixed(2) + "Cr";
  if (a >= 100000) return sign + "₹" + (a / 100000).toFixed(2) + "L";
  if (a >= 1000) return sign + "₹" + (a / 1000).toFixed(a >= 10000 ? 0 : 1) + "K";
  return sign + "₹" + a.toLocaleString("en-IN");
};

// Escape user-provided text before putting it into HTML.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : "");
const deviceName = (d) => `${d.brand} ${d.model}`.trim();

function timeSince(iso) {
  if (!iso) return "";
  const diff = (Date.now() - new Date(iso)) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return Math.floor(diff / 60) + "m ago";
  if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
  return Math.floor(diff / 86400) + "d ago";
}

const _mq = window.matchMedia("(max-width: 760px)");
const isMobile = () => _mq.matches;

function deviceIcon(type) {
  return type === "car" ? "🚗" : type === "phone" ? "📱" : "📦";
}

async function api(path, body, method) {
  // Beta build: the Python engine runs in this browser (Pyodide); same routes, no server.
  if (window.PY_API) {
    const r = await window.PY_API(path, body, method || (body === undefined ? "GET" : "POST"));
    if (r.status >= 400) throw new Error((r.data && r.data.error) || `Request failed (${r.status})`);
    return r.data;
  }
  const opts = body === undefined ? { method: method || "GET" }
    : { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    setOffline(!navigator.onLine);
    throw new Error(navigator.onLine ? "Couldn't reach the server." : "You're offline.");
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
  return data;
}

// ── This visitor's devices ─────────────────────────────────────────
// Devices live in this browser (localStorage), so every visitor has their own list
// and nobody sees anyone else's cars. The server only calculates; it stores nothing.
// Records keep the server store's shape: {id, device_type, brand, model, added_at, fields, analysis_cache}.
const Devices = {
  KEY: "od.devices.v1",
  _mem: null,                                     // fallback when storage is blocked (private mode)
  remote: null,                                   // optional synced store (the beta: per-login database)
  all() {
    if (this._mem) return this._mem;
    try { return JSON.parse(localStorage.getItem(this.KEY) || "[]"); } catch (e) { return []; }
  },
  _save(list) {
    if (this.remote) { this._mem = list; this.remote.save(list); return; }
    try { localStorage.setItem(this.KEY, JSON.stringify(list)); this._mem = null; }
    catch (e) { this._mem = list; }
  },
  get(id) { return this.all().find(d => d.id === id) || null; },
  add(device_type, brand, model, fields) {
    const id = (crypto.randomUUID ? crypto.randomUUID()
      : Date.now().toString(36) + Math.random().toString(36).slice(2));
    const rec = { id, device_type, brand, model, added_at: new Date().toISOString(), fields, analysis_cache: null };
    this._save(this.all().concat([rec]));
    return rec;
  },
  update(id, fields) {
    const list = this.all(); const rec = list.find(d => d.id === id);
    if (!rec) return null;
    rec.fields = Object.assign({}, rec.fields, fields);
    this._save(list); return rec;
  },
  saveAnalysis(id, holding_years, result) {
    const list = this.all(); const rec = list.find(d => d.id === id);
    if (!rec) return null;
    rec.analysis_cache = { run_at: new Date().toISOString(), holding_years, result };
    this._save(list); return rec;
  },
  remove(id) { this._save(this.all().filter(d => d.id !== id)); },
};

// Calculation payload for a stored device; a saved replacement goes inline (the server stores nothing).
function devicePayload(rec, extra) {
  const p = Object.assign({}, rec.fields, { device_type: rec.device_type, brand: rec.brand, model: rec.model }, extra || {});
  return withReplacement(p);
}
function withReplacement(p) {
  const out = Object.assign({}, p);
  const rid = out.replacement_id; delete out.replacement_id;
  const r = rid ? Devices.get(rid) : null;
  if (r) out.replacement = Object.assign({}, r.fields, { device_type: r.device_type, brand: r.brand, model: r.model });
  return out;
}

// One-time move of devices saved on a local server (CLI / older versions) into this browser.
async function importServerDevices() {
  if (!window.SERVER_STORE || Devices.all().length || localStorage.getItem("od.imported")) return;
  try {
    const list = (await api("/api/devices")).devices || [];
    if (list.length) Devices._save(list);
    localStorage.setItem("od.imported", "1");
  } catch (e) { /* no server store: nothing to import */ }
}

// In-page dialogs (alert/confirm are blocked in some hosts and look out of place everywhere).
function uiConfirm(title, text, okLabel = "OK") {
  return new Promise(resolve => {
    const wrap = document.createElement("div");
    wrap.className = "ui-dialog-wrap";
    wrap.innerHTML = `<div class="ui-dialog" role="alertdialog" aria-modal="true">
      <div class="ui-dialog-title"></div><p class="ui-dialog-text"></p>
      <div class="ui-dialog-actions"><button type="button" class="btn-secondary" data-r="0">Cancel</button>
      <button type="button" class="btn-primary small" data-r="1"></button></div></div>`;
    wrap.querySelector(".ui-dialog-title").textContent = title;
    wrap.querySelector(".ui-dialog-text").textContent = text || "";
    const ok = wrap.querySelector('[data-r="1"]'); ok.textContent = okLabel;
    if (!okLabel) { ok.remove(); wrap.querySelector('[data-r="0"]').textContent = "OK"; }
    const done = (v) => { wrap.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") done(false); };
    wrap.addEventListener("click", (e) => { if (e.target === wrap) done(false); const b = e.target.closest("[data-r]"); if (b) done(b.dataset.r === "1"); });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(wrap);
    (ok.isConnected ? ok : wrap.querySelector("[data-r]")).focus();
  });
}
const uiAlert = (title, text) => uiConfirm(title, text, "");

async function referenceData() {
  if (!_referenceData) _referenceData = await api("/api/reference");
  return _referenceData;
}

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// ── Theme ──────────────────────────────────────────────────────────
function toggleTheme() {
  const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("theme", next); } catch (e) {}
  syncThemeUi();
  if (_lastResult && document.getElementById("device-panel").style.display !== "none") switchChart(_activeChartTab);
  if (_planData && document.getElementById("plan-panel").style.display !== "none") renderPlanChart();
  if (_accuracyData && document.getElementById("plan-accuracy").open) renderAccuracyChart();
}

function syncThemeUi() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  document.getElementById("theme-toggle").textContent = dark ? "☀️" : "🌙";
  // Match the phone's status bar to the app's own theme, not just the system one.
  document.querySelectorAll('meta[name="theme-color"]').forEach(m => { m.content = cssVar("--surface") || (dark ? "#262019" : "#fffdfa"); });
}

// ── Navigation ─────────────────────────────────────────────────────
const PANELS = ["home-panel", "device-panel", "plan-panel", "alt-panel", "journey-panel", "compare-panel", "scrappage-panel", "empty-state"];

const TOP_TITLES = { "compare-panel": "Compare & Switch", "scrappage-panel": "Ban check", "plan-panel": "Plan a car",
  "alt-panel": "Same money, different car", "journey-panel": "Switch plan" };

function showPanel(id, nav) {
  PANELS.forEach(p => { document.getElementById(p).style.display = p === id ? "" : "none"; });
  document.querySelectorAll("#side-nav [data-nav]").forEach(b => b.classList.toggle("active", b.dataset.nav === nav));
  // On phones the device page belongs to the Home tab.
  document.querySelectorAll("#bottom-nav [data-nav]").forEach(b => b.classList.toggle("active", b.dataset.nav === (nav || "home")));
  document.getElementById("main").scrollTop = 0;
  window.scrollTo(0, 0);
  if (id !== "device-panel") document.body.classList.remove("has-unsaved");
  const sheet = document.getElementById("share-sheet"); if (sheet) sheet.style.display = "none";
  // Phone title bar: back arrow + screen title on every screen but Home.
  const sub = id !== "home-panel" && id !== "empty-state";
  document.getElementById("topbar").classList.toggle("sub", sub);
  document.getElementById("top-back").style.display = sub ? "" : "none";
  setTopTitle(TOP_TITLES[id] || "");
  watchTitle(id);
}

function setTopTitle(text) {
  document.getElementById("top-title").textContent = text;
}

// Show the small title in the bar once the big page title scrolls away (iOS style).
let _titleObserver = null;
function watchTitle(panelId) {
  const bar = document.getElementById("topbar");
  bar.classList.remove("scrolled");
  if (_titleObserver) _titleObserver.disconnect();
  const title = document.querySelector(`#${panelId} .panel-title`);
  if (!title || !("IntersectionObserver" in window)) return;
  _titleObserver = new IntersectionObserver(([e]) => bar.classList.toggle("scrolled", !e.isIntersecting),
    { rootMargin: "-56px 0px 0px 0px" });
  _titleObserver.observe(title);
}

// ── History: the phone's back gesture/button moves between screens ──
let _restoring = false;
let _navDepth = 0;

function viewHash(state) {
  if (state.view === "device") return `#device/${state.id}`;
  if (state.view === "alt") return `#alternatives/${state.id}`;
  if (state.view === "journey") return `#switch-plan/${state.id}`;
  if (state.view === "compare") return "#compare";
  if (state.view === "scrap") return "#ban-check";
  if (state.view === "plan") return "#plan";
  if (state.view === "shared") return `#${state.type || "car"}?${state.q}`;
  return location.pathname;
}

// Some hosts (sandboxed frames) refuse history changes: the app still works, without the back gesture.
function histSet(kind, state, url) {
  try { history[kind](state, "", url); } catch (e) { try { history[kind](state, ""); } catch (e2) { /* no history */ } }
}

function pushView(state) {
  if (_restoring) return;
  const cur = history.state;
  if (cur && cur.view === state.view && cur.id === state.id && cur.q === state.q) return;
  if (!cur) { histSet("replaceState", state, viewHash(state)); return; }
  histSet("pushState", state, viewHash(state));
  _navDepth++;
}

async function routeTo(state) {
  _restoring = true;
  try {
    if (state.view === "device" && state.id) await selectDevice(state.id);
    else if (state.view === "alt" && state.id) await openAlternatives(state.id);
    else if (state.view === "journey" && state.id) await openJourney(state.id);
    else if (state.view === "shared") await openShared(state);
    else if (state.view === "snap") {
      const snap = window.BETA_SHARE ? await window.BETA_SHARE.load(state.id).catch(() => null) : null;
      if (snap) await openShared({ view: "shared", type: snap.type, q: snap.q }); else await goHome();
    }
    else if (state.view === "compare") await openCompare();
    else if (state.view === "scrap") await openScrappage();
    else if (state.view === "plan") await openPlan();
    else await goHome();
  } finally {
    _restoring = false;
  }
}

window.addEventListener("popstate", (e) => {
  if (!document.getElementById("modal-overlay").classList.contains("modal-hidden")) closeAddModal();
  _navDepth = Math.max(0, _navDepth - 1);
  routeTo(e.state || stateFromUrl());   // no state = a link or typed #hash
});

function goBack() {
  if (_navDepth > 0) history.back();
  else goHome();
}

function stateFromUrl() {
  const h = location.hash.replace(/^#/, "");
  if (h.startsWith("device/")) return { view: "device", id: h.slice(7) };
  if (h.startsWith("alternatives/")) return { view: "alt", id: h.slice(13) };
  if (h.startsWith("switch-plan/")) return { view: "journey", id: h.slice(12) };
  if (h === "compare") return { view: "compare" };
  if (h === "ban-check") return { view: "scrap" };
  if (h === "plan") return { view: "plan" };
  if (/^s-[A-Za-z0-9]+$/.test(h)) return { view: "snap", id: h.slice(2) };
  const m = h.match(/^(car|phone)\?(.+)$/);
  if (m) return { view: "shared", type: m[1], q: m[2] };
  const q = new URLSearchParams(location.search);
  if (q.get("view") === "compare") return { view: "compare" };
  return { view: "home" };
}

// ── Offline ────────────────────────────────────────────────────────
function setOffline(off) {
  document.getElementById("offline-banner").style.display = off ? "" : "none";
}
window.addEventListener("online", () => setOffline(false));
window.addEventListener("offline", () => setOffline(true));

function destroyCharts() {
  if (_chart) { _chart.destroy(); _chart = null; }
  if (_compareChart) { _compareChart.destroy(); _compareChart = null; }
  if (typeof _planChart !== "undefined" && _planChart) { _planChart.destroy(); _planChart = null; }
  if (typeof _accuracyChart !== "undefined" && _accuracyChart) { _accuracyChart.destroy(); _accuracyChart = null; }
  if (typeof _altChart !== "undefined" && _altChart) { _altChart.destroy(); _altChart = null; }
}

document.addEventListener("DOMContentLoaded", async () => {
  syncThemeUi();
  setOffline(!navigator.onLine);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAddModal(); });
  const start = stateFromUrl();
  const wantsAdd = new URLSearchParams(location.search).get("action") === "add";  // home-screen shortcut
  histSet("replaceState", start, viewHash(start));
  if (window.BETA_STORE) {
    try { Devices._mem = await window.BETA_STORE.load(); Devices.remote = window.BETA_STORE; }
    catch (e) { /* keep this browser's list */ }
  }
  await importServerDevices();
  await routeTo(start);
  if (wantsAdd) openAddModal();
  // Installable app: cache the app files so it opens offline.
  if (!window.PY_API && "serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
});

// ── Sidebar ────────────────────────────────────────────────────────
async function loadDevices() {
  _allDevices = Devices.all();
  renderSidebar(_allDevices);
  return _allDevices;
}

function renderSidebar(devices) {
  const list = document.getElementById("device-list");
  if (!devices.length) {
    list.innerHTML = `<div class="device-list-empty">No devices yet.<br>Add one to get started.</div>`;
    return;
  }
  list.innerHTML = devices.map(d => {
    const v = d.analysis_cache ? verdictSummary(d.analysis_cache.result) : null;
    const selected = d.id === _activeDeviceId ? " selected" : "";
    return `
      <button class="device-card${selected}" onclick="selectDevice('${d.id}')" data-id="${d.id}" title="${esc(deviceName(d))}">
        <span class="device-card-icon">${deviceIcon(d.device_type)}</span>
        <span class="device-card-info">
          <span class="device-card-name">${esc(deviceName(d))}</span>
          <span class="device-card-meta ${v ? v.cls : ""}">${v ? esc(v.short) : "Not analysed yet"}</span>
        </span>
      </button>`;
  }).join("");
}

// ── Verdict summaries (shared by sidebar & home cards) ─────────────
function verdictSummary(result) {
  if (!result) return null;
  const d = result.decision;
  if (d) {
    if (d.verdict === "replace_now") {
      const why = d.reason === "end_of_life" ? "end of life" : "cheaper to switch";
      return { cls: "sell", short: "Replace now", long: `Replace now · ${why}` };
    }
    if (d.sell_in_years != null) {
      return { cls: "keep", short: `Keep ~${plural(d.sell_in_years, "yr")}`,
               long: `Keep ~${plural(d.sell_in_years, "year")}, then replace · ${fmtL(d.current_cost_per_year)}/yr` };
    }
    return { cls: "keep", short: "Keep it", long: `Keep it · ${fmtL(d.current_cost_per_year)}/yr` };
  }
  if (result.device && result.device.is_owned === undefined) {
    // Cached by an older version of the app: still show something useful.
    return { cls: "", short: "Open to refresh", long: "Saved with an older version · open to refresh" };
  }
  return { cls: "plan", short: `Best kept ~${result.optimal_hold_year} yrs`,
           long: `Best kept ~${plural(result.optimal_hold_year, "year")} · ${fmtL(result.optimal_euac)}/yr` };
}

function costPerYear(result) {
  if (!result) return null;
  return result.decision ? result.decision.current_cost_per_year : result.optimal_euac;
}

// ── Home ───────────────────────────────────────────────────────────
let _homeFilter = localStorage.getItem("homeFilter") || "all";
let _homeSel = [];

async function goHome() {
  pushView({ view: "home" });
  restoreOwnAssumptions();
  _activeDeviceId = null;
  _activeDevice = null;
  destroyCharts();
  showPanel("home-panel", "home");
  await renderHome();
}

function setHomeFilter(f) {
  _homeFilter = f;
  try { localStorage.setItem("homeFilter", f); } catch (e) {}
  _homeSel = [];
  renderHome();
}

function toggleHomeSel(id, cb) {
  const dev = _allDevices.find(d => d.id === id);
  if (cb.checked) {
    // Only devices of the same kind can be compared.
    const first = _allDevices.find(d => d.id === _homeSel[0]);
    if (first && first.device_type !== dev.device_type) _homeSel = [];
    _homeSel.push(id);
  } else {
    _homeSel = _homeSel.filter(x => x !== id);
  }
  document.querySelectorAll(".home-card[data-id]").forEach(c => {
    const on = _homeSel.includes(c.dataset.id);
    c.classList.toggle("selected", on);
    const box = c.querySelector(".hc-check");
    if (box) box.checked = on;
  });
  updateCompareBar();
}

function updateCompareBar() {
  const bar = document.getElementById("home-compare-bar");
  if (!bar) return;
  bar.innerHTML = _homeSel.length >= 2
    ? `<button class="btn-primary" onclick="openCompare(_homeSel.slice())">⇄ Compare ${_homeSel.length}</button>`
    : (_homeSel.length === 1 ? `<span class="hint-inline">Tick one more of the same kind</span>` : "");
}

async function renderHome() {
  let devices;
  try {
    devices = await loadDevices();
  } catch (e) {
    document.getElementById("home-stats").innerHTML = "";
    document.getElementById("home-toolbar").innerHTML = "";
    document.getElementById("home-cards").innerHTML = `
      <div class="welcome-card">
        <div class="welcome-icon">📡</div>
        <h3>Can't load your devices</h3>
        <p>${esc(e.message)} Check your connection and try again.</p>
        <button class="btn-primary" onclick="goHome()">Try again</button>
      </div>`;
    return;
  }
  const results = devices.map(d => d.analysis_cache && d.analysis_cache.result).filter(Boolean);
  const worth = results.reduce((s, r) => s + (r.device ? r.device.market_value_now || 0 : 0), 0);
  const attention = results.filter(r => r.decision && r.decision.verdict === "replace_now").length;

  const stat = (label, value, note, cls) =>
    `<div class="stat-card ${cls || ""}"><div class="stat-label">${label}</div><div class="stat-value">${value}</div>${note ? `<div class="stat-note">${note}</div>` : ""}</div>`;
  document.getElementById("home-stats").innerHTML = devices.length ? (
    stat("Devices", devices.length,
      `${plural(devices.filter(d => d.device_type === "car").length, "car")} · ${plural(devices.filter(d => d.device_type === "phone").length, "phone")}`) +
    stat("Worth today", results.length ? fmtL(worth) : "—", results.length ? "estimated resale, all devices" : "open a device to estimate") +
    stat("Need attention", attention, attention ? "worth replacing now" : "nothing to replace yet", attention ? "warn" : "")
  ) : "";

  const types = new Set(devices.map(d => d.device_type));
  const chip = (f, label) => `<button class="filter-btn ${_homeFilter === f ? "active" : ""}" onclick="setHomeFilter('${f}')">${label}</button>`;
  document.getElementById("home-toolbar").innerHTML = types.size > 1
    ? `<div class="home-filters">${chip("all", "All")}${chip("car", "🚗 Cars")}${chip("phone", "📱 Phones")}</div><span id="home-compare-bar"></span>`
    : `<span></span><span id="home-compare-bar"></span>`;
  document.getElementById("home-compare-hint").style.display = devices.length >= 2 ? "" : "none";

  if (!devices.length) {
    document.getElementById("home-cards").innerHTML = `
      <div class="welcome-card">
        <div class="welcome-icon">🚗📱</div>
        <h3>Should you keep it or replace it?</h3>
        <p>Add a car or phone you own. We'll estimate what it's worth, what it costs you each year,
           and whether replacing it would save money.</p>
        <button class="btn-primary" onclick="openAddModal()">+ Add your first device</button>
      </div>`;
    return;
  }

  const shown = _homeFilter === "all" ? devices : devices.filter(d => d.device_type === _homeFilter);

  // "Lowest cost" badge: only among devices of the same kind.
  const bestIds = new Set();
  ["car", "phone"].forEach(t => {
    const same = shown.filter(d => d.device_type === t && d.analysis_cache && costPerYear(d.analysis_cache.result) != null);
    if (same.length >= 2) {
      bestIds.add(same.reduce((a, b) => costPerYear(b.analysis_cache.result) < costPerYear(a.analysis_cache.result) ? b : a).id);
    }
  });

  document.getElementById("home-cards").innerHTML = shown.map(d => {
    const a = d.analysis_cache;
    const v = a ? verdictSummary(a.result) : null;
    const f = d.fields || {};
    const age = parseFloat(f.current_age_years || 0);
    const meta = [cap(d.device_type), age > 0 ? `${age} yr${age === 1 ? "" : "s"} old` : "new",
                  d.device_type === "car" && f.city ? cap(String(f.city)) : ""].filter(Boolean).join(" · ");
    const summary = v
      ? `<div class="hc-summary"><span class="verdict-pill ${v.cls}">${esc(v.long)}</span></div>`
      : `<div class="hc-summary muted">Open to see the advice</div>`;
    const checked = _homeSel.includes(d.id) ? "checked" : "";
    const badge = bestIds.has(d.id)
      ? `<span class="best-badge" title="Lowest cost per year among your ${d.device_type}s">★ Lowest cost ${d.device_type}</span>` : "";
    return `<div class="home-card${checked ? " selected" : ""}" data-id="${d.id}" onclick="selectDevice('${d.id}')" tabindex="0"
                 onkeydown="if(event.key==='Enter')selectDevice('${d.id}')">
      <input type="checkbox" class="hc-check" ${checked} aria-label="Select ${esc(deviceName(d))} to compare"
             onclick="event.stopPropagation(); toggleHomeSel('${d.id}', this)" />
      <div class="hc-top"><span class="hc-icon">${deviceIcon(d.device_type)}</span>
        <div><div class="hc-name">${esc(deviceName(d))}</div>
        <div class="hc-meta">${esc(meta)}</div></div></div>
      ${summary}${badge}</div>`;
  }).join("") + `<button class="home-card add" onclick="openAddModal()"><span>＋</span> Add device</button>`;
  updateCompareBar();
}

// ── Device detail ──────────────────────────────────────────────────
async function selectDevice(id) {
  const device = Devices.get(id);
  if (!device) return goHome();
  pushView({ view: "device", id });
  await showDevice(device);
}

// A shared link (#car?b=…&m=…): the same page, worked out from the link, saved nowhere until you save it.
async function openShared(state) {
  const rec = recordFromShare(state.type || "car", state.q);
  if (!rec) return goHome();
  pushView(state);
  // Use the sender's assumptions while viewing their link, without touching this visitor's own.
  if (rec.fields.assumptions) {
    if (!_assumeOwn) _assumeOwn = _assume;
    _assume = Object.assign({}, rec.fields.assumptions);
  }
  await showDevice(rec);
}

let _assumeOwn = null;
function restoreOwnAssumptions() {
  if (_assumeOwn) { _assume = _assumeOwn; _assumeOwn = null; }
}

async function showDevice(device) {
  if (!device.shared) restoreOwnAssumptions();
  const id = device.id;
  _activeDeviceId = id;
  _activeDevice = device;
  _lastResult = null;
  _depYear = 0;
  destroyCharts();
  if (!_allDevices.length) await loadDevices(); else renderSidebar(_allDevices);

  showPanel("device-panel", null);
  const f = device.fields || {};
  const age = parseFloat(f.current_age_years || 0);
  document.getElementById("device-title").textContent = `${deviceIcon(device.device_type)} ${deviceName(device)}`;
  setTopTitle(deviceName(device));
  document.getElementById("device-subtitle").textContent = [
    cap(device.device_type),
    age > 0 ? `${age} year${age === 1 ? "" : "s"} old` : "brand new",
    device.device_type === "car" && f.fuel_type ? cap(f.fuel_type) : "",
    device.device_type === "car" && f.city ? cap(String(f.city)) : "",
  ].filter(Boolean).join(" · ");
  document.getElementById("delete-btn").onclick = () => deleteDevice(id);
  document.getElementById("delete-btn").style.display = device.shared ? "none" : "";
  document.getElementById("share-btn").onclick = shareDevice;
  document.getElementById("shared-banner").style.display = device.shared ? "" : "none";
  document.getElementById("headline-card").innerHTML = `<div class="skeleton">Working it out…</div>`;

  await setupLiveControls(device);
  await liveUpdate();
}

// ── Live what-if controls ──────────────────────────────────────────
let _liveTimer = null;

async function setupLiveControls(device) {
  const f = device.fields || {};
  const isCar = device.device_type === "car";
  const owned = parseFloat(f.current_age_years || 0) > 0;

  document.querySelectorAll("#device-controls .car-only").forEach(el => { el.style.display = isCar ? "" : "none"; });
  document.querySelectorAll("#device-controls .owned-only").forEach(el => { el.style.display = owned ? "" : "none"; });
  document.getElementById("dep-section").style.display = isCar ? "" : "none";
  document.getElementById("dev-assumptions").style.display = isCar ? "" : "none";
  if (isCar) renderAssumptions_(() => { markDirty(true); scheduleLive(); });

  if (isCar) {
    const ref = await referenceData();
    const cur = String(f.city || "Delhi").toLowerCase();
    const cities = ref.cities.slice().sort();
    if (!cities.some(c => c.toLowerCase() === cur)) cities.unshift(cap(cur));
    document.getElementById("ctl-city").innerHTML = cities.map(c =>
      `<option value="${esc(c)}" ${c.toLowerCase() === cur ? "selected" : ""}>${esc(c)}</option>`).join("");
  }

  // Replacement options: a new one of the same model, or another saved device of the same kind.
  const others = _allDevices.filter(d => d.id !== device.id && d.device_type === device.device_type);
  document.getElementById("ctl-replacement").innerHTML =
    `<option value="">A new ${esc(deviceName(device))}</option>` +
    others.map(d => {
      const a = parseFloat((d.fields || {}).current_age_years || 0);
      return `<option value="${d.id}">${esc(deviceName(d))}${a > 0 ? ` (${a} yrs old)` : " (new)"}</option>`;
    }).join("");
  setVal("ctl-replacement", f.replacement_id || "");

  const km = f.monthly_km || 1000;
  setVal("km-slider", km);
  document.getElementById("km-label").textContent = km;
  setVal("ctl-km", f.current_km > 0 ? f.current_km : "");
  setVal("ctl-fuel", f.fuel_type || "petrol");
  setVal("ctl-owners", String(f.num_owners || 1));
  const hy = (device.analysis_cache && device.analysis_cache.holding_years) || f.holding_years || 5;
  setVal("holding-slider", hy);
  document.getElementById("holding-label").textContent = hy;

  // Phones: fold the controls and the value explainer so the answer stays on screen.
  document.getElementById("device-controls").classList.toggle("collapsed", isMobile());
  document.getElementById("controls-toggle").setAttribute("aria-expanded", String(!isMobile()));
  document.getElementById("dep-section").open = !isMobile();
  const working = document.getElementById("device-working");
  working.open = false;
  working.ontoggle = () => { if (working.open && _lastResult) switchChart(_activeChartTab); };
  updateControlsSummary();

  const onChange = () => { markDirty(true); updateControlsSummary(); scheduleLive(); };
  document.getElementById("holding-slider").oninput = (e) => { document.getElementById("holding-label").textContent = e.target.value; onChange(); };
  document.getElementById("km-slider").oninput = (e) => { document.getElementById("km-label").textContent = e.target.value; onChange(); };
  document.getElementById("ctl-km").oninput = onChange;
  ["ctl-city", "ctl-fuel", "ctl-owners", "ctl-replacement"].forEach(cid => { document.getElementById(cid).onchange = onChange; });
  document.getElementById("analyse-btn").onclick = saveLive;
  markDirty(!device.analysis_cache);
}

// ── Shareable links ────────────────────────────────────────────────
// Everything needed to redo the sum goes in the link (after the #, so it never reaches the server).
// No name, no account: just the car's details and the plan.
const SHARE_KEYS = {
  brand: "b", model: "m", variant: "v", current_age_years: "a", purchase_price: "p",
  original_ex_showroom: "o", fuel_type: "f", transmission: "t", city: "c", current_km: "k",
  monthly_km: "mk", num_owners: "n", holding_years: "h", mileage_kmpl: "ml", state: "st",
  compute_on_road: "cr", monthly_plan: "mp", accessories_per_year: "ac", storage_gb: "gb",
};
const SHARE_NUM = new Set(["current_age_years", "purchase_price", "original_ex_showroom", "current_km",
  "monthly_km", "num_owners", "holding_years", "mileage_kmpl", "monthly_plan", "accessories_per_year", "storage_gb"]);

function shareQuery(payload) {
  const q = new URLSearchParams();
  for (const [k, short] of Object.entries(SHARE_KEYS)) {
    const v = payload[k];
    if (v === undefined || v === null || v === "" || (SHARE_NUM.has(k) && !(Number(v) > 0) && k !== "current_age_years")) continue;
    q.set(short, String(v));
  }
  const a = payload.assumptions;
  if (a && Object.keys(a).length) q.set("x", JSON.stringify(a));
  return q.toString();
}

function recordFromShare(type, query) {
  const q = new URLSearchParams(query);
  const fields = {};
  for (const [k, short] of Object.entries(SHARE_KEYS)) {
    const v = q.get(short);
    if (v === null || v === "") continue;
    fields[k] = SHARE_NUM.has(k) ? parseFloat(v) : v.slice(0, 80);
  }
  if (!fields.brand || !fields.model || !(fields.purchase_price > 0)) return null;
  const brand = fields.brand, model = fields.model;
  delete fields.brand; delete fields.model;
  if (q.get("x")) {
    try { const a = JSON.parse(q.get("x")); if (a && typeof a === "object") fields.assumptions = a; } catch (e) {}
  }
  return { id: "shared", shared: true, device_type: type === "phone" ? "phone" : "car", brand, model,
           added_at: null, fields, analysis_cache: null };
}

function shareText(dev) {
  const v = verdictSummary(_lastResult);
  const age = parseFloat((dev.fields || {}).current_age_years || 0);
  const what = age > 0 ? `my ${dev.device_type === "car" ? THIS_YEAR - Math.round(age) + " " : ""}${deviceName(dev)}`
                       : `a new ${deviceName(dev)}`;
  return `${age > 0 ? "Keep or sell" : "Worth buying"} ${what}? ${v ? v.long + ". " : ""}See how it's worked out:`;
}

async function shareDevice() {
  const d = _activeDevice;
  if (!d) return;
  const payload = currentControlPayload();
  if (_assume && Object.keys(_assume).length && d.device_type === "car") payload.assumptions = _assume;
  else delete payload.assumptions;
  const text = shareText(d);
  let url = `${location.origin}${location.pathname}#${d.device_type}?${shareQuery(payload)}`;
  if (window.BETA_SHARE) {
    try { url = await window.BETA_SHARE.save({ type: d.device_type, q: shareQuery(payload) }); }
    catch (e) { return uiAlert("Couldn't make a link", e.message); }
  }
  if (navigator.share && isMobile()) {
    try { await navigator.share({ title: deviceName(d), text, url }); return; }
    catch (e) { if (e && e.name === "AbortError") return; }
  }
  openShareSheet(url, text);
}

function openShareSheet(url, text) {
  const box = document.getElementById("share-sheet");
  box.querySelector("#share-url").value = url;
  box.querySelector("#share-wa").href = "https://wa.me/?text=" + encodeURIComponent(`${text} ${url}`);
  box.querySelector("#share-copy").textContent = "Copy link";
  box.style.display = "";
}
function closeShareSheet() { document.getElementById("share-sheet").style.display = "none"; }
async function copyShareLink() {
  const inp = document.getElementById("share-url");
  try { await navigator.clipboard.writeText(inp.value); }
  catch (e) { inp.select(); document.execCommand && document.execCommand("copy"); }
  document.getElementById("share-copy").textContent = "Copied ✓";
}

function toggleControls() {
  const card = document.getElementById("device-controls");
  const collapsed = card.classList.toggle("collapsed");
  document.getElementById("controls-toggle").setAttribute("aria-expanded", String(!collapsed));
}

function updateControlsSummary() {
  if (!_activeDevice) return;
  const parts = [`Keep ${document.getElementById("holding-slider").value} more yrs`];
  if (_activeDevice.device_type === "car") {
    parts.push(`${Number(document.getElementById("km-slider").value).toLocaleString("en-IN")} km/mo`);
    parts.push(document.getElementById("ctl-city").value || "");
  }
  document.getElementById("controls-summary").textContent = parts.filter(Boolean).join(" · ");
}

function markDirty(dirty) {
  _dirty = dirty;
  // Phones: unsaved changes get a save bar pinned above the tab bar.
  document.body.classList.toggle("has-unsaved", dirty && !!_activeDevice && !!_activeDevice.analysis_cache);
  const btn = document.getElementById("analyse-btn");
  btn.disabled = !dirty;
  btn.textContent = _activeDevice && _activeDevice.shared ? "Save to my list" : dirty ? "Save changes" : "Saved ✓";
  document.getElementById("unsaved-note").textContent = dirty
    ? (_activeDevice && _activeDevice.analysis_cache ? "You have unsaved changes." : "Save to show this advice on your dashboard.")
    : "";
}

function setVal(id, v) { const el = document.getElementById(id); if (el) el.value = v; }

function currentControlPayload() {
  const d = _activeDevice;
  const payload = Object.assign({}, d.fields, {
    device_type: d.device_type, brand: d.brand, model: d.model,
    holding_years: parseInt(document.getElementById("holding-slider").value, 10),
  });
  if (d.device_type === "car") {
    payload.monthly_km = parseFloat(document.getElementById("km-slider").value);
    payload.city = document.getElementById("ctl-city").value;
    payload.fuel_type = document.getElementById("ctl-fuel").value;
    payload.num_owners = parseInt(document.getElementById("ctl-owners").value, 10);
    const km = parseFloat(document.getElementById("ctl-km").value);
    payload.current_km = km > 0 ? km : 0;
  }
  const rep = document.getElementById("ctl-replacement").value;
  payload.replacement_id = rep || "";
  if (d.device_type === "car") { payload.assumptions = _assume; payload.with_range = true; }
  return payload;
}

function scheduleLive() {
  clearTimeout(_liveTimer);
  document.getElementById("live-dot").classList.add("busy");
  document.getElementById("live-text").textContent = "Updating…";
  _liveTimer = setTimeout(liveUpdate, 220);
}

let _liveSeq = 0;
async function liveUpdate() {
  if (!_activeDevice) return;
  const seq = ++_liveSeq;
  const payload = currentControlPayload();
  const banner = document.getElementById("error-banner");
  try {
    const [result, resale] = await Promise.all([
      api("/api/device/tco", withReplacement(payload)),
      _activeDevice.device_type === "car" ? api("/api/resale", payload) : Promise.resolve(null),
    ]);
    if (seq !== _liveSeq) return;  // a newer update superseded this one
    banner.style.display = "none";
    renderAnalysisResults(result);
    if (resale) renderDepExplainer(resale, result);
  } catch (e) {
    if (seq !== _liveSeq) return;
    banner.textContent = `Couldn't calculate: ${e.message}`;
    banner.style.display = "";
  } finally {
    if (seq === _liveSeq) {
      document.getElementById("live-dot").classList.remove("busy");
      document.getElementById("live-text").textContent = "Updates as you change things";
    }
  }
}

async function saveLive() {
  if (!_activeDevice) return;
  if (_activeDevice.shared) return saveShared();
  const btn = document.getElementById("analyse-btn");
  btn.textContent = "Saving…"; btn.disabled = true;
  try {
    const payload = currentControlPayload();
    const result = await api("/api/device/tco", withReplacement(Object.assign({}, payload, { with_range: false })));
    const fields = {};
    for (const k of Object.keys(payload)) if (!["device_type", "brand", "model", "id", "with_range"].includes(k)) fields[k] = payload[k];
    Devices.update(_activeDevice.id, fields);
    Devices.saveAnalysis(_activeDevice.id, payload.holding_years, result);
    _activeDevice.fields = Object.assign({}, _activeDevice.fields, payload);
    _activeDevice.analysis_cache = { holding_years: payload.holding_years, result };
    await loadDevices();
    markDirty(false);
  } catch (e) {
    uiAlert("Couldn't save: " + e.message);
    markDirty(true);
  }
}

// Keep a shared result: it becomes one of this visitor's own devices.
async function saveShared() {
  const payload = currentControlPayload();
  try {
    const result = await api("/api/device/tco", withReplacement(Object.assign({}, payload, { with_range: false })));
    const fields = {};
    for (const k of Object.keys(payload)) if (!["device_type", "brand", "model", "id", "with_range", "replacement_id"].includes(k)) fields[k] = payload[k];
    const dev = Devices.add(_activeDevice.device_type, _activeDevice.brand, _activeDevice.model, fields);
    Devices.saveAnalysis(dev.id, payload.holding_years, result);
    await loadDevices();
    histSet("replaceState", { view: "device", id: dev.id }, `#device/${dev.id}`);
    _restoring = true;
    try { await showDevice(Devices.get(dev.id)); } finally { _restoring = false; }
  } catch (e) {
    uiAlert("Couldn't save: " + e.message);
  }
}

// ── Depreciation explainer (cars) ──────────────────────────────────
let _depYear = 0;     // 0 = today; N = N years from now
let _depYearTimer = null;

function renderDepExplainer(resale, tco) {
  const el = document.getElementById("dep-explainer");
  if (!resale || !resale.tier_rates) { el.innerHTML = ""; return; }
  const maxYear = (tco && tco.year_by_year) ? tco.year_by_year.length : 8;
  if (_depYear > maxYear) _depYear = 0;
  const r = resale.tier_rates;
  const pct = (x) => Math.round(x * 100) + "%";
  const label = (y) => y === 0 ? "today" : `in ${yearOf(y)}`;

  el.innerHTML = `
    <div class="dep-line">
      <span>Brand tier:</span>
      <span class="dep-tier-badge">${esc(resale.brand_tier)}</span>
      <span class="dep-rates">
        <span class="dep-rate">Yr 1 <b>−${pct(r.year_1)}</b></span>
        <span class="dep-rate">Yr 2–3 <b>−${pct(r.year_2_3)}/yr</b></span>
        <span class="dep-rate">Yr 4–7 <b>−${pct(r.year_4_7)}/yr</b></span>
        <span class="dep-rate">Yr 8+ <b>−${pct(r.year_8_plus)}/yr</b></span>
      </span>
    </div>
    <div class="dep-year-row">
      <label for="dep-year-slider">Show the value <strong id="dep-year-label">${label(_depYear)}</strong></label>
      <input type="range" id="dep-year-slider" min="0" max="${maxYear}" step="1" value="${_depYear}" />
    </div>
    <div id="dep-factors-box"></div>`;

  document.getElementById("dep-year-slider").oninput = (e) => {
    _depYear = parseInt(e.target.value, 10);
    document.getElementById("dep-year-label").textContent = label(_depYear);
    clearTimeout(_depYearTimer);
    _depYearTimer = setTimeout(recomputeDepAtYear, 200);
  };

  renderDepFactors(resale, 0);
  if (_depYear > 0) recomputeDepAtYear();
}

function renderDepFactors(resale, year) {
  const box = document.getElementById("dep-factors-box");
  if (!box) return;
  const fac = resale.factors;
  const factorChip = (label, v, tip) => {
    const cls = Math.abs(v - 1) < 0.005 ? "neutral" : (v < 1 ? "down" : "up");
    return `<span class="dep-factor ${cls}" title="${esc(tip)}">${label}<b>×${v.toFixed(2)}</b></span>`;
  };
  const when = year === 0 ? "Today" : `In ${yearOf(year)}`;
  const kmNote = resale.km_estimated && year === 0
    ? ` <span class="hint-inline">(assumes ~${Math.round(resale.km_used).toLocaleString("en-IN")} km: enter the odometer above for accuracy)</span>` : "";
  box.innerHTML = `
    <div>That base value is adjusted by:</div>
    <div class="dep-factors">
      ${factorChip("Kilometres", fac.km_adjustment, "More km than usual lowers value; fewer raises it.")}
      <span class="dep-op">×</span>
      ${factorChip("Ban cliff", fac.india_cliff, "NCR diesel 10-yr / petrol 15-yr bans and the 15-yr re-registration rule.")}
      <span class="dep-op">×</span>
      ${factorChip("Ownership", fac.ownership, "Each previous owner lowers value.")}
      <span class="dep-op">×</span>
      ${factorChip("Condition", fac.condition, "Service history and accident record.")}
      <span class="dep-op">×</span>
      ${factorChip("Popularity", (fac.model_override * fac.brand_exit * fac.new_model_launch), "Models in demand hold value better; brands that left India lose it.")}
      <span class="dep-op">=</span>
      <span class="dep-factor ${fac.combined_multiplier < 1 ? 'down' : 'up'}">Combined<b>×${fac.combined_multiplier.toFixed(2)}</b></span>
    </div>
    <div class="dep-result">
      ${when} it keeps <b>${resale.retention_pct}%</b> of its price when new — worth about <b>${fmtL(resale.estimated_resale_value)}</b>.${kmNote}
      ${fac.india_cliff < 0.98 ? '<div class="hint-inline">⚠ A ban or re-registration cliff is pulling the value down.</div>' : ''}
    </div>`;
}

let _depReqSeq = 0;
async function recomputeDepAtYear() {
  if (!_activeDevice || _activeDevice.device_type !== "car" || !_lastResult) return;
  const reqYear = _depYear;
  const seq = ++_depReqSeq;
  const base = currentControlPayload();
  const annualKm = (parseFloat(base.monthly_km) || 1000) * 12;
  const startAge = parseFloat(_activeDevice.fields.current_age_years || 0);
  const startKm = base.current_km > 0 ? base.current_km : (_lastResult.device.current_km || 0);
  const payload = Object.assign({}, base, {
    current_age_years: startAge + reqYear,
    current_km: startKm + annualKm * reqYear,
  });
  try {
    const resale = await api("/api/resale", payload);
    if (seq !== _depReqSeq || reqYear !== _depYear) return;
    renderDepFactors(resale, reqYear);
  } catch (e) { /* non-fatal */ }
}

// ── Render results ─────────────────────────────────────────────────
let _costMode = "year";

const COST_COLORS = {
  depreciation: "#c0744f", fuel: "#d6a25c", insurance: "#7f9b78", maintenance: "#c58a86",
  screen_repair_expected: "#c58a86", battery_replacement: "#d6a25c", plan: "#9a8c6a", accessories: "#7f9b78",
};
const ACCENT = "#c0744f";
const SAGE = "#7f9b78";
const BAND_FILL = "rgba(192,116,79,0.12)";
const COST_LABELS = {
  depreciation: "Value lost", fuel: "Fuel", insurance: "Insurance", maintenance: "Maintenance",
  screen_repair_expected: "Screen repairs", battery_replacement: "Battery", plan: "Mobile plan", accessories: "Accessories",
};

// Low–high of a scenario figure. For a car you own, "good" resale also raises what it's worth today,
// so the good case isn't always the cheaper one: sort instead of trusting the labels.
function scenarioSpan(result, key) {
  const sc = result.range && result.range.scenarios;
  if (!sc) return null;
  const vals = ["good", "likely", "bad"].map(k => sc[k] && sc[k][key]).filter(v => v != null);
  if (vals.length < 2) return null;
  return { low: Math.min(...vals), high: Math.max(...vals), likely: sc.likely[key] };
}
const spanText = (sp, f = fmtL) => sp && Math.round(sp.low) !== Math.round(sp.high) ? `${f(sp.low)} – ${f(sp.high)}` : "";
const perMonth = (n) => `${fmtL(n / 12)}<small>/month</small>`;

function verdictTiles(tiles) {
  return `<div class="verdict-tiles">${tiles.map(t => `
    <div class="vt${t.main ? " main" : ""}">
      <div class="vt-label">${t.label}${t.tip ? ` <span class="info" tabindex="0" data-tip="${esc(t.tip)}">ⓘ</span>` : ""}</div>
      <div class="vt-value">${t.value}</div>
      ${t.note ? `<div class="vt-note">${t.note}</div>` : ""}
    </div>`).join("")}</div>`;
}

// The one-screen answer: the verdict, what it's worth if you sell today, and what keeping it costs a month.
function headlineHTML(result, opts = {}) {
  const d = result.decision;
  const dev = result.device;
  const name = deviceName(dev);
  const rule = dev.end_of_life_rule;
  const isCar = dev.device_type === "car";
  const plan = result.holding_years;
  const eolLine = rule && !dev.past_end_of_life
    ? `<div class="headline-eol">Useful life: about ${plural(dev.life_years, "more year")} (until ~${yearOf(dev.life_years)}) · ${esc(rule)}</div>` : "";

  if (d) {
    const rep = esc(d.replacement.label);
    const save = Math.abs(d.yearly_saving_by_keeping);
    const sellNow = scenarioSpan(result, "upfront");
    const keepMonth = scenarioSpan(result, "per_month");
    const tiles = [
      { label: "If you sell today", value: fmtL(dev.market_value_now), main: true,
        note: sellNow ? `likely ${spanText(sellNow)}` : (dev.km_estimated ? `assumes ~${Math.round(dev.current_km / 1000)}K km` : "estimated"),
        tip: `What a buyer or dealer would likely pay you: the dealer's asking price for a car like this, less ${Math.round((result.assumptions && result.assumptions.sell_discount != null ? result.assumptions.sell_discount : 0.12) * 100)}% (selling below their price).` +
             (dev.km_estimated ? " The odometer is estimated; enter it under Adjust the details." : "") },
      { label: d.verdict === "replace_now" ? "Keeping it would cost" : "Keeping it costs",
        value: keepMonth ? `${fmtL(keepMonth.likely)}<small>/month</small>` : perMonth(d.current_cost_per_year),
        note: keepMonth ? `${spanText(keepMonth)} · next ${plural(plan, "yr")}, all-in` : "all-in",
        tip: "Value it loses + fuel + insurance + servicing, as a monthly average. Not counting what you already lost." },
      { label: `${cap(rep)}`, value: perMonth(d.replacement_cost_per_year),
        note: d.replacement.price ? `${fmtL(d.replacement.price)} to buy · best kept ~${plural(d.replacement_best_hold, "yr")}` : "all-in",
        tip: "Average monthly cost of owning the replacement for its cheapest holding period, in today's rupees." },
    ];
    let badge = "OUR ADVICE", main, sub = "", note, cls = "keep";
    if (d.reason === "end_of_life") {
      cls = "sell"; badge = "TIME TO REPLACE"; main = "Sell it now";
      note = `It's past the end of its useful life (${esc(rule || "end of life")}). Every month you wait it's worth less.`;
    } else if (d.verdict === "replace_now") {
      cls = "sell"; main = "Sell it now";
      sub = `and switch to ${rep}`;
      note = `Keeping it costs more each year than ${rep} would: switching saves you about <b>${fmtL(save)} a year</b>.`;
    } else if (d.sell_in_years != null) {
      main = `Keep it ~${plural(d.sell_in_years, "more year")}`;
      sub = `then sell, around ${yearOf(d.sell_in_years)}`;
      note = `Right now it's cheaper to keep than ${rep}. After about ${yearOf(d.sell_in_years)} repairs and fading value tip the balance.`;
    } else {
      main = "Keep it";
      sub = "for the rest of its useful life";
      note = `It's cheaper to keep than ${rep} all the way to the end of its life: about <b>${fmtL(save)} a year</b> less.`;
    }
    return `<div class="headline-card verdict ${cls}">
      <div class="headline-badge">${badge}</div>
      <div class="headline-main">${main}${sub ? ` <span class="headline-sub">${sub}</span>` : ""}</div>
      <div class="headline-note">${note}</div>
      ${verdictTiles(tiles)}
      ${eolLine}
    </div>`;
  }

  // Buying new: what it costs a month, all-in (the buyer view).
  const sc = result.range && result.range.scenarios;
  const s = result.summary || {};
  const months = plan * 12;
  const monthly = sc ? sc.likely.per_month : (s.plan_cost_per_year || result.optimal_euac) / 12;
  const span = scenarioSpan(result, "per_month");
  const lost = sc ? sc.likely.value_lost : s.total_depreciation;
  const running = sc ? sc.likely.running_costs : s.total_operating;
  const opt = result.optimal_hold_year;
  const tiles = [
    { label: "All-in, per month", value: `${fmtL(monthly)}<small>/month</small>`, main: true,
      note: span ? `likely ${spanText(span)}` : `over ${plural(plan, "year")}`,
      tip: "Value the car loses + fuel + insurance + servicing, spread over the years you keep it. Not an EMI: loan interest, parking and tolls are extra." },
    { label: dev.on_road_breakdown ? "On-road price" : "Price", value: fmtL(dev.purchase_price),
      note: dev.on_road_breakdown ? "ex-showroom + tax + registration + insurance" : "what you pay" },
    { label: `Worth after ${plural(plan, "year")}`, value: fmtL(s.final_resale_value),
      note: s.final_resale_value_band ? `likely ${fmtL(s.final_resale_value_band.low)} – ${fmtL(s.final_resale_value_band.high)}` : "" },
  ];
  let when;
  if (result.optimal_at_limit) when = `The longer you keep it, the cheaper each year gets: keeping it to the end of its life (~${plural(opt, "year")}) is cheapest.`;
  else when = `Cheapest if you keep it about ${plural(opt, "year")} (≈ ${fmtL(result.optimal_euac / 12)}/month).`;
  return `<div class="headline-card verdict buy">
    <div class="headline-badge">${isCar ? "BUYING" : "OWNING"} ${esc(name.toUpperCase())}${dev.current_age_years > 0 ? "" : " NEW"}</div>
    <div class="headline-main">${fmtL(monthly)} a month <span class="headline-sub">all-in, kept ${plural(plan, "year")}${isCar ? ` and driven ${Number(opts.km || 1000).toLocaleString("en-IN")} km a month` : ""}</span></div>
    <div class="headline-note">That's <b>${fmtL(lost / months)}</b> a month in value it loses and <b>${fmtL(running / months)}</b> in running costs. ${when}</div>
    ${verdictTiles(tiles)}
    ${eolLine}
  </div>`;
}

function renderAnalysisResults(result) {
  _lastResult = result;
  if (_activeDevice) renderScrappageBanner(_activeDevice);
  const dev = result.device;
  const s = result.summary || {};

  document.getElementById("headline-card").innerHTML = headlineHTML(result, { km: document.getElementById("km-slider").value });
  if (_activeDevice && result.decision) {
    const tk = _activeDevice.id + JSON.stringify(_activeDevice.fields) + JSON.stringify(_assume);
    if (tk !== _altTeaserKey) { _altTeaserKey = tk; renderAltTeaser(_activeDevice); }
  } else { _altTeaserKey = null; const t = document.getElementById("alt-teaser"); if (t) t.innerHTML = ""; }
  if (_activeDevice) {
    const jk = _activeDevice.id + JSON.stringify(_activeDevice.fields) + JSON.stringify(_assume);
    if (jk !== _jrTeaserKey) { _jrTeaserKey = jk; renderJourneyTeaser(_activeDevice); }
  }

  // Holding slider can't go past the device's life.
  const slider = document.getElementById("holding-slider");
  const maxPlan = Math.max(1, dev.life_years || 15);
  slider.max = maxPlan;
  document.getElementById("holding-max").textContent = maxPlan;
  if (parseInt(slider.value, 10) > maxPlan) {
    slider.value = maxPlan;
    document.getElementById("holding-label").textContent = maxPlan;
  }

  // Odometer estimate note
  if (dev.device_type === "car") {
    const kmInput = document.getElementById("ctl-km");
    kmInput.placeholder = dev.km_estimated ? `≈ ${Math.round(dev.current_km).toLocaleString("en-IN")} (estimated)` : "";
    document.getElementById("km-estimate-note").textContent = dev.km_estimated ? "estimated" : "";
  }

  // On-road waterfall
  const onroadSection = document.getElementById("onroad-section");
  if (dev.on_road_breakdown && dev.on_road_breakdown.length) {
    onroadSection.style.display = "";
    const total = dev.purchase_price;
    document.getElementById("onroad-waterfall").innerHTML =
      dev.on_road_breakdown.map(l => {
        const pct = Math.max(2, (l.amount / total) * 100);
        return `<div class="wf-row">
          <span class="wf-label">${esc(l.label)}</span>
          <span class="wf-bar-wrap"><span class="wf-bar" style="width:${pct}%"></span></span>
          <span class="wf-amt">${fmtL(l.amount)}</span></div>`;
      }).join("") +
      `<div class="wf-row wf-total"><span class="wf-label">On-road price</span><span class="wf-bar-wrap"></span>
        <span class="wf-amt">${fmtL(total)}</span></div>`;
  } else {
    onroadSection.style.display = "none";
  }

  // Key numbers
  const plan = result.holding_years;
  const cards = [
    { label: dev.on_road_breakdown ? "On-road price" : "Price paid", value: fmtL(dev.purchase_price) },
    { label: "Worth today", value: fmtL(dev.market_value_now),
      note: dev.km_estimated ? `assumes ~${Math.round(dev.current_km / 1000)}K km` : (dev.is_owned ? "estimated resale" : "what you pay") },
  ];
  if (dev.is_owned) {
    cards.push({ label: "Already lost", value: fmtL(s.already_lost),
      note: "past depreciation",
      tip: "Money already lost to depreciation. You can't get it back by keeping or selling, so it doesn't affect the advice." });
  }
  const rg = result.range && result.range.scenarios;
  cards.push({ label: `Keeping it ${plural(plan, "more year")}`, value: fmtL(s.plan_cost), accent: true,
    note: rg ? `range ${spanText(scenarioSpan(result, "total_cost")) || fmtL(s.plan_cost)} · then sell for ~${fmtL(s.final_resale_value)}`
             : `≈ ${fmtL(s.plan_cost_per_year)}/yr · then sell for ~${fmtL(s.final_resale_value)}`,
    tip: "Value lost plus running costs (fuel, insurance, maintenance) over your plan, as cash." });
  document.getElementById("summary-cards").innerHTML = cards.map(c => `
    <div class="stat-card${c.accent ? " accent" : ""}">
      <div class="stat-label">${c.label}${c.tip ? ` <span class="info" tabindex="0" data-tip="${esc(c.tip)}">ⓘ</span>` : ""}</div>
      <div class="stat-value">${c.value}</div>
      ${c.note ? `<div class="stat-note">${c.note}</div>` : ""}
    </div>`).join("");

  const devRange = document.getElementById("dev-range");
  if (rg) {
    const n = changedCount();
    devRange.innerHTML = `<p class="assume-intro">Keeping it ${plural(plan, "more year")} and then selling, as a range${n ? ` <span class="pill-changed">${n} changed</span>` : ""}:</p>` +
      rangesHTML(rg, result.range.scenarios.likely.years);
  } else {
    devRange.innerHTML = "";
  }
  renderBreakdownTable(result);
  renderAssumptions(result);
  attachTooltips();
  switchChart(_activeChartTab);
}

let _activeChartTab = localStorage.getItem("chartTab") || "resale";
const CHART_CAPTIONS = {
  resale: "What it's likely to be worth each year. The shaded band is the likely range.",
  cost: "Where the money goes each year: value lost plus running costs.",
  euac: "Average cost per year if you sell in that year (today's rupees). The lowest point is the cheapest time to sell.",
};

function switchChart(which) {
  _activeChartTab = which;
  try { localStorage.setItem("chartTab", which); } catch (e) {}
  document.querySelectorAll(".chart-tab").forEach(t => t.classList.toggle("active", t.dataset.chart === which));
  const tog = document.getElementById("cost-toggle");
  if (tog) tog.style.display = which === "cost" ? "inline-flex" : "none";
  document.getElementById("chart-caption").textContent = CHART_CAPTIONS[which] || "";
  if (!_lastResult) return;
  const w = document.getElementById("device-working");
  if (w && !w.open && document.getElementById("device-panel").style.display !== "none") return;  // drawn when opened
  const yby = _lastResult.year_by_year;
  if (which === "resale") renderResaleChart(yby);
  else if (which === "cost") renderCostChart(yby, _costMode);
  else renderEuacChart(_lastResult);
}

function bandArea(yby, key) {
  if (!yby.length || !yby[0][key]) return null;
  return { low: yby.map(r => r[key].low), high: yby.map(r => r[key].high) };
}

const yearLabels = (yby) => yby.map(r => String(yearOf(r.year)));

function renderResaleChart(yby) {
  const b = bandArea(yby, "resale_value_band");
  if (_chart) _chart.destroy();
  const datasets = [];
  if (b) {
    datasets.push(
      { label: "High estimate", data: b.high, borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: "+1", tension: 0.3 },
      { label: "Low estimate", data: b.low, borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: false, tension: 0.3 });
  }
  datasets.push({ label: "Worth", data: yby.map(r => r.resale_value), borderColor: ACCENT, backgroundColor: ACCENT,
    borderWidth: 2.5, pointRadius: 3, fill: false, tension: 0.3 });
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "line", data: { labels: yearLabels(yby), datasets }, options: lineOpts(),
  });
}

function renderCostChart(yby, mode) {
  const keys = Object.keys(yby[0].cost_breakdown || {}).filter(k => yby.some(r => (r.cost_breakdown[k] || 0) > 0));
  const cum = (arr) => arr.map((s => v => s += v)(0));
  const series = [{ key: "depreciation", data: yby.map(r => Math.max(r.depreciation_loss, 0)) }]
    .concat(keys.map(k => ({ key: k, data: yby.map(r => r.cost_breakdown[k] || 0) })));
  if (_chart) _chart.destroy();
  const grid = cssVar("--border");
  const text = cssVar("--text-muted");
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "bar",
    data: {
      labels: yearLabels(yby),
      datasets: series.map(s => ({
        label: COST_LABELS[s.key] || cap(s.key),
        data: mode === "cumulative" ? cum(s.data) : s.data,
        backgroundColor: COST_COLORS[s.key] || "#94a3b8",
        stack: "cost",
      })),
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: isMobile() ? 9 : 12, padding: isMobile() ? 8 : 10 } },
        tooltip: { callbacks: { label: c => ` ${c.dataset.label}: ${fmtL(c.parsed.y)}` } },
      },
      scales: {
        x: { stacked: true, ticks: xTicks(text), grid: { display: false } },
        y: { stacked: true, ticks: { callback: v => fmtL(v), font: { size: 11 }, color: text }, grid: { color: grid } },
      },
    },
  });
}

function renderEuacChart(result) {
  const yby = result.year_by_year;
  const opt = result.optimal_hold_year;
  const b = bandArea(yby, "euac_band");
  if (_chart) _chart.destroy();
  const datasets = [];
  if (b) {
    datasets.push(
      { label: "High", data: b.high, borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: "+1", tension: 0.3 },
      { label: "Low", data: b.low, borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: false, tension: 0.3 });
  }
  datasets.push({
    label: "Cost per year", data: result.euac, borderColor: ACCENT, backgroundColor: ACCENT,
    borderWidth: 2.5, fill: false, tension: 0.3,
    pointRadius: yby.map(r => r.year === opt ? 7 : 3),
    pointBackgroundColor: yby.map(r => r.year === opt ? SAGE : ACCENT),
  });
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "line", data: { labels: yearLabels(yby), datasets },
    options: lineOpts(`Cheapest: sell in ${yearOf(opt)}`),
  });
}

function lineOpts(subtitle) {
  const grid = cssVar("--border");
  const text = cssVar("--text-muted");
  return {
    responsive: true, maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: 12,
        filter: i => !["High", "Low", "High estimate", "Low estimate"].includes(i.text) } },
      title: subtitle ? { display: true, text: subtitle, color: SAGE, font: { size: 12, weight: "600" } } : { display: false },
      tooltip: {
        filter: i => !["High", "Low", "High estimate", "Low estimate"].includes(i.dataset.label),
        callbacks: { label: c => ` ${c.dataset.label}: ${fmtL(c.parsed.y)}` },
      },
    },
    scales: {
      y: { ticks: { callback: v => fmtL(v), font: { size: 11 }, color: text }, grid: { color: grid } },
      x: { ticks: xTicks(text), grid: { display: false } },
    },
  };
}

// Phones: fewer, flat year labels instead of a slanted crowd.
function xTicks(color) {
  return isMobile()
    ? { font: { size: 10 }, color, maxRotation: 0, autoSkip: true, maxTicksLimit: 6 }
    : { font: { size: 11 }, color, maxRotation: 0, autoSkip: true };
}

function renderBreakdownTable(result) {
  const yby = result.year_by_year;
  const opt = result.optimal_hold_year;
  const plan = result.holding_years;
  const sellIn = result.decision ? result.decision.sell_in_years : null;
  document.getElementById("breakdown-body").innerHTML = yby.map(r => {
    const tags = [];
    if (r.year === opt) tags.push(`<span class="row-tag best">cheapest</span>`);
    if (r.year === plan) tags.push(`<span class="row-tag plan">your plan</span>`);
    if (sellIn && r.year === sellIn) tags.push(`<span class="row-tag sell">replace</span>`);
    const breakdownItems = Object.entries(r.cost_breakdown || {}).filter(([, v]) => v > 0)
      .map(([k, v]) => `<span class="chip"><i style="background:${COST_COLORS[k] || '#94a3b8'}"></i>${COST_LABELS[k] || esc(k)}: ${fmtL(v)}</span>`).join("");
    const rb = r.resale_value_band, eb = r.euac_band;
    const detail = `
      <tr class="detail-row" data-detail="${r.year}" style="display:none">
        <td colspan="6">
          <div class="m-facts">
            <span><i>Age then</i>${Number(r.age_years).toFixed(0)} yrs</span>
            <span><i>Running costs that year</i>${fmtL(r.annual_operating_cost)}</span>
            <span><i>Value lost that year</i>${fmtL(r.depreciation_loss)}</span>
            <span><i>Worth then</i>${fmtL(r.resale_value)}</span>
          </div>
          <div class="detail-grid">
            <div>${breakdownItems || '<span class="hint-inline">No running costs this year.</span>'}</div>
            <div class="detail-bands">
              ${rb ? `<span class="chip">Worth: ${fmtL(rb.low)} – ${fmtL(rb.high)}</span>` : ""}
              ${eb ? `<span class="chip">Cost/yr: ${fmtL(eb.low)} – ${fmtL(eb.high)}</span>` : ""}
            </div>
          </div>
        </td></tr>`;
    return `<tr class="data-row${r.year === opt ? " optimal-row" : ""}" tabindex="0" onclick="toggleDetail(${r.year})" onkeydown="if(event.key==='Enter')toggleDetail(${r.year})">
      <td><b>${yearOf(r.year)}</b> <span class="muted">· in ${plural(r.year, "yr")}</span> ${tags.join("")}</td>
      <td>${Number(r.age_years).toFixed(0)} yrs</td>
      <td>${fmtL(r.annual_operating_cost)}</td>
      <td>${fmtL(r.depreciation_loss)}</td>
      <td>${fmtL(r.resale_value)}</td>
      <td><b>${fmtL(r.euac)}</b><span class="m-unit">/yr</span></td>
    </tr>${detail}`;
  }).join("");
}

function toggleDetail(year) {
  const row = document.querySelector(`tr[data-detail="${year}"]`);
  if (!row) return;
  const open = row.style.display === "none";
  row.style.display = open ? "" : "none";
  const head = row.previousElementSibling;
  if (head) { head.classList.toggle("open", open); head.setAttribute("aria-expanded", String(open)); }
}

function setCostMode(mode) {
  _costMode = mode;
  document.getElementById("cost-mode-year").classList.toggle("active", mode === "year");
  document.getElementById("cost-mode-cum").classList.toggle("active", mode === "cumulative");
  if (_lastResult) renderCostChart(_lastResult.year_by_year, mode);
}

function renderAssumptions(result) {
  const dev = result.device;
  const rate = ((result.basis && result.basis.discount_rate) || 0.035) * 100;
  const items = [
    ["The advice", dev.is_owned
      ? "We compare the cheapest yearly cost of keeping it (from now on) with the cheapest yearly cost of the replacement. Keep it while that's cheaper; replace it once it isn't."
      : "For a new purchase, the cheapest time to sell is the year with the lowest average cost per year."],
    ["Cost per year", `Value lost + running costs + the return your money could earn elsewhere, spread evenly over the years, in today's rupees (${rate.toFixed(1)}% real return: ~8.5% FD minus ~5% inflation).`],
    ["What you've already lost", "Depreciation that has already happened is a sunk cost: it can't be recovered by keeping or selling, so the advice starts from what it's worth today."],
    ["Fuel prices", "Shown rising ~7% a year in running costs. The advice uses today's prices, since any replacement burns fuel too."],
    ["Useful life", dev.end_of_life_rule || "Based on typical lifespans."],
    ["Uncertainty", "Resale estimates carry a ±20% range. Ranges shown are driven by that."],
  ];
  if (dev.device_type === "car") {
    items.push(["Value model", "Brand tier + kilometres + ownership + condition + model popularity + India ban cliffs (NCR diesel 10 yrs / petrol 15 yrs)."]);
    items.push(["Insurance & maintenance", "IRDAI IDV schedule with no-claim bonus; servicing that rises after the warranty, plus tyres, battery and expected repairs."]);
    if (dev.km_estimated) items.push(["Odometer", `Not entered, so estimated at ~${Math.round(dev.current_km).toLocaleString("en-IN")} km from age and monthly driving.`]);
  } else if (dev.device_type === "phone") {
    items.push(["Value model", "Depreciation by model tier (flagship / mid-range / budget), falling faster as software updates run out."]);
    items.push(["Running costs", "Probability-weighted screen repair, a battery replacement around year 2, accessories and (optionally) your mobile plan."]);
  }
  if (dev.on_road_breakdown) items.unshift(["On-road price", "Ex-showroom + state road tax + registration + insurance + handling + TCS"]);
  document.getElementById("assumptions-body").innerHTML =
    `<dl>${items.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
     <p class="validated-note">Car resale estimates are checked against sample used-car listings (<code>cli.py validate accuracy</code>). They're estimates, not quotes.</p>`;
}

// ── Tooltips (hover on desktop, tap on touch) ──────────────────────
function showTip(el) {
  let tip = document.getElementById("floating-tip");
  if (!tip) {
    tip = document.createElement("div");
    tip.id = "floating-tip";
    tip.setAttribute("role", "tooltip");
    document.body.appendChild(tip);
  }
  tip.textContent = el.dataset.tip;
  tip.style.display = "block";
  const r = el.getBoundingClientRect();
  const w = Math.min(280, window.innerWidth - 24);
  tip.style.maxWidth = w + "px";
  tip.style.top = (r.bottom + 6) + "px";
  tip.style.left = Math.max(12, Math.min(r.left, window.innerWidth - w - 12)) + "px";
}
function hideTip() {
  const tip = document.getElementById("floating-tip");
  if (tip) tip.style.display = "none";
}
function attachTooltips() {
  document.querySelectorAll(".info[data-tip]").forEach(el => {
    el.onmouseenter = () => showTip(el);
    el.onmouseleave = hideTip;
    el.onfocus = () => showTip(el);
    el.onblur = hideTip;
    el.onclick = (e) => { e.stopPropagation(); showTip(el); };
  });
}
document.addEventListener("click", hideTip);
document.addEventListener("scroll", hideTip, true);

// ── Delete device ──────────────────────────────────────────────────
async function deleteDevice(id) {
  const d = _activeDevice;
  if (!(await uiConfirm(`Delete ${d ? deviceName(d) : "this device"}?`, "This can't be undone.", "Delete"))) return;
  Devices.remove(id);
  goHome();
}

// ── Add Device Modal ───────────────────────────────────────────────
function openAddModal(deviceType = null) {
  document.getElementById("modal-overlay").classList.remove("modal-hidden");
  document.body.classList.add("modal-open");
  document.getElementById("modal-step1").style.display = "";
  document.getElementById("modal-step2").style.display = "none";
  document.getElementById("modal-title").textContent = "Add a device";
  if (deviceType) selectDeviceType(deviceType);
}

function closeAddModal() {
  document.getElementById("modal-overlay").classList.add("modal-hidden");
  document.body.classList.remove("modal-open");
  _selectedDeviceType = null;
}

function closeModal(event) {
  if (event.target === document.getElementById("modal-overlay")) closeAddModal();
}

function backToStep1() {
  document.getElementById("modal-step1").style.display = "";
  document.getElementById("modal-step2").style.display = "none";
  document.getElementById("modal-title").textContent = "Add a device";
}

async function selectDeviceType(type) {
  _selectedDeviceType = type;
  document.getElementById("modal-step1").style.display = "none";
  document.getElementById("modal-step2").style.display = "";
  document.getElementById("modal-error").style.display = "none";
  document.getElementById("modal-title").textContent = type === "car" ? "Add a car" : "Add a phone";
  await loadDeviceTypeFields(type);
  const first = document.querySelector("#modal-fields input, #modal-fields select");
  if (first && !isMobile()) first.focus();
}

function fieldHTML(field, cities) {
  const name = field.key;
  const label = esc(field.label || name.replace(/_/g, " "));
  const req = field.required ? ` <span class="req">*</span>` : "";
  const hint = field.hint ? `<div class="field-hint">${esc(field.hint)}</div>` : "";
  const ph = esc(field.placeholder || "");
  const id = `f-${name}`;
  if (field.type === "checkbox") {
    return `<div class="form-group checkbox"><label for="${id}"><input type="checkbox" id="${id}" name="${name}" ${field.default ? "checked" : ""}/> ${label}</label>${hint}</div>`;
  }
  if (field.type === "city") {
    const def = String(field.default || "").toLowerCase();
    return `<div class="form-group"><label for="${id}">${label}${req}</label>
      <select id="${id}" name="${name}">${cities.map(c => `<option ${c.toLowerCase() === def ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>${hint}</div>`;
  }
  if (field.type === "select" || (field.options && field.options.length)) {
    const opts = (field.options || []).map(o => {
      const val = typeof o === "object" ? o.value : o;
      const lbl = typeof o === "object" ? o.label : o;
      return `<option value="${esc(val)}" ${String(val) === String(field.default) ? "selected" : ""}>${esc(lbl)}</option>`;
    }).join("");
    return `<div class="form-group"><label for="${id}">${label}${req}</label><select id="${id}" name="${name}">${opts}</select>${hint}</div>`;
  }
  const isNum = ["number", "float", "int"].includes(field.type);
  return `<div class="form-group"><label for="${id}">${label}${req}</label>
    <input id="${id}" type="${isNum ? "number" : "text"}" ${isNum ? 'inputmode="decimal" min="0" step="any"' : ""} name="${name}" placeholder="${ph}" ${field.required ? "required" : ""}/>${hint}</div>`;
}

async function loadDeviceTypeFields(deviceType) {
  if (!_deviceTypeFields) _deviceTypeFields = await api("/api/device/types");
  const schema = _deviceTypeFields[deviceType];
  const container = document.getElementById("modal-fields");
  if (!schema) { container.innerHTML = "<p>Unknown device type.</p>"; return; }

  let brands = schema.brand_suggestions || [];
  let cities = [];
  if (deviceType === "car") {
    const ref = await referenceData();
    brands = ref.brands.map(b => b.name).sort();
    cities = ref.cities.slice().sort();
  }

  const basic = schema.fields.filter(f => (f.group || "basic") === "basic");
  const more = schema.fields.filter(f => f.group === "more");
  container.innerHTML = (deviceType === "car" ? `<div id="car-picker"></div>` : "") + `
    <div class="form-row" id="manual-name-row">
      <div class="form-group"><label for="f-brand">Brand <span class="req">*</span></label>
        <input id="f-brand" name="brand" list="brand-list" placeholder="e.g. ${deviceType === "car" ? "Hyundai" : "Samsung"}" autocomplete="off" required />
        <datalist id="brand-list">${brands.map(b => `<option value="${esc(b)}">`).join("")}</datalist></div>
      <div class="form-group"><label for="f-model">Model <span class="req">*</span></label>
        <input id="f-model" name="model" placeholder="${esc(schema.model_placeholder || "")}" autocomplete="off" required /></div>
    </div>${deviceType === "car" ? `<input type="hidden" name="variant" />` : ""}
    ${basic.map(f => fieldHTML(f, cities)).join("")}
    ${more.length ? `<details class="more-fields"><summary>More details (optional)</summary>${more.map(f => fieldHTML(f, cities)).join("")}</details>` : ""}`;
  if (deviceType === "car") await renderCarPicker();
}

// ── Car picker: brand → model → variant → year, with today's new price filled in ──
let _catalog = null;
async function carCatalog() {
  if (!_catalog) _catalog = await api("/api/catalog");
  return _catalog;
}
const fuelLabel = (f) => ({ petrol: "Petrol", diesel: "Diesel", cng: "CNG", ev: "Electric", hybrid: "Hybrid" }[f] || cap(f));

// Age in years from the model year: a car registered mid-year, rounded to half a year (0 = buying new).
function ageFromYear(y) {
  if (y === "new") return 0;
  const now = new Date(), t = now.getFullYear() + now.getMonth() / 12;
  return Math.max(0.5, Math.round((t - (parseInt(y, 10) + 0.5)) * 2) / 2);
}

async function renderCarPicker(pre) {
  const box = document.getElementById("car-picker");
  if (!box) return;
  let cat;
  try { cat = await carCatalog(); } catch (e) { cat = { brands: [] }; }
  if (!cat.brands.length) { box.remove(); return; }
  const years = [];
  for (let y = THIS_YEAR; y >= THIS_YEAR - 20; y--) years.push(y);
  box.className = "car-picker";
  box.innerHTML = `
    <div class="picker-head"><span>Pick your car</span>
      <button type="button" class="link-btn" onclick="setPickerMode(false)">Not listed? Type it in</button></div>
    <div class="form-row">
      <div class="form-group"><label for="p-brand">Brand</label>
        <select id="p-brand"><option value="">Choose…</option>${cat.brands.map((b, i) => `<option value="${i}">${esc(b.name)}</option>`).join("")}</select></div>
      <div class="form-group"><label for="p-model">Model</label><select id="p-model" disabled><option value="">—</option></select></div>
    </div>
    <div class="form-group"><label for="p-variant">Variant</label><select id="p-variant" disabled><option value="">—</option></select></div>
    <div class="form-group"><label for="p-year">Year</label>
      <select id="p-year"><option value="new">Buying it new</option>${years.map(y => `<option value="${y}" ${y === THIS_YEAR - 3 ? "selected" : ""}>${y}</option>`).join("")}</select></div>
    <div class="picker-note" id="picker-note">Prices: CarWale, ex-showroom${cat.as_of ? `, ${esc(cat.as_of)}` : ""}.</div>`;
  const brandSel = box.querySelector("#p-brand"), modelSel = box.querySelector("#p-model"),
        varSel = box.querySelector("#p-variant"), yearSel = box.querySelector("#p-year");
  const brand = () => cat.brands[brandSel.value];
  const model = () => brand() && brand().models[modelSel.value];
  brandSel.onchange = () => {
    const b = brand();
    modelSel.innerHTML = `<option value="">Choose…</option>` + (b ? b.models.map((m, i) => `<option value="${i}">${esc(m.name)}</option>`).join("") : "");
    modelSel.disabled = !b;
    varSel.innerHTML = `<option value="">—</option>`; varSel.disabled = true;
    applyPicker();
  };
  modelSel.onchange = () => {
    const m = model();
    if (!m) { varSel.innerHTML = `<option value="">—</option>`; varSel.disabled = true; return applyPicker(); }
    // Group variants by fuel and gearbox, cheapest first.
    const groups = {};
    m.variants.forEach((v, i) => { (groups[`${fuelLabel(v.fuel)} · ${cap(v.trans)}`] ||= []).push([v, i]); });
    varSel.innerHTML = `<option value="">Choose… (${m.variants.length} variants)</option>` +
      Object.entries(groups).map(([g, vs]) => `<optgroup label="${esc(g)}">${vs.map(([v, i]) =>
        `<option value="${i}">${esc(v.name)} · ${fmtL(v.price)}</option>`).join("")}</optgroup>`).join("");
    varSel.disabled = false;
    applyPicker();
  };
  varSel.onchange = applyPicker;
  yearSel.onchange = applyPicker;
  setPickerMode(true);

  // Pre-select (from a shared link): {brand, model, variant, year}
  if (pre && pre.brand) {
    const bi = cat.brands.findIndex(b => b.name.toLowerCase() === String(pre.brand).toLowerCase());
    if (bi >= 0) {
      brandSel.value = bi; brandSel.onchange();
      const mi = cat.brands[bi].models.findIndex(m => m.name.toLowerCase() === String(pre.model || "").toLowerCase());
      if (mi >= 0) {
        modelSel.value = mi; modelSel.onchange();
        const vi = cat.brands[bi].models[mi].variants.findIndex(v => v.name === pre.variant);
        if (vi >= 0) varSel.value = vi;
      }
    }
    if (pre.year) yearSel.value = pre.year;
    applyPicker();
  }

  function applyPicker() {
    const set = (name, v) => { const el = document.querySelector(`#modal-fields [name="${name}"]`); if (el) el.value = v; };
    const b = brand(), m = model(), v = m && m.variants[varSel.value];
    set("brand", b ? b.name : "");
    set("model", m ? m.name : "");
    set("current_age_years", ageFromYear(yearSel.value));
    const onroad = document.querySelector('#modal-fields [name="compute_on_road"]');
    if (onroad) onroad.checked = yearSel.value === "new";
    const note = document.getElementById("picker-note");
    if (v) {
      set("variant", v.name);
      set("fuel_type", v.fuel);
      set("transmission", v.trans);
      set("original_ex_showroom", v.price);
      set("purchase_price", v.price);
      note.innerHTML = `New today: <b>${fmt(v.price)}</b> ex-showroom (CarWale${cat.as_of ? `, ${esc(cat.as_of)}` : ""}). ` +
        `We filled this in as the price you paid; change it if you know yours.`;
    } else {
      set("variant", "");
      note.textContent = `Prices: CarWale, ex-showroom${cat.as_of ? `, ${cat.as_of}` : ""}.`;
    }
  }
}

// Picker on: the brand/model boxes and the age box are filled by the picker, so hide them.
function setPickerMode(on) {
  const picker = document.getElementById("car-picker");
  if (!picker) return;
  picker.style.display = on ? "" : "none";
  document.getElementById("manual-name-row").style.display = on ? "none" : "";
  const age = document.getElementById("f-current_age_years");
  if (age) age.closest(".form-group").style.display = on ? "none" : "";
  if (!on) {
    for (const n of ["variant", "original_ex_showroom"]) {
      const el = document.querySelector(`#modal-fields [name="${n}"]`); if (el) el.value = "";
    }
    const first = document.getElementById("f-brand"); if (first && !isMobile()) first.focus();
  }
}

async function saveDevice() {
  if (!_selectedDeviceType) return;
  const errBox = document.getElementById("modal-error");
  const showErr = (msg) => { errBox.textContent = msg; errBox.style.display = ""; };
  errBox.style.display = "none";

  const payload = { device_type: _selectedDeviceType };
  for (const inp of document.getElementById("modal-fields").querySelectorAll("input[name], select[name]")) {
    if (inp.type === "checkbox") { payload[inp.name] = inp.checked; continue; }
    const raw = inp.value.trim();
    if (!raw) continue;
    const numeric = inp.type === "number" || (inp.tagName === "SELECT" && /^\d+(\.\d+)?$/.test(raw));
    payload[inp.name] = numeric ? parseFloat(raw) : raw;
  }

  const picking = document.getElementById("car-picker") && document.getElementById("car-picker").style.display !== "none";
  if (!payload.brand || !payload.model) return showErr(picking ? "Pick your car's brand and model (or type it in)." : "Enter the brand and model.");
  if (!(payload.purchase_price > 0)) return showErr("Enter the price you paid.");
  if (payload.current_age_years === undefined) return showErr("Enter how old it is (0 if it's new).");
  if (payload.current_age_years < 0 || payload.current_age_years > 40) return showErr("Age should be between 0 and 40 years.");

  const btn = document.getElementById("save-device-btn");
  btn.textContent = "Saving…";
  btn.disabled = true;
  try {
    // Check the inputs and work out the advice first; only then keep it (in this browser).
    const result = await api("/api/device/tco", Object.assign({}, payload, { holding_years: 5, validate: true }));
    const fields = {};
    for (const k of Object.keys(payload)) if (!["device_type", "brand", "model"].includes(k)) fields[k] = payload[k];
    const dev = Devices.add(payload.device_type || "car", payload.brand, payload.model, fields);
    Devices.saveAnalysis(dev.id, 5, result);
    closeAddModal();
    await loadDevices();
    selectDevice(dev.id);
  } catch (e) {
    showErr(e.message);
  } finally {
    btn.textContent = "Save device";
    btn.disabled = false;
  }
}

// ── Compare & Switch ───────────────────────────────────────────────
let _compareSelection = [];    // ordered ids (first = the one you own)
let _compareChart = null;
const CMP_PALETTE = ["#c0744f", "#7f9b78", "#d6a25c", "#c58a86", "#b08968", "#9a8c6a"];

async function openCompare(preselect = null) {
  restoreOwnAssumptions();
  pushView({ view: "compare" });
  _activeDeviceId = null;
  destroyCharts();
  showPanel("compare-panel", "compare");
  await loadDevices();
  _compareSelection = Array.isArray(preselect)
    ? preselect.filter(id => _allDevices.some(d => d.id === id)) : [];
  renderComparePicker();
  refreshCompare();
}

function compareType() {
  const first = _allDevices.find(d => d.id === _compareSelection[0]);
  return first ? first.device_type : null;
}

function renderComparePicker() {
  const el = document.getElementById("compare-picker");
  if (!_allDevices.length) {
    el.innerHTML = `<span class="hint-inline">No saved devices yet. Add a couple first.</span>`;
    return;
  }
  const type = compareType();
  el.innerHTML = _allDevices.map(d => {
    const idx = _compareSelection.indexOf(d.id);
    const disabled = type && d.device_type !== type;
    const age = parseFloat((d.fields || {}).current_age_years || 0);
    return `<button class="cmp-chip${idx >= 0 ? " selected" : ""}${disabled ? " disabled" : ""}" ${disabled ? "disabled" : ""}
        onclick="toggleCompare('${d.id}')" title="${disabled ? "Compare devices of the same kind" : ""}">
      ${idx >= 0 ? `<span class="order">${idx === 0 ? "now" : idx}</span>` : ""}${deviceIcon(d.device_type)} ${esc(deviceName(d))}
      <span class="muted">${age > 0 ? `${age}y` : "new"}</span></button>`;
  }).join("");
}

function toggleCompare(id) {
  const i = _compareSelection.indexOf(id);
  if (i >= 0) _compareSelection.splice(i, 1);
  else if (_compareSelection.length < 6) _compareSelection.push(id);
  renderComparePicker();
  refreshCompare();
}

function refreshCompare() {
  const results = document.getElementById("compare-results");
  const hint = document.getElementById("compare-hint");
  if (_compareSelection.length >= 2) {
    hint.style.display = "none";
    runCompare();
  } else {
    results.style.display = "none";
    hint.style.display = "";
    hint.textContent = _compareSelection.length === 1
      ? "Now pick what you might switch to."
      : "Pick the device you own, then one or more you might switch to.";
  }
}

let _cmpSeq = 0;
async function runCompare() {
  const seq = ++_cmpSeq;
  const recs = _compareSelection.map(id => _allDevices.find(d => d.id === id));
  const payloadFor = (rec, extra) => devicePayload(rec, Object.assign({ holding_years: 5 }, extra || {}));
  try {
    const tcos = await Promise.all(recs.map(rec => api("/api/device/tco", payloadFor(rec))));
    const current = recs[0];
    const owned = parseFloat((current.fields || {}).current_age_years || 0) > 0;
    const decisions = owned
      ? await Promise.all(recs.slice(1).map(c => api("/api/device/tco", payloadFor(current, { replacement_id: c.id })).then(r => r.decision)))
      : [];
    if (seq !== _cmpSeq) return;
    const results = recs.map((rec, i) => ({ rec, tco: tcos[i] }));
    document.getElementById("compare-results").style.display = "";
    renderSwitchInsight(results, decisions);
    renderCompareChart(results);
    renderCompareTable(results);
    attachTooltips();
  } catch (e) {
    document.getElementById("switch-insight").innerHTML = `<div class="error-banner">Couldn't compare: ${esc(e.message)}</div>`;
  }
}

function renderCompareChart(results) {
  const n = Math.max(...results.map(r => r.tco.euac.length));
  const labels = Array.from({ length: n }, (_, i) => String(yearOf(i + 1)));
  if (_compareChart) _compareChart.destroy();
  _compareChart = new Chart(document.getElementById("compare-chart"), {
    type: "line",
    data: {
      labels,
      datasets: results.map((r, i) => ({
        label: deviceName(r.rec) + (i === 0 ? " (yours)" : ""),
        data: r.tco.euac,
        borderColor: CMP_PALETTE[i % CMP_PALETTE.length],
        backgroundColor: CMP_PALETTE[i % CMP_PALETTE.length],
        borderWidth: 2.5, tension: 0.3,
        pointRadius: r.tco.euac.map((_, yi) => yi + 1 === r.tco.optimal_hold_year ? 6 : 2),
      })),
    },
    options: lineOpts(),
  });
}

function renderCompareTable(results) {
  document.getElementById("compare-tbody").innerHTML = results.map((r, i) => {
    const dev = r.tco.device;
    const dot = `<span class="dot" style="background:${CMP_PALETTE[i % CMP_PALETTE.length]}"></span>`;
    const tag = i === 0 ? ' <span class="hint-inline">(yours)</span>' : "";
    return `<tr>
      <td>${dot}${esc(deviceName(r.rec))}${tag}</td>
      <td data-label="Price">${fmtL(dev.purchase_price)}</td>
      <td data-label="Worth now">${fmtL(dev.market_value_now)}</td>
      <td data-label="Cheapest to keep">${plural(r.tco.optimal_hold_year, "yr")}</td>
      <td data-label="Cost per year"><b>${fmtL(r.tco.optimal_euac)}/yr</b></td>
    </tr>`;
  }).join("");
}

function renderSwitchInsight(results, decisions) {
  const cur = deviceName(results[0].rec);
  const cards = [];
  if (decisions.length) {
    decisions.forEach((d, i) => {
      const cand = deviceName(results[i + 1].rec);
      let cls = "keep", text;
      if (d.reason === "end_of_life") {
        cls = "sell"; text = `Your <strong>${esc(cur)}</strong> is past its useful life, so switching to <strong>${esc(cand)}</strong> now makes sense.`;
      } else if (d.verdict === "replace_now") {
        cls = "sell"; text = `<strong>Switch to the ${esc(cand)} now.</strong> It costs ${fmtL(d.replacement_cost_per_year)}/yr vs ${fmtL(d.current_cost_per_year)}/yr to keep your ${esc(cur)}, saving about ${fmtL(-d.yearly_saving_by_keeping)} a year.`;
      } else if (d.sell_in_years != null) {
        text = `<strong>Keep your ${esc(cur)} ~${plural(d.sell_in_years, "more year")}</strong>, then switch to the ${esc(cand)} (around ${yearOf(d.sell_in_years)}).`;
      } else {
        text = `<strong>Keep your ${esc(cur)}.</strong> Switching to the ${esc(cand)} (${fmtL(d.replacement_cost_per_year)}/yr) costs more than keeping yours (${fmtL(d.current_cost_per_year)}/yr) for the rest of its life.`;
      }
      cards.push(`<div class="switch-card ${cls}">${text}</div>`);
    });
  } else {
    const cheapest = results.reduce((a, b) => b.tco.optimal_euac < a.tco.optimal_euac ? b : a);
    cards.push(`<div class="switch-card">Cheapest to own: <strong>${esc(deviceName(cheapest.rec))}</strong> at about ${fmtL(cheapest.tco.optimal_euac)}/yr if kept ~${plural(cheapest.tco.optimal_hold_year, "year")}.
      <span class="hint-inline">Pick a device you already own first to get keep-or-switch advice.</span></div>`);
  }
  document.getElementById("switch-insight").innerHTML = cards.join("");
}

// ── Scrappage check ────────────────────────────────────────────────
const URGENCY = {
  critical: { cls: "urg-critical", icon: "🛑" },
  high:     { cls: "urg-high",     icon: "⚠️" },
  medium:   { cls: "urg-medium",   icon: "🟡" },
  low:      { cls: "urg-low",      icon: "🟢" },
};

async function openScrappage() {
  restoreOwnAssumptions();
  pushView({ view: "scrap" });
  _activeDeviceId = null;
  destroyCharts();
  showPanel("scrappage-panel", "scrap");
  const [ref] = await Promise.all([referenceData(), loadDevices()]);
  const sel = document.getElementById("sc-city");
  if (!sel.options.length) {
    sel.innerHTML = ref.cities.slice().sort()
      .map(c => `<option ${c.toLowerCase() === "delhi" ? "selected" : ""}>${esc(c)}</option>`).join("");
  }
  const cars = _allDevices.filter(d => d.device_type === "car");
  document.getElementById("sc-saved-wrap").style.display = cars.length ? "" : "none";
  document.getElementById("sc-saved").innerHTML = `<option value="">Enter a car below…</option>` +
    cars.map(d => `<option value="${d.id}">${esc(deviceName(d))}</option>`).join("");
  if (cars.length === 1) { document.getElementById("sc-saved").value = cars[0].id; prefillScrappage(cars[0].id); return; }
  document.getElementById("scrappage-result").innerHTML =
    `<div class="hint-inline pad">Enter a car above and tap Check.</div>`;
}

function prefillScrappage(id) {
  const d = _allDevices.find(x => x.id === id);
  if (!d) return;
  const f = d.fields || {};
  setVal("sc-brand", d.brand);
  setVal("sc-model", d.model);
  setVal("sc-price", f.original_ex_showroom || f.purchase_price || "");
  setVal("sc-fuel", ["diesel", "petrol", "cng"].includes(f.fuel_type) ? f.fuel_type : "petrol");
  const city = String(f.city || "Delhi").toLowerCase();
  const sel = document.getElementById("sc-city");
  const opt = Array.from(sel.options).find(o => o.value.toLowerCase() === city);
  if (opt) sel.value = opt.value;
  setVal("sc-age", f.current_age_years || 0);
  setVal("sc-km", f.current_km > 0 ? f.current_km : "");
  runScrappage();
}

async function runScrappage() {
  const brand = document.getElementById("sc-brand").value.trim();
  const price = parseFloat(document.getElementById("sc-price").value);
  const out = document.getElementById("scrappage-result");
  if (!brand || !(price > 0)) {
    out.innerHTML = `<div class="error-banner">Enter at least the brand and the price when new.</div>`;
    return;
  }
  const payload = {
    brand, model: document.getElementById("sc-model").value.trim(),
    original_price: price,
    fuel_type: document.getElementById("sc-fuel").value,
    city: document.getElementById("sc-city").value,
    current_age_years: parseFloat(document.getElementById("sc-age").value) || 0,
    current_km: parseFloat(document.getElementById("sc-km").value) || 0,
  };
  try {
    const o = await api("/api/car/scrappage", payload);
    out.innerHTML = scrappageCardHTML(o, true);
  } catch (e) {
    out.innerHTML = `<div class="error-banner">Couldn't check: ${esc(e.message)}</div>`;
  }
}

function scrappageCardHTML(o, full) {
  const u = URGENCY[o.urgency] || URGENCY.low;
  const timeline = o.expired
    ? `<span class="sc-big">Past the ${o.ban_age}-year limit</span>`
    : `<span class="sc-big">${o.years_to_ban} yrs</span> <span class="sc-sub">(${o.months_to_ban} months) to the limit, around ${yearOf(o.years_to_ban)}</span>`;
  const numbers = full ? `
    <div class="sc-numbers">
      <div><div class="sc-n-label">Worth now</div><div class="sc-n-val">${fmtL(o.value_now)}</div></div>
      <div><div class="sc-n-label">Just before the limit</div><div class="sc-n-val">${fmtL(o.value_near_ban)}</div></div>
      <div><div class="sc-n-label">As scrap</div><div class="sc-n-val">${fmtL(o.scrap_value)}</div></div>
      ${o.monthly_bleed > 0 ? `<div><div class="sc-n-label">Value lost per month</div><div class="sc-n-val">${fmtL(o.monthly_bleed)}</div></div>` : ""}
    </div>
    ${o.km_estimated ? `<div class="hint-inline">Assumes ~${Math.round(o.km_used).toLocaleString("en-IN")} km on the odometer.</div>` : ""}` : "";
  return `<div class="scrappage-card ${u.cls}">
    <div class="sc-head">${u.icon} <strong>${esc(o.rule)}</strong></div>
    <div class="sc-timeline">${timeline}</div>
    <div class="sc-verdict">${esc(o.verdict)}</div>
    ${numbers}
  </div>`;
}

// Banner inside device detail when a saved car is near its end of life.
async function renderScrappageBanner(device) {
  const el = document.getElementById("scrappage-banner");
  if (!el) return;
  if (device.device_type !== "car") { el.innerHTML = ""; return; }
  const p = currentControlPayload();
  const payload = {
    brand: device.brand, model: device.model,
    original_price: p.original_ex_showroom || p.purchase_price || 0,
    fuel_type: p.fuel_type || "petrol", city: p.city || "",
    current_age_years: p.current_age_years || 0, current_km: p.current_km || 0,
    num_owners: p.num_owners || 1,
  };
  try {
    const o = await api("/api/car/scrappage", payload);
    el.innerHTML = (o.urgency === "high" || o.urgency === "critical") ? scrappageCardHTML(o, false) : "";
  } catch (e) { el.innerHTML = ""; }
}

// ══ Assumptions (the model's thresholds) ════════════════════════════
// One set of assumptions, shared by the planner and every car page, saved
// in this browser. Each number on screen becomes a good / likely / bad range.
let _assumeSpec = null;
let _assume = (() => { try { return JSON.parse(localStorage.getItem("assumptions") || "{}"); } catch (e) { return {}; } })();

async function assumeSpec() {
  if (!_assumeSpec) _assumeSpec = await api("/api/assumptions");
  return _assumeSpec;
}

function assumeValue(spec) {
  const v = _assume[spec.key];
  return v === undefined ? spec.default : v;
}

function fmtAssume(spec, v) {
  if (spec.unit === "x") return `×${Number(v).toFixed(2)}`;
  return `${(v * 100).toFixed(1)}%`;
}

function assumeCaseText(spec) {
  const fmt = (v) => spec.how === "add"
    ? `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)} pts`
    : `×${Number(v).toFixed(2)}`;
  return `good case ${fmt(spec.good)} · bad case ${fmt(spec.bad)}`;
}

function changedCount() {
  if (!_assumeSpec) return 0;
  return _assumeSpec.assumptions.filter(a => Math.abs(assumeValue(a) - a.default) > 1e-9).length;
}

// Draw the sliders into every host on the page ("plan" and "device").
async function renderAssumptions_(onChange) {
  const spec = await assumeSpec();
  const cal = spec.calibration, after = cal && cal.holdout_after;
  const resaleSpec = spec.assumptions.find(a => a.key === "resale");
  const backtest = after
    ? `Resale values are calibrated on <b>${cal.n_listings.toLocaleString("en-IN")} real listings</b> from Spinny and Cars24.
       On ${cal.n_test} listings held back from the fit, ${Math.round(after.within_20)}% were within ±20% of the asking price
       (typical miss ${after.median_ape}%), so the resale range runs ×${resaleSpec.bad.toFixed(2)} to ×${resaleSpec.good.toFixed(2)}:
       the 10th to 90th percentile of that error.`
    : `The resale spread comes from a ${esc(spec.resale_band_source)}.`;
  document.getElementById("assume-intro").innerHTML =
    `Each number is shown as a range: the <b>good case</b> nudges every assumption in your favour, the <b>bad case</b> against you. ${backtest}`;
  document.querySelectorAll("[data-assume-host]").forEach(host => {
    const which = host.dataset.assumeHost;
    host.innerHTML = spec.assumptions.map(a => {
      const v = assumeValue(a);
      const changed = Math.abs(v - a.default) > 1e-9;
      return `<div class="assume-row${changed ? " changed" : ""}" data-key="${a.key}">
        <div class="assume-head">
          <label for="as-${which}-${a.key}">${esc(a.label)} <span class="info" tabindex="0" data-tip="${esc(a.help)}">ⓘ</span></label>
          <span class="assume-val">${fmtAssume(a, v)}</span>
        </div>
        <input type="range" id="as-${which}-${a.key}" min="${a.min}" max="${a.max}" step="${a.step}" value="${v}"
               data-key="${a.key}" aria-describedby="as-${which}-${a.key}-note" />
        <div class="assume-note" id="as-${which}-${a.key}-note">
          <span>${assumeCaseText(a)}</span>
          <button type="button" class="link-btn" data-reset="${a.key}" ${changed ? "" : "hidden"}>reset to ${fmtAssume(a, a.default)}</button>
        </div>
      </div>`;
    }).join("") + `<div class="assume-foot"><button type="button" class="link-btn" data-reset="all" ${changedCount() ? "" : "hidden"}>Reset all assumptions</button></div>`;

    host.querySelectorAll('input[type="range"]').forEach(inp => {
      inp.oninput = () => {
        const a = spec.assumptions.find(x => x.key === inp.dataset.key);
        _assume[a.key] = parseFloat(inp.value);
        const row = inp.closest(".assume-row");
        row.querySelector(".assume-val").textContent = fmtAssume(a, _assume[a.key]);
        const changed = Math.abs(_assume[a.key] - a.default) > 1e-9;
        row.classList.toggle("changed", changed);
        row.querySelector("[data-reset]").hidden = !changed;
        host.querySelector('[data-reset="all"]').hidden = !changedCount();
        saveAssume();
        onChange();
      };
    });
    host.querySelectorAll("[data-reset]").forEach(btn => {
      btn.onclick = () => {
        if (btn.dataset.reset === "all") _assume = {};
        else delete _assume[btn.dataset.reset];
        saveAssume();
        renderAssumptions_(onChange);
        onChange();
      };
    });
  });
  attachTooltips();
}

function saveAssume() {
  if (_assumeOwn) return;   // viewing someone's shared link: don't overwrite your own settings
  try { localStorage.setItem("assumptions", JSON.stringify(_assume)); } catch (e) {}
}

// A metric as a range bar: the good–bad span, with a dot at the likely value.
function rangeRowHTML(label, sc, key, fmtFn, scaleMax, opts = {}) {
  const g = sc.good[key], l = sc.likely[key], b = sc.bad[key];
  const lo = Math.min(g, b), hi = Math.max(g, b);
  const pct = (v) => Math.max(0, Math.min(100, (v / scaleMax) * 100));
  return `<div class="range-row">
    <div class="rr-top"><span class="rr-label">${label}</span><span class="rr-likely">${fmtFn(l)}</span></div>
    <div class="rr-track"><span class="rr-span" style="left:${pct(lo)}%;width:${Math.max(pct(hi) - pct(lo), 1.2)}%"></span>
      <span class="rr-dot" style="left:${pct(l)}%"></span></div>
    <div class="rr-ends"><span>${opts.higherIsBetter ? "bad" : "good"} ${fmtFn(lo)}</span><span>${opts.higherIsBetter ? "good" : "bad"} ${fmtFn(hi)}</span></div>
  </div>`;
}

const fmtKm = (v) => `₹${Number(v).toFixed(1)}/km`;
const fmtMo = (v) => `${fmtL(v)}/mo`;

function rangesHTML(sc, years) {
  const totalMax = Math.max(sc.bad.total_cost, sc.good.total_cost) * 1.08;
  return [
    rangeRowHTML(`Total cost over ${plural(years, "year")}`, sc, "total_cost", fmtL, totalMax),
    rangeRowHTML("Per month, all-in", sc, "per_month", fmtMo, Math.max(sc.bad.per_month, sc.good.per_month) * 1.08),
    rangeRowHTML("Per km", sc, "per_km", fmtKm, Math.max(sc.bad.per_km, sc.good.per_km) * 1.08),
    rangeRowHTML("Value lost", sc, "value_lost", fmtL, totalMax),
    rangeRowHTML("Fuel, insurance &amp; servicing", sc, "running_costs", fmtL, totalMax),
    rangeRowHTML("Resale at the end", sc, "resale_at_end", fmtL, Math.max(sc.good.resale_at_end, sc.bad.resale_at_end) * 1.08, { higherIsBetter: true }),
  ].join("");
}

// ══ Plan a car ══════════════════════════════════════════════════════
let _planChart = null;
let _planData = null;
let _planTier = localStorage.getItem("planTier") || "good";
let _planTimer = null;
let _planSeq = 0;
let _planPick = null;   // index into the price rows shown in "pick a price"
let _planPickManual = false;   // true once the user moves that slider themselves

// ── Backtest: how accurate is the resale estimate? ────────────────
let _accuracyData = null, _accuracyChart = null;

async function openAccuracy() {
  if (!_accuracyData) {
    try {
      _accuracyData = await api("/api/backtest");
    } catch (e) {
      document.getElementById("accuracy-caption").textContent = "Couldn't load the backtest. Check your connection.";
      return;
    }
  }
  const d = _accuracyData;
  if (!d.available) {
    document.getElementById("accuracy-caption").textContent = "No backtest data yet (run: cli.py validate backtest).";
    return;
  }
  const s = d.summary, a = s.holdout_after || {}, b = s.holdout_before || {};
  const tile = (big, small, note) => `<div class="acc-stat"><b>${big}</b><span>${small}</span>${note ? `<em>${note}</em>` : ""}</div>`;
  document.getElementById("accuracy-stats").innerHTML =
    tile(`${Math.round(a.within_20)}%`, "of estimates within ±20% of the real price", b.within_20 != null ? `was ${Math.round(b.within_20)}% before calibrating` : "") +
    tile(`${a.median_ape}%`, "typical miss (median)", b.median_ape != null ? `was ${b.median_ape}%` : "") +
    tile((s.n_listings || 0).toLocaleString("en-IN"), "real listings from Spinny & Cars24", `${s.n_test} held back to test`);
  document.getElementById("accuracy-caption").innerHTML =
    `Each dot is a real used car${d.as_of ? ` listed on ${esc(d.as_of)}` : ""}, not used to fit the model. On the line = our estimate matched its asking price;
     the dashed lines are ±20%. Asking prices are dealer prices: when you sell, expect less (the "Selling below dealer price" assumption).
     New prices are today's, from CarWale.`;
  renderAccuracyChart();
}

// Label only the 1-2-5 steps of a log axis, as short lakh amounts.
function logTick(v) {
  const m = v / Math.pow(10, Math.floor(Math.log10(v) + 1e-9));
  if (![1, 2, 5].some(k => Math.abs(m - k) < 1e-6)) return "";
  return v >= 1e5 ? `₹${+(v / 1e5).toFixed(1)}L` : `₹${Math.round(v / 1e3)}K`;
}

function renderAccuracyChart() {
  const d = _accuracyData;
  if (!d || !d.available) return;
  const grid = cssVar("--border"), text = cssVar("--text-muted");
  const pts = (src) => d.points.filter(p => p.source === src).map(p => ({ x: p.predicted, y: p.actual, p }));
  const all = d.points.flatMap(p => [p.predicted, p.actual]);
  const lo = Math.min(...all) * 0.9, hi = Math.max(...all) * 1.1;
  const line = (k) => [{ x: lo, y: lo * k }, { x: hi, y: hi * k }];
  const dot = (color) => ({ backgroundColor: color + "99", borderColor: color, borderWidth: 1, pointRadius: isMobile() ? 2.5 : 3.5, showLine: false });
  if (_accuracyChart) _accuracyChart.destroy();
  _accuracyChart = new Chart(document.getElementById("accuracy-chart"), {
    type: "scatter",
    data: { datasets: [
      { label: "Spinny", data: pts("spinny"), ...dot(ACCENT) },
      { label: "Cars24", data: pts("cars24"), ...dot(SAGE) },
      { label: "Exact", data: line(1), type: "line", borderColor: text, borderWidth: 1.5, pointRadius: 0, fill: false },
      { label: "+20%", data: line(1.2), type: "line", borderColor: text, borderDash: [5, 5], borderWidth: 1, pointRadius: 0, fill: false },
      { label: "−20%", data: line(0.8), type: "line", borderColor: text, borderDash: [5, 5], borderWidth: 1, pointRadius: 0, fill: false },
    ] },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: 10,
          filter: i => ["Spinny", "Cars24"].includes(i.text) } },
        tooltip: {
          filter: i => !!(i.raw && i.raw.p),
          callbacks: {
            title: (items) => items[0].raw.p.label,
            label: (c) => {
              const p = c.raw.p, err = Math.round((p.predicted / p.actual - 1) * 100);
              return [` ${p.variant}`, ` ${Math.round(p.km).toLocaleString("en-IN")} km · ${p.city}`,
                      ` Asking ${fmtL(p.actual)} · we said ${fmtL(p.predicted)} (${err > 0 ? "+" : ""}${err}%)`,
                      ` New today ${fmtL(p.new_price)}`];
            },
          },
        },
      },
      scales: {
        x: { type: "logarithmic", min: lo, max: hi,
             title: { display: true, text: "Our estimate", color: text, font: { size: 11 } },
             ticks: { color: text, font: { size: 11 }, autoSkip: false, maxRotation: 0,
                      callback: logTick },
             grid: { color: grid } },
        y: { type: "logarithmic", min: lo, max: hi,
             title: { display: true, text: "Real asking price", color: text, font: { size: 11 } },
             ticks: { color: text, font: { size: 11 },
                      callback: logTick },
             grid: { color: grid } },
      },
    },
  });
}

async function openPlan() {
  restoreOwnAssumptions();
  pushView({ view: "plan" });
  _activeDeviceId = null;
  destroyCharts();
  showPanel("plan-panel", "plan");
  try {
    const [ref, spec] = await Promise.all([referenceData(), assumeSpec()]);
    const citySel = document.getElementById("pl-city");
    if (!citySel.options.length) {
      const saved = localStorage.getItem("planCity") || "Delhi";
      citySel.innerHTML = ref.cities.slice().sort().map(c => `<option ${c.toLowerCase() === saved.toLowerCase() ? "selected" : ""}>${esc(c)}</option>`).join("");
    }
    if (!_allDevices.length) loadDevices().catch(() => {});   // sidebar, when opened from a link
    const acc = document.getElementById("plan-accuracy");
    acc.ontoggle = () => { if (acc.open) openAccuracy(); };
    if (acc.open) openAccuracy();
    const tierOrder = ["excellent", "good", "average", "poor"].filter(k => spec.value_tiers[k]);
    document.getElementById("pl-tiers").innerHTML = tierOrder.map(k => [k, spec.value_tiers[k]]).map(([k, t]) =>
      `<button type="button" class="tier-chip${k === _planTier ? " active" : ""}" role="radio" aria-checked="${k === _planTier}"
         data-tier="${k}" title="${esc(t.examples)}"><b>${esc(t.label)}</b><span>${esc(t.examples)}</span></button>`).join("");
    document.querySelectorAll(".tier-chip").forEach(b => b.onclick = () => {
      _planTier = b.dataset.tier;
      try { localStorage.setItem("planTier", _planTier); } catch (e) {}
      document.querySelectorAll(".tier-chip").forEach(x => { x.classList.toggle("active", x === b); x.setAttribute("aria-checked", String(x === b)); });
      schedulePlan();
    });
    const bind = (id, labelId, fmtFn) => {
      const el = document.getElementById(id);
      const saved = localStorage.getItem("plan-" + id);
      if (saved) el.value = saved;
      const upd = () => { document.getElementById(labelId).textContent = fmtFn(el.value); };
      upd();
      el.oninput = () => { upd(); try { localStorage.setItem("plan-" + id, el.value); } catch (e) {} schedulePlan(); };
    };
    bind("pl-budget", "pl-budget-label", v => fmt(v));
    bind("pl-years", "pl-years-label", v => v);
    bind("pl-km", "pl-km-label", v => Number(v).toLocaleString("en-IN"));
    const fuel = document.getElementById("pl-fuel");
    fuel.value = localStorage.getItem("planFuel") || "petrol";
    fuel.onchange = () => { try { localStorage.setItem("planFuel", fuel.value); } catch (e) {} schedulePlan(); };
    citySel.onchange = () => { try { localStorage.setItem("planCity", citySel.value); } catch (e) {} schedulePlan(); };
    document.getElementById("pl-price").oninput = (e) => { _planPick = parseInt(e.target.value, 10); _planPickManual = true; renderPlanPick(); renderPlanChart(); };
    document.getElementById("plan-assumptions").open = !isMobile();
    await renderAssumptions_(() => { schedulePlan(); if (_activeDevice) scheduleLive(); });
    await setupPlanCar();
    await runPlan();
  } catch (e) {
    showPlanError(e.message);
  }
}

function showPlanError(msg) {
  const el = document.getElementById("plan-error");
  el.textContent = msg ? `Couldn't work it out: ${msg}` : "";
  el.style.display = msg ? "" : "none";
}

function schedulePlan() {
  clearTimeout(_planTimer);
  _planTimer = setTimeout(runPlan, 200);
}

async function runPlan() {
  const seq = ++_planSeq;
  const body = {
    monthly_budget: parseFloat(document.getElementById("pl-budget").value),
    years: parseInt(document.getElementById("pl-years").value, 10),
    monthly_km: parseInt(document.getElementById("pl-km").value, 10),
    fuel_type: document.getElementById("pl-fuel").value,
    city: document.getElementById("pl-city").value,
    tier: _planTier,
    assumptions: _assume,
  };
  try {
    const data = await api("/api/plan/budget", body);
    if (seq !== _planSeq) return;
    showPlanError("");
    _planData = data;
    // Default pick: the car that fits the budget in the likely case.
    const fit = data.budget && data.budget.fits.likely.on_road;
    const rows = data.rows;
    const slider = document.getElementById("pl-price");
    slider.max = rows.length - 1;
    // Follow the budget until the user picks a price themselves.
    if (_planPick === null || _planPick >= rows.length || !_planPickManual) {
      let idx = 0;
      if (fit) rows.forEach((r, i) => { if (r.on_road <= fit) idx = i; });
      _planPick = idx;
    }
    slider.value = _planPick;
    renderPlanAnswer();
    renderPlanChart();
    renderPlanPick();
    runPlanCar();
  } catch (e) {
    if (seq === _planSeq) showPlanError(e.message);
  }
}

// ── Buyer view: one specific car, all-in per month, against the budget ──
let _pcSeq = 0;
async function setupPlanCar() {
  const box = document.getElementById("plan-car");
  let cat;
  try { cat = await carCatalog(); } catch (e) { cat = { brands: [] }; }
  if (!cat.brands.length) { box.style.display = "none"; return; }
  const bSel = document.getElementById("pc-brand"), mSel = document.getElementById("pc-model"), vSel = document.getElementById("pc-variant");
  if (bSel.options.length) return;   // already set up
  bSel.innerHTML = `<option value="">Choose…</option>` + cat.brands.map((b, i) => `<option value="${i}">${esc(b.name)}</option>`).join("");
  const fillModels = () => {
    const b = cat.brands[bSel.value];
    mSel.innerHTML = `<option value="">Choose…</option>` + (b ? b.models.map((m, i) => `<option value="${i}">${esc(m.name)}</option>`).join("") : "");
    mSel.disabled = !b;
    vSel.innerHTML = `<option value="">—</option>`; vSel.disabled = true;
  };
  const fillVariants = () => {
    const b = cat.brands[bSel.value], m = b && b.models[mSel.value];
    if (!m) { vSel.innerHTML = `<option value="">—</option>`; vSel.disabled = true; return; }
    const groups = {};
    m.variants.forEach((v, i) => { (groups[`${fuelLabel(v.fuel)} · ${cap(v.trans)}`] ||= []).push([v, i]); });
    vSel.innerHTML = Object.entries(groups).map(([g, vs]) => `<optgroup label="${esc(g)}">${vs.map(([v, i]) =>
      `<option value="${i}">${esc(v.name)} · ${fmtL(v.price)}</option>`).join("")}</optgroup>`).join("");
    vSel.disabled = false;
  };
  const save = () => { try { localStorage.setItem("planCar", JSON.stringify([bSel.value, mSel.value, vSel.value])); } catch (e) {} };
  bSel.onchange = () => { fillModels(); save(); runPlanCar(); };
  mSel.onchange = () => { fillVariants(); save(); runPlanCar(); };
  vSel.onchange = () => { save(); runPlanCar(); };
  try {
    const [b, m, v] = JSON.parse(localStorage.getItem("planCar") || "[]");
    if (b !== undefined && b !== "") { bSel.value = b; fillModels(); }
    if (m !== undefined && m !== "") { mSel.value = m; fillVariants(); }
    if (v !== undefined && v !== "") vSel.value = v;
  } catch (e) {}
}

function planCarPick() {
  const cat = _catalog; if (!cat) return null;
  const b = cat.brands[document.getElementById("pc-brand").value];
  const m = b && b.models[document.getElementById("pc-model").value];
  const v = m && m.variants[document.getElementById("pc-variant").value];
  return v ? { brand: b.name, model: m.name, variant: v } : null;
}

async function runPlanCar() {
  const out = document.getElementById("plan-car-result");
  const pick = planCarPick();
  if (!pick) {
    out.innerHTML = `<p class="muted small-note">Pick a car to see what it costs you a month, all-in, and whether it fits your budget.</p>`;
    return;
  }
  const seq = ++_pcSeq;
  const years = parseInt(document.getElementById("pl-years").value, 10);
  const km = parseInt(document.getElementById("pl-km").value, 10);
  const budget = parseFloat(document.getElementById("pl-budget").value);
  const v = pick.variant;
  const payload = {
    device_type: "car", brand: pick.brand, model: pick.model, variant: v.name,
    purchase_price: v.price, original_ex_showroom: v.price, compute_on_road: true, current_age_years: 0,
    fuel_type: v.fuel, transmission: v.trans, city: document.getElementById("pl-city").value,
    monthly_km: km, holding_years: years,
  };
  try {
    const result = await api("/api/device/tco", Object.assign({}, payload, { with_range: true, assumptions: _assume }));
    if (seq !== _pcSeq) return;
    const sc = result.range.scenarios;
    const span = scenarioSpan(result, "per_month");
    const monthly = sc.likely.per_month;
    const gap = monthly - budget;
    const fit = span.high <= budget ? ["fits", "Fits your budget", `${fmt(budget - monthly)} a month to spare, even if costs run high`]
      : monthly <= budget ? ["close", "Just fits", `fits in the likely case, but could run ${fmt(span.high - budget)} a month over`]
      : ["over", "Over your budget", `about ${fmt(gap)} a month more than ${fmt(budget)}`];
    const s = result.summary, months = years * 12;
    const share = `#car?${shareQuery(Object.assign({}, payload, Object.keys(_assume || {}).length ? { assumptions: _assume } : {}))}`;
    out.innerHTML = `
      <div class="pc-head">
        <div><div class="pc-name">${esc(pick.brand)} ${esc(pick.model)} <span class="muted">${esc(v.name)}</span></div>
          <div class="pc-main">${fmtL(monthly)}<small>/month all-in</small> <span class="pc-range">likely ${spanText(span)}</span></div></div>
        <div class="pc-fit ${fit[0]}"><b>${fit[1]}</b><span>${fit[2]}</span></div>
      </div>
      ${verdictTiles([
        { label: "On-road price", value: fmtL(result.device.purchase_price), note: `${fmtL(v.price)} ex-showroom + tax, registration, insurance` },
        { label: "Value it loses", value: `${fmtL(sc.likely.value_lost / months)}<small>/month</small>`, note: `worth ~${fmtL(s.final_resale_value)} after ${plural(years, "year")}` },
        { label: "Fuel, insurance, servicing", value: `${fmtL(sc.likely.running_costs / months)}<small>/month</small>`, note: `${Number(km).toLocaleString("en-IN")} km a month, ${fuelLabel(v.fuel).toLowerCase()}` },
      ])}
      <div class="pc-foot"><span class="muted">Not an EMI: loan interest, parking and tolls are extra.</span>
        <a class="link-btn" href="${share}">See the full breakdown →</a></div>`;
    attachTooltips();
  } catch (e) {
    if (seq === _pcSeq) out.innerHTML = `<div class="error-banner">Couldn't work it out: ${esc(e.message)}</div>`;
  }
}

function renderPlanAnswer() {
  const d = _planData, b = d.budget;
  const el = document.getElementById("plan-answer");
  const yrs = plural(d.years, "year");
  if (!b) { el.innerHTML = ""; return; }
  const f = b.fits;
  if (!f.likely.on_road) {
    const cheapest = d.rows[0];
    el.innerHTML = `<div class="headline-card sell">
      <div class="headline-badge">YOUR BUDGET</div>
      <div class="headline-main">${fmt(b.monthly)}/month is tight</div>
      <p class="headline-note">Even a car around ${fmtL(cheapest.on_road)} on-road costs about <b>${fmtL(cheapest.likely.per_month)}/month</b> all-in over ${yrs}.
        Try keeping it longer, driving less, or a used car.</p></div>`;
    return;
  }
  const low = f.bad.on_road, high = f.good.on_road;
  el.innerHTML = `<div class="headline-card keep">
    <div class="headline-badge">WITH ${fmt(b.monthly).toUpperCase()} A MONTH, ALL-IN</div>
    <div class="headline-main">Aim for about ${fmtL(f.likely.on_road)} <span class="headline-sub">on-road</span></div>
    <p class="headline-note">That's roughly ${fmtL(f.likely.ex_showroom)} ex-showroom, kept ${yrs} and driven ${Number(d.monthly_km).toLocaleString("en-IN")} km a month.
      If costs run high, stay near <b>${low ? fmtL(low) : "—"}</b>; if they run low, you could stretch to <b>${high ? fmtL(high) : "—"}</b>.</p>
    <div class="headline-eol">"All-in" = value the car loses + fuel + insurance + servicing. It is not an EMI: loan interest, parking and tolls are extra.</div>
  </div>`;
}

function renderPlanChart() {
  const d = _planData;
  if (!d) return;
  const budget = d.budget ? d.budget.monthly : null;
  // Keep the chart readable: stop a little past where cars get far above budget.
  let rows = d.rows;
  if (budget) {
    const cut = rows.findIndex(r => r.likely.per_month > budget * 2.2);
    if (cut > 6) rows = rows.slice(0, cut + 1);
  }
  const pts = (k) => rows.map(r => ({ x: r.on_road, y: r[k].per_month }));
  const grid = cssVar("--border"), text = cssVar("--text-muted");
  const xs = rows.map(r => r.on_road);
  const datasets = [
    { label: "Good case", data: pts("good"), borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: false, tension: 0.3 },
    { label: "Bad case", data: pts("bad"), borderColor: "transparent", backgroundColor: BAND_FILL, pointRadius: 0, fill: "-1", tension: 0.3 },
    { label: "Likely cost", data: pts("likely"), borderColor: ACCENT, backgroundColor: ACCENT, borderWidth: 2.5, pointRadius: 2, tension: 0.3, fill: false },
  ];
  if (budget) {
    datasets.push({ label: "Your budget", data: [{ x: xs[0], y: budget }, { x: xs[xs.length - 1], y: budget }],
      borderColor: SAGE, borderDash: [6, 5], borderWidth: 2, pointRadius: 0, fill: false });
  }
  const pick = d.rows[_planPick];
  if (pick && pick.on_road <= xs[xs.length - 1]) {
    datasets.push({ label: "Picked", data: [{ x: pick.on_road, y: pick.likely.per_month }],
      borderColor: ACCENT, backgroundColor: cssVar("--surface"), pointRadius: 7, pointBorderWidth: 3, showLine: false });
  }
  if (_planChart) _planChart.destroy();
  _planChart = new Chart(document.getElementById("plan-chart"), {
    type: "line",
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: "nearest", axis: "x", intersect: false },
      plugins: {
        legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: 12,
          filter: i => !["Good case", "Picked"].includes(i.text) && (i.text !== "Bad case") } },
        tooltip: {
          filter: i => i.dataset.label === "Likely cost",
          callbacks: {
            title: (items) => `${fmtL(items[0].parsed.x)} on-road`,
            label: (c) => {
              const r = rows[c.dataIndex];
              return [` Likely ${fmtL(r.likely.per_month)}/month`, ` Range ${fmtL(r.good.per_month)} – ${fmtL(r.bad.per_month)}`];
            },
          },
        },
      },
      scales: {
        x: { type: "linear", min: xs[0], max: xs[xs.length - 1],
             title: { display: true, text: "On-road price", color: text, font: { size: 11 } },
             ticks: { ...xTicks(text), callback: v => fmtL(v) }, grid: { display: false } },
        y: { beginAtZero: true, title: { display: !isMobile(), text: "All-in cost per month", color: text, font: { size: 11 } },
             ticks: { callback: v => fmtL(v), font: { size: 11 }, color: text }, grid: { color: grid } },
      },
    },
  });
}

function renderPlanPick() {
  const d = _planData;
  const r = d.rows[_planPick];
  if (!r) return;
  document.getElementById("pl-price-label").textContent = fmtL(r.on_road);
  document.getElementById("pl-price-sub").textContent = `· ${fmtL(r.ex_showroom)} ex-showroom · ${SEGMENT_NAMES[r.segment] || r.segment}`;
  document.getElementById("plan-ranges").innerHTML =
    `<p class="hint-inline pad0">A typical new ${esc(SEGMENT_NAMES[r.segment] || r.segment)} at this price, kept ${plural(d.years, "year")}:</p>` +
    rangesHTML({ good: r.good, likely: r.likely, bad: r.bad }, d.years);
}

const SEGMENT_NAMES = { hatchback: "hatchback", compact_suv: "compact SUV / sedan", mid_suv: "mid-size SUV", full_suv: "large SUV", luxury: "luxury car" };

// ── Same money, different car ──────────────────────────────────────
// Keeping a car has a cost per year; so does every other car you could buy instead (new, or a real used
// listing). This screen lists the ones that cost about the same, so an upgrade nobody thought of shows up.
const ALT_DEFAULTS = { when: 0, band: "5", hold: "5", kind: "all", fuel: "any", trans: "any", body: "any", sort: "most", near: false, older: false };
const ALT_BANDS = {           // [lowest, highest] cost per year vs. keeping yours
  "0": [-0.10, 0], "5": [-0.10, 0.05], "10": [-0.10, 0.10], "20": [-0.10, 0.20], "cheaper": [-0.40, 0.05] };
const ALT_CHIPS = {
  band: [["0", "Same or less"], ["5", "Up to +5%"], ["10", "+10%"], ["20", "+20%"], ["cheaper", "Incl. much cheaper"]],
  hold: [["3", "3 yrs"], ["5", "5 yrs"], ["7", "7 yrs"], ["10", "10 yrs"], ["best", "As long as it pays"]],
  kind: [["all", "New & used"], ["new", "New"], ["used", "Used"]],
  fuel: [["any", "Any"], ["petrol", "Petrol"], ["diesel", "Diesel"], ["cng", "CNG"], ["hybrid", "Hybrid"]],
  trans: [["any", "Any"], ["automatic", "Automatic"], ["manual", "Manual"]],
  body: [["any", "Any"], ["suv", "SUV"], ["sedan", "Sedan"], ["hatchback", "Hatchback"], ["mpv", "MPV"], ["7", "7 seats"]],
  sort: [["most", "Most car for the money"], ["cheap", "Lowest cost"], ["newest", "Newest"], ["cash", "Least cash"]],
};
const ALT_PAGE = 24;
let _altF = Object.assign({}, ALT_DEFAULTS, (() => { try { return JSON.parse(localStorage.getItem("altFilters") || "{}"); } catch (e) { return {}; } })());
let _alt = null;               // { id, data }
let _altChart = null;
let _altPick = null;           // key of the option drawn on the chart
let _altOpen = new Set();      // groups showing all their options
let _altShown = ALT_PAGE;
const _altCache = new Map();   // request JSON -> promise of the answer

function altPayload(rec) {
  const p = devicePayload(rec, { assumptions: _assume });
  delete p.replacement;
  return p;
}
function fetchAlternatives(rec) {
  const body = altPayload(rec);
  const key = JSON.stringify(body);
  if (!_altCache.has(key)) {
    const pr = api("/api/device/alternatives", body);
    pr.catch(() => _altCache.delete(key));
    if (_altCache.size > 6) _altCache.clear();
    _altCache.set(key, pr);
  }
  return _altCache.get(key);
}

const altKey = (c) => [c.kind, c.url || "", c.brand, c.model, c.variant, c.price].join("|");
const altCostOf = (c, hold) => hold === "best" ? c.cost_best : c.cost_at[hold].cost;
const altYearsOf = (c, hold) => hold === "best" ? c.best_hold : c.cost_at[hold].years;
const altName = (c) => `${c.brand} ${c.model}`;
const titleCase = (s) => String(s || "").toLowerCase().replace(/\b([a-z])/g, m => m.toUpperCase()).replace(/\b(Ii|Iii|Iv)\b/g, m => m.toUpperCase());

// Every candidate with its numbers for the chosen switch year and holding period, filtered and sorted.
function altRows(data, f) {
  const keep = data.keep;
  const when = Math.min(f.when, keep.keep_from.length - 1);
  const base = keep.keep_from[when];
  const sell = keep.value_by_year[when];
  const [lo, hi] = ALT_BANDS[f.band] || ALT_BANDS["5"];
  const rows = [];
  for (const c of data.candidates) {
    if (f.kind !== "all" && c.kind !== f.kind) continue;
    if (f.fuel !== "any" && c.fuel !== f.fuel) continue;
    if (f.trans !== "any" && c.trans !== f.trans) continue;
    if (f.body === "7" ? !(c.seats >= 7) : (f.body !== "any" && c.body !== f.body)) continue;
    if (f.near && c.kind === "used" && c.rereg_tax > 0) continue;
    if (!f.older && c.kind === "used" && c.year < data.car.year) continue;
    // Your own model, no newer than yours: that's the same car again, not an alternative.
    if (c.kind === "used" && c.brand === data.car.brand && c.model === data.car.model && c.year <= data.car.year) continue;
    const cost = altCostOf(c, f.hold);
    const diff = cost / base - 1;
    if (diff < lo - 1e-9 || diff > hi + 1e-9) continue;
    const years = altYearsOf(c, f.hold);
    rows.push(Object.assign({}, c, { _key: altKey(c), _cost: cost, _diff: diff, _years: years,
      _cash: c.price - sell, _after: f.hold === "best" ? null : c.cost_at[f.hold].value_after }));
  }
  const by = {
    most: (a, b) => (b.new_price - a.new_price) || (a._cost - b._cost),
    cheap: (a, b) => a._cost - b._cost,
    newest: (a, b) => (b.year - a.year) || (a.km - b.km) || (a._cost - b._cost),
    cash: (a, b) => a._cash - b._cash,
  }[f.sort] || ((a, b) => a._cost - b._cost);
  rows.sort(by);
  const groups = new Map();
  for (const r of rows) {
    const g = `${r.kind}|${r.brand}|${r.model}`;
    if (!groups.has(g)) groups.set(g, { key: g, rows: [] });
    groups.get(g).rows.push(r);
  }
  return { rows, groups: [...groups.values()], base, sell, when };
}

// Why this car might be worth a look, next to the one you have.
function altWhy(c, data, when) {
  const car = data.car, keep = data.keep;
  const out = [];
  if (c.kind === "new") out.push("Brand new");
  else if (c.year > car.year) out.push(`${plural(c.year - car.year, "year")} newer`);
  else if (c.year < car.year) out.push(`${plural(car.year - c.year, "year")} older`);
  const moreLife = c.life_years - (keep.life_years - when);
  if (moreLife > 0) out.push(`+${plural(moreLife, "year")} on the road`);
  if (car.new_price && c.new_price > car.new_price * 1.1) out.push(`Pricier class (${fmtL(c.new_price)} new)`);
  else if (car.new_price && c.new_price < car.new_price * 0.75) out.push(`Lower price class (${fmtL(c.new_price)} new)`);
  if (c.fuel === "hybrid" && car.fuel !== "hybrid") out.push("Hybrid");
  if (c.trans === "automatic" && car.trans !== "automatic") out.push("Automatic");
  if (c.seats >= 7 && (car.seats || 5) < 7) out.push("7 seats");
  return out;
}

function altDiffHTML(c, base) {
  const perMo = (c._cost - base) / 12;
  const pct = Math.round(c._diff * 100);
  const cls = Math.abs(pct) <= 1 ? "same" : pct > 0 ? "up" : "down";
  const txt = Math.abs(pct) <= 1 ? "about the same"
    : `${perMo > 0 ? "+" : "−"}${fmtL(Math.abs(perMo))}/mo · ${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
  return `<span class="alt-diff ${cls}">${txt}</span>`;
}

function altSpec(c) {
  const bits = [c.kind === "used" ? titleCase(c.variant) : c.variant, cap(c.fuel), cap(c.trans)];
  if (c.body) bits.push(c.body === "suv" ? "SUV" : c.body === "mpv" ? "MPV" : cap(c.body));
  if (c.seats) bits.push(`${c.seats} seats`);
  return bits.filter(Boolean).map(esc).join(" · ");
}

function altPriceLine(c, data) {
  if (c.kind === "new") return `${fmtL(c.price)} on-road <span class="muted">(${fmtL(c.new_price)} ex-showroom)</span>`;
  const extra = [`${fmtL(data.transfer_cost)} transfer`];
  if (c.rereg_tax) extra.unshift(`${fmtL(c.rereg_tax)} road tax to re-register`);
  return `${fmtL(c.asking)} asking <span class="muted">+ ${extra.join(" + ")}</span>`;
}

function altUsedLine(c) {
  const where = [c.listed_in ? cap(c.listed_in) : "", c.rto ? `reg. ${esc(c.rto)}` : ""].filter(Boolean).join(", ");
  return `${Number(c.km).toLocaleString("en-IN")} km · ${c.owners === 1 ? "1st owner" : `${c.owners} owners`}${where ? ` · ${where}` : ""}`;
}

function altFullLink(c, data) {
  if (c.kind !== "new") return "";
  const q = shareQuery({ brand: c.brand, model: c.model, variant: c.variant, current_age_years: 0,
    purchase_price: c.new_price, original_ex_showroom: c.new_price, fuel_type: c.fuel, transmission: c.trans,
    city: cap(data.car.city), monthly_km: data.car.monthly_km, compute_on_road: true,
    holding_years: _altF.hold === "best" ? c.best_hold : Number(_altF.hold), assumptions: _assume });
  return `#car?${q}`;
}

function altRowHTML(c, data, base, lead) {
  const isPick = c._key === _altPick;
  const label = c.kind === "new" ? "" : `${c.year} · `;
  const yrs = plural(c._years, "year");
  const after = c._after != null ? ` · worth ${fmtL(c._after)} after ${yrs}` : "";
  const link = c.kind === "used" && c.url
    ? `<a class="link-btn" href="${esc(c.url)}" target="_blank" rel="noopener">View listing ↗</a>`
    : `<a class="link-btn" href="${altFullLink(c, data)}">Full numbers →</a>`;
  if (!lead) {
    return `<div class="alt-sub${isPick ? " picked" : ""}">
      <div class="alt-sub-main"><div class="alt-sub-name">${label}${c.kind === "used" ? esc(titleCase(c.variant)) : esc(c.variant)}</div>
        <div class="alt-sub-meta">${c.kind === "used" ? altUsedLine(c) + " · " : ""}${fmtL(c.price)}${c.kind === "new" ? " on-road" : " all-in"}</div></div>
      <div class="alt-sub-cost"><b>${fmtL(c._cost / 12)}</b><small>/mo</small>${altDiffHTML(c, base)}</div>
      <div class="alt-sub-act"><button type="button" class="link-btn" data-alt-pick="${esc(c._key)}">Chart</button>${link}</div>
    </div>`;
  }
  return `
    <div class="alt-head">
      <div class="alt-title">
        <div class="alt-name">${c.kind === "used" ? `${c.year} ` : ""}${esc(altName(c))}
          <span class="alt-badge ${c.kind}">${c.kind === "new" ? "NEW" : "USED"}</span></div>
        <div class="alt-var">${altSpec(c)}</div>
        ${c.kind === "used" ? `<div class="alt-var">${altUsedLine(c)}</div>` : ""}
      </div>
      <div class="alt-cost"><b>${fmtL(c._cost / 12)}</b><small>/month</small>${altDiffHTML(c, base)}</div>
    </div>
    <div class="alt-facts">
      <div><span>Price</span>${altPriceLine(c, data)}</div>
      <div><span>Cash to switch</span>${c._cash > 0 ? fmtL(c._cash) : `${fmtL(-c._cash)} back`} <span class="muted">after selling yours for ${fmtL(data.keep.value_by_year[_altF.when] || data.keep.sell_now)}</span></div>
      <div><span>Kept ${yrs}</span>${fmtL(c._cost)} a year all-in${after}</div>
      <div><span>On the road until</span>~${THIS_YEAR + Math.round(c.life_years)} <span class="muted">${esc(c.end_rule || "")}</span></div>
    </div>
    <div class="alt-why">${altWhy(c, data, _altF.when).map(w => `<span class="chip">${esc(w)}</span>`).join("")}</div>
    <div class="alt-actions">
      <button type="button" class="btn-secondary small${isPick ? " active" : ""}" data-alt-pick="${esc(c._key)}">${isPick ? "On the chart" : "Show on the chart"}</button>
      ${link}
    </div>`;
}

function altSegHTML(name, value) {
  return ALT_CHIPS[name].map(([v, t]) =>
    `<button type="button" role="radio" aria-checked="${String(v) === String(value)}" class="seg-btn${String(v) === String(value) ? " active" : ""}" data-v="${esc(v)}">${esc(t)}</button>`).join("");
}

function renderAltControls(data) {
  const life = data.keep.keep_from.length;
  ALT_CHIPS.when = Array.from({ length: Math.min(life, 6) }, (_, s) => [s, s === 0 ? "Now" : String(THIS_YEAR + s)]);
  if (_altF.when >= life) _altF.when = 0;
  for (const name of ["when", "band", "hold", "kind", "fuel", "trans", "body", "sort"]) {
    const el = document.getElementById("af-" + name);
    el.innerHTML = altSegHTML(name, _altF[name]);
    el.onclick = (e) => {
      const b = e.target.closest(".seg-btn"); if (!b) return;
      _altF[name] = name === "when" ? Number(b.dataset.v) : b.dataset.v;
      altFiltersChanged();
    };
  }
  const near = document.getElementById("af-near");
  near.checked = !!_altF.near;
  near.onchange = () => { _altF.near = near.checked; altFiltersChanged(); };
  const older = document.getElementById("af-older");
  older.checked = !!_altF.older;
  older.onchange = () => { _altF.older = older.checked; altFiltersChanged(); };
}

function altFiltersChanged() {
  try { localStorage.setItem("altFilters", JSON.stringify(Object.assign({}, _altF, { when: 0 }))); } catch (e) {}
  _altShown = ALT_PAGE;
  _altOpen = new Set();
  renderAltControls(_alt.data);
  renderAltList();
}

function renderAltKeep(data, rec) {
  const k = data.keep, car = data.car;
  const name = deviceName(rec);
  const endYear = THIS_YEAR + k.life_years;
  const trend = k.keep_from.length > 1 && k.keep_from[k.keep_from.length - 1] < k.keep_from[0]
    ? "It gets cheaper to keep each year: most of its value is already gone."
    : "It gets dearer to keep as it ages.";
  document.getElementById("alt-subtitle").textContent =
    `Instead of keeping your ${name}: new cars on sale today and real used listings, costed for ${cap(car.city)} at ${Number(car.monthly_km).toLocaleString("en-IN")} km a month.`;
  document.getElementById("alt-keep").innerHTML = `<div class="headline-card alt-keep-card">
    <div class="headline-badge">KEEPING YOUR ${esc(name.toUpperCase())}</div>
    <div class="headline-main">${fmtL(k.cost_per_year / 12)} a month <span class="headline-sub">all-in, kept to ${k.past_end_of_life ? "now" : `~${endYear}`} (${esc(k.end_rule)})</span></div>
    <div class="headline-note">That's the yardstick: a car below costs about the same once you sell yours (worth ${fmtL(k.sell_now)} today) and buy it.
      Every car here, yours included, counts ${(data.assumptions.discount_rate * 100).toFixed(1)}% a year interest on the money tied up in it, so this is a little above the car page's monthly figure. ${trend}</div>
  </div>`;
}

function renderAltList() {
  if (!_alt) return;
  const data = _alt.data;
  const res = altRows(data, _altF);
  const nNew = res.rows.filter(r => r.kind === "new").length, nUsed = res.rows.length - nNew;
  const [lo, hi] = ALT_BANDS[_altF.band];
  const whenTxt = res.when === 0 ? "switching now" : `switching in ${THIS_YEAR + res.when}`;
  document.getElementById("alt-summary").innerHTML = res.rows.length
    ? `<div class="alt-count"><b>${res.groups.length} models</b> (${plural(nNew, "new variant")}, ${plural(nUsed, "used listing")}) cost
        ${lo < -0.2 ? "up to" : `${Math.round(lo * 100)}% to`} ${hi > 0 ? "+" : ""}${Math.round(hi * 100)}% of keeping yours
        (${fmtL(res.base / 12)}/month, ${whenTxt}).</div>`
    : `<div class="alt-count">Nothing matches these filters. Try a wider cost band or another fuel or body.</div>`;
  const groups = res.groups.slice(0, _altShown);
  if (!groups.some(g => g.rows.some(r => r._key === _altPick))) _altPick = res.rows.length ? res.groups[0].rows[0]._key : null;
  document.getElementById("alt-list").innerHTML = groups.map(g => {
    const [lead, ...rest] = g.rows;
    const open = _altOpen.has(g.key);
    const more = rest.length
      ? `<button type="button" class="alt-more" data-alt-group="${esc(g.key)}" aria-expanded="${open}">${open ? "Hide" : `${rest.length} more ${lead.kind === "new" ? (rest.length === 1 ? "variant" : "variants") : (rest.length === 1 ? "listing" : "listings")}`}</button>` : "";
    return `<div class="card alt-card${g.rows.some(r => r._key === _altPick) ? " picked" : ""}">
      ${altRowHTML(lead, data, res.base, true)}
      ${more}
      ${open ? `<div class="alt-subs">${rest.slice(0, 40).map(r => altRowHTML(r, data, res.base, false)).join("")}</div>` : ""}
    </div>`;
  }).join("") + (res.groups.length > _altShown
    ? `<button type="button" class="btn-secondary alt-showmore" id="alt-showmore">Show more (${res.groups.length - _altShown} models)</button>` : "");
  const list = document.getElementById("alt-list");
  list.onclick = (e) => {
    const pick = e.target.closest("[data-alt-pick]");
    if (pick) {
      _altPick = pick.dataset.altPick; renderAltList();
      document.getElementById("alt-when").scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    const grp = e.target.closest("[data-alt-group]");
    if (grp) { const k = grp.dataset.altGroup; _altOpen.has(k) ? _altOpen.delete(k) : _altOpen.add(k); renderAltList(); return; }
    if (e.target.id === "alt-showmore") { _altShown += ALT_PAGE; renderAltList(); }
  };
  renderAltWhen(res);
}

// When does a switch pay? Keeping yours (cost per year from each year on) against the car you picked.
function renderAltWhen(res) {
  const data = _alt.data, k = data.keep;
  const pick = res.rows.find(r => r._key === _altPick);
  const note = document.getElementById("alt-when-note");
  const years = k.keep_from.map((_, s) => THIS_YEAR + s);
  if (!pick) { note.textContent = "Pick a car below to see when switching to it pays."; }
  else {
    const name = `${pick.kind === "used" ? pick.year + " " : "new "}${altName(pick)}`;
    const cheaperNow = k.keep_from[0] > pick._cost;
    const flip = k.keep_from.findIndex(v => cheaperNow ? v <= pick._cost : v > pick._cost);
    const gap = pick._cost - k.keep_from[0];
    const falling = k.keep_from[k.keep_from.length - 1] < k.keep_from[0];
    if (cheaperNow) note.innerHTML = `Switching to the <b>${esc(name)}</b> now costs less than keeping yours: about <b>${fmtL(-gap / 12)} a month less</b>.` +
      (flip > 0 ? ` Wait until <b>${years[flip]}</b> and that's gone: by then yours is cheaper to keep. If you're going to switch, sooner is better.` : " That stays true whenever you switch.");
    else if (flip > 0) note.innerHTML = `Keeping yours is cheaper until <b>${years[flip]}</b>; from then the <b>${esc(name)}</b> costs less a year than keeping yours. That's the time to switch.`;
    else note.innerHTML = `Keeping yours stays cheaper to the end of its road life (~${THIS_YEAR + k.life_years}). Switching to the <b>${esc(name)}</b> now costs <b>${fmtL(Math.max(gap, 0) / 12)} a month</b> more` +
      (gap > 0 ? ` (+${Math.round(gap / k.keep_from[0] * 100)}%): that's the price of the change.` : ".") +
      (falling ? " The gap grows if you wait, because yours keeps getting cheaper to keep." : "");
  }
  if (_altChart) { _altChart.destroy(); _altChart = null; }
  const text = cssVar("--text-muted"), grid = cssVar("--border");
  const datasets = [{ label: "Keeping yours, from that year on", data: k.keep_from.map(v => v / 12), borderColor: cssVar("--accent"),
    backgroundColor: cssVar("--accent"), tension: 0.25, pointRadius: 3, borderWidth: 2.5 }];
  if (pick) datasets.push({ label: `${pick.kind === "used" ? pick.year + " " : "New "}${altName(pick)}`, data: years.map(() => pick._cost / 12),
    borderColor: cssVar("--sage"), backgroundColor: cssVar("--sage"), borderDash: [6, 4], pointRadius: 0, borderWidth: 2 });
  _altChart = new Chart(document.getElementById("alt-chart"), {
    type: "line",
    data: { labels: years.map(String), datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: 12 } },
        tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmt(c.parsed.y)}/month` } },
      },
      scales: {
        x: { ticks: { font: { size: 11 }, color: text }, grid: { display: false } },
        y: { beginAtZero: false, grace: "8%", ticks: { callback: v => fmt(v), maxTicksLimit: 6, font: { size: 11 }, color: text }, grid: { color: grid },
             title: { display: !isMobile(), text: "per month", color: text, font: { size: 11 } } },
      },
    },
  });
}

function renderAltHow(data) {
  const s = data.sources || {};
  document.getElementById("alt-how").innerHTML = `<ul>
    <li><b>The yardstick</b> is what keeping your car costs a year from now on: the value it loses, fuel, insurance and servicing, plus interest on the money tied up in it (${(data.assumptions.discount_rate * 100).toFixed(1)}% a year, real). What you paid for it is gone either way, so it doesn't count.</li>
    <li><b>Every other car</b> is costed the same way for you: your city (its age limits apply where you drive), your ${Number(data.car.monthly_km).toLocaleString("en-IN")} km a month and your assumptions. A new car starts at its on-road price; a used one at its asking price plus transfer paperwork, plus road tax again if it's registered in another state.</li>
    <li><b>Used listings</b> are real cars for sale (${s.n_used || 0} usable, collected ${esc(s.listings || "")}). Each one's future value is set from its own asking price, so a cheap listing counts as a cheaper car, not as free money. They sell fast: open the listing to check it's still there.</li>
    <li><b>New cars</b>: ${s.n_new || 0} variants on sale today (prices ${esc(s.catalog || "")}). Fuel use is a typical real-world figure for each model.</li>
    <li><b>"Costs about the same"</b> compares cost per year, so cars you'd keep for different lengths of time can be compared. It isn't a loan EMI: borrowing costs extra.</li>
    <li>Electric cars are left out for now: there isn't enough resale data for them yet.</li>
  </ul>`;
}

async function openAlternatives(id) {
  const rec = Devices.get(id);
  if (!rec || rec.device_type !== "car") return goHome();
  restoreOwnAssumptions();
  pushView({ view: "alt", id });
  _activeDeviceId = id;
  destroyCharts();
  if (!_allDevices.length) await loadDevices(); else renderSidebar(_allDevices);
  showPanel("alt-panel", null);
  setTopTitle("Same money, different car");
  document.getElementById("alt-error").style.display = "none";
  document.getElementById("alt-keep").innerHTML = `<div class="skeleton">Costing every car on sale and every listing for you…</div>`;
  document.getElementById("alt-list").innerHTML = "";
  document.getElementById("alt-summary").innerHTML = "";
  try {
    const data = await fetchAlternatives(rec);
    if (_activeDeviceId !== id) return;
    _alt = { id, data };
    _altShown = ALT_PAGE; _altOpen = new Set(); _altPick = null;
    renderAltKeep(data, rec);
    renderAltControls(data);
    renderAltList();
    renderAltHow(data);
  } catch (e) {
    const err = document.getElementById("alt-error");
    err.textContent = e.message || "Couldn't work out the alternatives.";
    err.style.display = "";
    document.getElementById("alt-keep").innerHTML = "";
  }
}

// On the car's page: a short teaser that links to the full screen.
async function renderAltTeaser(rec) {
  const box = document.getElementById("alt-teaser");
  if (!box) return;
  box.innerHTML = "";
  if (!rec || rec.shared || rec.device_type !== "car" || !(parseFloat(rec.fields.current_age_years) > 0) || !Devices.get(rec.id)) return;
  box.innerHTML = `<div class="card alt-teaser loading"><div class="alt-t-title">🔁 Same money, different car</div><div class="alt-t-text muted">Looking for cars that cost about the same as keeping yours…</div></div>`;
  let data;
  try { data = await fetchAlternatives(rec); } catch (e) { box.innerHTML = ""; return; }
  if (!_activeDevice || _activeDevice.id !== rec.id) return;
  const res = altRows(data, ALT_DEFAULTS);
  const nNew = res.rows.filter(r => r.kind === "new").length, nUsed = res.rows.length - nNew;
  const picks = res.groups.slice(0, 3).map(g => g.rows[0])
    .map(c => `${c.kind === "new" ? "new" : c.year} ${altName(c)}`);
  box.innerHTML = `<div class="card alt-teaser">
    <div class="alt-t-title">🔁 Same money, different car</div>
    <div class="alt-t-text">${res.rows.length
      ? `For about what keeping it costs, you could drive one of <b>${res.groups.length} other models</b>:
         ${plural(nNew, "new variant")} and ${plural(nUsed, "used listing")}, kept 5 years. For example ${picks.map(esc).join(", ")}.`
      : `No other car costs about the same as keeping yours. See what costs a little more.`}</div>
    <button type="button" class="btn-primary small" onclick="openAlternatives('${esc(rec.id)}')">See the alternatives →</button>
  </div>`;
}

// ── Switch plan: buy, sell, buy again ──────────────────────────────
// Every rhythm over a horizon (new every k years, a 1–3-year-old every k years, after keeping yours s years),
// in today's rupees, against the base plan: keep each car as long as it may be driven.
const JR_DEFAULTS = { horizon: 10, start: "any", kind: "all", band: "5", sort: "newest" };
const JR_BANDS = { "0": 0, "5": 0.05, "10": 0.10, "20": 0.20, "all": Infinity };
const JR_CHIPS = {
  kind: [["all", "New or nearly new"], ["new", "Brand new"], ["used", "Nearly new (1–3 yrs)"]],
  band: [["0", "Same or less"], ["5", "Up to +5%"], ["10", "+10%"], ["20", "+20%"], ["all", "Any cost"]],
  sort: [["newest", "Newest car"], ["cheap", "Lowest cost"], ["cars", "Most cars"]],
};
let _jrF = Object.assign({}, JR_DEFAULTS, (() => { try { return JSON.parse(localStorage.getItem("jrFilters") || "{}"); } catch (e) { return {}; } })(), { horizon: JR_DEFAULTS.horizon });
let _jr = null;                // { id, rec, data }
let _jrPick = null;            // plan id shown in the picked card
let _jrChart = null;
const _jrCache = new Map();

function fetchJourney(rec, horizon) {
  const body = Object.assign(altPayload(rec), { horizon });
  const key = JSON.stringify(body);
  if (!_jrCache.has(key)) {
    const pr = api("/api/device/switch-plan", body);
    pr.catch(() => _jrCache.delete(key));
    if (_jrCache.size > 8) _jrCache.clear();
    _jrCache.set(key, pr);
  }
  return _jrCache.get(key);
}

const jrYear = (t) => THIS_YEAR + t;
const lcFirst = (t) => t.charAt(0).toLowerCase() + t.slice(1);
function jrCarWord(p, model, article) {
  if (p.kind === "used") return `${article ? "a " : ""}${p.age_bought}-year-old ${model}`;
  return `${article ? "a " : ""}new ${model}`;
}
// "Keep yours to 2028, then a 1-year-old Compass every 4 years"
function jrTitle(p, data) {
  const H = data.horizon, model = data.car.model, left = H - p.start;
  if (p.kind === "keep") return `Keep yours all ${H} years`;
  const once = p.every >= left;
  const rhythm = once ? `${jrCarWord(p, model, true)}, kept ${plural(left, "year")}` : `${jrCarWord(p, model, true)} ${jrEvery(p.every)}`;
  if (!data.owned) return cap(once ? `one ${jrCarWord(p, model, false)}, kept ${plural(left, "year")}` : rhythm);
  return p.start === 0 ? `Sell yours now, then ${rhythm}` : `Keep yours to ${jrYear(p.start)}, then ${rhythm}`;
}
const jrEvery = (k) => k === 1 ? "every year" : `every ${k} years`;
const jrYrs = (a) => `${a} ${a === 1 ? "yr" : "yrs"}`;
function jrDiff(p) {
  const pct = Math.round(p.vs_base * 100);
  if (Math.abs(pct) <= 1) return `<span class="alt-diff same">about the same</span>`;
  return `<span class="alt-diff ${pct > 0 ? "up" : "down"}">${pct > 0 ? "+" : "−"}${Math.abs(pct)}% vs base</span>`;
}
function jrDiffText(p) {
  const pct = Math.round(p.vs_base * 100);
  return Math.abs(pct) <= 1 ? "about the same money as" : pct > 0 ? `${pct}% more than` : `${-pct}% less than`;
}
function jrBadges(p, data) {
  const b = [];
  if (p.id === data.base_id) b.push(["base", "Base plan"]);
  if (p.id === data.newest_id) b.push(["newest", "Newest car for the money"]);
  if (p.id === data.cheapest_id) b.push(["cheap", "Cheapest"]);
  if (p.within_all && p.id !== data.base_id) b.push(["sure", "Within 5% in good, likely and bad cases"]);
  return b.map(([c, t]) => `<span class="jr-badge ${c}">${esc(t)}</span>`).join("");
}

function jrRows(data, f) {
  const max = JR_BANDS[f.band] ?? 0.05;
  const rows = data.plans.filter(p => {
    if (p.id === data.base_id) return true;
    if (f.kind !== "all" && p.kind !== f.kind) return false;
    if (data.owned && f.start !== "any" && p.start !== Number(f.start)) return false;
    return p.vs_base <= max + 1e-9;
  });
  const by = {
    newest: (a, b) => (a.average_age - b.average_age) || (a.cost_per_year - b.cost_per_year),
    cheap: (a, b) => a.cost_per_year - b.cost_per_year,
    cars: (a, b) => (b.cars - a.cars) || (a.cost_per_year - b.cost_per_year),
  }[f.sort] || ((a, b) => a.cost_per_year - b.cost_per_year);
  return rows.sort(by);
}

function renderJourneyControls(data) {
  const chips = Object.assign({}, JR_CHIPS, {
    horizon: data.horizons.map(h => [h, `${h} years`]),
    start: [["any", "Any"], ...data.starts.map(s => [s, s === 0 ? "Sell now" : String(jrYear(s))])],
  });
  if (_jrF.start !== "any" && !data.starts.includes(Number(_jrF.start))) _jrF.start = "any";
  document.getElementById("jf-start-row").style.display = data.owned ? "" : "none";
  for (const name of ["horizon", "start", "kind", "band", "sort"]) {
    const el = document.getElementById("jf-" + name);
    el.innerHTML = chips[name].map(([v, t]) =>
      `<button type="button" role="radio" aria-checked="${String(v) === String(_jrF[name])}" class="seg-btn${String(v) === String(_jrF[name]) ? " active" : ""}" data-v="${esc(v)}">${esc(t)}</button>`).join("");
    el.onclick = async (e) => {
      const b = e.target.closest(".seg-btn"); if (!b) return;
      _jrF[name] = name === "horizon" ? Number(b.dataset.v) : b.dataset.v;
      try { localStorage.setItem("jrFilters", JSON.stringify(Object.assign({}, _jrF, { start: "any", horizon: JR_DEFAULTS.horizon }))); } catch (err) {}
      if (name === "horizon") { await loadJourney(_jr.id); return; }
      renderJourneyControls(_jr.data);
      renderJourneyList();
    };
  }
}

function renderJourneyAnswer(data) {
  const P = Object.fromEntries(data.plans.map(p => [p.id, p]));
  const base = P[data.base_id], newest = P[data.newest_id], cheap = P[data.cheapest_id], bnew = P[data.best_new_id];
  const car = data.car, H = data.horizon;
  document.getElementById("jr-subtitle").textContent =
    `Every buy-sell-buy rhythm for your ${car.brand} ${car.model} over the next ${H} years, costed for ${cap(car.city)} at ${Number(car.monthly_km).toLocaleString("en-IN")} km a month, in today's rupees.`;
  const pickBtn = (p, t) => p ? `<button type="button" class="link-btn" data-jr-pick="${esc(p.id)}">${t}</button>` : "";
  let main, note;
  if (newest) {
    main = `${newest.kind === "new" ? "Yes" : "Yes, with a nearly-new car"}: ${esc(jrTitle(newest, data))}`;
    note = `That's ${plural(newest.cars, "car")} in ${H} years with an average age of <b>${newest.average_age} years</b> (instead of ${base.average_age}), for
      <b>${fmtL(newest.per_month)} a month</b>: ${jrDiffText(newest)} the base plan (${esc(lcFirst(jrTitle(base, data)))}, ${fmtL(base.per_month)} a month). ${pickBtn(newest, "See the journey ↓")}`;
  } else {
    main = "Not for the same money";
    note = `Every way of switching more often costs over ${Math.round(data.band * 100)}% more than the base plan (${esc(lcFirst(jrTitle(base, data)))}, ${fmtL(base.per_month)} a month). Widen the cost band below to see what it takes.`;
  }
  const bits = [];
  if (bnew) bits.push(`<li><b>Brand new more often</b>: ${esc(lcFirst(jrTitle(bnew, data)))} costs ${fmtL(bnew.per_month)} a month (${jrDiffText(bnew)} base).
    ${car.on_road_extra ? `Each new car pays about <b>${fmtL(car.on_road_extra)}</b> again in road tax, registration and first-year insurance, and` : "Each new car"} loses about <b>${fmtL(car.first_year_loss)}</b> in its first year: that's what makes brand-new switching dear. A 1–3-year-old car has already paid both. ${pickBtn(bnew, "See it")}</li>`);
  if (cheap && cheap.id !== data.base_id) bits.push(`<li><b>Cheapest of all</b>: ${esc(lcFirst(jrTitle(cheap, data)))}, ${fmtL(cheap.per_month)} a month (${jrDiffText(cheap)} base). ${pickBtn(cheap, "See it")}</li>`);
  if (data.owned) bits.push(`<li>Your car can stay on the road until about ${jrYear(car.life_years)} (${esc(car.end_rule)}); it's worth about ${fmtL(car.sell_now)} today.</li>`);
  document.getElementById("jr-answer").innerHTML = `<div class="headline-card jr-answer-card">
    <div class="headline-badge">CAN YOU KEEP SWITCHING FOR THE SAME MONEY?</div>
    <div class="headline-main jr-main">${main}</div>
    <div class="headline-note">${note}</div>
    ${bits.length ? `<ul class="jr-bits">${bits.join("")}</ul>` : ""}
  </div>`;
  document.getElementById("jr-answer").onclick = jrPickClick;
}

function jrPickClick(e) {
  const b = e.target.closest("[data-jr-pick]"); if (!b) return;
  _jrPick = b.dataset.jrPick;
  renderJourneyList();
  document.getElementById("jr-pick").scrollIntoView({ behavior: "smooth", block: "start" });
}

function jrLegLabel(leg) {
  return leg.kind === "yours" ? "Yours" : leg.kind === "new" ? "New" : `${Math.round(leg.age_from)}-yr-old`;
}

function renderJourneyPick(data) {
  const P = Object.fromEntries(data.plans.map(p => [p.id, p]));
  const p = P[_jrPick] || P[data.base_id];
  const base = P[data.base_id], H = data.horizon, model = data.car.model;
  document.getElementById("jr-pick-head").innerHTML = `<div class="alt-head">
      <div class="alt-title"><div class="alt-name">${esc(jrTitle(p, data))}</div>
        <div class="alt-var">${plural(p.cars, "car")} bought in ${H} years · average age ${p.average_age} years · net ${fmtL(p.cash_out)} put into cars</div>
        <div class="jr-badges">${jrBadges(p, data)}</div></div>
      <div class="alt-cost"><b>${fmtL(p.per_month)}</b><small>/month</small>${p.id === data.base_id ? "" : jrDiff(p)}
        <span class="jr-range">${fmtL(Math.min(p.range.good, p.range.bad) / 12)}–${fmtL(Math.max(p.range.good, p.range.bad) / 12)} good to bad</span></div>
    </div>`;
  document.getElementById("jr-timeline").innerHTML = `<div class="jr-bar">${p.legs.map(l =>
      `<div class="jr-leg ${l.kind}" style="flex:${l.to - l.from}" title="${esc(jrLegLabel(l))}: ${jrYear(l.from)}–${jrYear(l.to)}">
        <span class="jr-leg-name">${esc(jrLegLabel(l))}</span><span class="jr-leg-yrs">${jrYear(l.from)}–${String(jrYear(l.to)).slice(2)}</span></div>`).join("")}</div>`;
  const steps = [];
  p.legs.forEach((l, i) => {
    const run = l.running.length ? l.running.reduce((a, b) => a + b, 0) / l.running.length / 12 : 0;
    const what = l.kind === "yours" ? `your ${model}` : `${jrCarWord({ kind: l.kind, age_bought: Math.round(l.age_from) }, model, true)}`;
    let head;
    if (l.kind === "yours") head = `Keep your ${esc(model)} <span class="muted">(worth ${fmtL(l.buy)} today)</span>`;
    else if (i === 0 && !data.owned) head = `Buy ${esc(what)} for <b>${fmtL(l.buy)}</b> <span class="muted">${l.kind === "new" ? (data.car.all_in_price ? "all-in" : "on-road") : "dealer price + transfer"}</span>`;
    else head = `Sell for ${fmtL(i ? p.legs[i - 1].sell : data.car.sell_now)}, buy ${esc(what)} for ${fmtL(l.buy)}: <b>add ${fmtL(Math.max(0, l.topup))}</b>${l.topup < 0 ? ` <span class="muted">(${fmtL(-l.topup)} back)</span>` : ""}`;
    steps.push(`<li><span class="jr-y">${jrYear(l.from)}</span><div>${head}<div class="muted">Runs about ${fmtL(run)} a month (fuel, insurance, servicing) for ${plural(l.to - l.from, "year")}</div></div></li>`);
  });
  const last = p.legs[p.legs.length - 1];
  steps.push(`<li><span class="jr-y">${jrYear(H)}</span><div>You hold a ${last.age_to}-year-old ${esc(model)} worth about <b>${fmtL(last.sell)}</b> <span class="muted">(counted as money back)</span></div></li>`);
  document.getElementById("jr-steps").innerHTML = `<ol class="jr-steps">${steps.join("")}</ol>`;

  if (_jrChart) { _jrChart.destroy(); _jrChart = null; }
  const text = cssVar("--text-muted"), grid = cssVar("--border");
  const labels = p.cumulative.map((_, y) => String(jrYear(y)));
  const datasets = [{ label: p.id === data.base_id ? "Base plan" : "This plan", data: p.cumulative, borderColor: cssVar("--sage"), backgroundColor: cssVar("--sage"),
    tension: 0, pointRadius: 3, borderWidth: 2.5, stepped: false }];
  if (p.id !== data.base_id) datasets.push({ label: "Base plan", data: base.cumulative, borderColor: cssVar("--accent"), backgroundColor: cssVar("--accent"),
    borderDash: [6, 4], pointRadius: 0, borderWidth: 2 });
  _jrChart = new Chart(document.getElementById("jr-chart"), {
    type: "line", data: { labels, datasets },
    options: {
      responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "top", labels: { font: { size: 11 }, color: text, boxWidth: 12 } },
        tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmtL(c.parsed.y)}` } } },
      scales: {
        x: { ticks: { font: { size: 11 }, color: text }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { callback: v => fmtL(v), maxTicksLimit: 6, font: { size: 11 }, color: text }, grid: { color: grid } },
      },
    },
  });
}

function renderJourneyList() {
  if (!_jr) return;
  const data = _jr.data;
  const rows = jrRows(data, _jrF);
  if (!data.plans.some(p => p.id === _jrPick)) _jrPick = data.newest_id || data.base_id;
  const n = rows.length - 1;
  document.getElementById("jr-summary").innerHTML = `<div class="alt-count">${n > 0
    ? `<b>${plural(n, "other plan")}</b> ${_jrF.band === "all" ? "at any cost, against" : `cost ${_jrF.band === "0" ? "the same as or less than" : `up to ${_jrF.band}% more than`}`} the base plan (${fmtL(rows.find(r => r.id === data.base_id).per_month)}/month).`
    : "No other plan fits these filters. Try a wider cost band."} Tap a plan to see its journey.</div>`;
  document.getElementById("jr-list").innerHTML = rows.slice(0, 40).map(p => `
    <button type="button" class="card jr-row${p.id === _jrPick ? " picked" : ""}" data-jr-pick="${esc(p.id)}">
      <div class="jr-row-main"><div class="jr-row-name">${esc(jrTitle(p, data))}</div>
        <div class="jr-row-meta">${plural(p.cars, "car")} · average age ${jrYrs(p.average_age)} · net ${fmtL(p.cash_out)} into cars</div>
        <div class="jr-badges">${jrBadges(p, data)}</div></div>
      <div class="alt-sub-cost"><b>${fmtL(p.per_month)}</b><small>/mo</small>${p.id === data.base_id ? `<span class="alt-diff same">yardstick</span>` : jrDiff(p)}</div>
    </button>`).join("");
  document.getElementById("jr-list").onclick = jrPickClick;
  renderJourneyPick(data);
}

function renderJourneyHow(data) {
  const c = data.car;
  document.getElementById("jr-how").innerHTML = `<ul>
    <li><b>The base plan</b> keeps each car for as long as it may be driven within the ${data.horizon} years${data.owned ? `: yours to ~${jrYear(c.life_years)}, then a new one` : ""}. Every plan is compared with it.</li>
    <li><b>Cost per month</b> = everything you pay (car prices, fuel, insurance, servicing) minus everything you get back (each sale, and what the car you hold at the end is worth), spread evenly over the ${data.horizon} years with ${(data.assumptions.discount_rate * 100).toFixed(1)}% a year interest on money tied up in cars. All in today's rupees: a car costs the same in ${jrYear(5)} as today.</li>
    <li><b>Brand new</b> means the on-road price${c.on_road_extra ? ` (about ${fmtL(c.on_road_extra)} above the ${fmtL(c.ex_showroom)} ex-showroom price)` : ""} every time. <b>Nearly new</b> is the same car 1–3 years old, bought from a dealer at the asking price (what an owner gets plus the dealer's margin) plus ${fmtL(data.transfer_cost)} transfer paperwork. You always sell at what an owner gets, below the dealer's price.</li>
    <li>Your <b>no-claim bonus</b> moves with you to the next car, so insurance doesn't restart at full price.</li>
    <li>Age limits where you drive apply (${esc(c.end_rule)}): a plan never keeps a car past them.</li>
    <li>Not included: haggling, accessories you move across, loan interest above the ${(data.assumptions.discount_rate * 100).toFixed(1)}%, and new-car prices rising faster than inflation (that would make brand-new switching dearer still).</li>
  </ul>`;
}

async function loadJourney(id) {
  const rec = Devices.get(id);
  document.getElementById("jr-error").style.display = "none";
  document.getElementById("jr-answer").innerHTML = `<div class="skeleton">Costing every buy-sell-buy rhythm for you…</div>`;
  try {
    const data = await fetchJourney(rec, _jrF.horizon);
    if (_activeDeviceId !== id) return;
    _jr = { id, rec, data };
    if (!data.plans.some(p => p.id === _jrPick)) _jrPick = data.newest_id || data.base_id;
    renderJourneyAnswer(data);
    renderJourneyControls(data);
    renderJourneyList();
    renderJourneyHow(data);
  } catch (e) {
    const err = document.getElementById("jr-error");
    err.textContent = e.message || "Couldn't work out the switch plan.";
    err.style.display = "";
    document.getElementById("jr-answer").innerHTML = "";
  }
}

async function openJourney(id) {
  const rec = Devices.get(id);
  if (!rec || rec.device_type !== "car") return goHome();
  restoreOwnAssumptions();
  pushView({ view: "journey", id });
  _activeDeviceId = id;
  destroyCharts();
  if (!_allDevices.length) await loadDevices(); else renderSidebar(_allDevices);
  showPanel("journey-panel", null);
  _jrPick = null;
  document.getElementById("jr-list").innerHTML = "";
  document.getElementById("jr-summary").innerHTML = "";
  await loadJourney(id);
}

// On the car's page: one line on whether switching often can cost the same, with a link to the full plan.
async function renderJourneyTeaser(rec) {
  const box = document.getElementById("journey-teaser");
  if (!box) return;
  box.innerHTML = "";
  if (!rec || rec.shared || rec.device_type !== "car" || !Devices.get(rec.id)) return;
  let data;
  try { data = await fetchJourney(rec, JR_DEFAULTS.horizon); } catch (e) { return; }
  if (!_activeDevice || _activeDevice.id !== rec.id) return;
  const P = Object.fromEntries(data.plans.map(p => [p.id, p]));
  const newest = P[data.newest_id], base = P[data.base_id], bnew = P[data.best_new_id];
  const text = newest
    ? `Over ${data.horizon} years, <b>${esc(lcFirst(jrTitle(newest, data)))}</b> keeps you in a newer car (average age ${newest.average_age} years instead of ${base.average_age}) for ${jrDiffText(newest)} keeping each car as long as it's allowed.`
    : `Switching more often than keeping each car as long as it's allowed costs over ${Math.round(data.band * 100)}% more.`;
  box.innerHTML = `<div class="card alt-teaser jr-teaser">
    <div class="alt-t-title">🔄 Switch plan: a newer car for the same money?</div>
    <div class="alt-t-text">${text}${bnew ? ` Brand new ${jrEvery(bnew.every)}: ${bnew.vs_base > 0 ? "+" : ""}${Math.round(bnew.vs_base * 100)}%.` : ""}</div>
    <button type="button" class="btn-primary small" onclick="openJourney('${esc(rec.id)}')">See the switch plan →</button>
  </div>`;
}
