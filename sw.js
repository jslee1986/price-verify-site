/* 찜한 상품 가격 알림만 받는 서비스 워커. 페이지를 저장하거나 가로채지 않는다 (fetch 처리 없음).
   알림을 켠 브라우저에만 설치된다 (build/share.js). 보내는 쪽은 비공개 저장소의 collector/push_alerts.py */
self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (ev) { ev.waitUntil(self.clients.claim()); });
function inside(u) {                            // 우리 사이트 주소만 연다
  if (!u) return null;
  try { var x = new URL(u, self.location.origin); return x.origin === self.location.origin ? x.href : null; } catch (e) { return null; }
}
self.addEventListener('push', function (ev) {
  var d = {};
  try { d = ev.data.json() || {}; } catch (e) {}
  ev.waitUntil(self.registration.showNotification(String(d.title || '찜한 상품 가격이 내렸어요'), {
    body: String(d.body || ''), tag: String(d.tag || 'jjim'), icon: '/icon-192.png', lang: 'ko',
    data: { url: inside(d.url) || self.location.origin + '/jjim/' }
  }));
});
self.addEventListener('notificationclick', function (ev) {
  ev.notification.close();
  ev.waitUntil(self.clients.openWindow(ev.notification.data.url));
});
