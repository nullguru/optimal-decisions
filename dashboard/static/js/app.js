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
}

function syncThemeUi() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  document.getElementById("theme-toggle").textContent = dark ? "☀️" : "🌙";
  // Match the phone's status bar to the app's own theme, not just the system one.
  document.querySelectorAll('meta[name="theme-color"]').forEach(m => { m.content = cssVar("--surface") || (dark ? "#262019" : "#fffdfa"); });
}

// ── Navigation ─────────────────────────────────────────────────────
const PANELS = ["home-panel", "device-panel", "compare-panel", "scrappage-panel", "empty-state"];

const TOP_TITLES = { "compare-panel": "Compare & Switch", "scrappage-panel": "Ban check" };

function showPanel(id, nav) {
  PANELS.forEach(p => { document.getElementById(p).style.display = p === id ? "" : "none"; });
  document.querySelectorAll("#side-nav [data-nav]").forEach(b => b.classList.toggle("active", b.dataset.nav === nav));
  // On phones the device page belongs to the Home tab.
  document.querySelectorAll("#bottom-nav [data-nav]").forEach(b => b.classList.toggle("active", b.dataset.nav === (nav || "home")));
  document.getElementById("main").scrollTop = 0;
  window.scrollTo(0, 0);
  if (id !== "device-panel") document.body.classList.remove("has-unsaved");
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
  if (state.view === "compare") return "#compare";
  if (state.view === "scrap") return "#ban-check";
  return location.pathname;
}

function pushView(state) {
  if (_restoring) return;
  const cur = history.state;
  if (cur && cur.view === state.view && cur.id === state.id) return;
  if (!cur) { history.replaceState(state, "", viewHash(state)); return; }
  history.pushState(state, "", viewHash(state));
  _navDepth++;
}

async function routeTo(state) {
  _restoring = true;
  try {
    if (state.view === "device" && state.id) await selectDevice(state.id);
    else if (state.view === "compare") await openCompare();
    else if (state.view === "scrap") await openScrappage();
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
  if (h === "compare") return { view: "compare" };
  if (h === "ban-check") return { view: "scrap" };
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
}

document.addEventListener("DOMContentLoaded", async () => {
  syncThemeUi();
  setOffline(!navigator.onLine);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAddModal(); });
  const start = stateFromUrl();
  const wantsAdd = new URLSearchParams(location.search).get("action") === "add";  // home-screen shortcut
  history.replaceState(start, "", viewHash(start));
  await routeTo(start);
  if (wantsAdd) openAddModal();
  // Installable app: cache the app files so it opens offline.
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
});

// ── Sidebar ────────────────────────────────────────────────────────
async function loadDevices() {
  _allDevices = (await api("/api/devices")).devices || [];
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
  pushView({ view: "device", id });
  let device;
  try { device = await api(`/api/devices/${id}`); } catch (e) { return goHome(); }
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
  updateControlsSummary();

  const onChange = () => { markDirty(true); updateControlsSummary(); scheduleLive(); };
  document.getElementById("holding-slider").oninput = (e) => { document.getElementById("holding-label").textContent = e.target.value; onChange(); };
  document.getElementById("km-slider").oninput = (e) => { document.getElementById("km-label").textContent = e.target.value; onChange(); };
  document.getElementById("ctl-km").oninput = onChange;
  ["ctl-city", "ctl-fuel", "ctl-owners", "ctl-replacement"].forEach(cid => { document.getElementById(cid).onchange = onChange; });
  document.getElementById("analyse-btn").onclick = saveLive;
  markDirty(!device.analysis_cache);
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
  btn.textContent = dirty ? "Save changes" : "Saved ✓";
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
      api("/api/device/tco", payload),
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
  const btn = document.getElementById("analyse-btn");
  btn.textContent = "Saving…"; btn.disabled = true;
  try {
    const payload = currentControlPayload();
    await api(`/api/devices/${_activeDevice.id}`, payload, "PATCH");
    const result = await api(`/api/devices/${_activeDevice.id}/analyse`, {
      holding_years: payload.holding_years, replacement_id: payload.replacement_id,
    });
    _activeDevice.fields = Object.assign({}, _activeDevice.fields, payload);
    _activeDevice.analysis_cache = { holding_years: payload.holding_years, result };
    await loadDevices();
    markDirty(false);
  } catch (e) {
    alert("Couldn't save: " + e.message);
    markDirty(true);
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

function headlineHTML(result) {
  const d = result.decision;
  const dev = result.device;
  const name = deviceName(dev);
  const rule = dev.end_of_life_rule;
  const eolLine = rule && !dev.past_end_of_life
    ? `<div class="headline-eol">Useful life: about ${plural(dev.life_years, "more year")} (until ~${yearOf(dev.life_years)}) · ${esc(rule)}</div>` : "";
  const range = (b) => b ? `<span class="range-chip" title="Likely range, given uncertainty in resale prices">${fmtL(b.low)}–${fmtL(b.high)}/yr</span>` : "";

  if (d) {
    const rep = esc(d.replacement.label);
    const keep = fmtL(d.current_cost_per_year);
    const repCost = fmtL(d.replacement_cost_per_year);
    const save = Math.abs(d.yearly_saving_by_keeping);
    if (d.reason === "end_of_life") {
      return `<div class="headline-card sell">
        <div class="headline-badge">TIME TO REPLACE</div>
        <div class="headline-main">Replace it now</div>
        <div class="headline-note">It's past the end of its useful life (${esc(rule || "end of life")}). Selling soon gets you the most back: it's worth about ${fmtL(dev.market_value_now)} today.</div>
      </div>`;
    }
    if (d.verdict === "replace_now") {
      return `<div class="headline-card sell">
        <div class="headline-badge">OUR ADVICE</div>
        <div class="headline-main">Sell it and replace it now</div>
        <div class="headline-note">Keeping it costs about <b>${keep}/yr</b>. ${cap(rep)} would cost about <b>${repCost}/yr</b>, saving you roughly <b>${fmtL(save)} a year</b>.</div>
        ${eolLine}
      </div>`;
    }
    if (d.sell_in_years != null) {
      return `<div class="headline-card keep">
        <div class="headline-badge">OUR ADVICE</div>
        <div class="headline-main">Keep it ~${plural(d.sell_in_years, "more year")}
          <span class="headline-sub">then replace it, around ${yearOf(d.sell_in_years)}</span></div>
        <div class="headline-note">For now, keeping it costs about <b>${keep}/yr</b>, less than ${rep} at <b>${repCost}/yr</b>. After about ${yearOf(d.sell_in_years)}, ageing costs tip the balance.</div>
        ${eolLine}
      </div>`;
    }
    return `<div class="headline-card keep">
      <div class="headline-badge">OUR ADVICE</div>
      <div class="headline-main">Keep it <span class="headline-sub">for the rest of its useful life</span></div>
      <div class="headline-note">Keeping it costs about <b>${keep}/yr</b>. ${cap(rep)} would cost <b>${repCost}/yr</b>, so keeping it saves you about <b>${fmtL(save)} a year</b>.</div>
      ${eolLine}
    </div>`;
  }

  // Brand-new device: the ideal lifespan.
  const band = result.optimal_hold_year_band || {};
  const opt = result.optimal_hold_year;
  let note;
  if (result.optimal_at_limit) note = "Costs per year keep falling right up to the end of its life, so keep it as long as you can.";
  else if (band.low !== band.high) note = `Selling anywhere from ${band.low} to ${band.high} years costs within 5% of that, so you have flexibility.`;
  else note = `Year ${opt} is clearly the cheapest point to sell.`;
  return `<div class="headline-card">
    <div class="headline-badge">CHEAPEST WAY TO OWN ${esc(name.toUpperCase())}</div>
    <div class="headline-main">Keep it about ${plural(opt, "year")}
      <span class="headline-sub">then sell (around ${yearOf(opt)}) · ≈ ${fmtL(result.optimal_euac)}/yr ${range(result.optimal_euac_band)}</span></div>
    <div class="headline-note">${note}</div>
    ${eolLine}
  </div>`;
}

function renderAnalysisResults(result) {
  _lastResult = result;
  if (_activeDevice) renderScrappageBanner(_activeDevice);
  const dev = result.device;
  const s = result.summary || {};

  document.getElementById("headline-card").innerHTML = headlineHTML(result);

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
  cards.push({ label: `Keeping it ${plural(plan, "more year")}`, value: fmtL(s.plan_cost), accent: true,
    note: `≈ ${fmtL(s.plan_cost_per_year)}/yr · then sell for ~${fmtL(s.final_resale_value)}`,
    tip: "Value lost plus running costs (fuel, insurance, maintenance) over your plan, as cash." });
  document.getElementById("summary-cards").innerHTML = cards.map(c => `
    <div class="stat-card${c.accent ? " accent" : ""}">
      <div class="stat-label">${c.label}${c.tip ? ` <span class="info" tabindex="0" data-tip="${esc(c.tip)}">ⓘ</span>` : ""}</div>
      <div class="stat-value">${c.value}</div>
      ${c.note ? `<div class="stat-note">${c.note}</div>` : ""}
    </div>`).join("");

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
  if (!confirm(`Delete ${d ? deviceName(d) : "this device"}? This can't be undone.`)) return;
  try {
    await api(`/api/devices/${id}`, undefined, "DELETE");
  } catch (e) {
    alert("Couldn't delete: " + e.message);
    return;
  }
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
  container.innerHTML = `
    <div class="form-row">
      <div class="form-group"><label for="f-brand">Brand <span class="req">*</span></label>
        <input id="f-brand" name="brand" list="brand-list" placeholder="e.g. ${deviceType === "car" ? "Hyundai" : "Samsung"}" autocomplete="off" required />
        <datalist id="brand-list">${brands.map(b => `<option value="${esc(b)}">`).join("")}</datalist></div>
      <div class="form-group"><label for="f-model">Model <span class="req">*</span></label>
        <input id="f-model" name="model" placeholder="${esc(schema.model_placeholder || "")}" autocomplete="off" required /></div>
    </div>
    ${basic.map(f => fieldHTML(f, cities)).join("")}
    ${more.length ? `<details class="more-fields"><summary>More details (optional)</summary>${more.map(f => fieldHTML(f, cities)).join("")}</details>` : ""}`;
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

  if (!payload.brand || !payload.model) return showErr("Enter the brand and model.");
  if (!(payload.purchase_price > 0)) return showErr("Enter the price you paid.");
  if (payload.current_age_years === undefined) return showErr("Enter how old it is (0 if it's new).");
  if (payload.current_age_years < 0 || payload.current_age_years > 40) return showErr("Age should be between 0 and 40 years.");

  const btn = document.getElementById("save-device-btn");
  btn.textContent = "Saving…";
  btn.disabled = true;
  try {
    const dev = await api("/api/devices", payload);
    // Cache an analysis right away so the dashboard shows advice.
    try { await api(`/api/devices/${dev.id}/analyse`, { holding_years: 5 }); } catch (e) { /* shown on open */ }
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
  const payloadFor = (rec, extra) => Object.assign({}, rec.fields, {
    device_type: rec.device_type, brand: rec.brand, model: rec.model, holding_years: 5,
  }, extra || {});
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
