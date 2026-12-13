/* Tembo push notifications: show alerts even when the dashboard is closed. */
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { /* plain text fallback */ }
  const title = data.title || 'Tembo';
  const options = {
    body: data.body || '',
    icon: '/favicon.svg',
    tag: data.tag || 'tembo',
    data: { url: data.url || '/#/bot' },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || '/#/bot';
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
      for (const w of wins) {
        if ('focus' in w) { w.focus(); if ('navigate' in w) w.navigate(url); return; }
      }
      return clients.openWindow(url);
    }),
  );
});
