/* ── Asset TCO Tracker — Frontend ────────────────────────────────── */
"use strict";

// ── State ──────────────────────────────────────────────────────────
let _activeDeviceId = null;
let _activeFilter = "all";
let _euacChart = null;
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

// ── Filter buttons ─────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".filter-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      _activeFilter = btn.dataset.type;
      loadDevices();
    });
  });
  loadDevices();
});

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
  const panel = document.getElementById("device-panel");
  panel.style.display = "";

  document.getElementById("device-title").textContent =
    `${deviceIcon(device.device_type)} ${device.brand} ${device.model}`;
  document.getElementById("device-subtitle").textContent =
    `${device.device_type.charAt(0).toUpperCase() + device.device_type.slice(1)}  •  Added ${timeSince(device.added_at)}`;

  // Wire up analyse button
  const analyseBtn = document.getElementById("analyse-btn");
  analyseBtn.onclick = () => {
    const yrs = parseInt(document.getElementById("holding-slider").value, 10);
    runAnalysis(id, yrs);
  };

  // Wire up delete button
  document.getElementById("delete-btn").onclick = () => deleteDevice(id);

  // Show cached results if present
  const resultsSection = document.getElementById("results-section");
  if (device.analysis_cache) {
    const holdingYears = device.analysis_cache.holding_years;
    document.getElementById("holding-slider").value = holdingYears;
    document.getElementById("holding-label").textContent = holdingYears;
    resultsSection.style.display = "";
    renderAnalysisResults(device.analysis_cache.result);
  } else {
    resultsSection.style.display = "none";
    if (_euacChart) { _euacChart.destroy(); _euacChart = null; }
  }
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

// ── Render results: cards + chart + table ──────────────────────────
function renderAnalysisResults(result) {
  const dev = result.device;
  const optYear = result.optimal_hold_year;
  const optEuac = result.optimal_euac;
  const marketNow = dev.market_value_now;

  // ── Summary cards ──────────────────────────────────────────────
  const cards = [
    { label: "Purchase Price", value: fmt(dev.purchase_price) },
    { label: "Market Value Now", value: fmt(marketNow), note: "Current resale est." },
    { label: "Optimal Hold Year", value: `Year ${optYear}`, note: "Lowest EUAC", accent: true },
    { label: "EUAC at Optimal", value: fmt(optEuac), note: "Annualised cost", accent: true },
  ];

  document.getElementById("summary-cards").innerHTML = cards.map(c => `
    <div class="stat-card${c.accent ? " accent" : ""}">
      <div class="stat-label">${c.label}</div>
      <div class="stat-value">${c.value}</div>
      ${c.note ? `<div class="stat-note">${c.note}</div>` : ""}
    </div>
  `).join("");

  // ── Chart ──────────────────────────────────────────────────────
  const years = result.year_by_year.map(r => `Yr ${r.year}`);
  const euacData = result.euac;
  const opData = result.effective_annual_cost;

  if (_euacChart) _euacChart.destroy();
  const ctx = document.getElementById("euac-chart").getContext("2d");
  _euacChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: years,
      datasets: [
        {
          label: "EUAC (annualised, NPV-based)",
          data: euacData,
          borderColor: "#6c63ff",
          backgroundColor: "rgba(108,99,255,0.08)",
          borderWidth: 2.5,
          pointRadius: 4,
          pointBackgroundColor: "#6c63ff",
          fill: true,
          tension: 0.3,
        },
        {
          label: "Simple Avg Annual Cost",
          data: opData,
          borderColor: "#f59e0b",
          borderWidth: 1.5,
          borderDash: [5, 4],
          pointRadius: 2,
          fill: false,
          tension: 0.3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { font: { size: 12 } } },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ₹${ctx.parsed.y.toLocaleString("en-IN")}`,
          },
        },
      },
      scales: {
        y: {
          ticks: {
            callback: (v) => "₹" + (v / 1000).toFixed(0) + "k",
            font: { size: 11 },
          },
          grid: { color: "#f0f0f8" },
        },
        x: { ticks: { font: { size: 11 } } },
      },
    },
  });

  // ── Table ──────────────────────────────────────────────────────
  const tbody = document.getElementById("breakdown-body");
  tbody.innerHTML = result.year_by_year.map(r => {
    const optimal = r.year === optYear ? " optimal-row" : "";
    return `<tr class="${optimal}">
      <td>Year ${r.year}${r.year === optYear ? " ★" : ""}</td>
      <td>${r.age_years.toFixed(1)} yr</td>
      <td>${fmt(r.annual_operating_cost)}</td>
      <td>${fmt(r.depreciation_loss)}</td>
      <td>${fmt(r.annual_total_cost)}</td>
      <td>${fmt(r.resale_value)}</td>
      <td>${fmt(r.euac)}</td>
    </tr>`;
  }).join("");
}

// ── Delete device ──────────────────────────────────────────────────
async function deleteDevice(id) {
  if (!confirm("Delete this device and all its analysis data?")) return;
  const res = await fetch(`/api/devices/${id}`, { method: "DELETE" });
  if (!res.ok) { alert("Could not delete device."); return; }

  _activeDeviceId = null;
  document.getElementById("device-panel").style.display = "none";
  document.getElementById("empty-state").style.display = "";
  if (_euacChart) { _euacChart.destroy(); _euacChart = null; }
  loadDevices();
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
