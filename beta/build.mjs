// Build the in-browser beta (a Claude artifact) into beta/dist/.
//
//   cd beta && npm install && node build.mjs [--url https://claude.ai/artifact/<id>]
//
// The engine (devices/, dashboard/app.py, validation calibration) is compiled to Python 3.14
// bytecode inside Pyodide itself, so it matches the browser's Python; no .py source is shipped,
// docstrings are stripped (optimize=2), and the raw market listings are left out.
import { loadPyodide } from "pyodide";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const DIST = path.join(HERE, "dist");
const urlArg = process.argv.indexOf("--url");
const ARTIFACT_URL = urlArg > 0 ? process.argv[urlArg + 1] : "";

// What the engine needs, as (path on disk, path in the browser's file system).
const sources = [];
function addTree(dir, skip = []) {
  for (const name of fs.readdirSync(path.join(ROOT, dir))) {
    const rel = path.posix.join(dir, name);
    const full = path.join(ROOT, rel);
    if (name === "__pycache__" || skip.includes(rel)) continue;
    if (fs.statSync(full).isDirectory()) addTree(rel, skip);
    else if (/\.(py|json)$/.test(name)) sources.push([rel, rel]);
  }
}
addTree("devices", ["devices/car/visualizations.py"]);       // matplotlib charts: not used here
for (const f of ["dashboard/app.py", "dashboard/store.py", "validation/__init__.py", "validation/backtest.py",
                 "validation/calibration.json", "indian-car-market-data.json"]) sources.push([f, f]);
sources.push(["beta/flask_shim.py", "flask_shim.py"], ["beta/bridge.py", "bridge.py"]);

const py = await loadPyodide();
const files = {};
py.runPython("import py_compile, os");
for (const [rel, dest] of sources) {
  const text = fs.readFileSync(path.join(ROOT, rel));
  if (!rel.endsWith(".py")) { files[dest] = text.toString("base64"); continue; }
  const src = "/src/" + dest, out = "/out/" + dest + "c";
  py.FS.mkdirTree(path.posix.dirname(src)); py.FS.mkdirTree(path.posix.dirname(out));
  py.FS.writeFile(src, text);
  py.runPython(`py_compile.compile(${JSON.stringify(src)}, cfile=${JSON.stringify(out)}, dfile=${JSON.stringify(dest)}, optimize=2, doraise=True)`);
  files[dest + "c"] = Buffer.from(py.FS.readFile(out)).toString("base64");
}

// Used listings for "Same money, different car": only the fields the finder reads.
{
  const fx = JSON.parse(fs.readFileSync(path.join(ROOT, "validation/fixtures/market_listings.json"), "utf8"));
  const keep = ["model", "variant", "fuel_type", "transmission", "year", "age_years", "km_driven", "num_owners",
                "city", "rto", "bs_norm", "asking_price", "new_ex_showroom_today", "url", "source"];
  const listings = fx.listings.map(l => Object.fromEntries(keep.map(k => [k, l[k]])));
  files["validation/fixtures/market_listings.json"] = Buffer.from(JSON.stringify({ as_of: fx.as_of, listings })).toString("base64");
}

// Check the compiled engine runs on its own (bytecode only, nothing else on the path).
for (const [rel, b64] of Object.entries(files)) {
  const p = "/check/" + rel;
  py.FS.mkdirTree(path.posix.dirname(p));
  py.FS.writeFile(p, Buffer.from(b64, "base64"));
}
const check = py.runPython(`
import sys, json
sys.path[:0] = ['/check', '/check/dashboard']
from bridge import call
out = {}
for m, p, b in [("GET", "/api/catalog", None), ("GET", "/api/devices", None),
                ("POST", "/api/device/tco", {"device_type": "car", "brand": "Hyundai", "model": "Creta",
                  "purchase_price": 1200000, "current_age_years": 3, "with_range": True}),
                ("POST", "/api/device/alternatives", {"device_type": "car", "brand": "Hyundai", "model": "Creta",
                  "purchase_price": 1200000, "current_age_years": 3, "fuel_type": "petrol", "city": "Delhi"}),
                ("POST", "/api/device/switch-plan", {"device_type": "car", "brand": "Hyundai", "model": "Creta",
                  "purchase_price": 1500000, "current_age_years": 0, "fuel_type": "petrol", "city": "Delhi",
                  "compute_on_road": True})]:
    r = json.loads(call(m, p, json.dumps(b) if b else ""))
    out[p] = r["status"]
json.dumps(out)`);
const status = JSON.parse(check);
console.log("engine check:", status);
if (status["/api/catalog"] !== 200 || status["/api/devices"] !== 404 || status["/api/device/tco"] !== 200
    || status["/api/device/alternatives"] !== 200 || status["/api/device/switch-plan"] !== 200) {
  console.error("compiled engine failed its check"); process.exit(1);
}

// Page: the dashboard template with the beta glue, relative asset paths and no install bits.
fs.rmSync(DIST, { recursive: true, force: true });
fs.mkdirSync(DIST, { recursive: true });
const engine = JSON.stringify({ built: new Date().toISOString(), files });
fs.writeFileSync(path.join(DIST, "engine.json"), engine);
const copies = [["dashboard/static/js/app.js", "app.js"], ["dashboard/static/css/style.css", "style.css"],
                ["dashboard/static/vendor/chart.umd.min.js", "chart.umd.min.js"], ["beta/beta.js", "beta.js"],
                ["beta/beta.css", "beta.css"]];
for (const [from, to] of copies) fs.copyFileSync(path.join(ROOT, from), path.join(DIST, to));
// Pyodide itself ships as the artifact's own files: artifact pages may only fetch their own files.
const PYO = path.join(HERE, "node_modules", "pyodide");
fs.mkdirSync(path.join(DIST, "pyodide"));
for (const f of ["pyodide.js", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json"])
  fs.copyFileSync(path.join(PYO, f), path.join(DIST, "pyodide", f));
// The artifact host won't serve a .zip, so the standard library travels as base64 in JSON
// and becomes a blob: URL in the browser (beta.js passes it as stdLibURL).
fs.writeFileSync(path.join(DIST, "pyodide", "python_stdlib.json"),
  JSON.stringify({ zip: fs.readFileSync(path.join(PYO, "python_stdlib.zip")).toString("base64") }));
const v = crypto.createHash("sha1").update(engine).update(copies.map(([f]) => fs.readFileSync(path.join(ROOT, f))).join("")).digest("hex").slice(0, 10);

let html = fs.readFileSync(path.join(ROOT, "dashboard/templates/index.html"), "utf8");
const swap = (a, b) => { if (!html.includes(a)) throw new Error("template changed: " + a); html = html.replace(a, b); };
swap(/<title>[^<]*<\/title>/.exec(html)[0],
  `<title>Car Cost Check (beta)</title>\n  <meta name="claude:search" content="A calculator for Indian car owners and buyers: should you keep your car, sell it now or replace it, and what a car really costs per month all-in. Pick a car by brand, model, variant and year to see its resale value, monthly cost range and a plain verdict. Like a total-cost-of-ownership or car depreciation calculator." />`);
html = html.replace(/\s*<link rel="manifest"[^>]*>/, "").replace(/\s*<link rel="icon"[^>]*>/, "")
           .replace(/\s*<link rel="apple-touch-icon"[^>]*>/, "");
swap(`/static/css/style.css?v={{ v }}" />`, `style.css?v=${v}" />\n  <link rel="stylesheet" href="beta.css?v=${v}" />`);
swap(`/static/vendor/chart.umd.min.js?v={{ v }}`, `chart.umd.min.js?v=${v}`);
swap(`{{ 'true' if server_store else 'false' }}`, `false; window.BETA_ARTIFACT_URL = ${JSON.stringify(ARTIFACT_URL)}`);
swap(`<script src="/static/js/app.js?v={{ v }}"></script>`,
     `<script src="beta.js?v=${v}"></script>\n<script src="app.js?v=${v}"></script>`);
html = html.replace("var saved = localStorage.getItem('theme')", "var saved = null; try { saved = localStorage.getItem('theme'); } catch (e) {} saved = saved");
if (/\{\{|\{%/.test(html)) throw new Error("unrendered template syntax left");
fs.writeFileSync(path.join(DIST, "index.html"), html);

const kb = f => Math.round(fs.statSync(path.join(DIST, f)).size / 1024) + " KB";
console.log("wrote", DIST, Object.fromEntries(fs.readdirSync(DIST).filter(f => f !== "pyodide").map(f => [f, kb(f)])));
