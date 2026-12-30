/* 메타(인스타그램·페이스북) 광고 픽셀. 방문, 구매 버튼, 카톡 버튼, 찜 네 가지만 보낸다.
   - 자동 수집(버튼 글자, 페이지 상품 정보)은 autoConfig=false로 끈다
   - 상품 상세를 열 때 쌓는 방문 기록(pushState)은 방문으로 세지 않는다
   - 찜 페이지는 주소에 담은 목록이 들어갈 수 있어 아예 싣지 않는다. 찜 기록에는 상품 번호를 넣지 않는다 */
(function () {
  var ID = '1025175947333804';
  if (location.hostname !== 'pricedrop.kr' || /^\/jjim(\/|$)/.test(location.pathname)) return;
  if (!window.fbq) {
    var n = window.fbq = function () { n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments); };
    if (!window._fbq) window._fbq = n;
    n.push = n; n.loaded = true; n.version = '2.0'; n.queue = [];
    var s = document.createElement('script');
    s.async = true; s.src = 'https://connect.facebook.net/en_US/fbevents.js';
    document.head.appendChild(s);
  }
  fbq.disablePushState = true;
  fbq('set', 'autoConfig', false, ID);
  fbq('init', ID);
  fbq('track', 'PageView');
  // 하트는 다른 스크립트가 상태를 바꾸기 전에 읽어야 해서 먼저 받는다(capture). 막지는 않는다
  document.addEventListener('click', function (ev) {
    try {
      var t = ev.target.closest('a[data-pid],a[data-kakao],[data-save]');
      if (!t) return;
      if (t.dataset.save) { if (t.getAttribute('aria-pressed') !== 'true') fbq('track', 'AddToWishlist'); }
      else if (t.dataset.kakao) fbq('track', 'Contact');
      else fbq('track', 'InitiateCheckout', { content_ids: [t.dataset.pid], content_type: 'product' });
    } catch (e) {}
  }, true);
})();
