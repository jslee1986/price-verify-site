"""PRICE DROP 정적 사이트 빌더.

Supabase의 공개(읽기 전용) 키로 상품·판매처·일별 가격을 읽어
  - p/<id>.html   : 상품별 가격 기록 페이지 (검색 유입용)
  - c/<slug>.html : 카테고리별 페이지 (오늘 내린 상품 먼저, 그다음 기록 중인 나머지 전부)
  - ali/b/<slug>.html : 알리 브랜드별 페이지
  - data/cards.json : 대문(index.html)이 읽는 '오늘 내린 상품' (방문자마다 Supabase를 부르지 않도록)
  - data/c/<slug>-<n>.json : 대문에서 카테고리를 눌렀을 때 이어서 불러오는 '오늘 안 내린 상품' (LIST_PART개씩)
  - data/p/<상품번호>.json : 찜 페이지가 담은 상품의 지금 가격을 읽는 파일 (상품 하나씩)
  - data/archive.json : 최근 60일 안에 본 상품 기록 (쿠팡 베스트 목록에서 빠져도 페이지 유지)
  - sitemap.xml, robots.txt
를 만든다. 파이썬 표준 라이브러리만 쓴다.

환경변수
  SUPABASE_URL, SUPABASE_KEY : 공개 키 (index.html에 이미 들어 있는 값)
  SITE_URL                   : 사이트 주소 (도메인 연결 시 이것만 바꾸면 됨)
  OUT_DIR                    : 결과 폴더 (기본 _site)
  INPUT_JSON                 : (테스트용) Supabase 대신 읽을 product_cards JSON 파일
  ARCHIVE_URL                : 지난 빌드의 archive.json 주소 (기본 SITE_URL/data/archive.json)
  CODES_JSON                 : 할인코드를 결제 화면에 넣어 본 기록 파일 (codes 브랜치의 codes.json, build/codes.py)
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import time
import os
import posixpath
import re
import shutil
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codes  # noqa: E402
import customs  # noqa: E402
import deals  # noqa: E402
import names  # noqa: E402

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
MALL = "쿠팡"
PARTNER_ID = "AF8331009"   # 본인 쿠팡 파트너스 번호. 이 번호가 든 링크만 사이트에 올린다 (index.html의 CONFIG.PARTNER_ID와 같아야 함)
GA_ID = "G-94YKD1HWTY"
# 텔레그램·카톡·공유 버튼에 쓰는 짧은 주소(?t, ?k, ?s)를 애널리틱스가 읽는 출처 표시로 바꾼다 (index.html과 같은 규칙, GA를 부르기 전에 실행)
SHORT_SRC_JS = (r"(function(){var m=/^\?([tks])(?:[=&]|$)/.exec(location.search);if(m)history.replaceState(null,'',location.pathname"
                "+'?utm_source='+{t:'telegram',k:'kakao',s:'share'}[m[1]]+'&utm_medium=social&utm_campaign='"
                "+(m[1]==='s'?'product':'daily_drops')+location.hash);})();")
SHARE_ICON = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="17.5" cy="5.5" r="2.8"/>'
              '<circle cx="6" cy="12" r="2.8"/><circle cx="17.5" cy="18.5" r="2.8"/>'
              '<path d="M8.5 10.6 15 6.9M8.5 13.4l6.5 3.7"/></svg>')
MIN_PCT = 3            # 이보다 적게 내린 상품은 내린 상품으로 안 봄 (첫 화면과 같은 기준)
MAX_PCT = 50
MAX_SWING = 2
KEEP_DAYS = 60
FOREIGN_MAX, FOREIGN_RATE = 10, 0.02   # 본인 제휴링크가 아닌 상품이 이보다 많으면(10개 또는 2% 중 큰 쪽) 배포를 멈춘다
MAX_AGE_H = 24         # 가격 확인이 최신 수집보다 이만큼 넘게 뒤처진 상품은 '오늘 내린 상품'에서 뺌
# 새 사이트라 구글이 하루 몇 번밖에 안 온다. 사이트맵에는 중요한 페이지만 넣어서
# 그 몇 번이 기록 긴 상품·지금 내린 상품부터 가게 한다(나머지 페이지는 그대로 있고 링크로 연결됨).
SITEMAP_PRODUCTS = 150
CAT_ALIAS = {"로켓프레시": "식품"}


class Mall:
    """사이트 구역 하나(쿠팡 / 알리)의 이름·문구·주소."""
    def __init__(self, key, name, short, base, checks, method, disclose, best_word, archive_name="archive.json",
                 sitemap_products=SITEMAP_PRODUCTS, min_cards=100):
        self.key, self.name, self.short, self.base = key, name, short, base   # base: 사이트 안 경로 ('' 또는 'ali/')
        self.checks, self.method, self.disclose, self.best_word = checks, method, disclose, best_word
        self.archive_name, self.sitemap_products, self.min_cards = archive_name, sitemap_products, min_cards


COUPANG = Mall("coupang", "쿠팡", "쿠팡", "", "하루 4번",
               "쿠팡 파트너스 공식 상품 정보로 하루 4번 가격을 확인하고, 하루 중 가장 낮은 가격을 그날 기록으로 남깁니다.",
               "이 사이트는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.", "쿠팡 인기 목록")
ALI = Mall("ali", "알리익스프레스", "알리", "ali/", "하루 2번",
           "알리익스프레스 공식 제휴 상품 정보로 한국 배송·원화 가격을 하루 2번 확인하고, 하루 중 가장 낮은 가격을 그날 기록으로 남깁니다.",
           "이 구역의 알리익스프레스 링크는 제휴 링크로, 구매가 이루어지면 일정액의 수수료를 제공받습니다.", "추적 목록",
           sitemap_products=160, min_cards=30)
CUR = COUPANG          # 지금 만드는 구역 (build()가 바꿈)
RATE = dict(customs.DEFAULT)   # 관세청 과세환율 (build()가 바꿈). 알리 상품의 관부가세 예상에 쓴다
BOOK = dict(codes.EMPTY)       # 할인코드를 결제 화면에 넣어 본 기록 (build()가 바꿈)
ALI_HOME = "https://s.click.aliexpress.com/e/_c3H5wol2"   # 알리 첫 화면의 본인 제휴링크 (2026-12-28 공식 API로 받음). 전체 할인코드 옆 버튼에 쓴다
# 매일 아침 '오늘 내린 목록'을 알리는 카톡 오픈채팅방 (운영자가 방장, 관리자만 말하는 방). 비워 두면 카톡 버튼이 모두 사라진다
KAKAO_ROOM = "https://open.kakao.com/o/gOkRp52i"
INDEXNOW_KEY = "98b58e7b6d7a30e15cd530845274333c"   # 공개 키(비밀 아님): 루트의 <키>.txt 로 소유 확인 (build/indexnow.py)
OG_CARD = "og-card.png"
ALI_MIN_DAYS = 3       # 알리 기록이 이만큼 쌓이기 전에는 알리 구역을 검색에 내보내지 않음(noindex)

# 카테고리 주소용 영문 이름 (모르는 카테고리는 해시로)
CAT_SLUG = {
    "식품": "food", "주방용품": "kitchen", "생활용품": "living", "반려/애완용품": "pet",
    "뷰티": "beauty", "출산/유아": "baby", "가전디지털": "digital", "자동차용품": "car",
    "스포츠/레저용품": "sports", "패션잡화": "fashion-goods", "패션의류": "fashion",
    "문구/사무용품": "office", "완구/취미": "toys", "가구/홈인테리어": "home",
    "헬스/건강식품": "health", "도서/음반/DVD": "books", "국내투어": "tour", "해외여행": "travel",
    # 알리 구역 (collector/ali_catalog.py 의 이름)
    "가전·전자기기": "electronics", "컴퓨터·사무": "computer", "휴대폰": "phones", "휴대폰 액세서리": "phone-acc",
    "생활가전": "appliances", "홈·가든": "home-garden", "집수리·인테리어": "home-improvement", "공구": "tools",
    "스포츠·레저": "sports", "조명": "lighting", "문구·사무용품": "office", "뷰티·헬스": "beauty",
    "보안·안전": "security", "시계": "watches", "가방": "bags", "유아·아동": "kids", "전자부품": "components",
    "가구": "furniture", "오토바이용품": "motorcycle", "의류·액세서리": "apparel", "신발": "shoes", "주얼리": "jewelry",
    "여성 의류": "women", "남성 의류": "men", "패션 소품": "fashion-acc", "스포츠 의류·신발": "sportswear", "속옷": "underwear",
}


# ---------------------------------------------------------------- 데이터
LIST_PART = 48           # 첫 화면에서 카테고리를 눌렀을 때 한 번에 불러오는 상품 수 (제휴 주소가 길어 전부 한 번에 받으면 무겁다)
# 알리 세부 분류: 이만큼은 있어야 목록에서 따로 묶는다 (작은 것은 '그 밖의 상품')
SUB_MIN = 8
MIXED_SUB = {"사냥", "스마트 공공 안전 시스템"}      # 서로 다른 물건이 섞여 있어 이름을 붙이지 않는다
SUB_LABEL = {                                          # 알리 번역이 어색하거나 실제 담긴 물건과 안 맞는 이름만 바꾼다
    "휴대용 오디오 & 영상": "이어폰·휴대용 오디오", "사진기 & 사진": "카메라·렌즈·촬영 용품", "게임 및 액세서리": "게임기·컨트롤러",
    "스마트 전자": "스마트홈·웨어러블", "액세서리 및 용품": "케이블·배터리·액세서리", "홈 오디오 & 비디오 장비": "앰프·스피커·홈 오디오",
    "컴퓨터 주변 장치": "키보드·마우스·주변기기", "네트워킹": "네트워크 장비", "3D 프린트": "3D 프린터 용품",
    "자전거": "자전거 용품", "피트니스 & 바디 빌딩": "운동 용품", "휴대용 조명": "손전등·헤드램프",
    "가전제품 부품": "가전 부품·소모품", "개인 관리 가전": "욕실·개인 관리 가전", "청소 용품": "청소기·청소 용품",
    "자동차 전자 제품": "블랙박스·차량 전자기기", "RV 부품 및 액세서리": "RV·차량 용품", "인테리어 액세서리": "차량 실내 용품",
    "휴대 전화 액세서리 및 부품": "충전기·케이블·부품", "휴대폰 케이스 및 커버": "휴대폰 케이스",
    "가족 지능 시스템": "스마트홈 센서·스위치", "생활용품 보수용품": "도어락·보수 용품",
    "ACG 상품": "애니·게임 굿즈", "플레이 차량 및 모델": "모형 자동차",
    "Mobile Phone 부": "휴대폰 부품·수리 용품", "워키 토키 액세서리 및 부품": "무전기 용품", "이동 전화": "스마트폰",
    "연마 도구 및 연마재": "연마 용품", "측정 및 분석 장비": "측정 도구", "남자 가방": "남성 가방", "섭식": "수유·이유식 용품",
    "비상 안전 용품": "안전·전술 용품", "건물 자동화 접근": "감지기·출입 통제", "시계 액세서리": "시계 부품·시곗줄",
    "회화 용품": "미술 용품", "축제 & 파티 용품": "파티 용품", "네일아트 & 도구": "네일 용품",
}


def sub_label(name: str | None) -> str:
    name = (name or "").replace("(신규)", "").strip()
    if name in MIXED_SUB:
        return ""
    return SUB_LABEL.get(name) or re.sub(r"\s+(?:&|및)\s+|\s*,\s*", "·", name)


def group_items(items: list, key, least: int) -> list[tuple[str, list]]:
    """목록을 이름별로 묶는다: 큰 묶음부터, 작은 것은 '그 밖의 상품'. 나눌 게 없으면 이름 없는 묶음 하나. 안의 순서는 그대로."""
    by: dict[str, list] = {}
    for x in items:
        by.setdefault(key(x), []).append(x)
    big = sorted(((k, v) for k, v in by.items() if k and len(v) >= least), key=lambda kv: -len(kv[1]))
    if len(big) < 2:
        return [("", items)]
    named = {k for k, _ in big}
    small = [x for x in items if key(x) not in named]
    return big + ([("그 밖의 상품", small)] if small else [])


def http_json(url: str, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


API_ROWS = 1000          # Supabase가 한 번에 주는 최대 줄 수
WINDOW_DAYS = 30         # 카드에 담는 가격 기록 기간 (DB의 product_cards 뷰와 같음)
FRESH_H = 36             # 이 안에 확인된 가격만 '현재가'로 인정 (뷰와 같음)


def _api_headers(key: str) -> dict:
    return {"apikey": key} if key.startswith("sb_") else {"apikey": key, "Authorization": f"Bearer {key}"}


def _api_rows(base: str, headers: dict, query: str) -> list[dict]:
    """일시 오류는 3번까지 다시 시도."""
    for attempt in range(3):
        try:
            return http_json(f"{base}/rest/v1/{query}", headers)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
    return []


def _by_product(base: str, headers: dict, query: str, ids: list[str], size: int) -> dict[str, list[dict]]:
    """상품 번호 구간(size개씩)으로 나눠 읽어 상품별로 묶는다. ids는 DB가 준 순서 그대로여야 구간이 맞는다."""
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import quote

    def read(part: list[str]) -> list[dict]:
        rows = _api_rows(base, headers, f"{query}&product_id=gte.{quote(part[0], safe='')}"
                                        f"&product_id=lte.{quote(part[-1], safe='')}&limit={API_ROWS}")
        if len(rows) < API_ROWS or len(part) == 1:
            return rows
        mid = len(part) // 2                       # 줄 수 한도에 닿았으면 잘렸을 수 있으니 반으로 나눠 다시
        return read(part[:mid]) + read(part[mid:])

    out: dict[str, list[dict]] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for rows in ex.map(read, [ids[i:i + size] for i in range(0, len(ids), size)]):
            for r in rows:
                out.setdefault(r["product_id"], []).append(r)
    return out


def is_live(o: dict, now: datetime) -> bool:
    """'현재가'로 인정하는 오퍼: 재고 있고, 재확인 대상이 아니고, 36시간 안에 확인됨."""
    t = checked_dt(o)
    return bool(o.get("in_stock") and not o.get("needs_review") and t and t > now - timedelta(hours=FRESH_H))


def make_card(p: dict, offers: list[dict], days: list[dict], now: datetime) -> dict | None:
    """상품 하나의 카드. DB의 product_cards 뷰와 같은 규칙·같은 모양 (지금 가격이 없는 상품은 None)."""
    ofs = [{**{k: v for k, v in o.items() if k not in ("product_id", "needs_review")}, "is_fresh": is_live(o, now)} for o in offers]
    live = [o for o in ofs if o["is_fresh"]]
    if not live:
        return None
    ofs.sort(key=lambda o: (not o["is_fresh"], o["base_price"]))
    days = sorted(days, key=lambda r: r["day"])
    ps = [r["best_price"] for r in days]
    spark = [{k: v for k, v in (("d", r["day"]), ("p", r["best_price"]), ("v", r.get("vendor_item_id")),
                                ("q", r.get("unit_qty"))) if v is not None} for r in days]
    # 기록 시작일: 기록이 전부 30일 안이면 첫 기록일, 더 오래된 상품이면 처음 등록된 날
    first = checked_dt({"checked_at": p.get("first_observed_at")})
    first_day = first.astimezone(KST).strftime("%Y-%m-%d") if first else None
    start = (now.astimezone(KST) - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    since = first_day if first_day and first_day <= start else (days[0]["day"] if days else first_day)
    return {"id": p["id"], "title": p["title"], "category": p.get("category"), "image_url": p.get("image_url"), "note": p.get("note"),
            "current_best": min(o["base_price"] for o in live), "last_checked": max(o["checked_at"] for o in live),
            "days_observed": len(ps), "observed_since": since,
            "window_min": min(ps) if ps else None, "window_max": max(ps) if ps else None,
            "window_avg": int(sum(ps) / len(ps) + 0.5) if ps else None, "spark": spark or None, "offers": ofs}


def fetch_cards(base: str, key: str) -> list[dict]:
    """상품 카드를 읽는다.

    DB의 product_cards 뷰는 몇 개만 달라고 해도 매번 모든 상품의 전체 기록을 다시 계산한다. 기록이 쌓이면서
    한 번에 3초(공개 키 제한 시간)를 넘겨 500 오류가 나기 시작해(2026-12-25), 뷰 대신 상품·판매처·일별 가격을
    상품 번호 구간으로 조금씩 읽어 여기서 합친다."""
    from urllib.parse import quote
    headers, now = _api_headers(key), datetime.now(timezone.utc)
    products: list[dict] = []
    while True:
        after = f"&id=gt.{quote(products[-1]['id'], safe='')}" if products else ""
        page = _api_rows(base, headers, "products?select=id,title,category,image_url,note,first_observed_at"
                                        f"&is_active=is.true{after}&order=id&limit={API_ROWS}")
        products += page
        if len(page) < API_ROWS:
            break
    ids = [p["id"] for p in products]
    offers = _by_product(base, headers, "offers?select=product_id,mall,base_price,aff_url,is_affiliate,in_stock,needs_review,"
                                        "checked_at,vendor_item_id,title_seen,unit_qty", ids, 300)
    ids = [i for i in ids if any(is_live(o, now) for o in offers.get(i, []))]     # 지금 가격이 있는 상품의 기록만 읽는다
    start = (now.astimezone(KST) - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    days = _by_product(base, headers, "daily_best?select=product_id,day,best_price,vendor_item_id,unit_qty"
                                      f"&day=gt.{start}", ids, 30)
    out = [c for p in products if (c := make_card(p, offers.get(p["id"], []), days.get(p["id"], []), now))]
    out.sort(key=lambda c: str(c.get("last_checked") or ""), reverse=True)
    return out


def fetch_archive(url: str) -> dict:
    try:
        data = http_json(url, timeout=30)
        return data if isinstance(data, dict) else {}
    except Exception as e:  # 첫 빌드이거나 아직 없음
        print("이전 기록 없음:", type(e).__name__, str(e)[:120])
        return {}


def own_link(mall: str, url: str | None) -> bool:
    """본인 제휴링크인가. 쿠팡은 링크 안의 파트너스 번호까지 본다(번호가 안 보이는 짧은 링크는 확인할 수 없어 안 받는다).
    알리는 번호가 암호화돼 있어 공식 제휴링크 주소인지까지만 본다. 알리 링크는 모두 본인 추적 아이디로 공식 API에서 받은 것이고,
    등록 안 된 아이디로 부르면 API가 링크를 주지 않는다(2026-12-27 확인)."""
    try:
        u = urllib.parse.urlsplit(url or "")
    except ValueError:
        return False
    if u.scheme != "https":
        return False
    if mall == MALL:
        return (u.netloc == "link.coupang.com" and u.path.startswith("/re/")
                and urllib.parse.parse_qs(u.query).get("lptag") == [PARTNER_ID])
    return mall == ALI.name and u.netloc == "s.click.aliexpress.com" and len(u.path) > 4


def _sale(c: dict, mall: str) -> list[dict]:
    return [o for o in c.get("offers") or [] if o.get("mall") == mall and o.get("is_affiliate") and (o.get("base_price") or 0) > 0]


def mall_offer(c: dict, mall: str | None = None) -> dict | None:
    """그 몰의 지금 가격. 본인 제휴링크가 아니면 없는 것으로 본다."""
    mall = mall or CUR.name
    return next((o for o in _sale(c, mall) if own_link(mall, o.get("aff_url"))), None)


def foreign_links(cards: list[dict]) -> dict[str, tuple[list[str], int]]:
    """몰마다 (본인 제휴링크가 아니라서 빠지는 상품 번호들, 전체 상품 수)."""
    out = {}
    for m in (COUPANG, ALI):
        have = [c for c in cards if _sale(c, m.name)]
        out[m.name] = ([str(c["id"]) for c in have if not mall_offer(c, m.name)], len(have))
    return out


def coupang_offer(c: dict) -> dict | None:
    return mall_offer(c, MALL)


def checked_dt(o: dict | None) -> datetime | None:
    try:
        t = datetime.fromisoformat(str((o or {}).get("checked_at")).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def newest_check(offers) -> datetime | None:
    """그 몰의 가장 최근 확인 시각. 지금 시각이 아니라 이걸 기준으로 재야, 수집이 한 번 밀렸을 때 목록이 통째로 비지 않는다
    (그때는 화면 위 '마지막 확인 N시간 전'이 늦은 정도를 알려 준다)."""
    return max((t for t in map(checked_dt, offers) if t), default=None)


def checked_recently(o: dict | None, newest: datetime | None) -> bool:
    t = checked_dt(o)
    return bool(t and newest and newest - t <= timedelta(hours=MAX_AGE_H))


def note_meta(c: dict) -> dict:
    """알리 상품의 note 칸에 수집기가 남긴 정보(표시 정가·판매량·평점·스토어·브랜드)."""
    try:
        m = json.loads(c.get("note") or "")
        return m if isinstance(m, dict) else {}
    except (TypeError, ValueError):
        return {}


def slim(c: dict) -> dict:
    """대문·페이지에 필요한 칸만 남긴다 (용량 절약)."""
    o = mall_offer(c) or {}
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
        **ali_extra(c),
    }


def ali_extra(c: dict) -> dict:
    """알리 상품만: 표시 정가·브랜드·스토어·판매량 (값 있는 것만)."""
    if CUR is not ALI:
        return {}
    m = note_meta(c)
    pairs = (("list_price", m.get("lp")), ("brand", m.get("b")), ("brand_name", m.get("bn")),
             ("shop", m.get("shop")), ("volume", m.get("vol")), ("sub", m.get("c2")), ("ship_from", m.get("sf")))
    out = {k: v for k, v in pairs if v}
    if isinstance(m.get("fee"), int):      # 0원(무료)도 뜻이 있는 값
        out["ship_fee"] = m["fee"]
    if m.get("sd"):                        # 발송 정보를 물어본 상품 (답이 없었으면 ship_from이 없다)
        out["ship_asked"] = True
    if promo := deals.promo_of(m):
        out["promo"] = promo
    return out


def tax_of(c: dict, o: dict) -> dict | None:
    """알리 상품 하나만 살 때의 관부가세 (customs.estimate). c는 같은 옵션만 남긴 comparable() 결과."""
    if CUR is not ALI:
        return None
    return customs.estimate(o.get("base_price"), RATE, category=c.get("category") or "", sub=c.get("sub") or "",
                            title=c.get("raw_title") or c.get("title") or "", ship_from=c.get("ship_from"), fee=c.get("ship_fee"),
                            past_max=c.get("window_max") if (c.get("days_observed") or 0) >= 2 else None)


def tax_info(t: dict | None) -> dict | None:
    """첫 화면(index.html)이 그대로 보여 줄 관부가세 문구."""
    return t and {"s": t["s"], "card": customs.card_text(t), "text": customs.sentence(t, RATE), **({"sum": customs.total_text(t)} if t["s"] == "tax" else {})}


def tax_html(t: dict | None) -> str:
    if not t:
        return ""
    how = ' <a href="../../about.html#tax">계산 방법</a>'      # 알리 상품 페이지(/ali/p/)에서 본 경로
    if t["s"] == "tax":
        return (f'<div class="tax"><p class="sum">관부가세 포함 예상 <b>{customs.total_text(t)}</b></p>'
                f'<p class="small">{e(customs.sentence(t, RATE))}{how}</p></div>')
    if t["s"] == "edge":
        return f'<div class="tax"><p class="small">{e(customs.sentence(t, RATE))}{how}</p></div>'
    return f'<p class="small taxfree">{e(customs.sentence(t, RATE))}</p>'


# ---------------------------------------------------------------- 판정 (index.html과 같은 규칙)
def code_html(c: dict, tax: dict | None) -> str:
    """지금 쓸 수 있는 알리 할인코드 (deals.code_of, 없으면 아무 상품에나 쓰는 deals.site_code_of). 복사 버튼은 build/share.js"""
    k = c.get("code")
    if not k:
        return ""
    return (f'<div class="cpn"><div class="top2"><span>할인코드 <b>{e(k["c"])}</b></span>'
            f'<button class="cpy" type="button" data-copy="{e(k["c"])}" data-id="{e(c["id"])}" data-slot="product" aria-label="할인코드 {e(k["c"])} 복사하기"><span>복사</span></button></div>'
            f'<p class="after">코드 넣으면 {"약 " if k.get("all") else ""}<b>{won(k["p"])}</b>{" (관부가세 전)" if tax and tax["s"] == "tax" else ""}</p>'
            f'<p class="how">{e(k["t"])} <a href="../c/{CODE_SLUG}.html">다른 할인코드 보기</a></p></div>')


def own_code(c: dict) -> dict | None:
    """그 상품에 붙은 코드. 아무 상품에나 쓰는 코드는 이 상품으로 확인한 것이 아니라서 카드·공유 문구·검색 설명에는 쓰지 않는다."""
    k = c.get("code")
    return k if k and not k.get("all") else None


def sale_html(c: dict) -> str:
    """지난 세일 때 값과의 비교, 세일 중이면 세일 전 값과의 비교 (deals.sale_of)."""
    x = c.get("sale")
    return f'<div class="cmp {x["s"]}"><b>{e(x["h"])}</b>{e(x["t"])}</div>' if x else ""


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
    if pct < MIN_PCT or pct > MAX_PCT or max_prev > min_prev * MAX_SWING:
        return None
    if any(abs(cur / ref - k) <= 0.04 for k in (1 / 2, 1 / 3, 1 / 4, 2 / 3)):
        return None
    return {"pct": pct, "amount": ref - cur, "ref": ref, "basis": basis}


def verdict(c: dict, cur: int) -> tuple[str, str]:
    """(모양, 문구). 기록이 7일보다 짧거나 평소보다 비싼 때는 빈 값이라 판정 칸 자체가 없다 (비싼 쪽은 말하지 않고 숫자와 그래프만 둔다)."""
    if (c.get("days_observed") or 0) < 7 or not c.get("window_avg"):
        return "", ""
    if (c.get("window_max") or 0) <= (c.get("window_min") or 0) == cur:
        return "v-mid", "기록하는 동안 가격이 그대로입니다"
    if cur <= (c.get("window_min") or 0):
        return "v-low", "지금 쌈: 최근 30일 기록 중 가장 낮은 가격"
    r = (cur - c["window_avg"]) / c["window_avg"]
    if r <= -0.05:
        return "v-cheap", "평소보다 쌈"
    if r >= 0.05:
        return "", ""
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
    Y = lambda v: H / 2 if hi == lo else H - P - (v - lo) / rg * (H - 2 * P)  # noqa: E731  가격이 그대로면 가운데에 곧은 선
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


def head(title: str, desc: str, canonical: str, prefix: str, extra: str = "", home: str | None = None, noindex: bool = False) -> str:
    """prefix = 사이트 뿌리까지 경로, home = 지금 구역 첫 화면까지 경로. og:url은 넣지 않는다(이유는 hub_page의 '링크 카드' 설명)."""
    home = (prefix + CUR.base if home is None else home) or "./"     # 빈 주소는 '지금 이 페이지'라 첫 화면으로 못 간다
    if noindex:
        extra = '<meta name="robots" content="noindex,follow" />\n' + extra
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
<link rel="manifest" href="/manifest.webmanifest" />
<meta name="theme-color" content="#ffffff" />
{extra}<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" />
<link rel="stylesheet" href="{prefix}assets/page.css" />
<script>{SHORT_SRC_JS}</script>
<script defer src="{prefix}assets/pixel.js"></script>
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');
document.addEventListener('click',function(ev){{var a=ev.target.closest('a[data-pid]'),k=ev.target.closest('a[data-kakao]');if(k)gtag('event','kakao_join',{{slot:k.dataset.kakao}});if(a)gtag('event','affiliate_click',{{mall:a.dataset.mall||'{CUR.name}',product_id:a.dataset.pid,slot:a.dataset.slot||''}});}});</script>
</head>
<body>
<header><div class="wrap top"><a class="logo" href="{prefix or './'}">PRICE <b>DROP</b></a><nav class="homes"><a class="home" href="{prefix or './'}jjim/">찜</a><a class="home" href="{home}">{CUR.short} 가격 내린 상품</a></nav></div>
<div class="wrap disclose">{e(CUR.disclose)}</div></header>
<main class="wrap">
"""


def og_card(site: str) -> str:
    """카톡·텔레그램·쓰레드에 주소를 붙였을 때 뜨는 그림. 카톡은 그림 주소로 저장해 두므로 그림을 바꾸면 파일 이름도 바꾼다."""
    return (f'<meta property="og:image" content="{e(site)}/{OG_CARD}" />\n'
            '<meta property="og:image:width" content="1200" />\n<meta property="og:image:height" content="630" />\n')


def foot(prefix: str, updated: str) -> str:
    code = f'<a href="{prefix}{ALI.base}c/{CODE_SLUG}.html">알리 할인코드</a> · '
    return f"""</main>
<footer class="wrap">가격은 {e(updated)} 기준이며 결제 전 판매처 화면에서 꼭 확인하세요. {code}<a href="{prefix}about.html">사이트 소개</a> · <a href="{prefix}privacy.html">개인정보 처리방침</a></footer>
</body>
</html>
"""


def kakao_link(slot: str) -> str:
    """카톡방으로 가는 버튼. slot = 누른 자리 (애널리틱스의 kakao_join에 남는다)."""
    if not KAKAO_ROOM:
        return ""
    return f'<a class="kko" href="{e(KAKAO_ROOM)}" target="_blank" rel="nofollow noopener" data-kakao="{slot}">카톡으로 매일 받기</a>'


def kakao_box(slot: str) -> str:
    """버튼에 한 줄 설명을 붙인 칸. 카톡방 소개글에 적힌 약속(하루 한 번, 오전, 대화 없음)만 쓴다."""
    if not KAKAO_ROOM:
        return ""
    return ('<aside class="kko-box"><p><b>매일 들어오기 번거로우면</b>그날 내린 쿠팡·알리 상품 목록 링크를 오전에 한 번만 보내드려요. '
            f'대화 없이 보기만 하는 방이에요.</p>{kakao_link(slot)}</aside>')


def install_box() -> str:
    """홈 화면에 추가 칸. 설치할 수 있는 브라우저에서만 build/share.js가 보이게 한다."""
    return ('<aside class="app-box" data-install-box hidden><p><b>앱처럼 바로 열기</b>휴대폰이나 컴퓨터 바탕화면에 아이콘을 만들어요. 앱을 내려받지 않아도 돼요.</p>'
            '<button type="button" data-install>홈 화면에 추가</button></aside>')


def push_box() -> str:
    """찜 가격 알림 칸. 알림이 되는 브라우저에서만 build/share.js가 글을 채워 보이게 한다."""
    return ('<aside class="app-box" data-push-box hidden><p><b></b><span></span></p>'
            '<button type="button" data-push="on">알림 받기</button></aside>')


def share_text(c: dict, o: dict, d: dict | None, tax: dict | None, old: bool) -> tuple[str, str]:
    """공유할 때 같이 가는 (이름, 문구). 가격은 바뀌므로 확인한 날짜를 꼭 붙인다. index.html의 shareText와 같은 규칙."""
    name = " ".join((c.get("nm") or c.get("title") or "").split())
    name = name if len(name) <= 40 else name[:39].rstrip() + "…"
    t = checked_dt(o)
    if old or not t:
        return name, f"{name} 가격 기록"
    drop = f", {d['basis']} -{d['pct']}%" if d else ""
    plus = " + 관부가세" if tax and tax["s"] == "tax" else ""
    code = f", 할인코드 넣으면 {won(own_code(c)['p'])}" if own_code(c) else ""
    return name, f"{name} {won(o.get('base_price'))}{plus}{code}{drop} ({t.astimezone(KST).strftime('%m/%d')} 확인)"


def share_button(c: dict, name: str, text: str) -> str:
    pid = page_id(c["id"])
    return (f'<button class="share" type="button" data-share="{pid}.html?s" data-id="{e(c["id"])}" data-slot="product" '
            f'data-title="{e(name)}" data-text="{e(text)}" aria-label="이 상품 공유하기">{SHARE_ICON}<span>공유</span></button>')


HEART = '''<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M12 20.3 4.6 13a4.9 4.9 0 0 1 0-7 4.9 4.9 0 0 1 6.9 0l.5.5.5-.5a4.9 4.9 0 0 1 6.9 0 4.9 4.9 0 0 1 0 7z"/></svg>'''


def heart_button(c: dict, o: dict) -> str:
    """찜 버튼. 저장과 동작은 build/share.js, 모아 보기는 찜 페이지(jjim_page)."""
    return (f'<button class="heart" type="button" data-save="{e(c["id"])}" data-p="{e(o.get("base_price"))}" data-t="{e(c.get("nm") or c["title"])}" '
            f'data-i="{e(c.get("image_url") or "")}" aria-pressed="false" aria-label="찜하기">{HEART}</button>')


def mini_card(c: dict, o: dict, d: dict | None, prefix: str) -> str:
    img = f'<img src="{e(safe_url(c["image_url"]))}" alt="" loading="lazy" referrerpolicy="no-referrer">' if c.get("image_url") else ""
    pct = f'<span class="pct">-{d["pct"]}%</span>' if d else ""
    tx = customs.card_text(tax_of(c, o))
    tx = f'<span class="tx">{e(tx)}</span>' if tx else ""
    if own_code(c):
        tx = f'<span class="cp">코드 넣으면 <b>{won(c["code"]["p"])}</b></span>' + tx
    return (f'<a class="mini" href="{prefix}p/{page_id(c["id"])}.html">{img}<span class="t">{e(c["title"])}</span>'
            f'<span class="nums">{pct}<span class="now">{won(o.get("base_price"))}</span></span>{tx}</a>')


def json_ld(c: dict, o: dict, cat: str, canonical: str, site: str, stale: bool, cat_page: bool = True) -> str:
    """구글이 읽는 상품 정보(Product/Offer)와 경로(BreadcrumbList). 평점·리뷰처럼 없는 값, 없는 카테고리 페이지는 넣지 않는다."""
    name = c.get("nm") or c["title"]
    prod = {"@context": "https://schema.org", "@type": "Product", "name": name,
            **({"alternateName": c["raw_title"]} if c.get("nm") else {}),
            **({"brand": {"@type": "Brand", "name": c["brand_name"]}} if c.get("brand_name") else {}),
            "category": cat, "url": canonical}
    if c.get("image_url") and safe_url(c["image_url"]) != "#":
        prod["image"] = [c["image_url"]]
    cur = o.get("base_price")
    if cur and not stale and safe_url(o.get("aff_url")) != "#":
        prod["offers"] = {"@type": "Offer", "price": str(round(cur)), "priceCurrency": "KRW",
                          "availability": "https://schema.org/OutOfStock" if o.get("in_stock") is False
                          else "https://schema.org/InStock",
                          "url": o["aff_url"], "seller": {"@type": "Organization", "name": CUR.name}}
    path = [(f"{CUR.short} 가격 내린 상품", f"{site}/{CUR.base}")] + ([(cat, f"{site}/{CUR.base}c/{cat_slug(cat)}.html")] if cat_page else [])
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n, "name": name, "item": url} for n, (name, url) in enumerate(path + [(name, canonical)], 1)]}
    out = ""
    for obj in (prod, crumbs):
        txt = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
        out += f'<script type="application/ld+json">{txt}</script>\n'
    return out


def low_day(c: dict) -> str | None:
    lo = c.get("window_min")
    days = [p["d"] for p in c.get("spark") or [] if p.get("p") == lo and p.get("d")]
    return days[-1] if days else None


def faq_html(c: dict, cur, stale: bool, tax: dict | None = None, state: dict | None = None) -> str:
    """사람이 자주 묻는 질문을 기록 숫자로만 답한다. 기록에 없는 말(최저가 보장 등)은 하지 않는다."""
    enough = (c.get("days_observed") or 0) >= 7 and c.get("window_avg")
    qa = []
    if stale:
        qa.append(("지금 사도 될까요?", f"이 상품은 최근 {CUR.best_word}에서 빠져 지금 가격을 확인하지 못했습니다. "
                   f"아래 기록은 참고만 하시고 지금 가격은 {CUR.short}에서 확인해 주세요."))
    elif enough:
        avg, lo = c["window_avg"], c.get("window_min")
        diff = round((cur - avg) / avg * 100)
        a = ""
        if lo and cur == lo == c.get("window_max"):
            a = f"기록하는 동안 {won(cur)} 그대로였습니다. 오르내린 적이 없어 지금이 특별히 싼 때는 아닙니다."
        elif lo and cur <= lo:
            a = f"지금 가격 {won(cur)}은 최근 30일 기록 중 가장 낮습니다. 최근 평균 {won(avg)}보다 {won(avg - cur)} 쌉니다."
        elif diff <= -5:
            a = f"지금 가격 {won(cur)}은 최근 30일 평균 {won(avg)}보다 {abs(diff)}% 낮습니다."
        elif diff < 5:
            a = f"지금 가격 {won(cur)}은 최근 30일 평균 {won(avg)}과 비슷한 보통 수준입니다."
        if a:
            qa.append(("지금 사도 될까요?", a))
        ld = low_day(c)
        qa.append(("최근 가장 쌌던 가격은 얼마인가요?",
                   f"최근 30일 기록 중 가장 낮았던 가격은 {won(lo)}{f'({md(ld)})' if ld else ''}, 평균은 {won(avg)}, "
                   f"가장 높았던 가격은 {won(c.get('window_max'))}입니다."))
    if not stale:
        qa += deals.answers(c.get("code"), c.get("sale"), state)
    lp = c.get("list_price")
    if CUR is ALI and lp and cur and not stale and lp > cur:
        shown = round((lp - cur) * 100 / lp)
        hi = c.get("window_max") if (c.get("days_observed") or 0) >= 2 else None
        tail = (f" 이 사이트 기록으로는 최근 가장 비쌌던 날도 {won(hi)}였으니, 실제로 그만큼 싸진 것은 아닙니다."
                if hi and hi < lp * 0.8 else " 표시 정가는 판매자가 적은 값이라, 지금 가격이 정말 싼지는 날짜별 기록으로 판단하세요.")
        qa.append(("알리에 표시된 할인율은 믿어도 되나요?",
                   f"알리 화면에는 표시 정가 {won(lp)} 기준 {shown}% 할인으로 나옵니다.{tail}"))
    if tax and not stale:
        qa.append(("관부가세가 붙나요?", customs.answer(tax, RATE)))
    qa.append(("가격은 어떻게 기록하나요?", CUR.method + " 옵션·묶음 수량이 다른 날의 기록은 같은 물건이 아니라서 비교에서 뺍니다."))
    qa.append(("다른 쇼핑몰보다 싼가요?", f"이 페이지는 {CUR.name} 가격만 기록합니다. 다른 쇼핑몰 가격은 비교하지 않으므로 "
               "가장 싼 곳이라고 말씀드릴 수는 없습니다."))
    items = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in qa)
    return f'<section class="faq"><h2>자주 묻는 질문</h2><dl>{items}</dl></section>'


def product_page(c: dict, o: dict, d: dict | None, related: list, site: str, updated: str, stale: bool,
                 pages: set = frozenset(), state: dict | None = None) -> str:
    """pages = 이 구역에 실제로 있는 카테고리·브랜드 페이지 ('c/kitchen', 'b/ugreen'), state = 알리 세일 상태 (deals.sale_state)."""
    pid = page_id(c["id"])
    cur = o.get("base_price")
    cat = cat_name(c)
    canonical = f"{site}/{CUR.base}p/{pid}.html"
    nm, full = c.get("nm"), ""         # 알리만: '에디파이어 M60' 같은 짧은 이름 (names.py)
    title = (f"{nm} 알리 가격 변동 기록 | PRICE DROP" if nm else f"{c['head']} 알리 가격 기록 | PRICE DROP" if c.get("head")
             else f"{c['title']} 가격 기록·가격 추이 | PRICE DROP")
    h1 = f"{nm} 알리 가격 변동 기록" if nm else f"{c['title']} 가격 기록"
    code = own_code(c)
    rise = "" if stale else rise_note(c, o)
    if nm:
        full = f'<p class="small full">알리 상품명: {e(c["raw_title"])}</p>'
    stats = ""
    if (c.get("days_observed") or 0) >= 2 and c.get("window_min"):
        stats = f" 최근 기록 최저 {won(c['window_min'])}, 평균 {won(c.get('window_avg'))}, 최고 {won(c.get('window_max'))}."
    tax = None if stale else tax_of(c, o)
    if tax and tax["s"] == "tax":
        stats = f" 관부가세 포함 예상 {customs.total_text(tax)}.{stats}"
    if code:
        stats = f" 할인코드 넣으면 {won(code['p'])}.{stats}"
    desc = f"{nm or c['title']} {CUR.short} 가격을 매일 기록합니다. 확인된 가격 {won(cur)}.{stats} 지금 싼지 비싼지 그래프로 확인하세요."
    if nm:
        desc += f" 알리 상품명: {names.clip(c['raw_title'], 40)}"
    cls, vtext = verdict(c, cur) if not stale else ("v-wait", f"최근 {CUR.best_word}에서 빠져 지금 가격은 {CUR.short}에서 확인해 주세요")
    rows = "".join(f"<tr><th>{md(p['d'])}</th><td>{won(p['p'])}</td></tr>" for p in reversed((c.get("spark") or [])[-14:]))
    month = "".join(f"<tr><th>최근 30일 {k}</th><td>{won(c.get(v))}</td></tr>" for k, v in
                    (("최저", "window_min"), ("평균", "window_avg"), ("최고", "window_max"))) if (c.get("days_observed") or 0) >= 7 else ""
    drop_line = ""
    if d and not stale:
        drop_line = f'<p class="drop"><span class="pct">-{d["pct"]}%</span> {e(d["basis"])} ({won(d["ref"])} → {won(cur)})</p>'
    opt_note = (f'<p class="optnote">옵션·용량이 지금과 다른 날의 기록 {c["excluded"]}일은 같은 물건이 아니어서 그래프와 평균에서 뺐습니다.</p>'
                if c.get("excluded") else "")
    img = f'<img class="hero" src="{e(safe_url(c["image_url"]))}" alt="{e(c["title"])}" referrerpolicy="no-referrer">' if c.get("image_url") else ""
    checked = kst_time(o.get("checked_at"))
    rel = "".join(mini_card(rc, ro, rd, "../") for rc, ro, rd in related)
    claim = claim_html(c, cur) if not stale else ""
    crumbs = [("c/" + cat_slug(cat), cat)]
    if CUR is ALI and c.get("brand"):
        crumbs.append(("b/" + page_id(c["brand"]), c.get("brand_name") or c["brand"]))
    crumb = " · ".join(f'<a href="../{e(k)}.html">{e(v)}</a>' if k in pages else e(v) for k, v in crumbs)
    body = f"""<nav class="crumb"><a href="../">{CUR.short} 첫 화면</a> › {crumb}</nav>
<article class="product">
  <div class="pic">{img}</div>
  <div class="info">
    <h1>{e(h1)}</h1>
    {full}
    <p class="now-line"><span class="label">{'마지막으로 확인한 가격' if stale or c.get('aged') else '지금 가격'}</span> <b class="now">{won(cur)}</b></p>
    {code_html(c, tax)}
    {tax_html(tax)}
    {sale_html(c)}
    {f'<p class="small rise">{e(rise)}</p>' if rise else ''}
    {drop_line}
    {claim}
    {f'<div class="verdict {cls}">{e(vtext)}</div>' if vtext else ''}
    <div class="buy"><a class="btn" href="{e(safe_url(o.get('aff_url')))}" target="_blank" rel="sponsored nofollow noopener noreferrer"
       data-pid="{e(c['id'])}" data-slot="product">{CUR.short}에서 지금 가격 보기</a>{share_button(c, *share_text(c, o, d, tax, stale or bool(c.get('aged'))))}{'' if stale else heart_button(c, o)}</div>
    <p class="small">가격 확인 시각: {e(checked)}. {'배송비·쿠폰에 따라 실제 결제 금액이 다를 수 있으니 알리 결제 화면에서 확인해 주세요.' if CUR is ALI else '쿠폰·배송비·옵션에 따라 실제 결제 금액이 다를 수 있습니다.'}</p>
  </div>
</article>
<section>
  <h2>최근 가격 추이</h2>
  {opt_note}
  {chart_svg(c)}
  <table class="stats">
    <tr><th>{'마지막 확인 가격' if stale or c.get('aged') else '오늘 가격'}</th><td>{won(cur)}</td></tr>
    {month}
    <tr><th>기록 시작</th><td>{e(c.get('observed_since') or '-')}</td></tr>
  </table>
</section>
{kakao_box('product')}
<section>
  <h2>날짜별 가격 기록</h2>
  <table class="hist">{rows}</table>
  <p class="small">하루에 여러 번 확인한 날은 그날 가장 낮은 가격을 적었습니다. 판매처가 적은 정가가 아니라 직접 기록한 가격입니다.{' 옵션(색상·구성)이 바뀐 날은 다른 물건이라 따로 셉니다.' if CUR is ALI else ''}</p>
</section>
{faq_html(c, cur, stale, tax, state)}
{f'<section><h2>{e(cat)}에서 가격 내린 다른 상품</h2><div class="minis">{rel}</div></section>' if rel else ''}
"""
    root = "../" + ("../" if CUR.base else "")
    pic = safe_url(c.get("image_url") or "")      # 텔레그램·카톡에 주소를 붙였을 때 미리보기에 뜨는 사진
    og = f'<meta property="og:image" content="{e(pic)}" />\n' if pic != "#" else og_card(site)
    og += f'<script defer src="{root}assets/share.js"></script>\n'
    return head(title, desc, canonical, root, og + json_ld(c, o, cat, canonical, site, stale, "c/" + cat_slug(cat) in pages), home="../", noindex=NOINDEX) + body + foot(root, updated)


def cards_grid(items: list, prefix: str) -> str:
    return f'<div class="minis grid">{"".join(mini_card(x[0], x[1], x[2], prefix) for x in items)}</div>'


def sections(groups: list, prefix: str, after_first: str = "") -> str:
    """묶음마다 제목을 달고, 둘 이상이면 맨 위에 바로 가기를 둔다. groups: [(이름, 목록)], after_first = 첫 묶음 바로 뒤에 넣을 칸"""
    jump = "".join(f'<a href="#s{i}">{e(k)} <span>{len(v):,}</span></a>' for i, (k, v) in enumerate(groups, 1))
    return (f'<nav class="jump" aria-label="바로 가기">{jump}</nav>\n' if len(groups) > 1 else "") + "\n".join(
        f'<h2 id="s{i}">{e(k)} <span>{len(v):,}개</span></h2>\n{cards_grid(v, prefix)}{after_first if i == 1 else ""}' for i, (k, v) in enumerate(groups, 1))


def category_page(cat: str, drops: list, rest: list, site: str, updated: str, slug: str | None = None, kind: str = "c") -> str:
    """카테고리(c)·브랜드(b) 페이지: 오늘 내린 상품 먼저, 그다음 기록 중인 나머지 전부."""
    slug = slug or cat_slug(cat)
    canonical = f"{site}/{CUR.base}{kind}/{slug}.html"
    n = len(drops) + len(rest)
    word = f"{cat} 알리 상품" if kind == "b" else f"{cat} 가격 내린 {CUR.short} 상품"
    title = (f"{cat} 알리익스프레스 가격 기록 · 오늘 내린 상품 | PRICE DROP" if kind == "b"
             else f"{word} · 오늘 할인 순 | PRICE DROP")
    top = ", ".join(c.get("nm") or c["title"][:20] for c, _, _ in (drops or rest)[:3])
    desc = f"{CUR.short} {cat} 상품 {n:,}개의 가격을 매일 기록합니다. " + (f"오늘 내린 상품 {len(drops)}개: {top} 등." if drops else f"{top} 등.")
    lead = f"상품 {n:,}개의 가격을 매일 기록합니다. " + (
        f"오늘은 그중 {len(drops)}개가 내렸습니다." if drops else "오늘은 가격이 내린 상품이 없습니다.") + " 상품을 누르면 가격 기록을 볼 수 있습니다."
    groups = [("오늘 내린 상품", drops)] if drops else []
    if rest:
        kinds = group_items(rest, lambda x: sub_label(x[0].get("sub")), SUB_MIN) if kind == "c" else [("", rest)]
        groups += [(k or ("그 밖에 기록 중인 상품" if drops else "기록 중인 상품"), v) for k, v in kinds]
    body = f"""<nav class="crumb"><a href="../">{CUR.short} 첫 화면</a> › {e(cat)}</nav>
<h1>{e(word)}</h1>
<p class="lead">{lead}</p>
{sections(groups, '../', kakao_box('category'))}
"""
    root = "../" + ("../" if CUR.base else "")
    return head(title, desc, canonical, root, og_card(site), home="../", noindex=NOINDEX) + body + foot(root, updated)


CODE_TAB, CODE_SLUG = "할인코드", "code"      # 알리 첫 화면의 '할인코드' 탭과 그 페이지(c/code.html)
CODE_PICKS = 4                               # 첫 화면 오른쪽 할인코드 박스에 올릴 상품 수


def dubious(c: dict) -> bool:
    """'100% 정품'이라고 내세우는 모르는 상표의 상품(1만 2천 원짜리 유명 상표 공구 배터리 등)은 할인코드 모음에서 권하지 않는다."""
    return not c.get("brand") and "정품" in (c.get("raw_title") or c.get("title") or "")


def code_page(items: list, site: str, updated: str, today: str, state: dict | None = None) -> str:
    """알리 할인코드 모음: 결제 화면에 넣어 보고 되는 코드, 안 되는 코드, 넣는 방법. 내용은 build/codes.py가 만든다."""
    rows = [{"id": c["id"], "name": c.get("nm") or c["title"], "brand": c.get("brand_name") if c.get("brand") else None,
             "img": safe_url(c["image_url"]) if c.get("image_url") else "", "page": f"../p/{page_id(c['id'])}.html", "buy": safe_url(o.get("aff_url")),
             "now": o["base_price"], "need": c["promo"]["need"], "code": c["code"], "tx": customs.card_text(tax_of(c, o))} for c, o, _d in items]
    title, desc = codes.head_text(rows, BOOK, today)
    url, root = f"{site}/{CUR.base}c/{CODE_SLUG}.html", "../" + ("../" if CUR.base else "")
    extra = og_card(site) + f'<script defer src="{root}assets/share.js"></script>\n' + codes.json_ld(title, url, BOOK, site)
    return (head(title, desc, url, root, extra, home="../", noindex=NOINDEX)
            + f'<nav class="crumb"><a href="../">{CUR.short} 첫 화면</a> › {CODE_TAB}</nav>\n'
            + codes.body(rows, BOOK, state, today, ALI_HOME, kakao_box("code")) + foot(root, updated))


def claim_html(c: dict, cur) -> str:
    """판매처가 적은 정가 기준 '표시 할인'을 직접 기록한 가격과 나란히 보여 준다 (값이 있을 때만)."""
    lp = c.get("list_price")
    if not lp or not cur or lp <= cur:
        return ""
    pct = round((lp - cur) * 100 / lp)
    return f'<p class="small">{CUR.short} 표시 할인 -{pct}% (판매자가 적은 정가 {won(lp)} 기준)</p>' if pct >= 1 else ""


NOINDEX = False


ABOUT = """<h1>PRICE DROP 소개</h1>
<p>쿠팡 상품 페이지의 할인율은 판매처가 적은 정가를 기준으로 계산돼서, 실제로 어제보다 싸진 건지 알기 어렵습니다. PRICE DROP은 쿠팡 인기 상품의 가격을 매일 직접 기록해서, 지금 가격이 평소보다 싼지 비싼지 기록으로 보여 주는 사이트입니다.</p>
<h2>무엇을 기록하나요</h2>
<ul>
<li>쿠팡 카테고리별 인기 상품 1,500여 개의 가격을 쿠팡 파트너스 공식 상품 정보로 하루 4번 확인합니다.</li>
<li>알리익스프레스 상품 2,400여 개의 한국 배송 원화 가격을 알리 공식 제휴 상품 정보로 하루 2번 확인합니다.</li>
<li>하루에 여러 번 확인한 날은 그날 가장 낮은 가격을 그날의 기록으로 남깁니다.</li>
<li>같은 상품이라도 옵션이나 묶음 수량이 다른 날의 기록은 같은 물건이 아니므로 비교에서 뺍니다.</li>
<li>알리에서 받은 가격이 같은 모델의 다른 상품과 크게 다르거나, 한국으로 배송되는지 확인되지 않는 비싼 상품은 사이트에 올리지 않습니다.</li>
</ul>
<h2>'가격이 내렸다'는 어떻게 판단하나요</h2>
<ul>
<li>기록이 7일 이상 쌓인 상품은 최근 30일 평균 가격과 지금 가격을 비교합니다.</li>
<li>기록이 짧은 상품은 직전 기록이나 기록 중 가장 높았던 가격과 비교합니다.</li>
<li>하루 만에 절반 넘게 떨어진 경우처럼 기록 오류나 묶음 변경이 의심되는 경우, 가격이 크게 오르내리기만 하는 경우는 '내림'으로 보여 주지 않습니다.</li>
<li>가장 최근 수집보다 24시간 넘게 전에 확인한 가격은 '오늘 내린 상품'에서 뺍니다.</li>
</ul>
<h2>알아 두실 점</h2>
<ul>
<li>쿠팡과 알리익스프레스 가격을 따로 기록합니다. 다른 쇼핑몰 가격은 비교하지 않으므로, 여기 나온 가격이 가장 싼 가격이라는 뜻은 아닙니다.</li>
<li>쿠폰, 카드 할인, 배송비, 회원 전용 가격은 가격 기록에 넣지 않습니다. 가격은 계속 바뀌니 결제 전에 판매처 화면에서 꼭 확인해 주세요.</li>
</ul>
<h2 id="code">알리 할인코드와 세일 비교는 어떻게 하나요</h2>
<ul>
<li>할인코드는 판매자가 자기 상품에 붙인 코드로, 알리익스프레스가 제휴 파트너에게 알려 줍니다. 가격을 확인할 때 같이 받아서, 그 상품 하나만 사도 쓸 수 있는 코드만 보여 줍니다.</li>
<li>받은 코드는 알리 결제 화면에 직접 넣어 봅니다. 할인이 되면 확인한 날짜를 적고, 거절된 코드는 사이트에서 뺍니다. 코드마다 상품 하나로 확인하고, 주문은 하지 않습니다. 결과는 <a href="ali/c/code.html">알리 할인코드 모음</a>에 있습니다.</li>
<li>코드는 기한과 수량이 정해져 있고 계정마다 쓸 수 있는 횟수가 다를 수 있습니다. 결제 화면에서 실제로 깎였는지 확인해 주세요.</li>
<li>세일이 시작하거나 끝난 날은 하루 사이에 많은 상품의 값이 한꺼번에 움직인 날로 찾습니다. '지난 세일 때 값'은 그 기간에 이 사이트가 기록한 가장 낮은 값이고, 같은 옵션끼리만 비교합니다.</li>
<li>다음 세일 날짜는 알리가 매달 1일에 여는 초이스데이를 기준으로 한 예상입니다. 그때 얼마가 될지는 알 수 없습니다.</li>
</ul>
<h2 id="tax">알리 상품의 관부가세는 어떻게 계산하나요</h2>
<ul>
<li>해외직구는 내가 쓸 물건이고 값이 미화 150달러 이하면 관세와 부가세가 면제되고, 넘으면 넘은 만큼이 아니라 전체 금액에 세금이 붙습니다. 지금 기준 금액은 <!--LIMIT_WON-->입니다(<!--RATE_NOTE-->, 매주 바뀜).</li>
<li>관세는 (물건값 + 한국까지 배송비) × 관세율, 부가세는 (물건값 + 배송비 + 관세) × 10%로 계산합니다.</li>
<li>관세율은 관세법령정보포털의 관세율표에서 기본세율과 WTO 협정세율 중 낮은 쪽을 씁니다. 컴퓨터·태블릿·휴대폰·키보드·이어폰·스피커·블랙박스·게임기는 0%(부가세 10%만), 카메라 렌즈·조명·자전거 용품 등 대부분은 8%, 옷·신발·텐트는 13%입니다. 품목 분류가 갈릴 수 있는 상품은 0~8%로 폭을 두고 보여 줍니다.</li>
<li><a href="https://www.customs.go.kr/kcs/ad/tax/BuyTaxCalculation.do" target="_blank" rel="noopener nofollow">관세청 예상세액 조회</a> 화면은 기본세율(대부분 8%)로 계산해서, 협정세율이 0%인 상품은 이 사이트보다 세금이 크게 나옵니다.</li>
<li>이 세금은 알리 결제 금액에 들어 있지 않고 통관할 때 따로 냅니다. 국내에서 보내는 상품에는 붙지 않습니다.</li>
<li>같은 판매자에게 같은 날 산 것이나 한 운송장으로 같이 온 것은 값을 합쳐서 150달러를 넘는지 봅니다.</li>
<li>특송으로 들어올 때 기준입니다. 국제우편으로 오면 관세와 부가세를 합친 간이세율(대부분 15%)이 적용될 수 있어, 관세 8% 상품은 이 사이트 금액보다 적게 나올 수 있습니다.</li>
<li>실제 세금은 통관하는 날의 환율과 품목 분류에 따라 달라질 수 있는 예상액입니다.</li>
</ul>
<h2>운영과 수익</h2>
<p>개인이 운영하는 사이트입니다. '쿠팡에서 보기' 버튼은 쿠팡 파트너스 링크로, 이 링크를 통해 구매가 이루어지면 운영자가 쿠팡으로부터 일정액의 수수료를 받습니다. '알리에서 보기' 버튼도 알리익스프레스 제휴 링크라 같은 방식으로 수수료를 받습니다. 구매하시는 분이 내는 가격은 달라지지 않습니다. 수수료 때문에 특정 상품을 더 좋게 보여 주지는 않으며, 상품 순서와 판정은 위의 기록 기준으로만 정해집니다.</p>
"""


PRIVACY = """<h1>개인정보 처리방침</h1>
<p>PRICE DROP은 회원가입이나 개인정보 입력을 받지 않습니다.</p>
<h2>방문 통계</h2>
<p>사이트 개선을 위해 구글 애널리틱스를 사용합니다. 구글 애널리틱스는 쿠키를 이용해 방문한 페이지, 유입 경로, 기기 종류 같은 통계를 수집하며 개인을 식별하는 정보는 받지 않습니다. 브라우저 설정에서 쿠키를 거부하거나 구글 애널리틱스 차단 부가 기능(https://tools.google.com/dlpage/gaoptout)으로 수집을 막을 수 있습니다.</p>
<h2>광고 효과 측정</h2>
<p>인스타그램과 페이스북 광고의 효과를 보기 위해 메타 픽셀을 사용합니다. 메타 픽셀은 쿠키를 이용해 방문한 페이지 주소, 구매 버튼과 카톡 버튼과 찜 버튼을 눌렀는지, 구매 버튼을 누른 상품의 번호, 브라우저와 접속 정보(IP 주소 등)를 메타(Meta Platforms, Inc.)로 보내며, 메타는 이를 광고 측정과 맞춤 광고에 쓸 수 있습니다. 찜 페이지에서는 사용하지 않습니다. 브라우저 설정에서 쿠키를 거부하거나, 인스타그램·페이스북의 광고 설정에서 광고주가 보낸 활동 정보를 쓰지 않게 할 수 있습니다.</p>
<h2>찜한 상품</h2>
<p>찜한 상품의 번호, 이름, 담은 날과 담은 가격은 쓰고 있는 기기의 브라우저에만 저장되며 가격 알림을 켜지 않으면 밖으로 보내지 않습니다. 하트를 다시 누르거나 브라우저의 사이트 데이터를 지우면 없어집니다.</p>
<h2>찜한 상품 가격 알림</h2>
<p>찜 페이지에서 '알림 받기'를 누르고 브라우저에서 허용한 경우에만 사용합니다. 알림을 보내기 위해 브라우저가 만든 알림 주소와 암호화 키, 찜한 상품의 번호, 담은 날과 담은 가격, 마지막으로 알린 날과 가격을 데이터 보관 서비스인 Supabase에 저장합니다. 이름, 전화번호, 이메일은 받지 않습니다. 알림은 구글, 애플, 모질라, 마이크로소프트처럼 쓰고 있는 브라우저의 알림 서버를 거쳐 도착합니다. '알림 끄기'를 누르면 저장한 내용을 바로 지우며, 1년 동안 사이트에 오지 않으면 자동으로 지웁니다.</p>
<h2>제휴 링크</h2>
<p>'쿠팡에서 보기' 버튼은 쿠팡 파트너스 링크입니다. 링크를 누른 뒤 쿠팡에서 일어나는 일은 쿠팡의 개인정보 처리방침을 따르며, 이 사이트는 구매 정보를 받지 않습니다.</p>
<h2>카톡방</h2>
<p>'카톡으로 매일 받기' 버튼을 누르면 카카오톡 오픈채팅방으로 이동합니다. 참여는 카카오톡에서 이루어지며 카카오의 개인정보 처리방침을 따릅니다. 참여할 때 고른 프로필은 방에 있는 사람에게 보입니다.</p>
<h2>문의</h2>
<p>사이트 관련 문의는 사이트 운영자에게 연락해 주세요.</p>
"""


# ---------------------------------------------------------------- 빌드
FAR = 3                      # 같은 모델 중간값의 이 배수를 넘으면 믿지 않는다
RISE = 1.8                   # 할인 표시 없이 최근 최저의 이 배수 이상이면 안내를 붙인다
SHIP_ASK = 170_000           # 수집기가 발송 정보를 묻는 가격 (collector/ali_collect.py의 SHIP_MIN_PRICE)


def unsure(c: dict, usual: float | None = None) -> str | None:
    """알리 공식 자료가 실제와 다른 값을 준 것으로 보이는 상품인가. 아니면 None. (2026-12-27 실제 화면 30개와 대조해 찾은 경우들: 27개 일치, 2개 틀림, 1개는 신규 회원가만 보여 알 수 없음)
    far  = 품절 옵션에 판매자가 걸어 둔 터무니없는 값 (8BitDo Ultimate 2: 실제 6만 원, 자료 68만 원)
    ship = 발송 정보를 물었는데 없다고 답한 비싼 상품. 확인한 4개 중 3개가 한국으로 보내지 않는 상품이었다"""
    price = ((c.get("offers") or [{}])[0]).get("base_price") or 0
    if usual and price > usual * FAR:
        return "far"
    if price >= SHIP_ASK and c.get("ship_asked") and not c.get("ship_from"):
        return "ship"
    return None


def drop_unsure(fresh: dict, archived: dict) -> dict[str, str]:
    """가격이나 한국 배송이 확실하지 않은 알리 상품을 뺀다. 지난 기록이 멀쩡하면 '마지막으로 확인한 가격' 페이지로 남고, 그것도 이상하면 페이지째 뺀다.
    한꺼번에 많이 걸리면 상품이 아니라 규칙이나 알리 자료 형식이 바뀐 것이므로 빼지 않고 알리기만 한다."""
    rows = [{"id": pid, "title": c["title"], "brand": c.get("brand"), "price": c["offers"][0]["base_price"]} for pid, c in fresh.items()]
    usual = {}
    for same in names.group(rows).values():
        if len(same) >= 3:
            mid = sorted(r["price"] for r, _ in same)[len(same) // 2]
            usual.update({r["id"]: mid for r, _ in same})
    why = {pid: w for pid, c in fresh.items() if (w := unsure(c, usual.get(pid)))}
    dear = sum(1 for c in fresh.values() if c["offers"][0]["base_price"] >= SHIP_ASK)
    for kind, limit in (("far", len(fresh) * .02), ("ship", dear * .2)):
        hit = [pid for pid, w in why.items() if w == kind]
        if len(hit) > max(5, limit):
            print(f"::warning::알리 상품 {len(hit)}개가 한꺼번에 '{kind}'에 걸려 빼지 않았습니다. 규칙을 확인해 주세요: {', '.join(hit[:3])}")
            why = {pid: w for pid, w in why.items() if w != kind}
    for pid, w in why.items():
        fresh.pop(pid)
        if pid in archived and (w == "ship" or unsure(archived[pid], usual.get(pid))):
            archived.pop(pid)
    return why


def rise_note(c: dict, o: dict) -> str:
    """할인 표시가 사라지면서 값이 확 오른 상품에 붙이는 안내. 정말 할인이 끝난 것도 있고(확인한 4개 중 2개), 알리 자료에서만 할인이 빠져
    실제보다 비싸게 온 것도 있어서(8BitDo SN30 Pro: 화면 5만 4천 원, 자료 15만 원) 빼지 않고 확인하라고 알린다."""
    cur, low = o.get("base_price") or 0, min((p["p"] for p in c.get("spark") or [] if p.get("p")), default=0)
    if CUR is not ALI or not low or (c.get("list_price") or 0) > cur or cur < low * RISE:
        return ""
    return "할인이 잠깐 빠진 값일 수 있습니다. 알리 화면에서 지금 가격을 확인해 주세요."


def name_products(entries: list, held: dict) -> None:
    """알리 상품의 이름을 정한다(names.py). 원래 제목은 raw_title에 남기고, 목록에 보이는 title은 상표를 한글로 바꾼 것을 쓴다.
    nm = 짧은 이름('에디파이어 M60'), head = 짧은 이름이 없는 상품의 페이지 제목용 이름. held = 지난번에 쓴 짧은 이름."""
    rows = [{"id": pid, "title": c["title"], "brand": c.get("brand"), "volume": c.get("volume"), "price": o.get("base_price"), "stale": stale}
            for pid, c, o, _d, stale in entries]
    short = names.assign(rows, held)
    head = names.heads({r["id"]: names.full_name(r["title"], r["brand"], short=True) for r in rows if r["id"] not in short}, short.values())
    for pid, c, _o, _d, _stale in entries:
        c["raw_title"] = c["title"]
        c["title"] = names.full_name(c["title"], c.get("brand")) or c["title"]
        if c.get("brand"):
            c["brand_name"] = names.label_of(c["brand"], c.get("brand_name"))
        c.pop("nm", None)
        c.update({"nm": short[pid]} if pid in short else {"head": head[pid] or c["title"]})


def sitemap_products(entries: list, site: str, today: str, n: int = SITEMAP_PRODUCTS) -> list[tuple]:
    """사이트맵에 넣을 상품 페이지: 지금 가격이 있는 것 중 (알리) 사람들이 많이 찾는 모델 먼저, '지금 내린 상품',
    (알리) 모델명이 뚜렷한 것, 기록이 긴 순, (알리) 많이 팔린 순."""
    live = [(pid, c, d) for pid, c, o, d, stale in entries if not stale]
    live.sort(key=lambda x: (-names.searches(x[1].get("nm")), x[2] is None, not x[1].get("nm"),
                             -(x[1].get("days_observed") or 0), -(x[1].get("volume") or 0), str(x[0])))
    return [(f"{site}/p/{page_id(pid)}.html", c.get("last_seen") or today) for pid, c, d in live[:n]]


def build(cards_raw: list[dict], archive: dict, site: str, out: Path, ali_archive: dict | None = None,
          rate: dict | None = None, book: dict | None = None) -> dict:
    """사이트 전체: 쿠팡 구역(뿌리)과 알리 구역(/ali/). book = codes.json 내용 그대로"""
    global CUR, NOINDEX, RATE, BOOK
    RATE = rate or dict(customs.DEFAULT)
    now = datetime.now(KST)
    BOOK = codes.read(book, now.strftime("%Y-%m-%d"))
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "assets").mkdir()
    for name in (".nojekyll", "README.md", "favicon.ico", "apple-touch-icon.png", "manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png", "icon-mask.png", OG_CARD, INDEXNOW_KEY + ".txt"):
        if (ROOT / name).exists():
            shutil.copy2(ROOT / name, out / name)
    for name in ("page.css", "share.js", "jjim.js", "pixel.js"):
        shutil.copy2(ROOT / "build" / name, out / "assets" / name)
    if (ROOT / "ali").exists():
        shutil.copytree(ROOT / "ali", out / "ali")     # 알리 앱 콜백 페이지 (검색 제외)

    # 알리는 기록이 충분히 쌓이기 전에는 검색에 내보내지 않고 첫 화면에도 연결하지 않는다
    ali_cards = [c for c in cards_raw if mall_offer(c, ALI.name)]
    ali_days = max((c.get("days_observed") or 0) for c in ali_cards) if ali_cards else 0
    ali_public = ali_days >= ALI_MIN_DAYS or os.environ.get("ALI_PUBLIC") == "1"

    urls: list[tuple] = []
    live: set[str] = set()       # 지금 가격이 있는 상품 페이지 (첫 화면에서 갈 수 있어야 한다)
    stats = {}
    for mall, arch in ((COUPANG, archive), (ALI, ali_archive or {})):
        CUR = mall
        NOINDEX = mall is ALI and not ali_public
        if mall is ALI and not ali_cards:
            stats["ali"] = {"fresh": 0}
            continue
        st, u, ids = build_section(cards_raw, arch, site, out, now, nav=ali_public)
        if mall is ALI and book:                       # 다음에 기록을 못 받으면 사이트에 있는 이 파일을 쓴다
            (out / "ali" / "data" / "codes.json").write_text(json.dumps(book, ensure_ascii=False), encoding="utf-8")
        stats[mall.key] = st
        if not NOINDEX:
            urls += u
            live |= ids
    CUR, NOINDEX = COUPANG, False

    today = now.strftime("%Y-%m-%d")
    updated = now.strftime("%Y-%m-%d %H:%M (한국 시간)")
    (out / "about.html").write_text(head("사이트 소개: 쿠팡 가격을 기록하는 방법 | PRICE DROP",
                                         "PRICE DROP이 쿠팡 가격을 기록하고 가격 하락을 판단하는 방법, 알아 두실 점과 운영 방식을 설명합니다.",
                                         f"{site}/about.html", "", og_card(site))
                                    + ABOUT.replace("<!--LIMIT_WON-->", customs.limit_won(RATE)).replace("<!--RATE_NOTE-->", customs.rate_note(RATE))
                                    + foot("", updated), encoding="utf-8")
    urls.append((f"{site}/about.html", today))
    (out / "privacy.html").write_text(head("개인정보 처리방침 | PRICE DROP", "PRICE DROP 개인정보 처리방침",
                                           f"{site}/privacy.html", "", og_card(site)) + PRIVACY + foot("", updated), encoding="utf-8")
    (out / "jjim").mkdir()
    (out / "jjim" / "index.html").write_text(jjim_page(site, updated), encoding="utf-8")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"<url><loc>{e(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in urls]
    sm.append("</urlset>")
    (out / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /ali/callback/\nSitemap: {site}/sitemap.xml\n", encoding="utf-8")
    flat = dict(stats.get("coupang") or {})
    flat.update(sitemap=len(urls), ali=stats.get("ali"), ali_public=ali_public, ali_days=ali_days, links=check_links(out, live),
                buy_links=check_buy_links(out))
    return flat


def jjim_page(site: str, updated: str) -> str:
    """찜한 상품 모아 보기 (쿠팡·알리 함께). 내용은 방문자 브라우저에만 있어 화면에서 jjim.js가 그린다. 검색에는 내보내지 않는다."""
    s = head("찜한 상품 | PRICE DROP", "찜한 상품이 담은 뒤 얼마 내렸는지 보여줍니다.", f"{site}/jjim/", "../",
             og_card(site) + '<script defer src="../assets/share.js"></script>\n<script defer src="../assets/jjim.js"></script>\n', noindex=True)
    nav = s[s.index('<nav class="homes">'):s.index("</nav>") + len("</nav>")]
    s = s.replace(nav, "").replace(e(COUPANG.disclose), f"{e(COUPANG.disclose)} {e(ALI.disclose)}").replace(
        "</div></header>", f"</div>{section_nav('jjim', '../')}</header>")
    return s + f"""<h1>찜한 상품</h1>
<p class="lead" id="jcap">찜한 상품의 지금 가격을 읽는 중입니다.</p>
<div class="jact" id="jact"></div>
<div class="jlist" id="jlist"></div>
<noscript><p>찜한 상품을 보려면 브라우저에서 자바스크립트를 켜 주세요.</p></noscript>
{push_box()}
<p class="small">찜은 지금 쓰는 휴대폰이나 컴퓨터의 이 브라우저에서만 보여요. 다른 곳에서 보려면 '찜 목록 보내기'로 링크를 보내세요.</p>
<template id="heart">{HEART}</template>
{install_box()}
{kakao_box('jjim')}
""" + foot("../", updated)


def section_nav(active: str, root: str) -> str:
    links = [("coupang", "쿠팡", root or "./"), ("ali", "알리익스프레스", root + "ali/")]
    links.append(("jjim", '찜<span class="cnt" data-jjim-count hidden></span>', root + "jjim/"))
    return ('<div class="wrap malls"><nav aria-label="쇼핑몰과 찜">' + "".join(
        f'<a href="{href}"{" aria-current=\"page\"" if key == active else ""}>{label}</a>' for key, label, href in links)
            + "</nav></div>")


def hub_summary(entries: list, by_cat: dict, state: dict | None = None) -> str:
    """첫 화면 한 줄 요약: 기록 중인 상품 수, 오늘 내린 상품 수, (알리) 표시 할인과 실제 기록의 차이."""
    live = [(c, o) for _pid, c, o, _d, stale in entries if not stale]
    drops = sum(len(v) for v in by_cat.values())
    if not live:
        return ""
    text = f"지금 {CUR.short} 상품 <b>{len(live):,}개</b>의 가격을 기록하고 있고, 기록보다 실제로 내린 상품은 오늘 <b>{drops:,}개</b>입니다."
    if CUR is ALI:
        shown = [round((c["list_price"] - o["base_price"]) * 100 / c["list_price"]) for c, o in live
                 if c.get("list_price") and o.get("base_price") and c["list_price"] > o["base_price"]]
        big = sum(1 for x in shown if x >= 30)
        if shown:
            text = (f"알리 상품 <b>{len(live):,}개</b>를 매일 기록 중입니다. 그중 <b>{round(big * 100 / len(live))}%</b>가 알리 화면에 30% 넘는 할인으로 "
                    f"표시되지만, 이 사이트 기록보다 실제로 내린 상품은 오늘 <b>{drops:,}개</b>입니다.")
    line = deals.hub_line(state, [c["sale"]["s"] for c, _o in live if c.get("sale")])
    if CUR is ALI and BOOK["site"]:
        line += f' 아무 상품에나 쓰는 <a href="c/{CODE_SLUG}.html">할인코드 {len(BOOK["site"])}개</a>가 지금 됩니다.'
    elif BOOK["site"]:                            # 쿠팡 첫 화면에서도 할인코드 페이지로 갈 수 있게
        line += f'알리에서 쓰는 <a href="{ALI.base}c/{CODE_SLUG}.html">할인코드 {len(BOOK["site"])}개</a>도 지금 됩니다.'
    return f'<p class="summary">{text}{f"<span>{line}</span>" if line else ""}</p>'


def sale_compare(entries: list, state: dict | None) -> str:
    """알리 첫 화면: 표시 할인이 큰 상품이 세일 전보다 진짜 내렸는지 비교한 박스. 접어 두고 누르면 펼친다. 세일 중에만 나온다."""
    if CUR is not ALI:
        return ""
    rows = [{"id": str(c["id"]), "nm": c.get("nm"), "brand": c.get("brand"), "lp": c.get("list_price"), "now": o.get("base_price"),
             "spark": c.get("spark"), "sure": bool(c.get("nm")) and not dubious(c), "vol": c.get("volume") or 0, "buy": o.get("aff_url")}
            for _pid, c, o, _d, stale in entries if not stale and not c.get("aged")]
    rows.sort(key=lambda r: (-names.searches(r["nm"]), -r["vol"], r["id"]))
    got = deals.compare(rows, state)
    if not got:
        return ""
    n, few = got["n"], got["few"]
    low, top = round(few * 100 / n), round(got["many"] * 100 / n)
    parts = [(f"{deals.MOVE:.0%}도 안 내림", low), (f"{deals.MOVE:.0%}~{deals.REAL}% 내림", 100 - low - top), (f"{deals.REAL}% 이상 내림", top)]
    told = [f"{name} {pct}%" for name, pct in parts]

    def li(r: dict, buy: bool) -> str:
        real = f'실제 <b class="pct">-{round(r["real"])}%</b>' if buy else "실제 <b>거의 그대로</b>"
        go = (f'<a class="go" href="{e(safe_url(r["buy"]))}" target="_blank" rel="sponsored nofollow noopener noreferrer" data-mall="{e(CUR.name)}" '
              f'data-pid="{e(r["id"])}" data-slot="compare" aria-label="{e(r["nm"])} 알리에서 보기">알리에서 보기</a>' if buy else "")
        return (f'<li><a class="n" href="p/{page_id(r["id"])}.html">{e(r["nm"])}</a><span class="v">알리 표시 -{r["shown"]}%, {real}</span>'
                f'<span class="w"><i>세일 전 {won(r["ref"])}</i> <i>→ 지금 {won(r["now"])}</i></span>{go}</li>')

    def part(title: str, items: list, buy: bool) -> str:
        return f'<h3>{title}</h3><ul>{"".join(li(r, buy) for r in items)}</ul>' if items else ""

    return (f'<details class="scmp" id="sale"><summary><b>알리 {deals.BIG}% 이상 할인, 세일 전보다 진짜 내렸을까?</b>'
            f'<span>{n:,}개 가운데 {few:,}개는 3%도 내리지 않았습니다</span></summary>'
            f'<div class="bar" role="img" aria-label="{', '.join(told)}">{"".join(f'<i style="width:{pct}%"></i>' for _name, pct in parts)}</div>'
            f'<p class="leg">{"".join(f"<span>{x}</span>" for x in told)}</p>'
            + part("진짜 내린 상품", got["cut"], True) + part("표시만 큰 상품", got["flat"], False)
            + f'<p class="src">알리 화면의 할인율은 판매자가 적은 정가가 기준입니다. 여기서는 {deals.ko(state["start"])} 세일이 시작하기 전에 이 사이트가 마지막으로 기록한 값과, '
              f'같은 옵션끼리 비교했습니다. 하루에도 값이 오르내려서 개수는 그날 가장 낮은 값으로 셌습니다. 쿠폰과 할인코드는 넣지 않았습니다.</p>'
              f'<button class="share" type="button" data-share="?s#sale" data-id="sale" data-slot="compare" data-label="이 비교 공유하기" '
              f'data-title="알리 세일 비교" data-text="알리 {deals.BIG}% 이상 할인 {n:,}개를 세일 전 값과 비교했더니 {few:,}개는 3%도 안 내렸어요"><span>이 비교 공유하기</span></button></details>')


def hub_tabs(cats: list) -> str:
    """첫 화면 카테고리 탭. 화면에서는 누르면 그 자리에서 목록이 바뀌고, 링크는 검색엔진과 새 탭 열기용으로 카테고리 페이지에 이어 둔다."""
    return '<a class="tab" role="tab" href="./" data-tab="" aria-selected="true">전체</a>' + "".join(
        f'<a class="tab" role="tab" href="c/{e(c["slug"])}.html" data-tab="{e(c["name"])}" aria-selected="false">{e(c["name"])}'
        f'{f"<span>{c["n"]}개</span>" if c.get("code") else ""}</a>' for c in cats)


def code_picks(coded: list) -> list:
    """첫 화면 오른쪽 할인코드 박스에 올릴 상품. 아는 브랜드에서 하나씩만 골라 한 브랜드로 차지 않게 하고, 관부가세가 붙거나
    첫 구매 계정에서 금액이 모자랄 수 있는 상품은 뺀다."""
    out, seen = [], set()
    for c, o, _d in [x for x in coded if x[0]["code"].get("ok")] or coded:       # 결제 화면에서 확인한 코드만 (확인 기록이 없으면 전부)
        t = tax_of(c, o)
        if c.get("brand") and c["brand"] not in seen and c.get("image_url") and not c["code"].get("tight") and not (t and t["s"] in ("tax", "edge")):
            seen.add(c["brand"])
            out.append((c, o))
    return out[:CODE_PICKS]


def code_box(picks: list, total: int) -> str:
    """넓은 화면에서 제목 오른쪽 빈자리에 두는 할인코드 박스. 누르면 상품 박스가 열리고, '모두 보기'는 할인코드 탭을 누른 것과 같다.
    휴대폰은 옆자리가 없어서 보이지 않고 '할인코드' 탭으로 들어간다."""
    if not picks:
        return ""
    li = "".join(
        f'<li><a href="p/{page_id(c["id"])}.html" data-detail="{e(c["id"])}"><img src="{e(safe_url(c["image_url"]))}" alt="" loading="lazy" referrerpolicy="no-referrer">'
        f'<span class="n">{e(c.get("nm") or c["title"])}</span><span class="w">{won(o["base_price"])} <i aria-hidden="true">→</i> '
        f'<span class="sr">코드 넣으면</span> <b>{won(c["code"]["p"])}</b></span></a></li>' for c, o in picks)
    return (f'<section class="codes" id="codes" aria-labelledby="codesH"><div class="ch"><h2 id="codesH">할인코드 넣으면 더 싼 상품</h2>'
            f'<a href="c/{CODE_SLUG}.html" data-tab="{CODE_TAB}">{total}개 모두 보기</a></div><ul>{li}</ul></section>')


def hub_data(cats: list, picks: list = ()) -> str:
    txt = json.dumps({"part": LIST_PART, "cats": cats, **({"picks": list(picks)} if picks else {})}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/json" id="catData">{txt}</script>'


def shown_name(c: dict, o: dict) -> dict:
    """cards.json에 화면용 이름을 넣는다. 옵션이 바뀐 상품은 화면이 title_seen을 쓰므로 그것도 같이 바꾼다."""
    if not c.get("raw_title"):
        return {}
    return {"title": c["title"], "offers": [dict(o, title_seen=c["title"]) if o.get("title_seen") else o]}


def list_card(c: dict, o: dict, tax: dict | None) -> dict:
    """첫 화면 카드와 박스에 필요한 칸만. c는 같은 옵션 기록만 남긴 comparable() 결과라 화면에서 다시 거를 것이 없다."""
    out = {k: c[k] for k in ("id", "title", "nm", "category", "image_url", "days_observed", "observed_since", "window_min", "window_avg",
                             "window_max", "list_price", "excluded") if c.get(k)}
    out["spark"] = [{"d": p["d"], "p": p["p"]} for p in c.get("spark") or []]
    out["offers"] = [{"mall": o.get("mall"), "base_price": o.get("base_price"), "aff_url": o.get("aff_url"), "is_affiliate": True,
                      "is_fresh": True, "checked_at": o.get("checked_at")}]
    if tax:
        out["tax"] = tax
    out.update(extras(c, o))
    return out


def extras(c: dict, o: dict) -> dict:
    """첫 화면 박스에 넣을 할인코드·세일 비교·가격을 한 번 더 확인하라는 안내."""
    out = {k: c[k] for k in ("code", "sale") if c.get(k)}
    if note := rise_note(c, o):
        out["warn"] = note
    return out


HUB_CATS, HUB_PER, HUB_FULL = 6, 3, 3        # index.html CONFIG의 CATS, PER_CAT, MIN_FULL과 같아야 한다 (test_first.py가 확인)
HUB_LIST = 100                               # 첫 화면 '모두 보기' 목록에 적는 상품 수 (세일 때는 수백 개라서)


def hub_top(by_cat: dict) -> tuple[list, int]:
    """'전체' 탭에 나오는 상품. index.html의 buildCategories·showTab('')과 같은 규칙이라 화면이 새로 그려져도 상품이 바뀌지 않는다."""
    cats = []
    for name, lst in by_cat.items():
        top = lst[:HUB_PER]
        cats.append((sum(x[2]["pct"] for x in top) / len(top) * min(1, len(top) / HUB_FULL), name, top))
    cats.sort(key=lambda x: -x[0])
    items = [(name, *x) for _score, name, top in cats[:HUB_CATS] for x in top]
    return sorted(items, key=lambda x: (-x[3]["pct"], -x[3]["amount"])), min(len(cats), HUB_CATS)


def hub_cards(items: list) -> str:
    """검색 로봇과 자바스크립트가 늦는 기기도 상품을 바로 읽도록 카드를 미리 적어 둔다. 데이터가 오면 화면이 같은 카드를 그래프까지 넣어 다시 그린다."""
    out = []
    for cat, c, o, d in items:
        page, t = f'p/{page_id(c["id"])}.html', tax_of(c, o)
        card_tax = customs.card_text(t) if t else ""
        lp, cur = c.get("list_price"), o["base_price"]
        off = math.floor((lp - cur) * 100 / lp + 0.5) if lp and lp > cur else 0
        img = f'<img src="{e(safe_url(c["image_url"]))}" alt="" loading="lazy" referrerpolicy="no-referrer">' if c.get("image_url") else ""
        out.append(
            f'<article class="card" data-detail="{e(c["id"])}"><a class="shot" href="{page}" data-detail="{e(c["id"])}" tabindex="-1" aria-hidden="true">{img}</a>'
            f'<div class="body"><p class="cat">{e(cat)}</p><h3 class="title"><a href="{page}">{e(c["title"])}</a></h3>'
            f'<div class="nums"><span class="pct">-{d["pct"]}%</span><span class="now">{won(cur)}</span></div>'
            f'<p class="was"><s>{won(d["ref"])}</s>{e(d["basis"])}</p>'
            + (f'<p class="claim cp">코드 넣으면 {won(c["code"]["p"])}</p>' if own_code(c) else "")
            + (f'<p class="claim tx">{e(card_tax)}</p>' if card_tax else "")
            + (f'<p class="claim">{CUR.short} 표시 할인 -{off}%<span class="lp"> (표시 정가 {won(lp)})</span></p>' if off >= 1 else "")
            + ('<div class="trend"><svg viewBox="0 0 120 26" aria-hidden="true"></svg></div>' if len(c.get("spark") or []) >= 2 else "")
            + f'<a class="btn" href="{e(safe_url(o["aff_url"]))}" target="_blank" rel="sponsored noopener noreferrer" '
              f'data-mall="{e(o["mall"])}" data-pid="{e(c["id"])}" data-slot="card">{CUR.short}에서 보기</a></div></article>')
    return "".join(out)


def hub_first(s: str, by_cat: dict, newest: datetime | None) -> str:
    """'불러오는 중' 자리에 오늘 내린 상품 카드와 안내 문구를 넣는다. 내린 상품이 없으면 그대로 둔다."""
    items, n = hub_top(by_cat)
    if not items:
        return s
    cap = f"할인이 센 카테고리 {n}곳에서 {HUB_PER}개씩, 많이 내린 순서입니다. 카테고리를 누르면 안 내린 상품까지 모두 나옵니다."
    reps = [('<p class="empty">가격 기록을 불러오는 중입니다.</p>', hub_cards(items)),
            ('<p class="caption" id="caption"></p>', f'<p class="caption" id="caption">{cap}</p>')]
    if newest:
        reps.append(('id="updated">불러오는 중<', f'id="updated">마지막 확인 {newest.astimezone(KST):%m/%d %H:%M}<'))
    for a, b in reps:
        assert a in s, a
        s = s.replace(a, b)
    return s


def hub_guide(entries: list, by_cat: dict) -> str:
    """목록 아래: 오늘 내린 상품 전체를 글로 적은 목록(접어 둠)과 가격 추적 설명."""
    drops = sorted((x for lst in by_cat.values() for x in lst), key=lambda x: (-x[2]["pct"], -x[2]["amount"]))
    li = "".join(f'<li><a href="p/{page_id(c["id"])}.html">{e(c["title"])}</a> <b>{won(o["base_price"])}</b> <span>-{d["pct"]}%</span></li>'
                 for c, o, d in drops[:HUB_LIST])
    head = f"오늘 내린 {CUR.short} 상품 {f'{HUB_LIST}개' if len(drops) > HUB_LIST else f'{len(drops)}개 모두'} 이름으로 보기"
    listed = f'<details class="names"><summary>{head}</summary><ul>{li}</ul></details>' if li else ""
    live = sum(1 for _pid, _c, _o, _d, stale in entries if not stale)
    about = "../about.html" if CUR.base else "about.html"
    if CUR is ALI:
        text = (f"<h2>알리 가격 추적, 이렇게 보면 됩니다</h2>"
                f"<h3>지금 가격이 싼 편인지 보려면</h3><p>상품을 누르면 날짜별 가격 그래프와 기록한 기간의 최저가, 최고가가 나옵니다. 지금 가격과 나란히 놓고 보면 됩니다.</p>"
                f"<h3>알리 할인율과 숫자가 다른 이유</h3><p>알리 화면의 할인율은 판매자가 적은 정가가 기준입니다. 여기서는 같은 옵션을 실제로 기록한 가격과만 비교합니다.</p>"
                f"<h3>무엇을 기록하나요</h3><p>한국으로 배송되는 상품 {live:,}개의 원화 가격을 {CUR.checks} 확인합니다. ")
    else:
        text = (f"<h2>쿠팡 가격 추적, 이렇게 보면 됩니다</h2>"
                f"<h3>지금 가격이 싼 편인지 보려면</h3><p>상품을 누르면 최근 30일 동안의 가격 변동 그래프와 최저가, 최고가, 평균가가 나옵니다. 지금 가격과 나란히 놓고 보면 됩니다.</p>"
                f"<h3>쿠팡 할인율과 숫자가 다른 이유</h3><p>쿠팡 화면의 할인율은 판매처가 적은 정가가 기준입니다. 여기서는 이 사이트가 실제로 기록한 가격과만 비교합니다.</p>"
                f"<h3>무엇을 기록하나요</h3><p>쿠팡 인기 상품 {live:,}개의 가격을 {CUR.checks} 확인합니다. ")
    return f'{listed}<section class="how">{text}<a href="{about}">기록하는 방법 자세히 보기</a></p></section>'


def hub_page(entries: list, by_cat: dict, nav: bool, root: str, url: str, site: str, cats: list = (), state: dict | None = None, coded: list = ()) -> str:
    """구역 첫 화면: index.html 틀에 구역 설정·요약·몰 이동·카테고리 탭·(알리) 할인코드 박스를 넣는다."""
    s = (ROOT / "index.html").read_text(encoding="utf-8")
    s = s.replace("<!--SECTION_NAV-->", section_nav(CUR.key, root) if nav else "").replace("<!--KAKAO_TOP-->", kakao_link("top") if nav else "")
    s = s.replace("<!--HUB_SUMMARY-->", hub_summary(entries, by_cat, state) + sale_compare(entries, state)).replace("<!--KAKAO_BOX-->", kakao_box("list") + install_box() + hub_guide(entries, by_cat))
    s = hub_first(s, by_cat, newest_check(o for _pid, _c, o, _d, stale in entries if not stale))
    picks = code_picks(coded)
    s = s.replace("<!--CODE_BOX-->", code_box(picks, len(coded))).replace('<div class="wrap intro">', f'<div class="wrap intro{" two" if picks else ""}">')
    s = s.replace("<!--CAT_TABS-->", hub_tabs(cats)).replace(
        "<!--CAT_DATA-->", hub_data(cats, [list_card(c, o, tax_info(tax_of(c, o))) for c, o in picks]))
    if CUR is ALI:
        reps = [
            ("<title>쿠팡 가격 변동 기록 · 오늘 내린 상품 | PRICE DROP</title>", "<title>오늘 진짜로 가격 내린 알리익스프레스 상품 | PRICE DROP</title>"),
            ('content="쿠팡 상품 가격을 매일 직접 기록해, 정가가 아닌 실제 기록 대비로 오늘 내린 상품을 카테고리별로 보여줍니다."',
             'content="알리익스프레스 상품의 한국 배송 원화 가격을 매일 직접 기록해, 판매자가 적은 정가가 아닌 실제 기록 대비로 오늘 내린 상품을 보여줍니다."'),
            ('<span>이 사이트는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.</span>',
             f'<span>{e(ALI.disclose)}</span>'),
            ("<h1>오늘 주목해볼 가격인하 쿠팡상품</h1>", "<h1>오늘 진짜로 가격 내린 알리익스프레스 상품</h1>"),
            ("쿠팡은 같은 상품도 가격이 수시로 오르내립니다. 매일 가격을 기록해서 지금이 쌀 때인지 비쌀 때인지 한눈에 보이게 정리했어요.",
             "알리 할인율은 판매자가 적은 정가 기준이라 늘 50% 할인처럼 보입니다. 한국 배송 원화 가격을 매일 기록해서, "
             "같은 옵션끼리 비교했을 때 정말 싸진 상품만 골랐어요. "
             f"150달러({customs.limit_won(RATE)})를 넘는 상품은 누르면 관부가세까지 더한 예상 금액이 나와요."),
            ("  MALL: '쿠팡',\n  MALL_SHORT: '쿠팡',\n  CHECKS: '하루 4번',", "  MALL: '알리익스프레스',\n  MALL_SHORT: '알리',\n  CHECKS: '하루 2번',"),
            ("  MIN_STATIC: 100,", "  MIN_STATIC: 30,"),
            ('href="about.html"', 'href="../about.html"'),
            ('src="assets/share.js"', 'src="../assets/share.js"'),
            ('src="assets/pixel.js"', 'src="../assets/pixel.js"'),
            ('<meta name="naver-site-verification" content="d7f2901a5c4bb04bae4f4a9cfb07b045b218264e" />\n'
             '<meta name="msvalidate.01" content="D847F692F4AEED299C2337DF49A95F94" />\n', ""),
        ]
        for a, b in reps:
            assert a in s, a[:60]
            s = s.replace(a, b)
        if NOINDEX:
            s = s.replace('<meta name="viewport"', '<meta name="robots" content="noindex,follow" />\n<meta name="viewport"', 1)
    # 대표 주소: 쓰레드·텔레그램·카톡 표시가 붙은 주소(?utm_…, ?t, ?k)로 들어와도 검색엔진이 첫 화면 하나로 보게 한다
    # 링크 카드: og:url은 일부러 뺀다. 카톡은 og:url이 붙인 주소(?k)와 다르면 그 주소를 따로 읽어 카드가 안 뜰 수 있다
    title, desc = re.search(r"<title>(.*?)</title>", s)[1], re.search(r'<meta name="description" content="(.*?)"', s)[1]
    tags = (f'<link rel="canonical" href="{e(url)}" />\n<meta property="og:type" content="website" />\n'
            f'<meta property="og:title" content="{title}" />\n<meta property="og:description" content="{desc}" />\n{og_card(site)}')
    assert "</title>\n" in s
    return s.replace("</title>\n", "</title>\n" + tags, 1)


def build_section(cards_raw: list[dict], archive: dict, site: str, out: Path, now: datetime, nav: bool) -> tuple[dict, list, set]:
    today = now.strftime("%Y-%m-%d")
    updated = now.strftime("%Y-%m-%d %H:%M (한국 시간)")
    cutoff = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    base = out / CUR.base if CUR.base else out
    root = "../" if CUR.base else ""          # 구역 첫 화면에서 사이트 뿌리까지
    surl = f"{site}/{CUR.base}"

    fresh = {}
    for c in cards_raw:
        if mall_offer(c):
            sl = slim(c)
            sl["last_seen"] = today
            fresh[str(c["id"])] = sl
    # 이전 기록과 합치기: 오늘 안 보인 상품도 60일 동안은 페이지 유지
    held = {k: v["nm"] for k, v in (archive.get("items") or {}).items() if v.get("nm")}
    merged = {k: v for k, v in (archive.get("items") or {}).items() if (v.get("last_seen") or "") >= cutoff and mall_offer(v)}
    dropped = drop_unsure(fresh, merged) if CUR is ALI else {}
    merged.update(fresh)
    state = deals.sale_state(deals.crowd_days([c["spark"] for c in fresh.values()]), today) if CUR is ALI else None

    for d in ("p", "c", "data") + (("b",) if CUR is ALI else ()):
        (base / d).mkdir(parents=True, exist_ok=True)

    newest = newest_check((c.get("offers") or [None])[0] for c in fresh.values())
    entries, aged_drops = [], 0
    taxes: dict[str, dict] = {}      # 알리 관부가세 문구. 첫 화면(index.html)은 cards.json에 든 이 문구를 그대로 보여 준다
    for pid, c in merged.items():
        o = (c.get("offers") or [None])[0]
        if not o:
            continue
        cv = comparable(c, o)
        stale = pid not in fresh
        t = None if stale else tax_of(cv, o)
        if t:
            taxes[pid] = tax_info(t)
        d = None if stale else judge(cv, o.get("base_price"))
        if not stale and not checked_recently(o, newest):   # 하루 넘게 다시 못 본 가격은 '오늘 내린 상품'이 아님
            aged_drops += d is not None
            d, cv = None, dict(cv, aged=True)
        if CUR is ALI and not stale and not cv.get("aged"):
            for key, val in (("code", deals.code_of(cv.get("promo"), o.get("base_price"), today, BOOK) or deals.site_code_of(BOOK, o.get("base_price"))),
                             ("sale", deals.sale_of(cv.get("spark"), o.get("base_price"), state))):
                if val:
                    cv[key] = val
        entries.append((pid, cv, o, d, stale))
    if CUR is ALI:
        name_products(entries, held)
        for pid, c, _o, _d, _stale in entries:       # 짧은 이름은 다음 빌드에도 같은 상품이 갖도록 기록에 남긴다
            merged[pid].pop("nm", None)
            merged[pid].update({"nm": c["nm"]} if c.get("nm") else {})

    by_cat: dict[str, list] = {}
    for pid, c, o, d, stale in entries:
        if d and not stale:
            by_cat.setdefault(cat_name(c), []).append((c, o, d))
    for lst in by_cat.values():
        lst.sort(key=lambda x: (-x[2]["pct"], -x[2]["amount"]))

    # 기록 중인 상품 전부를 카테고리·브랜드로 나눈다: 오늘 내린 상품(많이 내린 순) 먼저, 나머지는 알리는 많이 팔린 순·쿠팡은 기록 긴 순
    # (하루 넘게 다시 못 본 가격은 맨 뒤)
    def split(lst: list) -> tuple[list, list]:
        down = sorted((x for x in lst if x[2]), key=lambda x: (-x[2]["pct"], -x[2]["amount"]))
        rest = sorted((x for x in lst if not x[2]), key=lambda x: (
            bool(x[0].get("aged")), -(x[0].get("volume") or 0), -(x[0].get("days_observed") or 0), str(x[0]["id"])))
        return down, rest

    all_cats: dict[str, list] = {}
    by_brand: dict[str, list] = {}
    for pid, c, o, d, stale in entries:
        if not stale:
            all_cats.setdefault(cat_name(c), []).append((c, o, d))
            if CUR is ALI and c.get("brand"):
                by_brand.setdefault(c["brand"], []).append((c, o, d))
    by_brand = {k: v for k, v in by_brand.items() if len(v) >= 3}
    cat_list = sorted(((k, len(v)) for k, v in all_cats.items()), key=lambda x: (-x[1], x[0]))
    brand_list = sorted(((k, v[0][0].get("brand_name") or k, len(v)) for k, v in by_brand.items()), key=lambda x: (-x[2], x[1]))
    pages = {"c/" + cat_slug(k) for k in all_cats} | {"b/" + page_id(k) for k in by_brand}

    urls = [(surl, today)]
    for pid, c, o, d, stale in entries:
        related = [x for x in by_cat.get(cat_name(c), []) if str(x[0]["id"]) != pid][:6]
        (base / "p" / f"{page_id(pid)}.html").write_text(product_page(c, o, d, related, site, updated, stale, pages, state), encoding="utf-8")
    urls += [(f"{site}/{CUR.base}p/{u.rsplit('/p/', 1)[1]}", d) for u, d in
             sitemap_products(entries, site, today, CUR.sitemap_products)]
    for cat, _n in cat_list:
        (base / "c" / f"{cat_slug(cat)}.html").write_text(category_page(cat, *split(all_cats[cat]), site, updated), encoding="utf-8")
        urls.append((f"{surl}c/{cat_slug(cat)}.html", today))
    for key, name, _n in brand_list:
        (base / "b" / f"{page_id(key)}.html").write_text(
            category_page(name, *split(by_brand[key]), site, updated, slug=page_id(key), kind="b"), encoding="utf-8")
        urls.append((f"{surl}b/{page_id(key)}.html", today))

    # 첫 화면에서 카테고리(와 그 안의 종류)를 눌렀을 때 이어서 보여 줄 '오늘 안 내린 상품' 목록
    (base / "data" / "c").mkdir(parents=True, exist_ok=True)

    # 찜 페이지가 상품 하나씩 지금 가격을 읽는 파일
    (base / "data" / "p").mkdir(parents=True, exist_ok=True)
    for pid, c, o, _d, stale in entries:
        if not stale:
            (base / "data" / "p" / f"{page_id(pid)}.json").write_text(json.dumps(
                list_card(c, o, taxes.get(str(c["id"]))), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    def write_list(name: str, items: list) -> None:
        for n in range(0, len(items), LIST_PART):
            (base / "data" / "c" / f"{name}-{n // LIST_PART + 1}.json").write_text(json.dumps(
                [list_card(c, o, taxes.get(str(c["id"]))) for c, o, _d in items[n:n + LIST_PART]],
                ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    cats, kind_of = [], {}
    coded = sorted(((c, o, d) for _pid, c, o, d, _stale in entries if own_code(c) and not dubious(c)),
                   key=lambda x: (-names.searches(x[0].get("nm")), -x[0]["code"]["off"] / x[1]["base_price"], str(x[0]["id"])))
    if CUR is ALI:       # 많이 찾는 모델 먼저, 그다음 많이 깎이는 순
        (base / "c" / f"{CODE_SLUG}.html").write_text(code_page(coded, site, updated, today, state), encoding="utf-8")
        urls.append((f"{surl}c/{CODE_SLUG}.html", today))
        if coded:
            write_list(CODE_SLUG, coded)
            cats.append({"name": CODE_TAB, "slug": CODE_SLUG, "n": len(coded), "rest": len(coded), "code": 1})
    for cat, n in cat_list:
        down, rest = split(all_cats[cat])
        row = {"name": cat, "slug": cat_slug(cat), "n": n, "rest": len(rest)}
        write_list(row["slug"], rest)
        kinds = group_items(down + rest, lambda x: sub_label(x[0].get("sub")), SUB_MIN)
        if len(kinds) > 1:
            row["kinds"] = []        # [이름, 전체 수, 안 내린 수] — 목록 파일은 data/c/<slug>.<순번>-<n>.json
            for j, (label, items) in enumerate(kinds, 1):
                left = [x for x in items if not x[2]]
                write_list(f"{row['slug']}.{j}", left)
                row["kinds"].append([label, len(items), len(left)])
                kind_of.update({str(x[0]["id"]): label for x in items})
        cats.append(row)

    (base / "index.html").write_text(hub_page(entries, by_cat, nav, root, surl, site, cats, state, coded), encoding="utf-8")
    (base / "data" / "cards.json").write_text(json.dumps(
        # 처음에는 '오늘 내린 상품'만 그리므로 그 상품만 담는다 (전부 담으면 알리 3.7MB·쿠팡 2.2MB로 휴대폰에서 느림)
        {"generated_at": now.isoformat(), "tracked": len(fresh),
         "cards": [dict(fresh[str(c["id"])], **({"tax": taxes[str(c["id"])]} if str(c["id"]) in taxes else {}),
                        **({"kind": kind_of[str(c["id"])]} if str(c["id"]) in kind_of else {}), **shown_name(c, o), **extras(c, o))
                   for lst in by_cat.values() for c, o, _d in lst if str(c["id"]) in fresh]},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (base / "data" / "archive.json").write_text(json.dumps(
        {"generated_at": now.isoformat(), "items": merged}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if CUR is ALI:
        (base / "data" / "customs.json").write_text(json.dumps(RATE), encoding="utf-8")
    st = {"named": sum(1 for x in entries if x[1].get("nm") and not x[4]), "fresh": len(fresh), "pages": len(entries), "stale": sum(1 for x in entries if x[4]),
          "categories": len(by_cat), "drops": sum(len(v) for v in by_cat.values()), "brands": len(brand_list), "aged_drops": aged_drops}
    if CUR is ALI:
        kinds = [t["s"] for t in taxes.values()]
        st["tax"] = {k: kinds.count(k) for k in ("tax", "edge", "free", "kr")}
        st["usd"] = RATE["usd"]
        st["unsure"] = {k: sorted(p for p, w in dropped.items() if w == k) for k in ("far", "ship")}
        st["codes"] = len(coded)
        st["code_book"] = {"at": BOOK["at"], "site": len(BOOK["site"]), "checked": len({c["code"]["c"] for c, _o, _d in coded if c["code"].get("ok")}),
                           "unchecked": sorted({c["code"]["c"] for c, _o, _d in coded if not c["code"].get("ok")}), "tried": len(BOOK["tried"]), "dead": len(BOOK["dead"])}
        sales = [c["sale"]["s"] for _pid, c, _o, _d, _stale in entries if c.get("sale")]
        st["sale"] = {**(state or {}), "n": {k: sales.count(k) for k in dict.fromkeys(sales)}}
    return st, urls, {f"{CUR.base}p/{page_id(pid)}.html" for pid, _c, _o, _d, stale in entries if not stale}


def check_links(out: Path, must: set[str]) -> dict:
    """첫 화면에서 링크만 눌러 다녀 본다: 끊긴 링크, 첫 화면에서 갈 길이 없는 상품(지금 가격이 있는 것)을 센다."""
    seen: set[str] = set()
    broken: dict[str, str] = {}
    queue = ["index.html"]
    while queue:
        rel = queue.pop()
        if rel in seen:
            continue
        seen.add(rel)
        page = re.sub(r"<script\b.*?</script>", "", (out / rel).read_text(encoding="utf-8"), flags=re.S)
        ids = set(re.findall(r'\sid="([^"]+)"', page))
        for href in set(re.findall(r'<a\b[^>]*?\shref="([^"]*)"', page)):
            href = html.unescape(href)
            if re.match(r"[a-z][a-z0-9+.-]*:|//", href):
                continue
            path = href.split("#")[0].split("?")[0]
            if not path:                      # 같은 페이지 안 이동(#…)은 그 자리가 있어야 하고, 빈 주소는 잘못된 링크
                if href[1:] not in ids:
                    broken.setdefault(href, rel)
                continue
            to = posixpath.normpath(posixpath.join(posixpath.dirname(rel), urllib.parse.unquote(path)))
            if (out / to).is_dir():
                to = posixpath.normpath(posixpath.join(to, "index.html"))
            if (out / to).is_file():
                queue.append(to)
            else:
                broken.setdefault(href, rel)
    lost = sorted(must - seen)
    return {"broken": len(broken), "unreached": len(lost), "sample": [f"{k} (← {v})" for k, v in list(broken.items())[:3]] + lost[:3]}


SHOP_LINK = re.compile(r'''(?:href="|"(?:aff_url|url)":\s*")(https?://(?:[\w-]+\.)*(?:coupang\.com|coupa\.ng|aliexpress\.[a-z]+)(?![\w.-])[^"]*)"''')


def check_buy_links(out: Path) -> dict:
    """만든 파일 전체에서 쿠팡·알리로 나가는 링크를 찾아 본인 제휴링크인지 본다. 하나라도 아니면 main()이 배포를 멈춘다."""
    n, bad = {MALL: 0, ALI.name: 0}, []
    for f in sorted(out.rglob("*")):
        if f.suffix not in (".html", ".json"):
            continue
        for url in SHOP_LINK.findall(f.read_text(encoding="utf-8")):
            url = html.unescape(url)
            mall = ALI.name if "aliexpress" in urllib.parse.urlsplit(url).netloc else MALL
            if own_link(mall, url):
                n[mall] += 1
            else:
                bad.append(f"{f.relative_to(out).as_posix()} → {url[:70]}")
    return {"coupang": n[MALL], "ali": n[ALI.name], "bad": len(bad), "sample": bad[:3]}


def main() -> int:
    site = (os.environ.get("SITE_URL") or "https://jslee1986.github.io/price-verify-site").rstrip("/")
    out = Path(os.environ.get("OUT_DIR") or ROOT / "_site")
    if os.environ.get("INPUT_JSON"):
        cards = json.loads(Path(os.environ["INPUT_JSON"]).read_text(encoding="utf-8"))
        archive, ali_archive, rate = {}, {}, dict(customs.DEFAULT)
        book = codes.load(os.environ.get("CODES_JSON"))
    else:
        cards = fetch_cards(os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_KEY"])
        archive = fetch_archive(os.environ.get("ARCHIVE_URL") or f"{site}/data/archive.json")
        ali_archive = fetch_archive(f"{site}/ali/data/archive.json")
        rate = customs.load_rate(fetch_archive(f"{site}/ali/data/customs.json"))
        book = codes.load(os.environ.get("CODES_JSON"))
        if book is None:
            print("::warning::할인코드 확인 기록(codes 브랜치)을 받지 못해 지금 사이트에 있는 기록을 씁니다.")
            book = fetch_archive(f"{site}/ali/data/codes.json")
    if sum(1 for c in cards if coupang_offer(c)) < 100 and not os.environ.get("INPUT_JSON"):
        # 데이터가 비정상적으로 적으면 배포하지 않음 (빈 사이트가 올라가는 것 방지)
        print(f"상품이 {len(cards)}개뿐이라 빌드를 멈춥니다.")
        return 1
    # 본인 제휴링크가 아닌 상품은 한두 개면 그 상품만 빼고, 많으면(API 키·링크 형식이 바뀐 경우) 멈춰서 지금 사이트를 그대로 둔다
    off = foreign_links(cards)
    for name, (ids, total) in off.items():
        if len(ids) > max(FOREIGN_MAX, total * FOREIGN_RATE):
            print(f"::error::{name} 상품 {total}개 중 {len(ids)}개가 본인 제휴링크가 아니라 배포를 멈춥니다(지금 사이트 유지). 예: {', '.join(ids[:3])}")
            return 1
        if ids:
            print(f"::warning::{name} 상품 {len(ids)}개는 본인 제휴링크가 아니라 뺐습니다: {', '.join(ids[:5])}")
    stats = build(cards, archive, site, out, ali_archive, rate, book)
    bl = stats["buy_links"]
    if bl["bad"]:
        print(f"::error::본인 제휴링크가 아닌 링크가 {bl['bad']}개 있어 배포를 멈춥니다(지금 사이트 유지): {' / '.join(bl['sample'])}")
        return 1
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(json.dumps(dict(stats, site_mb=round(size / 1e6, 1)), ensure_ascii=False))
    lk = stats["links"]
    if lk["broken"] or lk["unreached"]:
        print(f"::warning::끊긴 링크 {lk['broken']}개, 첫 화면에서 갈 수 없는 상품 {lk['unreached']}개: {' / '.join(lk['sample'])}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            a = stats.get("ali") or {}
            f.write(f"### 사이트 빌드\n- 상품 페이지 {stats['pages']}개 (지금 가격 있는 것 {stats['fresh']}, 최근 60일 기록만 {stats['stale']})\n"
                    f"- 카테고리 페이지 {stats['categories']}개, 가격 내린 상품 {stats['drops']}개 (확인한 지 {MAX_AGE_H}시간 넘어 뺀 것 {stats['aged_drops']}개)\n- 사이트맵 주소 {stats['sitemap']}개\n- 전체 용량 {size / 1e6:.1f}MB\n"
                    f"- 알리: 상품 {a.get('fresh', 0)}개(모델명 제목 {a.get('named', 0)}개), 내린 상품 {a.get('drops', 0)}개, 브랜드 페이지 {a.get('brands', 0)}개, "
                    f"기록 최장 {stats['ali_days']}일 → {'공개' if stats['ali_public'] else '비공개(검색 제외·첫 화면 연결 안 함)'}\n"
                    f"- 관부가세: {customs.rate_note(RATE)}, 과세 {(a.get('tax') or {}).get('tax', 0)}개 · 경계 {(a.get('tax') or {}).get('edge', 0)}개 · "
                    f"국내 발송 {(a.get('tax') or {}).get('kr', 0)}개\n"
                    f"- 할인코드 쓸 수 있는 상품 {a.get('codes', 0)}개, 넣어 본 기록: {json.dumps(a.get('code_book') or {}, ensure_ascii=False)}\n"
                    f"- 세일 비교: {json.dumps(a.get('sale') or {}, ensure_ascii=False)}\n"
                    f"- 가격·한국 배송이 확실하지 않아 뺀 알리 상품 {sum(len(v) for v in (a.get('unsure') or {}).values())}개: "
                    f"{', '.join(f'{k} {len(v)}' for k, v in (a.get('unsure') or {}).items())}\n"
                    f"- 링크 점검: 끊긴 링크 {lk['broken']}개, 첫 화면에서 갈 수 없는 상품 {lk['unreached']}개\n"
                    f"- 제휴링크 점검: 쿠팡 {bl['coupang']}개·알리 {bl['ali']}개 모두 본인 링크, 본인 링크가 아니라서 뺀 상품 {sum(len(i) for i, _ in off.values())}개\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
