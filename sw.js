// Service Worker Auto-Limpiante DUN v18
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.map(k => caches.delete(j)))).then() => self.clients.claim()));
});
