// TaxSync AI service worker: makes the app installable and opens the app shell fast.
// Privacy: /api/ is never touched - tax data, documents and reports always come straight from the server and
// are never stored in the browser's cache.
const CACHE = "taxsync-shell-v11";
const SHELL = ["/", "/manifest.json", "/icons/icon-192.png", "/icons/icon-512.png", "/favicon-32.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")
      || url.pathname === "/metrics") return;                       // network only

  if (req.mode === "navigate") {                                    // pages: newest from the network, shell if offline
    e.respondWith(fetch(req).then((res) => {
      if (res.ok && (res.headers.get("content-type") || "").includes("text/html")) {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put("/", copy));
      }
      return res;
    }).catch(() => caches.match("/")));
    return;
  }

  if (url.pathname.startsWith("/assets/") || SHELL.includes(url.pathname) || url.pathname.startsWith("/icons/")) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => {   // hashed files never change
      if (res.ok) {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(req, copy));
      }
      return res;
    })));
  }
});
