"""알리 해외직구 상품의 관부가세 예상액.

기준 (2026-12-26 공식 화면·법령 원문에서 확인)
- 면세: 내가 쓸 물건이고 값이 미화 150달러 이하(국제 배송비는 빼고 봄). 넘으면 '넘은 만큼'이 아니라 전체 금액에 세금이 붙는다.
  — 관세법 시행규칙 제45조제2항제1호, 관세청 해외직구물품 예상세액 조회 (RATE_URL)
  미국에서 특송으로 보내는 것은 품목에 따라 200달러까지(특송물품 수입통관 고시 제9조). 식품·의약품 등은 미국발도 150달러.
- 합쳐서 보는 경우: 한 운송장으로 같이 온 것, 같은 해외 판매자에게 같은 날 산 것 — 수입통관 고시 제68조
- 환율: 관세청 과세환율. 지난주 환율의 평균이라 일요일마다 바뀐다(관세법 제18조). 위 화면에 그날 값이 들어 있어 사이트를
  만들 때마다 읽고, 관세청 화면이 안 열리면(가끔 그렇다) 같은 주에 읽어 둔 값 → 지난주 평균 환율(유럽중앙은행) 순으로 쓴다.
- 계산: 관세 = 과세가격 × 관세율, 부가세 = (과세가격 + 관세) × 10%. 과세가격 = 물건값 + 한국까지 오는 배송비.
- 간이세율(관세·부가세를 합쳐 대부분 15%)은 국제우편으로 올 때 쓴다(국제우편물 고시 제25조). 개인이 특송으로 받는
  150~2,000달러 물건은 세관이 매겨 고지하는 대상에서 빠져 있어(납세업무 고시 제16조제3항제1호) 관세율대로 신고한다.
- 관세율: 관세법령정보포털(CLIP) 2026년 관세율표에서 품목 번호마다 확인. 기본세율과 WTO 협정세율 중 낮은 쪽이
  붙는다(관세법 제50조제3항).
  0%  컴퓨터·태블릿·키보드·마우스(8471) 램·PC 케이스(8473.30) 저장장치(8471.70·8523) 휴대폰·공유기(8517)
      이어폰·스피커·앰프(8518) 음악 재생기(8519·8521) 카메라·블랙박스(8525.8) 컴퓨터 모니터(8528.52) 게임기·조이스틱(9504.50)
      드론(8806) 마사지기(9019) 거리측정기(9015.10) 멀티미터(9030.3)
  8%  카메라 렌즈(9002.11) 조명(9405) 손전등(8513) 오디오 인터페이스(8543.70) 자전거·부품(8712·8714) 전동킥보드(8711) 시계(9102)
      배터리(8507) 청소기(8508) 주방가전(8509·8516) 공구(8467) 3D 프린터(8485) 악기(92류) 운동용품(9506) 그 밖 대부분
  13% 옷·신발·텐트(6306) / 5% 유모차
- 관세청 조회 화면은 기본세율(8%)만 보여 줘서, 0% 품목은 거기서 계산한 값이 더 크게 나온다.
- 알리 결제 금액에는 이 세금이 없다(알리 API가 주는 한국 세율 값이 0). 통관할 때 따로 낸다.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone

RATE_URL = "https://www.customs.go.kr/kcs/ad/tax/BuyTaxCalculation.do"
AVG_URL = "https://api.frankfurter.dev/v1/{0}..{1}?base=USD&symbols=KRW"
UA = {"User-Agent": "Mozilla/5.0 (compatible; pricedrop.kr; +https://pricedrop.kr/about.html)", "Accept-Language": "ko"}
KST = timezone(timedelta(hours=9))
DEFAULT = {"usd": 1337.88, "date": "2026-12-26", "src": "customs"}   # 아무 데서도 못 읽었을 때만 쓴다
LIMIT_USD, LIMIT_USD_US = 150, 200
EDGE = 0.03          # 기준 금액 위아래 3%는 통관하는 주의 환율에 따라 갈릴 수 있어 '경계'로 본다


# ---------------------------------------------------------------- 환율
def parse_rate(page: str) -> float | None:
    m = re.search(r'xList\["USD"\]\s*=\s*"([\d.,]+)"', page or "")
    try:
        v = float(m[1].replace(",", "")) if m else 0
    except ValueError:
        return None
    return v if 800 <= v <= 2500 else None


def _get(url: str, wait: int) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=wait) as r:
        return r.read().decode("utf-8", "replace")


def week_start(d: date) -> date:
    """과세환율이 바뀌는 일요일."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


def valid(r) -> dict | None:
    try:
        date.fromisoformat(r["date"])
        return {"usd": float(r["usd"]), "date": r["date"], "src": r.get("src") or "customs"} if 800 <= float(r["usd"]) <= 2500 else None
    except (KeyError, TypeError, ValueError):
        return None


def load_rate(prev: dict | None = None, today: date | None = None, get=_get) -> dict:
    """{"usd": 1달러가 몇 원, "date": 읽은 날, "src": customs(관세청) / avg(지난주 평균)}"""
    today = today or datetime.now(KST).date()
    prev = valid(prev)
    for wait in (12, 20):
        try:
            v = parse_rate(get(RATE_URL, wait))
            if v:
                return {"usd": v, "date": today.isoformat(), "src": "customs"}
            print("관세청 환율: 화면은 열렸지만 값을 못 찾음")
            break
        except Exception as ex:  # noqa: BLE001  환율을 못 읽었다고 사이트를 안 만들 수는 없다
            print("관세청 환율 읽기 실패:", type(ex).__name__, str(ex)[:100])
    week = week_start(today)
    if prev and prev["src"] == "customs" and week_start(date.fromisoformat(prev["date"])) == week:
        return prev                                    # 같은 주에는 값이 바뀌지 않는다
    try:
        days = json.loads(get(AVG_URL.format(week - timedelta(days=6), week - timedelta(days=2)), 15))["rates"].values()
        v = round(sum(d["KRW"] for d in days) / len(days), 2)
        if 800 <= v <= 2500:
            return {"usd": v, "date": today.isoformat(), "src": "avg"}
    except Exception as ex:  # noqa: BLE001
        print("지난주 평균 환율 읽기 실패:", type(ex).__name__, str(ex)[:100])
    return prev or dict(DEFAULT)


# ---------------------------------------------------------------- 관세율
Z, E, MIX = (0, 0), (8, 8), (0, 8)        # MIX: 품목 분류가 갈릴 수 있어 0~8%로 폭을 보여 준다
CLOTHES_SUB = re.compile(r"의류|신발|Clothings|속옷")
CLOTHES_CAT = {"여성 의류", "남성 의류", "신발", "속옷", "의류·액세서리"}
BY_SUB = {**dict.fromkeys(("미니 PC", "노트북", "태블릿", "이동 전화", "중고 및 리퍼브 휴대폰", "저장 장치", "네트워킹", "마사지 & 휴식"), Z),
          "3D 프린트": E}
MIX_CATS = {"가전·전자기기", "컴퓨터·사무", "휴대폰", "휴대폰 액세서리", "전자부품", "보안·안전", "완구·취미", "가구"}
# 이름을 봐야 갈리는 하위 분류: 위에서부터 먼저 맞는 것. 아무것도 안 맞으면 맨 끝 값
BY_TITLE = {
    "컴퓨터 부품": ((r"쿨러", MIX), (r"램\b|\bRAM\b|메모리|DDR\d|SSD|CPU|프로세서|그래픽|메인보드|마더보드|케이스", Z), ("", MIX)),
    "컴퓨터 주변 장치": ((r"모니터\s?암|거치대|스탠드|라이트\s?바|스크린\s?바", E),
                  (r"키보드|keychron|키크론|마우스|모니터|웹캠|도킹|타블렛|프린터|스캐너", Z), ("", MIX)),
    "게임 및 액세서리": ((r"케이스|거치대|충전기", MIX), (r"게임|콘솔|컨트롤러|조이스틱|패드", Z), ("", MIX)),
    "자동차 전자 제품": ((r"블랙박스|대시\s?캠|대쉬\s?캠|dash\s?cam", Z), ("", MIX)),
    "영상 감시": ((r"거치대|브래킷", E), (r"카메라|CCTV|NVR|DVR", Z), ("", MIX)),
    "사진기 & 사진": ((r"^.{0,40}(?:액션\s?캠|액션\s?카메라|웹캠|디지털\s?카메라)", Z), (r"렌즈|\d+mm\s?[FT]\d", E), (r"짐벌|스태빌라이저", MIX),
                (r"조명|라이트|\bLED\b|삼각대|배터리", E), ("", MIX)),
    "캠핑 & 하이킹": ((r"텐트|타프|쉘터", (13, 13)), (r"의자|체어|테이블", MIX), ("", E)),
    "측정 및 분석 장비": ((r"거리\s?측정|멀티미터|테스터|오실로스코프|열화상", Z), ("", MIX)),
    "유모차 및 액세서리": ((r"유모차", (5, 5)), ("", E)),
}
AUDIO_SUBS = {"휴대용 오디오 & 영상", "홈 오디오 & 비디오 장비"}
AUDIO_RULES = ((r"^.{0,45}(?:플레이어|파워\s?앰프|스피커)", Z),        # 이름 앞부분에 있으면 DAC가 들어 있어도 재생기·앰프·스피커
               (r"DAC|디코더|인터페이스|사운드\s?카드|스트리머|프로젝터", MIX),
               (r"이어폰|헤드폰|헤드셋|IEM|인이어|스피커|사운드바|앰프|\bAMP\b|증폭기|플레이어|마이크", Z), ("", MIX))


def duty(category: str, sub: str, title: str) -> tuple[int, int]:
    """(낮은 관세율, 높은 관세율) %. 품목 분류가 분명하면 둘이 같다."""
    category, sub, title = category or "", sub or "", title or ""
    if CLOTHES_SUB.search(sub) or category in CLOTHES_CAT:
        return 13, 13
    if sub in BY_SUB:
        return BY_SUB[sub]
    rules = AUDIO_RULES if sub in AUDIO_SUBS else BY_TITLE.get(sub)
    if rules:
        return next(rate for pat, rate in rules if re.search(pat, title, re.I))
    if "드론" in title and not re.search(r"배터리|프로펠러|가방|케이스", title):
        return Z
    return MIX if category in MIX_CATS else E


# ---------------------------------------------------------------- 계산
KR_TITLE = re.compile(r"한국\s?본사|(?:국내|한국)\s?(?:발송|창고|재고|출고)")   # 발송 나라를 아직 모를 때만 이름으로 짐작


def _parts(base: int, rate: int) -> tuple[int, int]:
    """(관세, 부가세). 관세청 화면 확인값: 300,000원·8% → 24,000 + 32,400"""
    d = base * rate // 100
    return d, (base + d) // 10


def estimate(price, rate: dict, *, category: str = "", sub: str = "", title: str = "", ship_from: str | None = None,
             fee: int | None = None, past_max: int | None = None) -> dict | None:
    """상품 하나만 살 때의 관부가세. s = kr(국내 발송) / free(면세) / edge(갈릴 수 있음) / tax(과세)

    tax·edge: r = 관세율 (낮음, 높음), duty·vat·total = 낮은 관세율 기준, duty_hi·vat_hi·hi = 높은 관세율 기준
    free: from = 최근 30일 안에 세금이 붙는 가격이었으면 그 가격
    """
    if not price or price <= 0:
        return None
    if ship_from == "KR" or (not ship_from and KR_TITLE.search(title or "")):
        return {"s": "kr"}
    low, high = LIMIT_USD * rate["usd"] * (1 - EDGE), LIMIT_USD * rate["usd"] * (1 + EDGE)
    if ship_from == "US":                       # 품목에 따라 150달러 또는 200달러
        high = LIMIT_USD_US * rate["usd"] * (1 + EDGE)
    if price <= low:
        out = {"s": "free"}
        if past_max and past_max > high:
            out["from"] = int(past_max)
        return out
    base = round(price) + (fee or 0)
    lo, hi = duty(category, sub, title)
    d1, v1 = _parts(base, lo)
    d2, v2 = _parts(base, hi)
    return {"s": "tax" if price > high else "edge", "us": ship_from == "US", "r": [lo, hi], "fee": fee,
            "duty": d1, "vat": v1, "total": int(base + d1 + v1), "duty_hi": d2, "vat_hi": v2, "hi": int(base + d2 + v2)}


# ---------------------------------------------------------------- 글로 쓰기
def r100(n) -> str:
    return f"{int(n / 100 + 0.5) * 100:,}원"


def man(n) -> str:
    return f"{n / 10000:.1f}".removesuffix(".0") + "만"


def span(lo, hi, f=r100) -> str:
    a, b = f(lo), f(hi)
    return a if a == b else f"{a.removesuffix('원')}~{b}"


def limit_won(rate: dict) -> str:
    return f"{int(LIMIT_USD * rate['usd']):,}원"


def total_text(t: dict) -> str:
    return "약 " + span(t["total"], t["hi"])


def card_text(t: dict | None) -> str:
    """목록 카드에 붙는 짧은 한 줄 (해당 없으면 빈 문자열)."""
    if not t:
        return ""
    if t["s"] == "tax":
        return f"세금 포함 약 {span(t['total'], t['hi'], man)}원"
    if t["s"] == "edge":
        return "품목 따라 세금 붙을 수 있음" if t.get("us") else "환율 따라 세금 붙을 수 있음"
    if t["s"] == "free" and t.get("from"):
        return "세금 없는 가격으로 내려옴"
    return ""


def rate_note(rate: dict) -> str:
    d = date.fromisoformat(rate["date"])
    who = "관세청 환율" if rate.get("src", "customs") == "customs" else "지난주 평균 환율"
    return f"{who} 1달러 {rate['usd']:,.2f}원({d.month}/{d.day})"


def parts_text(t: dict) -> str:
    """'관세 8% 약 27,600원 + 부가세 10% 약 37,200원'"""
    lo, hi = t["r"]
    if lo != hi:
        return (f"관세 {lo}~{hi}%(품목 분류에 따라 다름) + 부가세 10%, "
                f"합쳐서 약 {span(t['duty'] + t['vat'], t['duty_hi'] + t['vat_hi'])}")
    return f"관세 {lo}%{f' 약 {r100(t["duty"])}' if lo else ''} + 부가세 10% 약 {r100(t['vat'])}"


def fee_note(t: dict) -> str:
    if t.get("fee"):
        return f" 배송비 {t['fee']:,}원도 넣어 계산했습니다."
    return "" if t.get("fee") == 0 else " 배송비가 따로 붙으면 그만큼 늘어납니다."


def sentence(t: dict, rate: dict) -> str:
    """관부가세가 왜 붙는지(안 붙는지) 짧게."""
    if t["s"] == "kr":
        return "국내에서 보내는 상품이라 관부가세가 없습니다."
    line = f"{LIMIT_USD}달러({limit_won(rate)})"
    if t["s"] == "free":
        was = f" 최근 30일 안에는 세금이 붙는 가격({t['from']:,}원)이었습니다." if t.get("from") else ""
        return f"{line} 이하라 하나만 사면 관부가세가 없습니다.{was}"
    if t["s"] == "edge":
        why = (f"미국에서 보내는 상품은 {line}를 넘어도 품목에 따라 {LIMIT_USD_US}달러까지 관부가세가 없습니다." if t.get("us") else
               f"{line} 근처라 통관하는 날 환율에 따라 관부가세가 붙을 수 있습니다.")
        return f"{why} 붙으면 세금 포함 {total_text(t)}입니다."
    return f"{line}를 넘어 전체 금액에 세금이 붙습니다. {parts_text(t)}. 알리 결제 때가 아니라 통관할 때 따로 냅니다.{fee_note(t)}"


def answer(t: dict, rate: dict) -> str:
    """상품 페이지 '관부가세가 붙나요?'의 답."""
    if t["s"] == "kr":
        return "붙지 않습니다. 국내에서 보내는 상품이라 해외직구 통관을 거치지 않습니다."
    line = f"미화 {LIMIT_USD}달러(지금 환율로 {limit_won(rate)})"
    if t["s"] == "free":
        return (f"하나만 사면 붙지 않습니다. 해외직구는 내가 쓸 물건이고 값이 {line} 이하면 관세와 부가세가 면제됩니다. "
                f"다만 같은 판매자에게 같은 날 산 것이나 한 운송장으로 같이 온 것은 합쳐서 계산해서, 합계가 {LIMIT_USD}달러를 넘으면 "
                "전체 금액에 세금이 붙습니다.")
    if t["s"] == "tax":
        first = f"네. 물건값이 {line}를 넘으면 넘은 만큼이 아니라 전체 금액에 세금이 붙습니다."
    elif t.get("us"):
        first = f"품목에 따라 다릅니다. 해외직구 면세 기준은 {line}인데, 미국에서 특송으로 보내는 상품은 품목에 따라 {LIMIT_USD_US}달러까지 면세됩니다."
    else:
        first = f"지금 가격이 {line} 근처라 통관하는 날 환율에 따라 갈립니다. 넘으면 전체 금액에 세금이 붙습니다."
    return (f"{first} 이 상품의 예상 세금은 {parts_text(t)}이고, 세금까지 더하면 {total_text(t)}입니다. "
            f"{rate_note(rate)}으로 계산한 예상액이라 품목 분류와 통관 방식(특송·우편), 통관하는 날 환율에 따라 달라질 수 있습니다.")
