// Офлайн-режим тренажёра. Страница отдаётся из кэша сразу, а в фоне, если есть сеть,
// кэш обновляется свежей версией: новое содержание появляется при следующем открытии.
const CACHE = "trainer-v1";
const PAGE = "./ai_engineer_training.html";
const CORE = [PAGE, "./manifest.webmanifest", "./icons/icon-192.png", "./icons/icon-512.png", "./icons/apple-touch-icon.png"];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const req = event.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const hit = await cache.match(req, { ignoreSearch: true });
    const fresh = fetch(req)
      .then(res => {
        if (res.ok) return cache.put(req, res.clone()).then(() => res);
        return res;
      })
      .catch(() => null);
    if (hit) {
      event.waitUntil(fresh);
      return hit;
    }
    const res = await fresh;
    if (res) return res;
    if (req.mode === "navigate") return (await cache.match(PAGE)) || Response.error();
    return Response.error();
  })());
});
