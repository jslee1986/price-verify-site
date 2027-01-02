/* 찜: 상품 번호와 담은 날·담은 가격을 이 브라우저(localStorage)에 저장한다. 가격 알림을 켠 사람 것만 서버로 보낸다 (아래 알림 부분).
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
    window.dispatchEvent(new Event('jjim-change'));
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
    window.Jjim.offer();                       // 알림을 켤 수 있는 브라우저면 알림을 권하는 말로 바뀐다
  });
  window.addEventListener('storage', function (ev) { if (ev.key === KEY) paint(); });
  window.Jjim = { all: all, add: add, toast: toast, now: now, drop: drop, dir: dir, page: page, offer: function () {} };
  paint();
})();

/* 찜한 상품 가격 알림(웹 푸시). 켠 사람의 알림 주소와 찜 목록(번호·담은 가격·담은 날)만 저장소에 보낸다.
   저장 함수는 비공개 저장소의 supabase/push_alerts.sql, 보내기는 collector/push_alerts.py.
   서명 키가 아직 없거나(기능이 꺼져 있음) 인스타·카톡 속 브라우저처럼 알림이 안 되는 곳에서는 아무것도 보이지 않는다. */
(function () {
  var API = 'https://xccmyduakzegsgmtpxxv.supabase.co/rest/v1/rpc/', PUB = 'sb_publishable_DhgadnU8liNy7y9DjsP62A_UOoU_UP1';      // index.html에도 있는 공개 키
  var J = window.Jjim, can = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window, key, wait, busy = false;
  if (!can) return;
  function flag(v) { try { if (v === undefined) return localStorage.getItem('push'); if (v) localStorage.setItem('push', v); else localStorage.removeItem('push'); } catch (e) {} return null; }
  function track(name) { try { gtag('event', name); } catch (e) {} }
  function rpc(name, body) {
    return fetch(API + name, { method: 'POST', headers: { apikey: PUB, 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { if (!r.ok) throw new Error(name + ' ' + r.status); return r.json(); });
  }
  function getKey() {                           // 서명용 공개 키. 없으면 null
    return key = key || rpc('push_key').then(function (k) { return /^[\w-]{87}$/.test(k || '') ? k : null; }).catch(function () { key = null; return null; });
  }
  function bytes(k) {
    return Uint8Array.from(atob(k.replace(/-/g, '+').replace(/_/g, '/')), function (c) { return c.charCodeAt(0); });
  }
  function current() {
    return navigator.serviceWorker.getRegistration('/').then(function (r) { return r ? r.pushManager.getSubscription() : null; });
  }
  function save(sub) {
    var k = sub.toJSON(), o = J.all();
    return rpc('push_save', { p_endpoint: k.endpoint, p_p256dh: k.keys.p256dh, p_auth: k.keys.auth, p_items: Object.keys(o).slice(0, 50).map(function (id) { return { id: id, p: o[id].p, d: o[id].d }; }) })
      .then(function (ok) { if (ok !== true) throw new Error('push_save'); flag(new Date().toISOString().slice(0, 10)); });
  }
  function paint() {                            // 찜 페이지의 알림 칸
    var box = document.querySelector('[data-push-box]');
    if (!box) return;
    getKey().then(function (k) {
      if (!k) return;
      var on = !!flag() && Notification.permission === 'granted', no = Notification.permission === 'denied', b = box.querySelector('button');
      box.querySelector('b').textContent = on ? '가격 알림이 켜져 있어요' : '가격이 내리면 알려드려요';
      box.querySelector('span').textContent = no ? '이 브라우저에서 알림이 막혀 있어요. 브라우저의 사이트 설정에서 pricedrop.kr 알림을 허용해 주세요.'
        : on ? '찜한 상품이 내리면 하루 한 번까지, 낮에만 보내요.' : '찜한 상품이 3% 넘게 내리면 이 브라우저로 알림을 보내요. 하루 한 번까지, 낮에만 보내요. 켜면 찜 목록이 알림을 보내는 데만 쓰려고 저장되고, 끄면 바로 지워져요.';
      b.textContent = on ? '알림 끄기' : '알림 받기'; b.dataset.push = on ? 'off' : 'on'; b.hidden = no; b.classList.toggle('off', on);
      box.hidden = false;
    });
  }
  async function turnOn() {
    if (busy) return;
    busy = true;
    try {
      var perm = await Notification.requestPermission();      // 누른 바로 그때 물어봐야 창이 뜬다
      if (perm !== 'granted') { J.toast(perm === 'denied' ? '알림이 막혀 있어요. 브라우저의 사이트 설정에서 허용할 수 있어요' : '알림을 켜지 않았어요'); track('push_refused'); return; }
      var k = await getKey();
      if (!k) throw new Error('key');
      await navigator.serviceWorker.register('/sw.js', { scope: '/' });
      var reg = await navigator.serviceWorker.ready;
      var sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(k) });
      await save(sub);
      J.toast('알림을 켰어요. 찜한 상품이 내리면 알려드릴게요'); track('push_on');
    } catch (e) { J.toast('알림을 켜지 못했어요. 잠시 뒤 다시 눌러 주세요'); }
    finally { busy = false; paint(); }
  }
  async function turnOff() {
    if (busy) return;
    busy = true;
    try {
      var sub = await current();
      if (sub) { await rpc('push_remove', { p_endpoint: sub.endpoint, p_auth: sub.toJSON().keys.auth }); await sub.unsubscribe(); }
      flag(''); J.toast('알림을 껐어요. 찜은 그대로 있어요'); track('push_off');
    } catch (e) { J.toast('알림을 끄지 못했어요. 잠시 뒤 다시 눌러 주세요'); }
    finally { busy = false; paint(); }
  }
  // 켜 둔 사람의 찜이 바뀌면 목록을 다시 보낸다. 하루 한 번은 바뀌지 않아도 보내서 아직 쓰는 사람인지 안다
  function sync() {
    if (!flag() || busy) return;
    current().then(function (sub) {
      if (!sub || Notification.permission !== 'granted') { flag(''); paint(); return; }      // 브라우저 설정에서 끈 것
      return save(sub);
    }).catch(function () {});
  }
  J.offer = function () {
    if (flag() || Notification.permission !== 'default') return;
    getKey().then(function (k) { if (k) J.toast('찜했어요. 가격이 내리면 알려드릴까요?', '알림 받기', turnOn); });
  };
  window.addEventListener('jjim-change', function () { clearTimeout(wait); wait = setTimeout(sync, 1500); });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-push]');
    if (b) (b.dataset.push === 'off' ? turnOff : turnOn)();
  });
  if (flag() && flag() !== new Date().toISOString().slice(0, 10)) sync();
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
  // 공유한 주소(#sale)로 들어오면 접어 둔 세일 비교를 펼쳐서 보여 준다
  var cmp = document.getElementById('sale');
  if (cmp && location.hash === '#sale') { cmp.open = true; cmp.scrollIntoView(); }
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
