const C = 'bunnychat-v3', OFF = '/offline'; // takeShared() in CHAT_JS opens this cache by name
self.addEventListener('install', e => e.waitUntil(caches.open(C).then(c => c.add(OFF)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const r = e.request;
  if (r.method === 'POST' && new URL(r.url).pathname === '/share-target') { // "Share to Bunny Tale" from the system share sheet
    e.respondWith((async () => {
      try {
        const f = await r.formData(), c = await caches.open(C);
        const fs = f.getAll('files').filter(x => typeof x !== 'string');
        await Promise.all((await c.keys()).filter(k => k.url.includes('/__share/')).map(k => c.delete(k)));
        await Promise.all(fs.map((x, i) => c.put('/__share/' + i, new Response(x, { headers: { 'x-name': encodeURIComponent(x.name || 'file'), 'content-type': x.type || 'application/octet-stream' } }))));
        const s = k => { const v = f.get(k); return typeof v === 'string' ? v.trim() : ''; };
        let text = [s('text'), s('url')].filter(Boolean).filter((v, i, a) => !a.some((o, j) => j !== i && o.includes(v) && o.length > v.length)).join('\n');
        if (!text && !fs.length) text = s('title');
        await c.put('/__share/meta', new Response(JSON.stringify({ n: fs.length, text })));
      } catch (_) {}
      return Response.redirect('/?share=1', 303);
    })());
    return;
  }
  if (r.mode === 'navigate') e.respondWith(fetch(r).catch(() => caches.match(OFF)));
});
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (_) {}
  e.waitUntil((async () => {
    if (d.alarm) return self.registration.showNotification(d.title || 'Alarm', {
      body: d.body || 'Someone is trying to wake you', icon: '/icon-192.png', tag: 'bunnyalarm', renotify: true,
      requireInteraction: true, vibrate: [500, 300, 500, 300, 500], data: { url: '/' }});
    const cs = await clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (cs.some(c => c.visibilityState === 'visible' && c.focused)) return; // the chat is in front of the user right now
    return self.registration.showNotification(d.title || 'Bunny Tale', {
      body: d.body || 'New message', icon: '/icon-192.png', tag: 'bunnychat', renotify: true, data: { url: '/' }});
  })());
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(cs => {
    const c = cs.find(w => 'focus' in w);
    return c ? c.focus() : clients.openWindow('/');
  }));
});
