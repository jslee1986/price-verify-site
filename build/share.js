/* 찜: 상품 번호와 담은 날·담은 가격을 이 브라우저(localStorage)에만 저장한다. 서버로 보내지 않는다.
   첫 화면(index.html)의 '찜' 탭이 읽어 그사이 얼마 내렸는지 보여 준다. { 번호: { p: 담은 가격, d: 담은 날, t: 이름, i: 사진 } } */
(function () {
  var KEY = 'jjim', MAX = 50, mem = {}, timer;
  function all() {
    try { var o = JSON.parse(localStorage.getItem(KEY)); return o && typeof o === 'object' && !Array.isArray(o) ? o : {}; }
    catch (e) { return Object.assign({}, mem); }
  }
  function put(o) {
    mem = o;
    try { localStorage.setItem(KEY, JSON.stringify(o)); } catch (e) { return false; }
    return true;
  }
  function today() { return new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10); }
  function paint() {
    var o = all();
    document.querySelectorAll('[data-save]').forEach(function (b) {
      var on = !!o[b.dataset.save];
      b.setAttribute('aria-pressed', String(on));
    });
    document.dispatchEvent(new Event('jjim'));
  }
  function toast(text, label, act) {          // act = 누르면 할 일(함수) 또는 갈 주소
    var t = document.getElementById('toast');
    if (!t) {
      t = document.createElement('div'); t.id = 'toast'; t.setAttribute('role', 'status');
      document.body.appendChild(t);
    }
    t.textContent = text; t.className = 'on';
    if (label) {
      var b = document.createElement(typeof act === 'string' ? 'a' : 'button');
      b.textContent = label;
      if (typeof act === 'string') b.href = act; else b.type = 'button';
      b.addEventListener('click', function () { t.className = ''; if (typeof act !== 'string') act(); });
      t.appendChild(b);
    }
    clearTimeout(timer);
    timer = setTimeout(function () { t.className = ''; }, 4000);
  }
  function add(list) {                         // list = [[번호, {p, d, t, i}]]. 이미 담은 것은 처음 담은 가격을 지킨다
    var o = all(), n = 0, full = false;
    list.forEach(function (x) {
      if (o[x[0]]) return;
      if (Object.keys(o).length >= MAX) { full = true; return; }
      o[x[0]] = x[1]; n++;
    });
    var kept = put(o);
    paint();
    return { n: n, full: full, kept: kept };
  }
  function track(name, id) { try { gtag('event', name, { item_id: id }); } catch (e) {} }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-save]');
    if (!b) return;
    ev.preventDefault();
    var id = b.dataset.save, o = all(), old = o[id];
    if (old) {
      delete o[id]; put(o); paint(); track('jjim_remove', id);
      toast('찜에서 뺐어요', '되돌리기', function () { var n = all(); n[id] = old; put(n); paint(); });
      return;
    }
    var r = add([[id, { p: Number(b.dataset.p), d: today(), t: b.dataset.t || '', i: b.dataset.i || '' }]]);
    if (r.full) { toast('찜은 ' + MAX + '개까지 담을 수 있어요'); return; }
    track('add_to_wishlist', id);
    if (!r.kept) { toast('이 브라우저는 저장을 막아 두어서 창을 닫으면 찜이 사라져요'); return; }
    toast('찜했어요. 다음에 오면 얼마 내렸는지 보여드려요', '보기', (/^ali-/.test(id) ? '/ali/' : '/') + '#jjim');
  });
  window.addEventListener('storage', function (ev) { if (ev.key === KEY) paint(); });
  window.Jjim = { all: all, add: add, toast: toast };
  paint();
})();

/* 상품 공유 버튼: 휴대폰은 공유 창(카톡 등)을 열고, 컴퓨터나 앱 속 브라우저처럼 공유 창이 없는 곳은 주소를 복사한다.
   할인코드 복사 버튼(알리)도 여기서 처리한다. 첫 화면 박스(index.html)와 상품 페이지(build_site.py)가 같이 쓴다. */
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
  async function copy(btn, text, name) {       // name = 1.8초 뒤 되돌릴 버튼 글자
    var ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) { ok = oldCopy(text); }
    var label = btn.querySelector('span');
    clearTimeout(btn.timer);
    label.textContent = ok ? '복사됨' : '복사 실패';
    btn.classList.toggle('ok', ok);
    btn.timer = setTimeout(function () { label.textContent = name; btn.classList.remove('ok'); }, 1800);
    return ok;
  }
  document.addEventListener('click', async function (ev) {
    var code = ev.target.closest('[data-copy]');
    if (code) {
      if (await copy(code, code.dataset.copy, '복사')) {
        try { gtag('event', 'code_copy', { product_id: code.dataset.id, slot: code.dataset.slot }); } catch (e) {}
      }
      return;
    }
    var btn = ev.target.closest('[data-share]');
    if (!btn) return;
    var url = new URL(btn.dataset.share, location.href).href;
    if (navigator.share && matchMedia('(pointer:coarse)').matches) {
      try { await navigator.share({ title: btn.dataset.title, text: btn.dataset.text, url: url }); done(btn, 'app'); return; }
      catch (e) { if (e && e.name === 'AbortError') return; }      // 공유 창을 그냥 닫은 것
    }
    if (await copy(btn, url, btn.dataset.label || '공유')) done(btn, 'copy');
  });
})();
