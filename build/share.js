/* 찜: 상품 번호와 담은 날·담은 가격을 이 브라우저(localStorage)에만 저장한다. 서버로 보내지 않는다.
   찜 페이지(build/jjim.js)가 읽어 그사이 얼마 내렸는지 보여 준다. { 번호: { p: 담은 가격, d: 담은 날, t: 이름, i: 사진 } } */
(function () {
  var KEY = 'jjim', MAX = 50, mem = {}, timer, got = {};
  var ROOT = new URL('../', document.currentScript.src).href;      // 사이트 첫 주소 (이 파일은 assets/ 안에 있다)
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
    count();
  }
  var dir = function (id) { return ROOT + (/^ali-/.test(id) ? 'ali/' : ''); };
  var page = function (id) { return String(id).replace(/[^A-Za-z0-9_-]/g, '-').slice(0, 80); };
  // 담은 상품의 지금 가격 (사이트를 만들 때 상품마다 만들어 둔 파일). 더는 확인하지 않는 상품은 null
  function now(id) {
    return got[id] = got[id] || fetch(dir(id) + 'data/p/' + page(id) + '.json', { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }
  // 담은 뒤 내린 금액. 담은 날부터 같은 옵션 기록이 이어진 상품만 견준다 (옵션이 바뀌었으면 다른 물건이라 0)
  function drop(c, s) {
    return c && (c.spark || []).some(function (p) { return p.d <= s.d; }) ? Math.max(0, s.p - c.offers[0].base_price) : 0;
  }
  // 맨 위 '찜' 칸에 개수를 적고, 담은 뒤 내린 상품이 있으면 '2개 내림'으로 바꾼다
  function count() {
    var el = document.querySelector('[data-jjim-count]'), o = all(), ids = Object.keys(o);
    if (!el) return;
    el.hidden = !ids.length; el.textContent = ids.length; el.classList.remove('down');
    Promise.all(ids.map(function (id) { return now(id).then(function (c) { return drop(c, o[id]) > 0; }); })).then(function (list) {
      var n = list.filter(Boolean).length;
      if (n && Object.keys(all()).join() === ids.join()) { el.textContent = n + '개 내림'; el.classList.add('down'); }
    });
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
    toast('찜했어요. 다음에 오면 얼마 내렸는지 보여드려요', '보기', ROOT + 'jjim/');
  });
  window.addEventListener('storage', function (ev) { if (ev.key === KEY) paint(); });
  window.Jjim = { all: all, add: add, toast: toast, now: now, drop: drop, dir: dir, page: page };
  paint();
})();

/* 홈 화면에 추가: 브라우저가 설치할 수 있다고 알려 줄 때(안드로이드 크롬·삼성 인터넷)만 버튼 칸을 보인다.
   아이폰 사파리는 버튼으로 띄울 수 없어 방법을 알려 준다. 인스타·카톡 속 브라우저나 이미 설치한 화면에서는 숨은 채로 둔다. */
(function () {
  var ask = null, ua = navigator.userAgent;
  var app = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  var ios = /iPhone|iPad/.test(ua) && /Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|NAVER|KAKAO|Instagram|FBA[NV]/i.test(ua);
  function show(on) { document.querySelectorAll('[data-install-box]').forEach(function (b) { b.hidden = !on; }); }
  function track(name) { try { gtag('event', name, { how: ios ? 'ios' : 'prompt' }); } catch (e) {} }
  if (app) return;
  if (ios) show(true);
  window.addEventListener('beforeinstallprompt', function (ev) { ev.preventDefault(); ask = ev; show(true); });
  window.addEventListener('appinstalled', function () { show(false); track('app_installed'); });
  document.addEventListener('click', function (ev) {
    if (!ev.target.closest('[data-install]')) return;
    track('install_click');
    if (!ask) { window.Jjim.toast("아래쪽 공유 버튼을 누르고 '홈 화면에 추가'를 고르세요"); return; }
    ask.prompt();
    ask.userChoice.then(function (c) { if (c && c.outcome === 'accepted') show(false); });
    ask = null;
    show(false);                               // 한 번 물어본 창은 다시 못 띄운다. 거절하면 브라우저가 다시 알려 줄 때 나온다
  });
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
