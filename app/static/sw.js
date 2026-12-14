const CACHE_NAME = "yosin-ar-static-v4";
const CORE_ASSETS = ["/static/manifest.json", "/static/yosin-icon.svg",
  "/static/live-intel.js"];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(CORE_ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // البيانات الحية لا تُخزّن محلياً؛ تُطلب دائماً من الخادم.
  if (url.pathname.startsWith("/api/")) return;

  // صفحات الواجهة تُحمّل من الخادم حتى تبقى نسخة الهاتف/الكمبيوتر صحيحة.
  if (request.mode === "navigate") return;

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then(cached => cached || fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
        }
        return response;
      }))
    );
  }
});
