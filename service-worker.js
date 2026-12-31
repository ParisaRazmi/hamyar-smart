/* همیار: پوستهٔ آفلاین‌پذیر؛ داده‌های شخصی و API عمداً cache نمی‌شوند. */
const CACHE_NAME = "hamyar-shell-v1";
const APP_SHELL = [
  "/",
  "/manifest.json",
  "/static/style.css",
  "/static/client.js",
  "/static/IMG_2168.jpeg"
];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);

  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // پاسخ‌های API، پنل کارشناسان و داده‌های کاربران هرگز در cache قرار نمی‌گیرند.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/panel")) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put("/", copy));
          }
          return response;
        })
        .catch(async () => (await caches.match("/")) || Response.error())
    );
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.json") {
    event.respondWith(
      caches.match(request).then(cached => cached || caches.match(url.pathname).then(pathCached => pathCached || fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
        }
        return response;
      })))
    );
  }
});