// Beta build glue, loaded before app.js.
// 1. Runs the Python engine in this browser (Pyodide + engine.json, compiled bytecode).
// 2. Keeps each signed-in person's cars in the artifact's database (falls back to this browser).
// 3. Turns "Share" into a saved snapshot with a short #s-<id> link.
(function () {
  "use strict";
  // Pyodide 314.0.8, shipped with the page (artifact pages can only fetch their own files).
  const PYODIDE = new URL("pyodide/", location.href).href;
  const ARTIFACT_URL = window.BETA_ARTIFACT_URL || "";   // set at build time once the artifact exists

  // Storage can be missing in sandboxed frames: give the app an in-memory stand-in.
  try { localStorage.setItem("_t", "1"); localStorage.removeItem("_t"); }
  catch (e) {
    const m = {};
    const st = { getItem: k => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); },
                 removeItem: k => { delete m[k]; }, clear: () => { for (const k in m) delete m[k]; } };
    try { Object.defineProperty(window, "localStorage", { value: st, configurable: true }); } catch (e2) {}
  }

  // ── Loading screen ──────────────────────────────────────────────
  function setLoading(text, done) {
    let el = document.getElementById("beta-loading");
    if (!el) {
      el = document.createElement("div");
      el.id = "beta-loading";
      el.innerHTML = '<div class="bl-card"><div class="bl-title">Car Cost Check · beta</div><div class="bl-text"></div><div class="bl-bar"><span></span></div></div>';
      (document.body || document.documentElement).appendChild(el);
    }
    el.querySelector(".bl-text").textContent = text;
    el.querySelector(".bl-bar span").style.width = (done || 0) + "%";
  }
  function hideLoading() { const el = document.getElementById("beta-loading"); if (el) el.remove(); }

  // ── The engine ──────────────────────────────────────────────────
  let callPy = null;
  const ready = (async () => {
    await new Promise(r => (document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", r) : r()));
    setLoading("Loading the calculator (about 13 MB the first time)…", 10);
    const s = document.createElement("script");
    s.src = PYODIDE + "pyodide.js";
    await new Promise((res, rej) => { s.onload = res; s.onerror = () => rej(new Error("Couldn't load Python")); document.head.appendChild(s); });
    setLoading("Loading the calculator (about 13 MB the first time)…", 35);
    const std = await fetch(PYODIDE + "python_stdlib.json").then(r => { if (!r.ok) throw new Error("stdlib " + r.status); return r.json(); });
    const stdBytes = Uint8Array.from(atob(std.zip), c => c.charCodeAt(0));
    const stdLibURL = URL.createObjectURL(new Blob([stdBytes], { type: "application/zip" }));
    const py = await window.loadPyodide({ indexURL: PYODIDE, stdLibURL });
    setLoading("Loading the car data…", 70);
    const eng = await fetch("engine.json").then(r => { if (!r.ok) throw new Error("engine.json " + r.status); return r.json(); });
    for (const [rel, b64] of Object.entries(eng.files)) {
      const path = "/app/" + rel;
      py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      const bin = atob(b64), bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      py.FS.writeFile(path, bytes);
    }
    setLoading("Starting…", 90);
    py.runPython("import sys; sys.path[:0] = ['/app', '/app/dashboard']; from bridge import call as _call");
    const fn = py.globals.get("_call");
    callPy = (m, p, b) => JSON.parse(fn(m, p, b === undefined ? "" : JSON.stringify(b)));
    hideLoading();
  })();
  ready.catch(e => setLoading("Couldn't start: " + e.message + ". Reload to try again.", 0));

  window.PY_API = async (path, body, method) => { await ready; return callPy(method, path, body); };

  // ── Capabilities (database + who is viewing) ─────────────────────
  const withTimeout = (p, ms) => Promise.race([p, new Promise(r => setTimeout(() => r(null), ms))]);
  const caps = (async () => {
    if (!window.claude || !window.claude.use) return {};
    const [db, user] = await withTimeout(Promise.all([window.claude.use("db"), window.claude.use("user")]), 10000) || [];
    const uid = user ? await withTimeout(user.id(), 10000) : null;
    return { db, user, uid };
  })().catch(() => ({}));

  // Records are big (cached analyses): keep what the home screen needs.
  const SLIM_DROP = ["year_by_year", "cumulative_tco", "euac", "euac_band", "effective_annual_cost", "range"];
  function slim(rec) {
    const r = JSON.parse(JSON.stringify(rec));
    if (r.analysis_cache && r.analysis_cache.result) for (const k of SLIM_DROP) delete r.analysis_cache.result[k];
    return r;
  }
  function note(text) {
    let el = document.getElementById("beta-note");
    if (!el) { el = document.createElement("div"); el.id = "beta-note"; document.body.appendChild(el); }
    el.textContent = text;
    clearTimeout(note._t); note._t = setTimeout(() => el.remove(), 6000);
  }

  const LOCAL_KEY = "od.devices.v1";
  let saved = {};            // id -> JSON last written
  let col = null, writable = true, chain = Promise.resolve();

  window.BETA_STORE = {
    async load() {
      const { db, uid } = await caps;
      if (!db || !uid) { writable = false; throw new Error("no database"); }
      col = db.collection("data/users/" + uid);
      const snap = await withTimeout(col.get(), 10000);
      if (!snap || snap.metadata.fromCache && snap.empty) { writable = false; col = null; throw new Error("database not reachable"); }
      const list = snap.docs.filter(d => d.id.startsWith("dev-")).map(d => d.data().rec)
        .filter(Boolean).sort((a, b) => String(a.added_at).localeCompare(String(b.added_at)));
      for (const r of list) saved[r.id] = JSON.stringify(slim(r));
      // First visit with the database: bring along cars saved in this browser before.
      if (!list.length) {
        try { const local = JSON.parse(localStorage.getItem(LOCAL_KEY) || "[]"); if (local.length) { this.save(local); return local; } } catch (e) {}
      }
      return list;
    },
    save(list) {
      try { localStorage.setItem(LOCAL_KEY, JSON.stringify(list)); } catch (e) {}
      if (!col || !writable) return;
      const now = {};
      for (const r of list) now[r.id] = JSON.stringify(slim(r));
      const writes = [];
      for (const [id, body] of Object.entries(now)) if (saved[id] !== body) writes.push(["set", id, body]);
      for (const id of Object.keys(saved)) if (!(id in now)) writes.push(["delete", id]);
      saved = now;
      for (const [op, id, body] of writes) {
        chain = chain.then(() => {
          const ref = col.doc("dev-" + id.replace(/[^A-Za-z0-9_-]/g, ""));
          return op === "set" ? ref.set({ rec: JSON.parse(body) }) : ref.delete();
        }).catch(e => {
          if (e && e.code === "invalid_argument") { writable = false; note("You can use the beta, but your cars are saved on this device only (ask for Editor access to keep them across devices)."); }
          else if (e && e.code === "quota_exceeded") note("Couldn't save: the beta's storage is full.");
        });
      }
    },
  };

  window.BETA_SHARE = {
    async save(snap) {
      const { db } = await caps;
      if (!db) throw new Error("Sharing needs you to be signed in.");
      const id = Array.from(crypto.getRandomValues(new Uint8Array(8)), b => "abcdefghjkmnpqrstuvwxyz23456789"[b % 31]).join("");
      try { await db.doc("shares/" + id).set({ type: snap.type, q: snap.q, at: new Date().toISOString() }); }
      catch (e) { throw new Error(e && e.code === "invalid_argument" ? "Your access to this beta is view-only, so you can't create links." : "Try again in a moment."); }
      return (ARTIFACT_URL || location.href.split("#")[0]) + "#s-" + id;
    },
    async load(id) {
      const { db } = await caps;
      if (!db) return null;
      const s = await withTimeout(db.doc("shares/" + id).get(), 10000);
      if (!s || !s.exists) return null;
      const d = s.data();
      return { type: String(d.type || "car"), q: String(d.q || "") };
    },
  };
})();
