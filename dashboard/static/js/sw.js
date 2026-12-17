// Service worker: makes the app installable and lets it open offline.
// The server replaces __VERSION__ with a hash of the app files, so a new
// release installs a fresh cache and drops the old one.
const CACHE = "tco-shell-__VERSION__";
const SHELL = [
  "/",
  "/static/css/style.css?v=__VERSION__",
  "/static/js/app.js?v=__VERSION__",
  "/static/vendor/chart.umd.min.js?v=__VERSION__",
  "/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/favicon-32.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("tco-shell-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Data always comes from the server: advice must never be stale.
  if (url.pathname.startsWith("/api/")) return;

  // Pages: network first, fall back to the cached shell when offline.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put("/", copy));
        return res;
      }).catch(() => caches.match("/"))
    );
    return;
  }

  // Static files are versioned, so the cached copy is always right.
  event.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
});
