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
# 새 사이트라 구글이 하루 몇 번밖에 안 온다. 사이트맵에는 중요한 페이지만 넣어서
# 그 몇 번이 기록 긴 상품·지금 내린 상품부터 가게 한다(나머지 페이지는 그대로 있고 링크로 연결됨).
SITEMAP_PRODUCTS = 150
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
    # 지금 옵션 번호를 알면 같은 번호로 기록된 날끼리만 비교 (번호 없는 옛 기록은 묶음 수량을 몰라서 뺌)
    # 같은 옵션 = 같은 묶음 수량이라, 가격 변화율이 곧 낱개 가격 변화율
    if v:
        return str(p.get("v") or "") == str(v)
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
<footer class="wrap">가격은 {e(updated)} 기준이며 결제 전 판매처 화면에서 꼭 확인하세요. <a href="{prefix}about.html">사이트 소개</a> · <a href="{prefix}privacy.html">개인정보 처리방침</a></footer>
</body>
</html>
"""


def mini_card(c: dict, o: dict, d: dict | None, prefix: str) -> str:
    img = f'<img src="{e(safe_url(c["image_url"]))}" alt="" loading="lazy" referrerpolicy="no-referrer">' if c.get("image_url") else ""
    pct = f'<span class="pct">-{d["pct"]}%</span>' if d else ""
    return (f'<a class="mini" href="{prefix}p/{page_id(c["id"])}.html">{img}<span class="t">{e(c["title"])}</span>'
            f'<span class="nums">{pct}<span class="now">{won(o.get("base_price"))}</span></span></a>')


def json_ld(c: dict, o: dict, cat: str, canonical: str, site: str, stale: bool) -> str:
    """구글이 읽는 상품 정보(Product/Offer)와 경로(BreadcrumbList). 평점·리뷰처럼 없는 값은 넣지 않는다."""
    prod = {"@context": "https://schema.org", "@type": "Product", "name": c["title"],
            "category": cat, "url": canonical}
    if c.get("image_url") and safe_url(c["image_url"]) != "#":
        prod["image"] = [c["image_url"]]
    cur = o.get("base_price")
    if cur and not stale and safe_url(o.get("aff_url")) != "#":
        prod["offers"] = {"@type": "Offer", "price": str(round(cur)), "priceCurrency": "KRW",
                          "availability": "https://schema.org/OutOfStock" if o.get("in_stock") is False
                          else "https://schema.org/InStock",
                          "url": o["aff_url"], "seller": {"@type": "Organization", "name": "쿠팡"}}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "오늘 가격 내린 상품", "item": f"{site}/"},
        {"@type": "ListItem", "position": 2, "name": cat, "item": f"{site}/c/{cat_slug(cat)}.html"},
        {"@type": "ListItem", "position": 3, "name": c["title"], "item": canonical}]}
    out = ""
    for obj in (prod, crumbs):
        txt = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
        out += f'<script type="application/ld+json">{txt}</script>\n'
    return out


def low_day(c: dict) -> str | None:
    lo = c.get("window_min")
    days = [p["d"] for p in c.get("spark") or [] if p.get("p") == lo and p.get("d")]
    return days[-1] if days else None


def faq_html(c: dict, cur, stale: bool) -> str:
    """사람이 자주 묻는 질문을 기록 숫자로만 답한다. 기록에 없는 말(최저가 보장 등)은 하지 않는다."""
    enough = (c.get("days_observed") or 0) >= 7 and c.get("window_avg")
    qa = []
    if stale:
        qa.append(("지금 사도 될까요?", "이 상품은 최근 쿠팡 인기 목록에서 빠져 지금 가격을 확인하지 못했습니다. "
                   "아래 기록은 참고만 하시고 지금 가격은 쿠팡에서 확인해 주세요."))
    elif not enough:
        qa.append(("지금 사도 될까요?", f"아직 기록이 {c.get('days_observed') or 0}일치라 싼지 비싼지 판정하지 않습니다. "
                   "7일 이상 쌓이면 최근 평균과 비교해 알려 드립니다."))
    else:
        avg, lo = c["window_avg"], c.get("window_min")
        diff = round((cur - avg) / avg * 100)
        if lo and cur <= lo:
            a = f"지금 가격 {won(cur)}은 최근 30일 기록 중 가장 낮습니다. 최근 평균 {won(avg)}보다 {won(avg - cur)} 쌉니다."
        elif diff <= -5:
            a = f"지금 가격 {won(cur)}은 최근 30일 평균 {won(avg)}보다 {abs(diff)}% 낮습니다."
        elif diff >= 5:
            a = f"지금 가격 {won(cur)}은 최근 30일 평균 {won(avg)}보다 {diff}% 높습니다. 급하지 않다면 기다려 보는 것도 방법입니다."
        else:
            a = f"지금 가격 {won(cur)}은 최근 30일 평균 {won(avg)}과 비슷한 보통 수준입니다."
        qa.append(("지금 사도 될까요?", a))
        ld = low_day(c)
        qa.append(("최근 가장 쌌던 가격은 얼마인가요?",
                   f"최근 30일 기록 중 가장 낮았던 가격은 {won(lo)}{f'({md(ld)})' if ld else ''}, "
                   f"가장 높았던 가격은 {won(c.get('window_max'))}입니다."))
    qa.append(("가격은 어떻게 기록하나요?", "쿠팡 파트너스 공식 상품 정보로 하루 4번 가격을 확인하고, 하루 중 가장 낮은 가격을 그날 기록으로 남깁니다. "
               "옵션·묶음 수량이 다른 날의 기록은 같은 물건이 아니라서 비교에서 뺍니다."))
    qa.append(("다른 쇼핑몰보다 싼가요?", "이 사이트는 쿠팡 가격만 기록합니다. 다른 쇼핑몰 가격은 비교하지 않으므로 "
               "가장 싼 곳이라고 말씀드릴 수는 없습니다."))
    items = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in qa)
    return f'<section class="faq"><h2>자주 묻는 질문</h2><dl>{items}</dl></section>'


def product_page(c: dict, o: dict, d: dict | None, related: list, site: str, updated: str, stale: bool) -> str:
    pid = page_id(c["id"])
    cur = o.get("base_price")
    cat = cat_name(c)
    canonical = f"{site}/p/{pid}.html"
    title = f"{c['title']} 가격 기록·가격 추이 | PRICE VERIFY"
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
    <tr><th>{'마지막 확인 가격' if stale else '오늘 가격'}</th><td>{won(cur)}</td></tr>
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
{faq_html(c, cur, stale)}
{f'<section><h2>{e(cat)}에서 가격 내린 다른 상품</h2><div class="minis">{rel}</div></section>' if rel else ''}
"""
    return head(title, desc, canonical, "../", json_ld(c, o, cat, canonical, site, stale)) + body + foot("../", updated)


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


ABOUT = """<h1>PRICE VERIFY 소개</h1>
<p>쿠팡 상품 페이지의 할인율은 판매처가 적은 정가를 기준으로 계산돼서, 실제로 어제보다 싸진 건지 알기 어렵습니다. PRICE VERIFY는 쿠팡 인기 상품의 가격을 매일 직접 기록해서, 지금 가격이 평소보다 싼지 비싼지 기록으로 보여 주는 사이트입니다.</p>
<h2>무엇을 기록하나요</h2>
<ul>
<li>쿠팡 카테고리별 인기 상품 1,500여 개의 가격을 쿠팡 파트너스 공식 상품 정보로 하루 4번 확인합니다.</li>
<li>하루에 여러 번 확인한 날은 그날 가장 낮은 가격을 그날의 기록으로 남깁니다.</li>
<li>같은 상품이라도 옵션이나 묶음 수량이 다른 날의 기록은 같은 물건이 아니므로 비교에서 뺍니다.</li>
</ul>
<h2>'가격이 내렸다'는 어떻게 판단하나요</h2>
<ul>
<li>기록이 7일 이상 쌓인 상품은 최근 30일 평균 가격과 지금 가격을 비교합니다.</li>
<li>기록이 짧은 상품은 직전 기록이나 기록 중 가장 높았던 가격과 비교합니다.</li>
<li>하루 만에 절반 넘게 떨어진 경우처럼 기록 오류나 묶음 변경이 의심되는 경우, 가격이 크게 오르내리기만 하는 경우는 '내림'으로 보여 주지 않습니다.</li>
</ul>
<h2>알아 두실 점</h2>
<ul>
<li>이 사이트는 쿠팡 가격만 기록합니다. 다른 쇼핑몰 가격은 비교하지 않으므로, 여기 나온 가격이 가장 싼 가격이라는 뜻은 아닙니다.</li>
<li>쿠폰, 카드 할인, 배송비, 회원 전용 가격은 반영하지 않습니다. 가격은 계속 바뀌니 결제 전에 쿠팡 화면에서 꼭 확인해 주세요.</li>
</ul>
<h2>운영과 수익</h2>
<p>개인이 운영하는 사이트입니다. '쿠팡에서 보기' 버튼은 쿠팡 파트너스 링크로, 이 링크를 통해 구매가 이루어지면 운영자가 쿠팡으로부터 일정액의 수수료를 받습니다. 구매하시는 분이 내는 가격은 달라지지 않습니다. 수수료 때문에 특정 상품을 더 좋게 보여 주지는 않으며, 상품 순서와 판정은 위의 기록 기준으로만 정해집니다.</p>
"""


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
def sitemap_products(entries: list, site: str, today: str, n: int = SITEMAP_PRODUCTS) -> list[tuple]:
    """사이트맵에 넣을 상품 페이지: 지금 가격이 있는 것 중 '지금 내린 상품' 먼저, 그다음 기록이 긴 순."""
    live = [(pid, c, d) for pid, c, o, d, stale in entries if not stale]
    live.sort(key=lambda x: (x[2] is None, -(x[1].get("days_observed") or 0), str(x[0])))
    return [(f"{site}/p/{page_id(pid)}.html", c.get("last_seen") or today) for pid, c, d in live[:n]]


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
    for name in ("index.html", ".nojekyll", "README.md", "favicon.ico", "apple-touch-icon.png"):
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
    urls += sitemap_products(entries, site, today)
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
    (out / "about.html").write_text(head("사이트 소개: 쿠팡 가격을 기록하는 방법 | PRICE VERIFY",
                                         "PRICE VERIFY가 쿠팡 가격을 기록하고 가격 하락을 판단하는 방법, 알아 두실 점과 운영 방식을 설명합니다.",
                                         f"{site}/about.html", "") + ABOUT + foot("", updated), encoding="utf-8")
    urls.append((f"{site}/about.html", today))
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
             "categories": len(by_cat), "drops": sum(len(v) for v in by_cat.values()), "sitemap": len(urls)}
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
                    f"- 카테고리 페이지 {stats['categories']}개, 가격 내린 상품 {stats['drops']}개\n- 사이트맵 주소 {stats['sitemap']}개\n- 전체 용량 {size / 1e6:.1f}MB\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
