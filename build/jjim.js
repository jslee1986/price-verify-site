/* 찜 페이지(jjim/index.html). 담은 상품을 지금 가격으로 다시 읽어 담은 뒤 내린 금액을 보여 준다. 저장과 계산은 share.js의 Jjim.
   #번호~가격~날짜,... 주소로 열면 다른 사람이나 다른 브라우저에서 보낸 목록을 보여 주고 담을 수 있게 한다. */
(function () {
  var J = window.Jjim, $ = function (id) { return document.getElementById(id); }, gift = null, rows = [];
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); };
  var safe = function (u) { try { var x = new URL(u); return x.protocol === 'https:' ? x.href : '#'; } catch (e) { return '#'; } };
  var won = function (n) { return Number(n).toLocaleString('ko-KR') + '원'; };
  var md = function (d) { return d.slice(5).replace('-', '/'); };
  function readHash() {
    var txt = '', mine = J.all();
    try { txt = decodeURIComponent(location.hash.slice(1)); } catch (e) {}      // 잘린 주소
    var list = txt.split(',').slice(0, 50).map(function (x) { return x.split('~'); }).filter(function (x) {
      return /^(cp|ali)-[\w-]{1,76}$/.test(x[0]) && Number(x[1]) > 0 && /^\d{6}$/.test(x[2]);
    }).map(function (x) { return [x[0], { p: Number(x[1]), d: '20' + x[2].slice(0, 2) + '-' + x[2].slice(2, 4) + '-' + x[2].slice(4) }]; });
    return list.some(function (x) { return !mine[x[0]]; }) ? list : null;       // 모두 이미 담은 상품이면 내 찜을 보여 준다
  }
  function card(x) {
    var id = x.id, s = x.s, c = x.c, ali = /^ali-/.test(id), o = c && c.offers[0], href = J.dir(id) + 'p/' + J.page(id) + '.html';
    var name = c ? c.nm || c.title : s.t || '이름을 알 수 없는 상품', pic = safe(c ? c.image_url : s.i);
    var img = pic === '#' ? '' : '<img src="' + esc(pic) + '" alt="" loading="lazy" referrerpolicy="no-referrer">';
    return '<article class="jc">' + (c ? '<a class="ph" href="' + esc(href) + '" tabindex="-1" aria-hidden="true">' + img + '</a>' : '<div class="ph">' + img + '</div>')
      + '<div class="in"><p class="ml">' + (ali ? '알리익스프레스' : '쿠팡') + '</p><h2>' + (c ? '<a href="' + esc(href) + '">' + esc(name) + '</a>' : esc(name)) + '</h2>'
      + (c ? '<p class="now">' + won(o.base_price) + '</p>'
        + (x.down ? '<p class="since">담은 뒤 ' + won(x.down) + ' 내렸어요</p>' : '<p class="day">' + md(s.d) + '에 담음</p>')
        + (c.tax && c.tax.card ? '<p class="tx">' + esc(c.tax.card) + '</p>' : '')
        + '<a class="btn" href="' + esc(safe(o.aff_url)) + '" target="_blank" rel="sponsored nofollow noopener noreferrer" data-mall="' + (ali ? '알리익스프레스' : '쿠팡')
        + '" data-pid="' + esc(id) + '" data-slot="jjim">' + (ali ? '알리' : '쿠팡') + '에서 보기</a>'
        : '<p class="day">지금은 가격을 확인하지 않는 상품이에요</p>')
      + '</div><button class="heart" type="button" data-save="' + esc(id) + '" data-p="' + (c ? o.base_price : s.p) + '" data-t="' + esc(name) + '" data-i="' + esc(pic === '#' ? '' : pic)
      + '" aria-pressed="' + !!J.all()[id] + '" aria-label="찜하기">' + $('heart').innerHTML + '</button></article>';
  }
  function show() {
    var list = gift || Object.entries(J.all()).filter(function (x) { return x[1] && x[1].p > 0; });
    $('jact').innerHTML = '';
    if (!list.length) {
      $('jcap').textContent = '';
      $('jlist').innerHTML = '<p class="none">아직 찜한 상품이 없어요.<br>상품 사진에 있는 하트를 누르면 여기에 모이고,<br>다음에 오면 그사이 얼마 내렸는지 보여드려요.</p>';
      return;
    }
    Promise.all(list.map(function (x) {
      return J.now(x[0]).then(function (c) { return { id: x[0], s: x[1], c: c, down: J.drop(c, x[1]) }; });
    })).then(function (all) {
      rows = all.filter(function (x) { return x.c || !gift; }).sort(function (a, b) {
        return !a.c - !b.c || b.down / b.s.p - a.down / a.s.p || (a.s.d < b.s.d ? 1 : a.s.d > b.s.d ? -1 : 0);
      });
      var n = rows.filter(function (x) { return x.down > 0; }).length;
      $('jcap').textContent = gift ? '받은 찜 목록 ' + rows.length + '개입니다. 내 찜에 담으면 다음에 와서 얼마 내렸는지 볼 수 있어요.'
        : rows.length + '개를 찜했어요. ' + (n ? n + '개가 담은 뒤 내렸어요.' : '담은 뒤 내린 상품은 아직 없어요.');
      var url = './#' + list.map(function (x) { return x[0] + '~' + x[1].p + '~' + x[1].d.slice(2).replace(/-/g, ''); }).join(',');
      $('jact').innerHTML = gift ? '<button type="button" id="take">내 찜에 모두 담기</button>'
        : '<button type="button" data-share="' + esc(url) + '" data-id="jjim" data-slot="jjim" data-label="찜 목록 보내기" data-title="찜한 상품 ' + list.length + '개" data-text="찜한 상품 '
          + list.length + '개의 지금 가격"><span>찜 목록 보내기</span></button>';
      $('jlist').innerHTML = rows.map(card).join('');
    });
  }
  function start() { gift = readHash(); show(); }
  document.addEventListener('click', function (ev) {
    if (!ev.target.closest('#take')) return;
    var r = J.add(rows.map(function (x) { return [x.id, { p: x.s.p, d: x.s.d, t: x.c.nm || x.c.title, i: x.c.image_url || '' }]; }));
    J.toast(r.full ? r.n + '개만 담았어요. 찜은 50개까지예요' : r.n + '개를 내 찜에 담았어요');
    gift = null; history.replaceState(null, '', location.pathname); show();
  });
  window.addEventListener('hashchange', start);
  window.addEventListener('pageshow', function (ev) { if (ev.persisted) start(); });      // 상품을 보고 뒤로 왔을 때 새로 그린다
  start();
})();
