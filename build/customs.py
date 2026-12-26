"""알리 해외직구 상품의 관부가세 예상액.

기준 (2026-12-26 공식 화면에서 확인)
- 면세: 내가 쓰려고 산 물건값이 미화 150달러 이하(미국에서 특송으로 보내는 것은 200달러). 넘으면 '넘은 만큼'이 아니라
  전체 금액에 세금이 붙는다. — 관세청 해외직구물품 예상세액 조회 (RATE_URL)
- 환율: 관세청 과세환율. 지난주 평일 환율의 평균으로 정해져 일요일마다 바뀐다. 위 화면에 그날 값이 들어 있어 사이트를
  만들 때마다 읽고, 관세청 화면이 안 열리면(가끔 그렇다) 같은 주에 읽어 둔 값 → 지난주 평균 환율(유럽중앙은행) 순으로 쓴다.
- 계산: 관세 = 과세가격 × 관세율, 부가세 = (과세가격 + 관세) × 10%. 과세가격 = 물건값 + 한국까지 오는 배송비.
- 관세율: 관세법령정보포털(CLIP) 2026년 관세율표. 기본세율과 WTO 협정세율 중 낮은 쪽이 붙는다.
  0%  컴퓨터·태블릿·키보드(8471) 램(8473.30) 저장장치(8471.70·8523) 휴대폰·공유기(8517) 이어폰·스피커·앰프(8518)
      음악 재생기(8519·8521) 카메라·블랙박스(8525.8) 게임기·조이스틱(9504.50) 드론(8806)
  8%  카메라 렌즈(9002.11) 조명(9405) 오디오 인터페이스(8543.70) 자전거 부품(8714) 시계(9102) 배터리(8507) 그 밖 대부분
  13% 옷·신발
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
CLOTHES_SUB = re.compile(r"의류|신발|Clothings|속옷")
CLOTHES_CAT = {"여성 의류", "남성 의류", "신발", "속옷", "의류·액세서리"}
ZERO_SUBS = {"미니 PC", "노트북", "태블릿", "이동 전화", "중고 및 리퍼브 휴대폰", "저장 장치", "네트워킹"}
# 이름을 봐야 갈리는 분류: (0%인 것, 8%인 것). 어느 쪽도 아니면 0~8%로 폭을 보여 준다
BY_TITLE = {
    "컴퓨터 부품": (r"노트북 램|\bRAM\b|메모리|DDR\d|SSD|CPU|프로세서|그래픽|메인보드|마더보드", r"쿨러|케이스"),
    "컴퓨터 주변 장치": (r"키보드|keychron|키크론|마우스|웹캠|도킹|타블렛", r"모니터\s?암|거치대|스탠드"),
    "게임 및 액세서리": (r"게임|콘솔|컨트롤러|조이스틱|게임패드", r"케이스|거치대"),
    "자동차 전자 제품": (r"블랙박스|대시\s?캠|대쉬\s?캠|dash\s?cam", r"공기|점프|인버터|청소기"),
    "영상 감시": (r"카메라|CCTV", r"거치대|브래킷"),
    "사진기 & 사진": (r"액션\s?캠|액션\s?카메라|웹캠|디지털\s?카메라", r"렌즈|조명|라이트|\bLED\b|짐벌|스태빌라이저|삼각대|배터리"),
}
AUDIO_SUBS = {"휴대용 오디오 & 영상", "홈 오디오 & 비디오 장비"}
AUDIO_MAIN = re.compile(r"플레이어|파워\s?앰프|스피커", re.I)     # 이름 앞부분에 있으면 DAC가 들어 있어도 재생기·앰프·스피커
AUDIO_MIXED = re.compile(r"DAC|디코더|인터페이스|사운드\s?카드|스트리머|프로젝터", re.I)
AUDIO_ZERO = re.compile(r"이어폰|헤드폰|헤드셋|IEM|인이어|스피커|사운드바|앰프|\bAMP\b|증폭기|플레이어|마이크", re.I)


def duty(category: str, sub: str, title: str) -> tuple[int, int]:
    """(낮은 관세율, 높은 관세율) %. 품목 분류가 분명하면 둘이 같다."""
    category, sub, title = category or "", sub or "", title or ""
    if CLOTHES_SUB.search(sub) or category in CLOTHES_CAT:
        return 13, 13
    if sub in ZERO_SUBS:
        return 0, 0
    if sub in AUDIO_SUBS:
        if AUDIO_MIXED.search(title) and not AUDIO_MAIN.search(title[:45]):
            return 0, 8
        return (0, 0) if AUDIO_ZERO.search(title) else (0, 8)
    if sub in BY_TITLE:
        zero, eight = BY_TITLE[sub]
        if re.search(eight, title, re.I):
            return 8, 8
        return (0, 0) if re.search(zero, title, re.I) else (0, 8)
    if "드론" in title and not re.search(r"배터리|프로펠러|가방|케이스", title):
        return 0, 0
    if category in ("가전·전자기기", "컴퓨터·사무"):
        return 0, 8
    return 8, 8


# ---------------------------------------------------------------- 계산
KR_TITLE = re.compile(r"한국\s?본사|(?:국내|한국)\s?(?:발송|창고|재고|출고)")   # 발송 나라를 아직 모를 때만 이름으로 짐작


def _parts(base: int, rate: int) -> tuple[int, int]:
    """(관세, 부가세). 관세청 화면 확인값: 300,000원·8% → 24,000 + 32,400"""
    d = base * rate // 100
    return d, (base + d) // 10


def estimate(price, rate: dict, *, category: str = "", sub: str = "", title: str = "", ship_from: str | None = None,
             fee: int | None = None, past_max: int | None = None) -> dict | None:
    """상품 하나만 살 때의 관부가세. s = kr(국내 발송) / free(면세) / edge(경계) / tax(과세)

    tax·edge: r = 관세율 (낮음, 높음), duty·vat·total = 낮은 관세율 기준, duty_hi·vat_hi·hi = 높은 관세율 기준
    free: from = 최근 30일 안에 세금이 붙는 가격이었으면 그 가격
    """
    if not price or price <= 0:
        return None
    if ship_from == "KR" or (not ship_from and KR_TITLE.search(title or "")):
        return {"s": "kr"}
    usd = LIMIT_USD_US if ship_from == "US" else LIMIT_USD
    limit = usd * rate["usd"]
    if price <= limit * (1 - EDGE):
        out = {"s": "free", "usd": usd}
        if past_max and past_max > limit * (1 + EDGE):
            out["from"] = int(past_max)
        return out
    base = round(price) + (fee or 0)
    lo, hi = duty(category, sub, title)
    d1, v1 = _parts(base, lo)
    d2, v2 = _parts(base, hi)
    return {"s": "tax" if price > limit * (1 + EDGE) else "edge", "usd": usd, "r": [lo, hi], "fee": fee,
            "duty": d1, "vat": v1, "total": int(base + d1 + v1), "duty_hi": d2, "vat_hi": v2, "hi": int(base + d2 + v2)}


# ---------------------------------------------------------------- 글로 쓰기
def r100(n) -> str:
    return f"{int(n / 100 + 0.5) * 100:,}원"


def man(n) -> str:
    return f"{n / 10000:.1f}".removesuffix(".0") + "만"


def span(lo, hi, f=r100) -> str:
    a, b = f(lo), f(hi)
    return a if a == b else f"{a.removesuffix('원')}~{b}"


def limit_won(rate: dict, usd: int = LIMIT_USD) -> str:
    return f"{int(usd * rate['usd']):,}원"


def total_text(t: dict) -> str:
    return "약 " + span(t["total"], t["hi"])


def card_text(t: dict | None) -> str:
    """목록 카드에 붙는 짧은 한 줄 (해당 없으면 빈 문자열)."""
    if not t:
        return ""
    if t["s"] == "tax":
        return f"세금 포함 약 {span(t['total'], t['hi'], man)}원"
    if t["s"] == "edge":
        return "환율 따라 세금 붙을 수 있음"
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
    line = f"{t['usd']}달러({limit_won(rate, t['usd'])})"
    if t["s"] == "free":
        was = f" 최근 30일 안에는 세금이 붙는 가격({t['from']:,}원)이었습니다." if t.get("from") else ""
        return f"{line} 이하라 하나만 사면 관부가세가 없습니다.{was}"
    if t["s"] == "edge":
        return f"{line} 근처라 통관하는 날 환율에 따라 관부가세가 붙을 수 있습니다. 붙으면 세금 포함 {total_text(t)}입니다."
    return f"{line}를 넘어 전체 금액에 세금이 붙습니다. {parts_text(t)}. 알리 결제 때가 아니라 통관할 때 따로 냅니다.{fee_note(t)}"


def answer(t: dict, rate: dict) -> str:
    """상품 페이지 '관부가세가 붙나요?'의 답."""
    if t["s"] == "kr":
        return "붙지 않습니다. 국내에서 보내는 상품이라 해외직구 통관을 거치지 않습니다."
    line = f"{t['usd']}달러(지금 환율로 {limit_won(rate, t['usd'])})"
    if t["s"] == "free":
        return (f"하나만 사면 붙지 않습니다. 해외직구는 물건값이 미화 {line} 이하면 관세와 부가세가 면제됩니다. "
                f"같은 판매자에게 같은 날 여러 개를 사서 합계가 {t['usd']}달러를 넘으면 전체 금액에 세금이 붙습니다.")
    first = (f"네. 물건값이 미화 {line}를 넘으면 넘은 만큼이 아니라 전체 금액에 세금이 붙습니다." if t["s"] == "tax" else
             f"지금 가격이 미화 {line} 근처라 통관하는 날 환율에 따라 갈립니다. 넘으면 전체 금액에 세금이 붙습니다.")
    return (f"{first} 이 상품의 예상 세금은 {parts_text(t)}이고, 세금까지 더하면 {total_text(t)}입니다. "
            f"{rate_note(rate)}으로 계산한 예상액이라 품목 분류와 통관하는 날 환율에 따라 달라질 수 있습니다.")
