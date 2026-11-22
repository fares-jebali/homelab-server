// Service worker : notifications push + cache de l'écran de l'appli.
// Le flux, l'API et les enregistrements ne sont JAMAIS mis en cache.
const CACHE = 'camera-v3';
const SHELL = ['/', '/login', '/manifest.webmanifest', '/apple-touch-icon.png', '/icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL).catch(() => {})));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (!SHELL.includes(url.pathname) || url.search) return;   // stream, api, media : réseau direct
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok && !r.redirected) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
      return r;
    }).catch(() => caches.match(e.request))
  );
});

// ---- alertes de mouvement
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (_) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'Caméra', {
    body: d.body || '',
    tag: d.tag || 'camera',
    renotify: true,
    icon: '/icon-192.png',
    badge: '/icon-192.png',
    timestamp: d.ts || Date.now(),
    data: { url: d.url || '/' },
  }));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || '/', self.location.origin).href;
  e.waitUntil((async () => {
    const list = await clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of list) {
      try { await c.navigate(url); } catch (_) { c.postMessage({ open: url }); }
      return c.focus();
    }
    return clients.openWindow(url);
  })());
});
