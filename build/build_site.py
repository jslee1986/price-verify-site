"""PRICE VERIFY 정적 사이트 빌더.

Supabase의 공개(읽기 전용) 키로 product_cards를 읽어
  - p/<id>.html   : 상품별 가격 기록 페이지 (검색 유입용)
  - c/<slug>.html : 카테고리별 가격 내린 상품 페이지
  - data/cards.json : 대문(index.html)이 읽는 데이터 (방문자마다 Supabase를 부르지 않도록)
  - data/archive.json : 최근 60일 안에 본 상품 기록 (쿠팡 베스트 목록에서 빠져도 페이지 유지)
  - sitemap.xml, robots.txt
를 만든다. 파이썬 표준 라이브러리만 쓴다.

환경변수
  SUPABASE_URL, SUPABASE_KEY : 공개 키 (index.html에 이미 들어 있는 값)
  SITE_URL                   : 사이트 주소 (도메인 연결 시 이것만 바꾸면 됨)
  OUT_DIR                    : 결과 폴더 (기본 _site)
  INPUT_JSON                 : (테스트용) Supabase 대신 읽을 product_cards JSON 파일
  ARCHIVE_URL                : 지난 빌드의 archive.json 주소 (기본 SITE_URL/data/archive.json)
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
MALL = "쿠팡"
GA_ID = "G-94YKD1HWTY"
MAX_PCT = 50
MAX_SWING = 2
KEEP_DAYS = 60
CAT_ALIAS = {"로켓프레시": "식품"}
# 카테고리 주소용 영문 이름 (모르는 카테고리는 해시로)
CAT_SLUG = {
    "식품": "food", "주방용품": "kitchen", "생활용품": "living", "반려/애완용품": "pet",
    "뷰티": "beauty", "출산/유아": "baby", "가전디지털": "digital", "자동차용품": "car",
    "스포츠/레저용품": "sports", "패션잡화": "fashion-goods", "패션의류": "fashion",
    "문구/사무용품": "office", "완구/취미": "toys", "가구/홈인테리어": "home",
    "헬스/건강식품": "health", "도서/음반/DVD": "books", "국내투어": "tour", "해외여행": "travel",
}


# ---------------------------------------------------------------- 데이터
def http_json(url: str, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_cards(base: str, key: str) -> list[dict]:
    headers = {"apikey": key}
    if not key.startswith("sb_"):
        headers["Authorization"] = f"Bearer {key}"
    out: list[dict] = []
    for off in range(0, 6000, 1000):
        page = http_json(f"{base}/rest/v1/product_cards?select=*&order=last_checked.desc&limit=1000&offset={off}", headers)
        out.extend(page)
        if len(page) < 1000:
            break
    return out


def fetch_archive(url: str) -> dict:
    try:
        data = http_json(url, timeout=30)
        return data if isinstance(data, dict) else {}
    except Exception as e:  # 첫 빌드이거나 아직 없음
        print("이전 기록 없음:", type(e).__name__, str(e)[:120])
        return {}


def coupang_offer(c: dict) -> dict | None:
    for o in c.get("offers") or []:
        if o.get("mall") == MALL and o.get("is_affiliate") and (o.get("base_price") or 0) > 0:
            return o
    return None


def slim(c: dict) -> dict:
    """대문·페이지에 필요한 칸만 남긴다 (용량 절약)."""
    o = coupang_offer(c) or {}
    keep_o = {k: o.get(k) for k in ("mall", "base_price", "aff_url", "is_affiliate", "checked_at",
                                    "vendor_item_id", "title_seen", "unit_qty", "in_stock")}
    keep_o["is_fresh"] = bool(o.get("is_fresh"))
    return {
        "id": c["id"], "title": c.get("title") or "", "category": c.get("category") or "",
        "image_url": c.get("image_url") or "", "spark": c.get("spark") or [],
        "days_observed": c.get("days_observed") or 0, "observed_since": c.get("observed_since"),
        "window_min": c.get("window_min"), "window_avg": c.get("window_avg"), "window_max": c.get("window_max"),
        "current_best": c.get("current_best"), "last_checked": c.get("last_checked"),
        "offers": [keep_o] if o else [],
    }


# ---------------------------------------------------------------- 판정 (index.html과 같은 규칙)
def kst_today() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def same_item(p: dict, v, q) -> bool:
    if v and p.get("v") and str(p["v"]) != str(v):
        return False
    if q and q > 0 and (p.get("q") or 0) > 0 and abs(p["q"] - q) > q * 0.01:
        return False
    return True


def comparable(c: dict, o: dict) -> dict:
    v, q = o.get("vendor_item_id"), float(o.get("unit_qty") or 0) or None
    pts = [p for p in c.get("spark") or [] if p and (p.get("p") or 0) > 0]
    keep = [p for p in pts if same_item(p, v, q)]
    out = dict(c, spark=keep, excluded=len(pts) - len(keep))
    if out["excluded"]:
        ps = [p["p"] for p in keep]
        out.update(days_observed=len(keep), title=o.get("title_seen") or c["title"],
                   window_min=min(ps) if ps else None, window_max=max(ps) if ps else None,
                   window_avg=round(sum(ps) / len(ps)) if ps else None)
    return out


def kst_time(iso: str | None) -> str:
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(KST)
        return t.strftime("%Y-%m-%d %H:%M (한국 시간)")
    except (TypeError, ValueError):
        return "-"


def md(d: str) -> str:
    return d[5:].replace("-", "/")


def is_seesaw(spark: list) -> bool:
    """같은 두 가격대를 크게(15%+) 오르내리기만 하는 상품 → 진짜 할인으로 보지 않음."""
    last, flips = 0, 0
    for a, b in zip(spark, spark[1:]):
        r = (b["p"] - a["p"]) / a["p"]
        if abs(r) < 0.15:
            continue
        sgn = 1 if r > 0 else -1
        if last and sgn != last:
            flips += 1
        last = sgn
    return flips >= 2


def judge(c: dict, cur: int) -> dict | None:
    today = kst_today()
    prev = [p for p in c.get("spark") or [] if p["d"] < today and p["p"] > 0]
    if not prev or not cur or cur <= 0:
        return None
    last = prev[-1]
    min_prev, max_prev = min(p["p"] for p in prev), max(p["p"] for p in prev)
    drop = cur < last["p"]
    low = cur < min_prev or (cur <= min_prev and max_prev > cur)
    if not drop and not low:
        return None
    if (c.get("days_observed") or 0) >= 7 and (c.get("window_avg") or 0) > cur:
        ref, basis = c["window_avg"], "최근 30일 평균가 대비"
    elif drop:
        ref, basis = last["p"], f"직전 기록({md(last['d'])}) 대비"
    else:
        ref, basis = max_prev, "기록 최고가 대비"
    pct = round((ref - cur) * 100 / ref)
    if pct < 1 or pct > MAX_PCT or max_prev > min_prev * MAX_SWING:
        return None
    if any(abs(cur / ref - k) <= 0.04 for k in (1 / 2, 1 / 3, 1 / 4, 2 / 3)):
        return None
    if is_seesaw(c.get("spark") or []):
        return None
    return {"pct": pct, "amount": ref - cur, "ref": ref, "basis": basis}


def verdict(c: dict, cur: int) -> tuple[str, str]:
    if (c.get("days_observed") or 0) < 7 or not c.get("window_avg"):
        return "v-wait", "가격 기록을 모으는 중이라 아직 비싼지 싼지 판정하지 않습니다"
    if cur <= (c.get("window_min") or 0):
        return "v-low", "지금 쌈: 최근 30일 기록 중 가장 낮은 가격"
    r = (cur - c["window_avg"]) / c["window_avg"]
    if r <= -0.05:
        return "v-cheap", "평소보다 쌈"
    if r >= 0.05:
        return "v-high", "평소보다 비쌈: 기다려 보세요"
    return "v-mid", "보통 가격"


# ---------------------------------------------------------------- HTML 조각
e = lambda s: html.escape(str(s if s is not None else ""), quote=True)  # noqa: E731


def won(n) -> str:
    return "-" if n is None else f"{round(n):,}원"


def safe_url(u: str) -> str:
    try:
        p = urllib.parse.urlparse(u or "")
        return u if p.scheme == "https" else "#"
    except ValueError:
        return "#"


def cat_name(c: dict) -> str:
    return CAT_ALIAS.get(c.get("category") or "", c.get("category") or "기타") or "기타"


def cat_slug(name: str) -> str:
    return CAT_SLUG.get(name) or "c" + hashlib.md5(name.encode()).hexdigest()[:6]


def page_id(pid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "-", str(pid))[:80]


def chart_svg(c: dict) -> str:
    pts = [p for p in c.get("spark") or [] if p.get("p", 0) > 0]
    if len(pts) < 2:
        return '<div class="chart"><p class="pending">가격 기록을 모으는 중입니다</p></div>'
    W, H, P = 600, 180, 10
    ps = [p["p"] for p in pts]
    lo, hi = min(ps), max(ps)
    rg = max(1, hi - lo)
    X = lambda i: P + i * (W - 2 * P) / (len(pts) - 1)  # noqa: E731
    Y = lambda v: H - P - (v - lo) / rg * (H - 2 * P)  # noqa: E731
    line = " ".join(f"{X(i):.1f},{Y(p['p']):.1f}" for i, p in enumerate(pts))
    lx, ly = X(len(pts) - 1), Y(pts[-1]["p"])
    avg = ""
    if (c.get("days_observed") or 0) >= 7 and c.get("window_avg") and lo <= c["window_avg"] <= hi:
        ay = Y(c["window_avg"])
        avg = f'<line x1="{P}" x2="{W - P}" y1="{ay:.1f}" y2="{ay:.1f}" stroke="#7b8494" stroke-width="1" stroke-dasharray="5 5"/>'
    return (f'<div class="chart"><div class="meta"><span>최고 {won(hi)}</span>'
            f'{"<span>점선 = 30일 평균</span>" if avg else ""}<span>최저 {won(lo)}</span></div>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="최근 가격 추이 그래프">{avg}'
            f'<polyline fill="none" stroke="#2a5bd7" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="{line}"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="5" fill="#2a5bd7"/></svg>'
            f'<div class="meta"><span>{md(pts[0]["d"])}</span><span>{md(pts[-1]["d"])}</span></div></div>')


def head(title: str, desc: str, canonical: str, prefix: str, extra: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}" />
<link rel="canonical" href="{e(canonical)}" />
<meta property="og:type" content="website" />
<meta property="og:title" content="{e(title)}" />
<meta property="og:description" content="{e(desc)}" />
<meta property="og:url" content="{e(canonical)}" />
{extra}<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" />
<link rel="stylesheet" href="{prefix}assets/page.css" />
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');
document.addEventListener('click',function(ev){{var a=ev.target.closest('a[data-pid]');if(a)gtag('event','affiliate_click',{{mall:'쿠팡',product_id:a.dataset.pid,slot:a.dataset.slot||''}});}});</script>
</head>
<body>
<header><div class="wrap top"><a class="logo" href="{prefix}">PRICE <b>VERIFY</b></a><a class="home" href="{prefix}">오늘 가격 내린 상품</a></div>
<div class="wrap disclose">이 사이트는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.</div></header>
<main class="wrap">
"""


def foot(prefix: str, updated: str) -> str:
    return f"""</main>
<footer class="wrap">가격은 {e(updated)} 기준이며 결제 전 판매처 화면에서 꼭 확인하세요. <a href="{prefix}privacy.html">개인정보 처리방침</a></footer>
</body>
</html>
"""


def mini_card(c: dict, o: dict, d: dict | None, prefix: str) -> str:
    img = f'<img src="{e(safe_url(c["image_url"]))}" alt="" loading="lazy" referrerpolicy="no-referrer">' if c.get("image_url") else ""
    pct = f'<span class="pct">-{d["pct"]}%</span>' if d else ""
    return (f'<a class="mini" href="{prefix}p/{page_id(c["id"])}.html">{img}<span class="t">{e(c["title"])}</span>'
            f'<span class="nums">{pct}<span class="now">{won(o.get("base_price"))}</span></span></a>')


def product_page(c: dict, o: dict, d: dict | None, related: list, site: str, updated: str, stale: bool) -> str:
    pid = page_id(c["id"])
    cur = o.get("base_price")
    cat = cat_name(c)
    canonical = f"{site}/p/{pid}.html"
    title = f"{c['title']} 가격 기록·최저가 추이 | PRICE VERIFY"
    stats = ""
    if (c.get("days_observed") or 0) >= 2 and c.get("window_min"):
        stats = f" 최근 기록 최저 {won(c['window_min'])}, 평균 {won(c.get('window_avg'))}, 최고 {won(c.get('window_max'))}."
    desc = f"{c['title']} 쿠팡 가격을 매일 기록합니다. 확인된 가격 {won(cur)}.{stats} 지금 싼지 비싼지 그래프로 확인하세요."
    cls, vtext = verdict(c, cur) if not stale else ("v-wait", "최근 쿠팡 베스트 목록에서 빠져 지금 가격은 쿠팡에서 확인해 주세요")
    rows = "".join(f"<tr><th>{md(p['d'])}</th><td>{won(p['p'])}</td></tr>" for p in reversed((c.get("spark") or [])[-14:]))
    enough = (c.get("days_observed") or 0) >= 7
    drop_line = ""
    if d and not stale:
        drop_line = f'<p class="drop"><span class="pct">-{d["pct"]}%</span> {e(d["basis"])} ({won(d["ref"])} → {won(cur)})</p>'
    opt_note = (f'<p class="optnote">옵션·용량이 지금과 다른 날의 기록 {c["excluded"]}일은 같은 물건이 아니어서 그래프와 평균에서 뺐습니다.</p>'
                if c.get("excluded") else "")
    img = f'<img class="hero" src="{e(safe_url(c["image_url"]))}" alt="{e(c["title"])}" referrerpolicy="no-referrer">' if c.get("image_url") else ""
    checked = kst_time(o.get("checked_at"))
    rel = "".join(mini_card(rc, ro, rd, "../") for rc, ro, rd in related)
    body = f"""<nav class="crumb"><a href="../">대문</a> › <a href="../c/{cat_slug(cat)}.html">{e(cat)}</a></nav>
<article class="product">
  <div class="pic">{img}</div>
  <div class="info">
    <h1>{e(c['title'])} 가격 기록</h1>
    <p class="now-line"><span class="label">{'마지막으로 확인한 가격' if stale else '지금 가격'}</span> <b class="now">{won(cur)}</b></p>
    {drop_line}
    <div class="verdict {cls}">{e(vtext)}</div>
    <a class="btn" href="{e(safe_url(o.get('aff_url')))}" target="_blank" rel="sponsored nofollow noopener noreferrer"
       data-pid="{e(c['id'])}" data-slot="product">쿠팡에서 지금 가격 보기</a>
    <p class="small">가격 확인 시각: {e(checked)}. 쿠폰·배송비·옵션에 따라 실제 결제 금액이 다를 수 있습니다.</p>
  </div>
</article>
<section>
  <h2>최근 가격 추이</h2>
  {opt_note}
  {chart_svg(c)}
  <table class="stats">
    <tr><th>최근 30일 최저</th><td>{won(c.get('window_min')) if enough else '-'}</td></tr>
    <tr><th>최근 30일 평균</th><td>{won(c.get('window_avg')) if enough else '-'}</td></tr>
    <tr><th>최근 30일 최고</th><td>{won(c.get('window_max')) if enough else '-'}</td></tr>
    <tr><th>기록 시작</th><td>{e(c.get('observed_since') or '-')}</td></tr>
  </table>
</section>
<section>
  <h2>날짜별 가격 기록</h2>
  <table class="hist">{rows}</table>
  <p class="small">하루에 여러 번 확인한 날은 그날 가장 낮은 가격을 적었습니다. 판매처가 적은 정가가 아니라 직접 기록한 가격입니다.</p>
</section>
{f'<section><h2>{e(cat)}에서 가격 내린 다른 상품</h2><div class="minis">{rel}</div></section>' if rel else ''}
"""
    return head(title, desc, canonical, "../") + body + foot("../", updated)


def category_page(cat: str, items: list, site: str, updated: str, has_drops: bool = True) -> str:
    slug = cat_slug(cat)
    canonical = f"{site}/c/{slug}.html"
    title = f"{cat} 가격 내린 쿠팡 상품 · 오늘 할인 순 | PRICE VERIFY"
    top = ", ".join(c["title"][:20] for c, _, _ in items[:3])
    desc = (f"쿠팡 {cat} 상품 가격을 매일 기록해 오늘 내린 상품만 모았습니다. {top} 등 {len(items)}개." if has_drops
            else f"쿠팡 {cat} 상품 가격을 매일 기록합니다. {top} 등.")
    cards = "".join(mini_card(c, o, d, "../") for c, o, d in items)
    body = f"""<nav class="crumb"><a href="../">대문</a> › {e(cat)}</nav>
<h1>{e(cat)} 가격 내린 쿠팡 상품</h1>
<p class="lead">{'매일 기록한 가격과 비교해 내린 상품을 많이 내린 순서로 보여 줍니다.' if has_drops else '오늘은 이 카테고리에서 가격이 내린 상품이 없습니다. 최근 가격을 기록 중인 상품입니다.'} 상품을 누르면 가격 기록을 볼 수 있습니다.</p>
<div class="minis grid">{cards}</div>
"""
    return head(title, desc, canonical, "../") + body + foot("../", updated)


PRIVACY = """<h1>개인정보 처리방침</h1>
<p>PRICE VERIFY는 회원가입이나 개인정보 입력을 받지 않습니다.</p>
<h2>방문 통계</h2>
<p>사이트 개선을 위해 구글 애널리틱스를 사용합니다. 구글 애널리틱스는 쿠키를 이용해 방문한 페이지, 유입 경로, 기기 종류 같은 통계를 수집하며 개인을 식별하는 정보는 받지 않습니다. 브라우저 설정에서 쿠키를 거부하거나 구글 애널리틱스 차단 부가 기능(https://tools.google.com/dlpage/gaoptout)으로 수집을 막을 수 있습니다.</p>
<h2>제휴 링크</h2>
<p>'쿠팡에서 보기' 버튼은 쿠팡 파트너스 링크입니다. 링크를 누른 뒤 쿠팡에서 일어나는 일은 쿠팡의 개인정보 처리방침을 따르며, 이 사이트는 구매 정보를 받지 않습니다.</p>
<h2>문의</h2>
<p>사이트 관련 문의는 사이트 운영자에게 연락해 주세요.</p>
"""


# ---------------------------------------------------------------- 빌드
def build(cards_raw: list[dict], archive: dict, site: str, out: Path) -> dict:
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    updated = now.strftime("%Y-%m-%d %H:%M (한국 시간)")
    cutoff = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")

    fresh = {}
    for c in cards_raw:
        if coupang_offer(c):
            s = slim(c)
            s["last_seen"] = today
            fresh[str(c["id"])] = s
    # 이전 기록과 합치기: 오늘 안 보인 상품도 60일 동안은 페이지 유지
    merged = {k: v for k, v in (archive.get("items") or {}).items() if (v.get("last_seen") or "") >= cutoff}
    merged.update(fresh)

    if out.exists():
        shutil.rmtree(out)
    (out / "p").mkdir(parents=True)
    (out / "c").mkdir()
    (out / "data").mkdir()
    (out / "assets").mkdir()
    for name in ("index.html", ".nojekyll", "README.md"):
        if (ROOT / name).exists():
            shutil.copy2(ROOT / name, out / name)
    shutil.copy2(ROOT / "build" / "page.css", out / "assets" / "page.css")
    if (ROOT / "ali").exists():
        shutil.copytree(ROOT / "ali", out / "ali")

    # 판정
    entries = []
    for pid, c in merged.items():
        o = (c.get("offers") or [None])[0]
        if not o:
            continue
        cv = comparable(c, o)
        stale = pid not in fresh
        d = None if stale else judge(cv, o.get("base_price"))
        entries.append((pid, cv, o, d, stale))

    by_cat: dict[str, list] = {}
    for pid, c, o, d, stale in entries:
        if d and not stale:
            by_cat.setdefault(cat_name(c), []).append((c, o, d))
    for lst in by_cat.values():
        lst.sort(key=lambda x: (-x[2]["pct"], -x[2]["amount"]))

    urls = [(f"{site}/", today)]
    for pid, c, o, d, stale in entries:
        cat = cat_name(c)
        related = [x for x in by_cat.get(cat, []) if str(x[0]["id"]) != pid][:6]
        (out / "p" / f"{page_id(pid)}.html").write_text(product_page(c, o, d, related, site, updated, stale), encoding="utf-8")
        urls.append((f"{site}/p/{page_id(pid)}.html", c.get("last_seen") or today))
    # 모든 카테고리에 페이지를 만든다 (상품 페이지 위 경로 링크가 끊기지 않도록).
    # 오늘 내린 상품이 없는 카테고리는 최근 확인한 상품을 보여 준다.
    all_cats: dict[str, list] = {}
    for pid, c, o, d, stale in entries:
        if not stale:
            all_cats.setdefault(cat_name(c), []).append((c, o, None))
    for cat in set(all_cats) | set(by_cat):
        items = by_cat.get(cat) or sorted(all_cats.get(cat, []), key=lambda x: -(x[0].get("days_observed") or 0))[:24]
        (out / "c" / f"{cat_slug(cat)}.html").write_text(
            category_page(cat, items, site, updated, has_drops=bool(by_cat.get(cat))), encoding="utf-8")
        urls.append((f"{site}/c/{cat_slug(cat)}.html", today))
    (out / "privacy.html").write_text(head("개인정보 처리방침 | PRICE VERIFY", "PRICE VERIFY 개인정보 처리방침",
                                           f"{site}/privacy.html", "") + PRIVACY + foot("", updated), encoding="utf-8")

    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"<url><loc>{e(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in urls]
    sm.append("</urlset>")
    (out / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /ali/\nSitemap: {site}/sitemap.xml\n", encoding="utf-8")

    # 대문용 데이터: 지금 신선한 상품만 (기존 product_cards와 같은 모양)
    (out / "data" / "cards.json").write_text(json.dumps(
        {"generated_at": now.isoformat(), "cards": list(fresh.values())}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "data" / "archive.json").write_text(json.dumps(
        {"generated_at": now.isoformat(), "items": merged}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    stats = {"fresh": len(fresh), "pages": len(entries), "stale": sum(1 for x in entries if x[4]),
             "categories": len(by_cat), "drops": sum(len(v) for v in by_cat.values())}
    return stats


def main() -> int:
    site = (os.environ.get("SITE_URL") or "https://jslee1986.github.io/price-verify-site").rstrip("/")
    out = Path(os.environ.get("OUT_DIR") or ROOT / "_site")
    if os.environ.get("INPUT_JSON"):
        cards = json.loads(Path(os.environ["INPUT_JSON"]).read_text(encoding="utf-8"))
        archive = {}
    else:
        cards = fetch_cards(os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_KEY"])
        archive = fetch_archive(os.environ.get("ARCHIVE_URL") or f"{site}/data/archive.json")
    if len(cards) < 100 and not os.environ.get("INPUT_JSON"):
        # 데이터가 비정상적으로 적으면 배포하지 않음 (빈 사이트가 올라가는 것 방지)
        print(f"상품이 {len(cards)}개뿐이라 빌드를 멈춥니다.")
        return 1
    stats = build(cards, archive, site, out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(json.dumps(dict(stats, site_mb=round(size / 1e6, 1)), ensure_ascii=False))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### 사이트 빌드\n- 상품 페이지 {stats['pages']}개 (지금 가격 있는 것 {stats['fresh']}, 최근 60일 기록만 {stats['stale']})\n"
                    f"- 카테고리 페이지 {stats['categories']}개, 가격 내린 상품 {stats['drops']}개\n- 전체 용량 {size / 1e6:.1f}MB\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
