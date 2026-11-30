/* SafeYatra PWA worker. Only same-origin app resources and selected public
   datasets are eligible. OSM tiles, account APIs and route POSTs are excluded. */
const CACHE_VERSION = "safeyatra-shell-v1";
const DATA_CACHE = "safeyatra-public-data-v1";
const SHELL = [
  "/", "/static/offline.html", "/static/manifest.webmanifest", "/static/css/style.css",
  "/static/vendor/leaflet/leaflet.css", "/static/vendor/leaflet/leaflet.js",
  "/static/vendor/leaflet/images/marker-icon.png", "/static/vendor/leaflet/images/marker-icon-2x.png", "/static/vendor/leaflet/images/marker-shadow.png",
  "/static/js/map.js", "/static/js/route.js", "/static/js/dashboard.js", "/static/js/main.js", "/static/js/pwa.js",
  "/static/icons/icon-192.png", "/static/icons/icon-512.png", "/static/icons/icon-maskable-512.png",
  "/static/icons/apple-touch-icon.png"
];
const PUBLIC_DATA_PATHS = new Set([
  "/api/boundary", "/api/roads", "/api/road-exposure", "/api/landslide",
  "/api/accidents", "/api/analytics", "/api/statistics"
]);

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_VERSION).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => ![CACHE_VERSION, DATA_CACHE].includes(key)).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});

self.addEventListener("message", event => { if (event.data?.type === "SKIP_WAITING") self.skipWaiting(); });

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || request.method !== "GET") return;

  if (url.pathname.startsWith("/api/auth/") || url.pathname === "/api/auth/me" || url.pathname === "/api/search" || url.pathname === "/api/reverse-geocode") return;

  if (request.mode === "navigate") {
    event.respondWith(fetch(request).then(async response => {
      if (response.status >= 500) throw new Error("SafeYatra server is starting or unavailable");
      if (response.ok && url.pathname === "/") await (await caches.open(CACHE_VERSION)).put("/", response.clone());
      return response;
    }).catch(async () => (await caches.match("/")) || (await caches.match("/static/offline.html"))));
    return;
  }

  if (PUBLIC_DATA_PATHS.has(url.pathname)) {
    event.respondWith(fetch(request).then(async response => {
      if (response.ok && response.headers.get("content-type")?.includes("json")) {
        const bytes = await response.clone().arrayBuffer();
        if (bytes.byteLength < 2 * 1024 * 1024) {
          const cache = await caches.open(DATA_CACHE);
          await cache.put(request, new Response(bytes, { status: response.status, statusText: response.statusText, headers: response.headers }));
          const keys = await cache.keys();
          while (keys.length > 12) await cache.delete(keys.shift());
        }
      }
      return response;
    }).catch(async () => {
      const cached = await caches.match(request);
      return cached || Response.json({ status: "offline", message: "This public dataset has not been loaded on this device. Connect to the internet to retrieve it." }, { status: 503 });
    }));
    return;
  }

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(caches.match(request).then(async cached => cached || fetch(request).then(async response => {
      if (response.ok) {
        const bytes = await response.clone().arrayBuffer();
        if (bytes.byteLength <= 4 * 1024 * 1024) await (await caches.open(CACHE_VERSION)).put(request, new Response(bytes, { status: response.status, statusText: response.statusText, headers: response.headers }));
      }
      return response;
    })));
  }
});
