/* 상품 공유 버튼: 휴대폰은 공유 창(카톡 등)을 열고, 컴퓨터나 앱 속 브라우저처럼 공유 창이 없는 곳은 주소를 복사한다.
   첫 화면 박스(index.html)와 상품 페이지(build_site.py)가 같이 쓴다. */
(function () {
  function done(btn, how) {
    try { gtag('event', 'share', { method: how, content_type: 'product', item_id: btn.dataset.id, slot: btn.dataset.slot }); } catch (e) {}
  }
  function oldCopy(text) {                     // 복사 기능이 막힌 앱 속 브라우저용
    var t = document.createElement('textarea'), ok = false;
    t.value = text; t.readOnly = true; t.style.cssText = 'position:fixed;top:0;opacity:0';
    document.body.appendChild(t); t.select();
    try { ok = document.execCommand('copy'); } catch (e) {}
    t.remove();
    return ok;
  }
  async function copy(btn, url) {
    var ok = false;
    try { await navigator.clipboard.writeText(url); ok = true; } catch (e) { ok = oldCopy(url); }
    var label = btn.querySelector('span');
    clearTimeout(btn.timer);
    label.textContent = ok ? '복사됨' : '복사 실패';
    btn.classList.toggle('ok', ok);
    btn.timer = setTimeout(function () { label.textContent = '공유'; btn.classList.remove('ok'); }, 1800);
    if (ok) done(btn, 'copy');
  }
  document.addEventListener('click', async function (ev) {
    var btn = ev.target.closest('[data-share]');
    if (!btn) return;
    var url = new URL(btn.dataset.share, location.href).href;
    if (navigator.share && matchMedia('(pointer:coarse)').matches) {
      try { await navigator.share({ title: btn.dataset.title, text: btn.dataset.text, url: url }); done(btn, 'app'); return; }
      catch (e) { if (e && e.name === 'AbortError') return; }      // 공유 창을 그냥 닫은 것
    }
    copy(btn, url);
  });
})();
