/* ── Asset TCO Tracker — Frontend ────────────────────────────────── */
"use strict";

// ── State ──────────────────────────────────────────────────────────
let _activeDeviceId = null;
let _activeFilter = "all";
let _chart = null;            // single always-visible main chart
let _deviceTypeFields = null; // cached from /api/device/types
let _selectedDeviceType = null;
let _referenceData = null; // cached from /api/reference (brands etc.)

// ── Formatting helpers ─────────────────────────────────────────────
const fmt = (n) =>
  "₹" + Math.round(n).toLocaleString("en-IN");

function timeSince(iso) {
  if (!iso) return "Never analysed";
  const d = new Date(iso);
  const diff = (Date.now() - d) / 1000;
  if (diff < 60) return "Just now";
  if (diff < 3600) return Math.floor(diff / 60) + "m ago";
  if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
  return Math.floor(diff / 86400) + "d ago";
}

function deviceIcon(type) {
  return type === "car" ? "🚗" : type === "phone" ? "📱" : "📦";
}

function destroyCharts() {
  if (_chart) { _chart.destroy(); _chart = null; }
}

// ── Load & render sidebar device list ──────────────────────────────
async function loadDevices() {
  const res = await fetch("/api/devices");
  const json = await res.json();
  const devices = json.devices || [];
  renderSidebar(devices);
}

function renderSidebar(devices) {
  const list = document.getElementById("device-list");
  const filtered = _activeFilter === "all"
    ? devices
    : devices.filter(d => d.device_type === _activeFilter);

  if (filtered.length === 0) {
    list.innerHTML = `<div class="device-list-empty">No devices yet.<br>Click "+ Add Device".</div>`;
    return;
  }

  list.innerHTML = filtered.map(d => {
    const lastRun = d.analysis_cache
      ? timeSince(d.analysis_cache.run_at)
      : "Not analysed";
    const selected = d.id === _activeDeviceId ? " selected" : "";
    return `
      <div class="device-card${selected}" onclick="selectDevice('${d.id}')" data-id="${d.id}">
        <span class="device-card-icon">${deviceIcon(d.device_type)}</span>
        <div class="device-card-info">
          <div class="device-card-name">${d.brand} ${d.model}</div>
          <div class="device-card-meta">${lastRun}</div>
        </div>
      </div>`;
  }).join("");
}

// ── Init ───────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => { goHome(); });

// ── Navigation ─────────────────────────────────────────────────────
function setNav(which) {
  document.querySelectorAll(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.nav === which));
}

async function goHome() {
  _activeDeviceId = null;
  destroyCharts();
  document.getElementById("device-panel").style.display = "none";
  document.getElementById("compare-panel").style.display = "none";
  document.getElementById("empty-state").style.display = "none";
  document.getElementById("scrappage-panel").style.display = "none";
  document.getElementById("home-panel").style.display = "";
  setNav("home");
  await renderHome();
}

let _homeFilter = localStorage.getItem("homeFilter") || "all";
let _homeSel = new Set();

function setHomeFilter(f) {
  _homeFilter = f;
  try { localStorage.setItem("homeFilter", f); } catch (e) {}
  _homeSel.clear();
  renderHome();
}

function toggleHomeSel(id, cb) {
  if (cb.checked) _homeSel.add(id); else _homeSel.delete(id);
  document.querySelector(`.home-card[data-id="${id}"]`)?.classList.toggle("selected", cb.checked);
  updateCompareBar();
}

function updateCompareBar() {
  const bar = document.getElementById("home-compare-bar");
  if (!bar) return;
  bar.innerHTML = _homeSel.size >= 2
    ? `<button class="btn-primary" onclick="compareSelected()">⇄ Compare ${_homeSel.size} selected</button>`
    : (_homeSel.size === 1 ? `<span class="hint-inline">Select one more to compare</span>` : "");
}

function compareSelected() {
  openCompare(Array.from(_homeSel));
}

async function renderHome() {
  const devices = (await (await fetch("/api/devices")).json()).devices || [];
  renderSidebar(devices);

  const analysed = devices.filter(d => d.analysis_cache);
  const stat = (label, value) => `<div class="stat-card"><div class="stat-label">${label}</div><div class="stat-value">${value}</div></div>`;
  document.getElementById("home-stats").innerHTML =
    stat("Devices tracked", devices.length) +
    stat("Analyses run", analysed.length) +
    stat("Cars", devices.filter(d => d.device_type === "car").length) +
    stat("Phones", devices.filter(d => d.device_type === "phone").length);

  // filter chips + compare bar
  const chip = (f, label) => `<button class="filter-btn ${_homeFilter === f ? "active" : ""}" onclick="setHomeFilter('${f}')">${label}</button>`;
  document.getElementById("home-toolbar").innerHTML =
    `<div class="home-filters">${chip("all", "All")}${chip("car", "🚗 Cars")}${chip("phone", "📱 Phones")}</div>
     <span id="home-compare-bar"></span>`;

  const shown = _homeFilter === "all" ? devices : devices.filter(d => d.device_type === _homeFilter);

  // Best value = lowest cost/yr among analysed devices currently shown
  // (only meaningful when 2+ are comparable).
  const analysedShown = shown.filter(d => d.analysis_cache);
  const bestId = analysedShown.length >= 2
    ? analysedShown.reduce((a, b) => b.analysis_cache.result.optimal_euac < a.analysis_cache.result.optimal_euac ? b : a).id
    : null;

  document.getElementById("home-cards").innerHTML = shown.map(d => {
    const a = d.analysis_cache;
    const summary = a
      ? `<div class="hc-summary"><span class="hc-opt">Year ${a.result.optimal_hold_year}</span> best · ${fmtL(a.result.optimal_euac)}/yr</div>`
      : `<div class="hc-summary muted">Not analysed yet</div>`;
    const checked = _homeSel.has(d.id) ? "checked" : "";
    const badge = d.id === bestId
      ? `<span class="best-badge" title="Lowest cost per year among your analysed devices">★ Best value</span>` : "";
    return `<div class="home-card${checked ? " selected" : ""}" data-id="${d.id}" onclick="selectDevice('${d.id}')">
      <input type="checkbox" class="hc-check" ${checked} title="Select to compare"
             onclick="event.stopPropagation(); toggleHomeSel('${d.id}', this)" />
      <div class="hc-top"><span class="hc-icon">${deviceIcon(d.device_type)}</span>
        <div><div class="hc-name">${d.brand} ${d.model}</div>
        <div class="hc-meta">${d.device_type} · ${timeSince(d.added_at)}</div></div></div>
      ${summary}${badge}</div>`;
  }).join("") + `<div class="home-card add" onclick="openAddModal()"><span>＋</span> Add device</div>`;
  updateCompareBar();

  const recent = analysed.slice()
    .sort((x, y) => new Date(y.analysis_cache.run_at) - new Date(x.analysis_cache.run_at)).slice(0, 6);
  document.getElementById("home-recent").innerHTML = recent.length
    ? `<div class="recent-list">` + recent.map(d => {
        const r = d.analysis_cache.result;
        return `<div class="recent-row" onclick="selectDevice('${d.id}')">
          <span class="rr-name">${deviceIcon(d.device_type)} ${d.brand} ${d.model}</span>
          <span class="rr-when">${timeSince(d.analysis_cache.run_at)}</span>
          <span class="rr-result">Year ${r.optimal_hold_year} · ${fmtL(r.optimal_euac)}/yr</span>
        </div>`;
      }).join("") + `</div>`
    : `<div class="hint-inline">No analyses yet — open a device and hit Save to cache one.</div>`;
}

// ── Select & display a device ──────────────────────────────────────
async function selectDevice(id) {
  _activeDeviceId = id;

  // Highlight in sidebar
  document.querySelectorAll(".device-card").forEach(c => {
    c.classList.toggle("selected", c.dataset.id === id);
  });

  const res = await fetch(`/api/devices/${id}`);
  if (!res.ok) return;
  const device = await res.json();

  // Switch panels
  document.getElementById("empty-state").style.display = "none";
  document.getElementById("home-panel").style.display = "none";
  document.getElementById("compare-panel").style.display = "none";
  document.getElementById("scrappage-panel").style.display = "none";
  setNav(null);
  const panel = document.getElementById("device-panel");
  panel.style.display = "";

  _activeDevice = device;
  document.getElementById("compare-panel").style.display = "none";

  document.getElementById("device-title").textContent =
    `${deviceIcon(device.device_type)} ${device.brand} ${device.model}`;
  document.getElementById("device-subtitle").textContent =
    `${device.device_type.charAt(0).toUpperCase() + device.device_type.slice(1)}  •  Added ${timeSince(device.added_at)}`;

  document.getElementById("delete-btn").onclick = () => deleteDevice(id);

  await setupLiveControls(device);
  // Initial render: live what-if from stored fields (always fresh, even if no cache)
  document.getElementById("results-section").style.display = "";
  liveUpdate();
}

// ── Live what-if controls ──────────────────────────────────────────
let _activeDevice = null;
let _liveTimer = null;

async function setupLiveControls(device) {
  const f = device.fields || {};
  const isCar = device.device_type === "car";

  // populate city dropdown (cars only) from reference
  const citySel = document.getElementById("ctl-city");
  if (isCar) {
    if (!_referenceData) { _referenceData = await (await fetch("/api/reference")).json(); }
    const cities = _referenceData.cities.slice().sort();
    const cur = (f.city || "Delhi");
    citySel.innerHTML = cities.map(c => `<option ${c.toLowerCase() === String(cur).toLowerCase() ? "selected" : ""}>${c}</option>`).join("");
  }

  // car-only controls visibility
  ["ctl-city", "ctl-fuel", "ctl-owners", "km-slider"].forEach(cid => {
    const field = document.getElementById(cid).closest(".ctrl-field");
    if (field) field.style.display = isCar ? "" : "none";
  });

  // seed values
  setVal("km-slider", f.monthly_km || 1000);
  document.getElementById("km-label").textContent = f.monthly_km || 1000;
  setVal("ctl-fuel", f.fuel_type || "petrol");
  setVal("ctl-owners", String(f.num_owners || 1));
  const hy = (device.analysis_cache && device.analysis_cache.holding_years) || 8;
  setVal("holding-slider", hy);
  document.getElementById("holding-label").textContent = hy;

  // wire live listeners (once per element via onX assignment)
  document.getElementById("holding-slider").oninput = (e) => { document.getElementById("holding-label").textContent = e.target.value; scheduleLive(); };
  document.getElementById("km-slider").oninput = (e) => { document.getElementById("km-label").textContent = e.target.value; scheduleLive(); };
  document.getElementById("ctl-city").onchange = scheduleLive;
  document.getElementById("ctl-fuel").onchange = scheduleLive;
  document.getElementById("ctl-owners").onchange = scheduleLive;
  document.getElementById("analyse-btn").onclick = saveLive;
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
  }
  return payload;
}

function scheduleLive() {
  clearTimeout(_liveTimer);
  document.getElementById("live-dot").classList.add("busy");
  document.getElementById("live-text").textContent = "Updating…";
  _liveTimer = setTimeout(liveUpdate, 220);
}

async function liveUpdate() {
  if (!_activeDevice) return;
  const payload = currentControlPayload();
  try {
    const [tcoRes, resaleRes] = await Promise.all([
      fetch("/api/device/tco", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
      _activeDevice.device_type === "car"
        ? fetch("/api/resale", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
        : Promise.resolve(null),
    ]);
    const result = await tcoRes.json();
    renderAnalysisResults(result);
    if (resaleRes) renderDepExplainer(await resaleRes.json(), result);
    else document.getElementById("dep-explainer").innerHTML = "";
  } finally {
    document.getElementById("live-dot").classList.remove("busy");
    document.getElementById("live-text").textContent = "Live";
  }
}

async function saveLive() {
  if (!_activeDevice) return;
  const btn = document.getElementById("analyse-btn");
  btn.textContent = "Saving…"; btn.disabled = true;
  try {
    const payload = currentControlPayload();
    // persist edited fields, then cache the analysis
    await fetch(`/api/devices/${_activeDevice.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    await fetch(`/api/devices/${_activeDevice.id}/analyse`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ holding_years: payload.holding_years }),
    });
    _activeDevice.fields = Object.assign({}, _activeDevice.fields, payload);
    loadDevices();
    btn.textContent = "Saved ✓";
    setTimeout(() => { btn.textContent = "Save"; btn.disabled = false; }, 1200);
  } catch (e) {
    btn.textContent = "Save"; btn.disabled = false;
  }
}

// ── Depreciation explainer (factor chain, with future-year view) ───
let _depYear = 0;     // 0 = today (current age); N = N years from now
let _depYearTimer = null;

function renderDepExplainer(resale, tco) {
  const el = document.getElementById("dep-explainer");
  if (!resale || !resale.tier_rates) { el.innerHTML = ""; return; }
  const maxYear = (tco && tco.year_by_year) ? tco.year_by_year.length : 8;
  if (_depYear > maxYear) _depYear = 0;
  const r = resale.tier_rates;
  const pct = (x) => Math.round(x * 100) + "%";

  el.innerHTML = `
    <div class="dep-line">
      <span>Brand tier:</span>
      <span class="dep-tier-badge">${resale.brand_tier}</span>
      <span class="dep-rates">
        <span class="dep-rate">Yr 1 <b>−${pct(r.year_1)}</b></span>
        <span class="dep-rate">Yr 2–3 <b>−${pct(r.year_2_3)}/yr</b></span>
        <span class="dep-rate">Yr 4–7 <b>−${pct(r.year_4_7)}/yr</b></span>
        <span class="dep-rate">Yr 8+ <b>−${pct(r.year_8_plus)}/yr</b></span>
      </span>
    </div>
    <div class="dep-year-row">
      <label>View breakdown at: <strong id="dep-year-label">${_depYear === 0 ? "today" : "year " + _depYear}</strong></label>
      <input type="range" id="dep-year-slider" min="0" max="${maxYear}" step="1" value="${_depYear}" />
    </div>
    <div id="dep-factors-box"></div>`;

  document.getElementById("dep-year-slider").oninput = (e) => {
    _depYear = parseInt(e.target.value, 10);
    document.getElementById("dep-year-label").textContent = _depYear === 0 ? "today" : "year " + _depYear;
    clearTimeout(_depYearTimer);
    _depYearTimer = setTimeout(recomputeDepAtYear, 200);
  };

  // Render factors for the current snapshot, then — if a future year is
  // selected — re-apply it so a concurrent liveUpdate can't reset the view.
  renderDepFactors(resale, 0);
  if (_depYear > 0) recomputeDepAtYear();
}

function renderDepFactors(resale, year) {
  const box = document.getElementById("dep-factors-box");
  if (!box) return;
  const fac = resale.factors;
  const factorChip = (label, v) => {
    const cls = Math.abs(v - 1) < 0.005 ? "neutral" : (v < 1 ? "down" : "up");
    return `<span class="dep-factor ${cls}">${label}<b>×${v.toFixed(2)}</b></span>`;
  };
  const when = year === 0 ? "At its current age" : `In year ${year}`;
  box.innerHTML = `
    <div>Base value is adjusted by these factors:</div>
    <div class="dep-factors">
      ${factorChip("Kilometres", fac.km_adjustment)}
      <span class="dep-op">×</span>
      ${factorChip("India cliff", fac.india_cliff)}
      <span class="dep-op">×</span>
      ${factorChip("Ownership", fac.ownership)}
      <span class="dep-op">×</span>
      ${factorChip("Condition", fac.condition)}
      <span class="dep-op">×</span>
      ${factorChip("Market", (fac.model_override * fac.brand_exit * fac.new_model_launch))}
      <span class="dep-op">=</span>
      <span class="dep-factor ${fac.combined_multiplier < 1 ? 'down' : 'up'}">Combined<b>×${fac.combined_multiplier.toFixed(2)}</b></span>
    </div>
    <div class="dep-result">
      ${when} it retains <b>${resale.retention_pct}%</b> of value —
      worth ≈ <b>${fmtL(resale.estimated_resale_value)}</b>.
      ${fac.india_cliff < 0.98 ? '<span class="hint-inline">⚠ An India scrappage/ban cliff is dragging this down.</span>' : ''}
    </div>`;
}

let _depReqSeq = 0;
async function recomputeDepAtYear() {
  if (!_activeDevice || _activeDevice.device_type !== "car") return;
  const reqYear = _depYear;
  const seq = ++_depReqSeq;
  const base = currentControlPayload();
  const annualKm = (parseFloat(base.monthly_km) || 1000) * 12;
  const startAge = parseFloat(_activeDevice.fields.current_age_years || 0);
  const startKm = parseFloat(_activeDevice.fields.current_km || 0);
  // project age & odometer to the chosen future year
  const payload = Object.assign({}, base, {
    current_age_years: startAge + reqYear,
    current_km: startKm + annualKm * reqYear,
  });
  const resale = await (await fetch("/api/resale", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  })).json();
  // ignore stale responses (a newer request superseded this one)
  if (seq !== _depReqSeq || reqYear !== _depYear) return;
  renderDepFactors(resale, reqYear);
}

// ── Run TCO analysis ───────────────────────────────────────────────
async function runAnalysis(deviceId, holdingYears) {
  const btn = document.getElementById("analyse-btn");
  btn.textContent = "Analysing…";
  btn.disabled = true;

  try {
    const res = await fetch(`/api/devices/${deviceId}/analyse`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ holding_years: holdingYears }),
    });
    if (!res.ok) {
      const err = await res.json();
      alert("Analysis failed: " + (err.error || res.statusText));
      return;
    }
    const result = await res.json();

    document.getElementById("results-section").style.display = "";
    renderAnalysisResults(result);

    // Refresh sidebar meta
    loadDevices();
  } finally {
    btn.textContent = "Analyse";
    btn.disabled = false;
  }
}

// ── Render results: narrative, explainable view ────────────────────
let _lastResult = null;
let _costMode = "year";

// Shared warm colour language for cost categories.
const COST_COLORS = {
  depreciation: "#c0744f",  // clay
  fuel: "#d6a25c",          // amber
  insurance: "#7f9b78",     // sage
  maintenance: "#c58a86",   // dusty rose
};
const ACCENT = "#c0744f";
const SAGE = "#7f9b78";
const BAND_FILL = "rgba(192,116,79,0.12)";

const fmtL = (n) => {
  n = Math.round(n);
  if (Math.abs(n) >= 100000) return "₹" + (n / 100000).toFixed(2) + "L";
  if (Math.abs(n) >= 1000) return "₹" + (n / 1000).toFixed(0) + "K";
  return "₹" + n.toLocaleString("en-IN");
};

const COST_LABELS = { fuel: "Fuel", insurance: "Insurance", maintenance: "Maintenance" };

function renderAnalysisResults(result) {
  _lastResult = result;
  if (_activeDevice) renderScrappageBanner(_activeDevice);
  const dev = result.device;
  const optYear = result.optimal_hold_year;
  const optEuac = result.optimal_euac;
  const yby = result.year_by_year;
  const band = result.optimal_hold_year_band;
  const euacBand = result.optimal_euac_band;

  // ── 1. Headline answer ─────────────────────────────────────────
  const rangeChip = euacBand
    ? `<span class="range-chip">${fmtL(euacBand.low)} – ${fmtL(euacBand.high)}/yr</span>` : "";
  const sweet = band && band.low !== band.high
    ? `Years ${band.low}–${band.high} are all within 5% of cheapest — you have flexibility on exactly when to sell.`
    : `Year ${optYear} is the clear sweet spot.`;
  document.getElementById("headline-card").innerHTML = `
    <div class="headline-badge">BEST TIME TO SELL</div>
    <div class="headline-main">Year ${optYear}
      <span class="headline-sub">· about ${fmtL(optEuac)}/yr to own ${rangeChip}</span>
    </div>
    <div class="headline-note">${sweet}</div>`;

  // ── 2. On-road waterfall ───────────────────────────────────────
  const onroadSection = document.getElementById("onroad-section");
  if (dev.on_road_breakdown && dev.on_road_breakdown.length) {
    onroadSection.style.display = "";
    const total = dev.purchase_price;
    document.getElementById("onroad-waterfall").innerHTML =
      dev.on_road_breakdown.map(l => {
        const pct = Math.max(2, (l.amount / total) * 100);
        return `<div class="wf-row">
          <span class="wf-label">${l.label}</span>
          <span class="wf-bar-wrap"><span class="wf-bar" style="width:${pct}%"></span></span>
          <span class="wf-amt">${fmtL(l.amount)}</span></div>`;
      }).join("") +
      `<div class="wf-row wf-total">
        <span class="wf-label">On-road price</span><span class="wf-bar-wrap"></span>
        <span class="wf-amt">${fmtL(total)}</span></div>`;
  } else {
    onroadSection.style.display = "none";
  }

  // ── 3. Summary cards ───────────────────────────────────────────
  const finalBand = result.summary && result.summary.final_resale_value_band;
  const cards = [
    { label: "Purchase / On-road", value: fmtL(dev.purchase_price),
      tip: dev.on_road_breakdown ? "Total on-road outflow (see build-up above)." : "What you paid." },
    { label: "Market Value Now", value: fmtL(dev.market_value_now), note: "Current resale est." },
    { label: "Optimal Hold Year", value: `Year ${optYear}`, note: "Lowest cost/yr", accent: true },
    { label: "Cost/yr at Optimal", value: fmtL(optEuac),
      note: euacBand ? `${fmtL(euacBand.low)}–${fmtL(euacBand.high)}` : "Annualised", accent: true },
  ];
  document.getElementById("summary-cards").innerHTML = cards.map(c => `
    <div class="stat-card${c.accent ? " accent" : ""}">
      <div class="stat-label">${c.label}${c.tip ? ` <span class="info" data-tip="${c.tip}">ⓘ</span>` : ""}</div>
      <div class="stat-value">${c.value}</div>
      ${c.note ? `<div class="stat-note">${c.note}</div>` : ""}
    </div>`).join("");

  // ── 4-6. Charts: only the active tab is rendered (switchChart draws
  //          the others on demand, avoiding hidden-pane mis-sizing).

  // ── 7. Expandable table ────────────────────────────────────────
  renderBreakdownTable(yby, optYear);

  // ── 8. Assumptions panel ───────────────────────────────────────
  renderAssumptions(result);

  attachTooltips();
  switchChart(_activeChartTab);  // sync tab visibility + resize hidden charts
}

let _activeChartTab = localStorage.getItem("chartTab") || "resale";
function switchChart(which) {
  _activeChartTab = which;
  try { localStorage.setItem("chartTab", which); } catch (e) {}
  document.querySelectorAll(".chart-tab").forEach(t => t.classList.toggle("active", t.dataset.chart === which));
  const tog = document.getElementById("cost-toggle");
  if (tog) tog.style.display = which === "cost" ? "inline-flex" : "none";
  if (!_lastResult) return;
  const yby = _lastResult.year_by_year;
  // Single always-visible canvas — render the chosen chart into it.
  if (which === "resale") renderResaleChart(yby);
  else if (which === "cost") renderCostChart(yby, _costMode);
  else renderEuacChart(_lastResult, _lastResult.optimal_hold_year);
}

function bandArea(yby, key) {
  // returns {low, high, expected} arrays from <key>_band rows, or null
  if (!yby.length || !yby[0][key]) return null;
  return {
    low: yby.map(r => r[key].low),
    high: yby.map(r => r[key].high),
    expected: yby.map(r => r[key].expected),
  };
}

function renderResaleChart(yby) {
  const labels = yby.map(r => `Yr ${r.year}`);
  const expected = yby.map(r => r.resale_value);
  const b = bandArea(yby, "resale_value_band");
  if (_chart) _chart.destroy();
  const datasets = [];
  if (b) {
    datasets.push(
      { label: "High estimate", data: b.high, borderColor: "transparent",
        backgroundColor: BAND_FILL, pointRadius: 0, fill: "+1", tension: 0.3 },
      { label: "Low estimate", data: b.low, borderColor: "transparent",
        backgroundColor: BAND_FILL, pointRadius: 0, fill: false, tension: 0.3 });
  }
  datasets.push({ label: "Resale value", data: expected, borderColor: ACCENT,
    borderWidth: 2.5, pointRadius: 3, fill: false, tension: 0.3 });
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "line", data: { labels, datasets }, options: lineOpts("Resale value"),
  });
}

function renderCostChart(yby, mode) {
  const labels = yby.map(r => `Yr ${r.year}`);
  const keys = Object.keys(yby[0].cost_breakdown || {});
  const cum = (arr) => arr.map((s => v => s += v)(0));
  const dep = yby.map(r => r.depreciation_loss);
  const series = [{ key: "depreciation", data: dep }]
    .concat(keys.map(k => ({ key: k, data: yby.map(r => r.cost_breakdown[k] || 0) })));
  if (_chart) _chart.destroy();
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "bar",
    data: {
      labels,
      datasets: series.map(s => ({
        label: COST_LABELS[s.key] || (s.key[0].toUpperCase() + s.key.slice(1)),
        data: mode === "cumulative" ? cum(s.data) : s.data,
        backgroundColor: COST_COLORS[s.key] || "#94a3b8",
        stack: "cost",
      })),
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { font: { size: 11 } } },
        tooltip: { callbacks: { label: c => ` ${c.dataset.label}: ${fmtL(c.parsed.y)}` } },
      },
      scales: {
        x: { stacked: true, ticks: { font: { size: 11 } } },
        y: { stacked: true, ticks: { callback: v => fmtL(v), font: { size: 11 } }, grid: { color: "#f0f0f8" } },
      },
    },
  });
}

function renderEuacChart(result, optYear) {
  const yby = result.year_by_year;
  const labels = yby.map(r => `Yr ${r.year}`);
  const expected = result.euac;
  const b = bandArea(yby, "euac_band");
  if (_chart) _chart.destroy();
  const datasets = [];
  if (b) {
    datasets.push(
      { label: "High", data: b.high, borderColor: "transparent",
        backgroundColor: BAND_FILL, pointRadius: 0, fill: "+1", tension: 0.3 },
      { label: "Low", data: b.low, borderColor: "transparent",
        backgroundColor: BAND_FILL, pointRadius: 0, fill: false, tension: 0.3 });
  }
  datasets.push({
    label: "EUAC (true cost/yr)", data: expected, borderColor: ACCENT,
    borderWidth: 2.5, fill: false, tension: 0.3,
    pointRadius: yby.map(r => r.year === optYear ? 7 : 3),
    pointBackgroundColor: yby.map(r => r.year === optYear ? SAGE : ACCENT),
  });
  _chart = new Chart(document.getElementById("main-chart"), {
    type: "line", data: { labels, datasets },
    options: lineOpts("EUAC", `Cheapest: Year ${optYear}`),
  });
}

function lineOpts(yTitle, subtitle) {
  return {
    responsive: true, maintainAspectRatio: false,
    plugins: {
      legend: { position: "top", labels: { font: { size: 11 }, filter: i => !["High","Low","High estimate","Low estimate"].includes(i.text) } },
      title: subtitle ? { display: true, text: subtitle, color: SAGE, font: { size: 12, weight: "600" } } : { display: false },
      tooltip: { callbacks: { label: c => ` ${c.dataset.label}: ${fmtL(c.parsed.y)}` } },
    },
    scales: {
      y: { ticks: { callback: v => fmtL(v), font: { size: 11 } }, grid: { color: "#f0f0f8" } },
      x: { ticks: { font: { size: 11 } } },
    },
  };
}

function renderBreakdownTable(yby, optYear) {
  const tbody = document.getElementById("breakdown-body");
  tbody.innerHTML = yby.map(r => {
    const optimal = r.year === optYear ? " optimal-row" : "";
    const rb = r.resale_value_band;
    const eb = r.euac_band;
    const breakdownItems = Object.entries(r.cost_breakdown || {})
      .map(([k, v]) => `<span class="chip"><i style="background:${COST_COLORS[k] || '#94a3b8'}"></i>${COST_LABELS[k] || k}: ${fmtL(v)}</span>`).join("");
    const detail = `
      <tr class="detail-row" data-detail="${r.year}" style="display:none">
        <td colspan="7">
          <div class="detail-grid">
            <div>${breakdownItems}</div>
            <div class="detail-bands">
              ${rb ? `<span class="chip">Resale range: ${fmtL(rb.low)} – ${fmtL(rb.high)}</span>` : ""}
              ${eb ? `<span class="chip">EUAC range: ${fmtL(eb.low)} – ${fmtL(eb.high)}</span>` : ""}
            </div>
          </div>
        </td></tr>`;
    return `<tr class="data-row${optimal}" tabindex="0" onclick="toggleDetail(${r.year})" onkeydown="if(event.key==='Enter')toggleDetail(${r.year})">
      <td>Year ${r.year}${r.year === optYear ? " ★" : ""}</td>
      <td>${r.age_years.toFixed(1)} yr</td>
      <td>${fmtL(r.annual_operating_cost)}</td>
      <td>${fmtL(r.depreciation_loss)}</td>
      <td>${fmtL(r.annual_total_cost)}</td>
      <td>${fmtL(r.resale_value)}</td>
      <td>${fmtL(r.euac)}</td>
    </tr>${detail}`;
  }).join("");
}

function toggleDetail(year) {
  const row = document.querySelector(`tr[data-detail="${year}"]`);
  if (row) row.style.display = row.style.display === "none" ? "" : "none";
}

function setCostMode(mode) {
  _costMode = mode;
  document.getElementById("cost-mode-year").classList.toggle("active", mode === "year");
  document.getElementById("cost-mode-cum").classList.toggle("active", mode === "cumulative");
  if (_lastResult) renderCostChart(_lastResult.year_by_year, mode);
}

function renderAssumptions(result) {
  const dev = result.device;
  const items = [
    ["Discount rate", "8.5% (≈ Indian FD / opportunity cost) — used for NPV & EUAC"],
    ["Fuel inflation", "7% per year"],
    ["Resale uncertainty band", "±20% around the expected estimate"],
    ["Depreciation model", "Brand tier + kilometres + ownership + India cliffs (NCR diesel 10-yr / petrol 15-yr)"],
    ["Insurance", "IRDAI IDV schedule, NCB build-up, zero-dep add-on"],
    ["Sweet-spot range", "Years whose cost/yr is within 5% of the minimum"],
  ];
  if (dev.on_road_breakdown) items.unshift(["On-road price", "Ex-showroom + state road tax + registration + insurance + handling + TCS"]);
  document.getElementById("assumptions-body").innerHTML =
    `<dl>${items.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
     <p class="validated-note">Model validated against Cars24/CarDekho sample — see <code>cli.py validate accuracy</code>.</p>`;
}

// Lightweight hover tooltips for ⓘ affordances.
function attachTooltips() {
  document.querySelectorAll(".info[data-tip]").forEach(el => {
    el.onmouseenter = () => {
      let tip = document.getElementById("floating-tip");
      if (!tip) {
        tip = document.createElement("div");
        tip.id = "floating-tip";
        document.body.appendChild(tip);
      }
      tip.textContent = el.dataset.tip;
      tip.style.display = "block";
      const r = el.getBoundingClientRect();
      tip.style.top = (r.bottom + 6 + window.scrollY) + "px";
      tip.style.left = Math.min(r.left, window.innerWidth - 280) + "px";
    };
    el.onmouseleave = () => {
      const tip = document.getElementById("floating-tip");
      if (tip) tip.style.display = "none";
    };
  });
}

// ── Delete device ──────────────────────────────────────────────────
async function deleteDevice(id) {
  if (!confirm("Delete this device and all its analysis data?")) return;
  const res = await fetch(`/api/devices/${id}`, { method: "DELETE" });
  if (!res.ok) { alert("Could not delete device."); return; }

  goHome();
}

// ── Add Device Modal ───────────────────────────────────────────────
function openAddModal(deviceType = null) {
  document.getElementById("modal-overlay").classList.remove("modal-hidden");
  document.getElementById("modal-step1").style.display = "";
  document.getElementById("modal-step2").style.display = "none";
  if (deviceType) selectDeviceType(deviceType);
}

function closeAddModal() {
  document.getElementById("modal-overlay").classList.add("modal-hidden");
  _selectedDeviceType = null;
}

function closeModal(event) {
  if (event.target === document.getElementById("modal-overlay")) closeAddModal();
}

function backToStep1() {
  document.getElementById("modal-step1").style.display = "";
  document.getElementById("modal-step2").style.display = "none";
}

async function selectDeviceType(type) {
  _selectedDeviceType = type;
  document.getElementById("modal-step1").style.display = "none";
  document.getElementById("modal-step2").style.display = "";
  await loadDeviceTypeFields(type);
}

// ── Fetch field schema and render form ────────────────────────────
async function loadDeviceTypeFields(deviceType) {
  if (!_deviceTypeFields) {
    const res = await fetch("/api/device/types");
    _deviceTypeFields = await res.json();
  }

  const schema = _deviceTypeFields[deviceType];
  if (!schema) { document.getElementById("modal-fields").innerHTML = "<p>Unknown device type.</p>"; return; }

  // For car brand dropdown, get reference data
  let brands = [];
  if (deviceType === "car") {
    if (!_referenceData) {
      const rr = await fetch("/api/reference");
      _referenceData = await rr.json();
    }
    brands = _referenceData.brands.map(b => b.name).sort();
  }

  const container = document.getElementById("modal-fields");

  // Always show brand + model at top
  let html = `
    <div class="form-group">
      <label>Brand *</label>
      ${deviceType === "car" && brands.length
        ? `<select name="brand"><option value="">Select brand…</option>${brands.map(b => `<option>${b}</option>`).join("")}</select>`
        : `<input type="text" name="brand" placeholder="e.g. Samsung" />`}
    </div>
    <div class="form-group">
      <label>Model *</label>
      <input type="text" name="model" placeholder="e.g. Galaxy S24" />
    </div>
  `;

  // Add device-type-specific fields
  for (const field of schema.fields) {
    const name = field.key || field.name || "";
    if (name === "brand" || name === "model") continue; // already rendered

    const label = field.label || name.replace(/_/g, " ");
    const type = field.type || "text";
    const placeholder = field.placeholder || field.hint || "";
    const required = field.required ? " *" : "";

    if (type === "select" || (field.options && field.options.length)) {
      const opts = (field.options || []).map(o => {
        const val = typeof o === "object" ? o.value : o;
        const lbl = typeof o === "object" ? o.label : o;
        return `<option value="${val}">${lbl}</option>`;
      }).join("");
      html += `<div class="form-group"><label>${label}${required}</label><select name="${name}"><option value="">Select…</option>${opts}</select></div>`;
    } else {
      const inputType = (type === "number" || type === "float" || type === "int") ? "number" : "text";
      const step = (type === "float") ? ' step="any"' : "";
      html += `<div class="form-group"><label>${label}${required}</label><input type="${inputType}"${step} name="${name}" placeholder="${placeholder}" /></div>`;
    }
  }

  // City dropdown for cars (from reference)
  if (deviceType === "car" && _referenceData) {
    const cities = _referenceData.cities.sort();
    html += `<div class="form-group"><label>City</label><select name="city"><option value="">Select city…</option>${cities.map(c => `<option>${c}</option>`).join("")}</select></div>`;
  }

  container.innerHTML = html;
}

// ── Save device ────────────────────────────────────────────────────
async function saveDevice() {
  if (!_selectedDeviceType) return;

  const fields = document.getElementById("modal-fields");
  const inputs = fields.querySelectorAll("input, select");
  const payload = { device_type: _selectedDeviceType };

  for (const inp of inputs) {
    const name = inp.name;
    if (!name) continue;
    const raw = inp.value.trim();
    if (!raw) continue;
    const num = parseFloat(raw);
    payload[name] = isNaN(num) ? raw : num;
  }

  if (!payload.brand || !payload.model) {
    alert("Brand and Model are required.");
    return;
  }

  const btn = document.getElementById("save-device-btn");
  btn.textContent = "Saving…";
  btn.disabled = true;

  try {
    const res = await fetch("/api/devices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) { alert("Could not save device."); return; }
    const newDevice = await res.json();
    closeAddModal();
    await loadDevices();
    selectDevice(newDevice.id);
  } finally {
    btn.textContent = "Save Device";
    btn.disabled = false;
  }
}

// ── Compare & Switch view ──────────────────────────────────────────
let _compareDevices = [];      // all stored device records
let _compareSelection = [];    // ordered selected ids (first = current)
let _compareChart = null;
const CMP_PALETTE = ["#c0744f", "#7f9b78", "#d6a25c", "#c58a86", "#b08968", "#9a8c6a"];

async function openCompare(preselect = null) {
  // hide other panels
  document.getElementById("empty-state").style.display = "none";
  document.getElementById("home-panel").style.display = "none";
  document.getElementById("device-panel").style.display = "none";
  document.getElementById("scrappage-panel").style.display = "none";
  document.getElementById("compare-panel").style.display = "";
  setNav("compare");

  const res = await fetch("/api/devices");
  _compareDevices = (await res.json()).devices || [];
  // honour preselected ids (from dashboard multi-select), else clear
  _compareSelection = Array.isArray(preselect)
    ? preselect.filter(id => _compareDevices.some(d => d.id === id))
    : [];
  renderComparePicker();

  // holding-period slider is live — any change re-runs automatically
  const slider = document.getElementById("cmp-holding-slider");
  slider.oninput = (e) => {
    document.getElementById("cmp-holding-label").textContent = e.target.value;
    scheduleCompare();
  };

  refreshCompare();   // render immediately if 2+ are selected
}
let _cmpTimer = null;

function scheduleCompare() {
  clearTimeout(_cmpTimer);
  _cmpTimer = setTimeout(refreshCompare, 220);
}

// Single reactive entry point: runs the comparison when 2+ cars are picked,
// otherwise shows a gentle prompt. No button needed.
function refreshCompare() {
  const results = document.getElementById("compare-results");
  const hint = document.getElementById("compare-hint");
  if (_compareSelection.length >= 2) {
    if (hint) hint.style.display = "none";
    runCompare();
  } else {
    results.style.display = "none";
    if (hint) {
      hint.style.display = "";
      hint.textContent = _compareSelection.length === 1
        ? "Pick one more car to compare."
        : "Pick two or more cars above to compare them.";
    }
  }
}

function closeCompare() {
  if (_compareChart) { _compareChart.destroy(); _compareChart = null; }
  if (_activeDeviceId) {
    document.getElementById("compare-panel").style.display = "none";
    document.getElementById("device-panel").style.display = "";
  } else {
    goHome();
  }
}

function renderComparePicker() {
  const el = document.getElementById("compare-picker");
  if (!_compareDevices.length) {
    el.innerHTML = `<span class="hint-inline">No saved cars yet — add some first.</span>`;
    return;
  }
  el.innerHTML = _compareDevices.map(d => {
    const idx = _compareSelection.indexOf(d.id);
    const sel = idx >= 0 ? " selected" : "";
    const order = idx >= 0 ? `<span class="order">${idx + 1}</span>` : "";
    return `<span class="cmp-chip${sel}" onclick="toggleCompare('${d.id}')">
      ${order}${deviceIcon(d.device_type)} ${d.brand} ${d.model}</span>`;
  }).join("");
}

function toggleCompare(id) {
  const i = _compareSelection.indexOf(id);
  if (i >= 0) _compareSelection.splice(i, 1);
  else { if (_compareSelection.length >= 6) return; _compareSelection.push(id); }
  renderComparePicker();
  scheduleCompare();   // fully reactive — no button
}

async function runCompare() {
  if (_compareSelection.length < 2) return;
  const years = parseInt(document.getElementById("cmp-holding-slider").value, 10);
  const dot = document.getElementById("cmp-live-dot");
  const txt = document.getElementById("cmp-live-text");
  if (dot) dot.classList.add("busy");
  if (txt) txt.textContent = "Updating…";

  try {
    const results = [];
    for (const id of _compareSelection) {
      const rec = _compareDevices.find(d => d.id === id);
      const payload = Object.assign({}, rec.fields, {
        device_type: rec.device_type, brand: rec.brand, model: rec.model, holding_years: years,
      });
      const r = await fetch("/api/device/tco", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      results.push({ rec, tco: await r.json() });
    }
    document.getElementById("compare-results").style.display = "";
    renderCompareChart(results, years);
    renderCompareTable(results);
    renderSwitchInsight(results);
    attachTooltips();
  } finally {
    if (dot) dot.classList.remove("busy");
    if (txt) txt.textContent = "Live";
  }
}

function renderCompareChart(results, years) {
  const labels = Array.from({ length: years }, (_, i) => `Yr ${i + 1}`);
  if (_compareChart) _compareChart.destroy();
  _compareChart = new Chart(document.getElementById("compare-chart"), {
    type: "line",
    data: {
      labels,
      datasets: results.map((r, i) => {
        const optY = r.tco.optimal_hold_year;
        return {
          label: `${r.rec.brand} ${r.rec.model}`,
          data: r.tco.euac,
          borderColor: CMP_PALETTE[i % CMP_PALETTE.length],
          backgroundColor: "transparent",
          borderWidth: 2.5, tension: 0.3,
          pointRadius: r.tco.euac.map((_, yi) => yi + 1 === optY ? 6 : 3),
          pointBackgroundColor: CMP_PALETTE[i % CMP_PALETTE.length],
        };
      }),
    },
    options: lineOpts("Cost per year"),
  });
}

function renderCompareTable(results) {
  document.getElementById("compare-tbody").innerHTML = results.map((r, i) => {
    const dev = r.tco.device;
    const dot = `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${CMP_PALETTE[i % CMP_PALETTE.length]};margin-right:6px"></span>`;
    const tag = i === 0 ? ' <span class="hint-inline">(current)</span>' : "";
    return `<tr>
      <td>${dot}${dev.brand} ${dev.model}${tag}</td>
      <td>${fmtL(dev.purchase_price)}</td>
      <td>${fmtL(dev.market_value_now)}</td>
      <td>Year ${r.tco.optimal_hold_year}</td>
      <td>${fmtL(r.tco.optimal_euac)}</td>
    </tr>`;
  }).join("");
}

function renderSwitchInsight(results) {
  const current = results[0];
  const cards = [];
  // cheapest overall
  const cheapest = results.reduce((a, b) => b.tco.optimal_euac < a.tco.optimal_euac ? b : a);
  cards.push(`<div class="switch-card">Lowest cost per year: <strong>${cheapest.rec.brand} ${cheapest.rec.model}</strong>
    at ${fmtL(cheapest.tco.optimal_euac)}/yr (sell around year ${cheapest.tco.optimal_hold_year}).</div>`);

  // for each candidate vs current, find first year its EUAC dips below current's
  for (let i = 1; i < results.length; i++) {
    const cand = results[i];
    const n = Math.min(current.tco.euac.length, cand.tco.euac.length);
    let crossover = null;
    for (let y = 0; y < n; y++) {
      if (cand.tco.euac[y] < current.tco.euac[y]) { crossover = y + 1; break; }
    }
    const cur = current.rec.brand + " " + current.rec.model;
    const nw = cand.rec.brand + " " + cand.rec.model;
    if (crossover) {
      cards.push(`<div class="switch-card">Switching from <strong>${cur}</strong> to <strong>${nw}</strong>:
        ${nw} becomes the cheaper car to be holding from <strong>year ${crossover}</strong> onward.</div>`);
    } else {
      cards.push(`<div class="switch-card">Switching from <strong>${cur}</strong> to <strong>${nw}</strong>:
        ${cur} stays cheaper per year across the whole window — no payoff to switching.</div>`);
    }
  }
  document.getElementById("switch-insight").innerHTML = cards.join("");
}

// ── Scrappage check (acquisition wedge) ─────────────────────────────
const URGENCY = {
  critical: { cls: "urg-critical", icon: "🛑" },
  high:     { cls: "urg-high",     icon: "⚠️" },
  medium:   { cls: "urg-medium",   icon: "🟡" },
  low:      { cls: "urg-low",      icon: "🟢" },
};

async function openScrappage() {
  ["home-panel", "device-panel", "compare-panel", "empty-state"].forEach(id =>
    document.getElementById(id).style.display = "none");
  document.getElementById("scrappage-panel").style.display = "";
  setNav("scrap");
  // populate city dropdown from reference
  if (!_referenceData) { _referenceData = await (await fetch("/api/reference")).json(); }
  const sel = document.getElementById("sc-city");
  if (sel && !sel.options.length) {
    sel.innerHTML = _referenceData.cities.slice().sort()
      .map(c => `<option ${c.toLowerCase() === "delhi" ? "selected" : ""}>${c}</option>`).join("");
  }
  document.getElementById("scrappage-result").innerHTML =
    `<div class="hint-inline" style="padding:20px 4px">Enter your car above and hit Check.</div>`;
}

async function runScrappage() {
  const payload = {
    brand: document.getElementById("sc-brand").value || "Maruti",
    model: document.getElementById("sc-model").value,
    original_price: parseFloat(document.getElementById("sc-price").value) || 1000000,
    fuel_type: document.getElementById("sc-fuel").value,
    city: document.getElementById("sc-city").value,
    current_age_years: parseFloat(document.getElementById("sc-age").value) || 0,
    current_km: parseFloat(document.getElementById("sc-km").value) || 0,
  };
  const o = await (await fetch("/api/car/scrappage", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  })).json();
  document.getElementById("scrappage-result").innerHTML = scrappageCardHTML(o, true);
  attachTooltips();
}

function scrappageCardHTML(o, full) {
  const u = URGENCY[o.urgency] || URGENCY.low;
  const timeline = o.expired
    ? `<span class="sc-big">Past the ${o.ban_age}-yr limit</span>`
    : `<span class="sc-big">${o.years_to_ban} yrs</span> <span class="sc-sub">(${o.months_to_ban} months) to the limit</span>`;
  const numbers = full ? `
    <div class="sc-numbers">
      <div><div class="sc-n-label">Value now</div><div class="sc-n-val">${fmtL(o.value_now)}</div></div>
      <div><div class="sc-n-label">Near the ban</div><div class="sc-n-val">${fmtL(o.value_near_ban)}</div></div>
      <div><div class="sc-n-label">Scrap value</div><div class="sc-n-val">${fmtL(o.scrap_value)}</div></div>
      ${o.monthly_bleed > 0 ? `<div><div class="sc-n-label">Bleeding</div><div class="sc-n-val">${fmtL(o.monthly_bleed)}/mo</div></div>` : ""}
    </div>` : "";
  return `<div class="scrappage-card ${u.cls}">
    <div class="sc-head">${u.icon} <strong>${o.rule}</strong></div>
    <div class="sc-timeline">${timeline}</div>
    <div class="sc-verdict">${o.verdict}</div>
    ${numbers}
  </div>`;
}

// Banner inside device detail when a saved car is near its end-of-life.
async function renderScrappageBanner(device) {
  const el = document.getElementById("scrappage-banner");
  if (!el) return;
  el.innerHTML = "";
  if (device.device_type !== "car") return;
  const f = device.fields || {};
  const payload = {
    brand: device.brand, model: device.model,
    original_price: f.original_ex_showroom || f.purchase_price || 0,
    fuel_type: f.fuel_type || "petrol", city: f.city || "",
    current_age_years: f.current_age_years || 0, current_km: f.current_km || 0,
    num_owners: f.num_owners || 1,
  };
  try {
    const o = await (await fetch("/api/car/scrappage", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    })).json();
    // Only surface when it actually matters.
    if (o.urgency === "high" || o.urgency === "critical") {
      el.innerHTML = scrappageCardHTML(o, false);
    }
  } catch (e) { /* non-fatal */ }
}
