"""알리 할인코드와 세일 비교 (알리 구역에서만 쓴다).

할인코드: 알리가 제휴 파트너에게 홍보하라고 주는 상품별 코드. 수집기(price-verify)가 가격과 함께 하루 2번 받아 note에 남긴다.
  pc 코드 / pn 이 금액 이상 살 때 / po 할인액 / pe 끝나는 날 / pq 남은 수량
  2026-12-27 에디파이어 M60 결제 화면에서 확인: 123,568원 + AF12EDF → 119,442원 (자료의 po 4,126원과 같음)
  자료에 있어도 안 되는 코드가 있다(남은 수량이 1,763개로 나오는데 '다른 쇼퍼가 이미 받은 쿠폰'이라고 거절된 것도 있었다).
  그래서 결제 화면에 넣어 본 기록(book, build/codes.py)을 같이 본다. 안 되는 코드는 빼고, 되는 코드에는 확인한 날짜를 붙인다.

세일: 알리 세일이 시작하거나 끝나는 날에는 상품 수백 개의 값이 하루 사이에 같은 쪽으로 움직인다.
  (12월 21~23일 브랜드데이가 끝난 24일에는 비교한 2,066개 중 333개가 3% 넘게 올랐고, 보통 날은 1~5%였다)
  그래서 세일 날짜를 사람이 적지 않고 기록에서 그날을 찾는다.
  다음 세일은 알리가 매달 1일에 여는 '초이스데이'로 예상한다(2023년 3월부터 매달. 2025·2026년 1월은 1~7일, 2026년 12월은 1~3일).
"""
from __future__ import annotations

import re
from datetime import date, timedelta

MOVE = 0.03        # 이만큼은 움직여야 '값이 달라졌다'고 본다
CROWD = 0.08       # 하루 사이 이 비율 넘는 상품이 같은 쪽으로 움직이면 세일이 시작했거나 끝난 날
BACK = 0.3         # 세일 첫날 내린 상품 가운데 이만큼은 다시 올라야 세일이 끝난 것이다
MIN_ITEMS = 300    # 전날과 비교할 상품이 이보다 적은 날은 판단하지 않는다
LONGEST = 20       # 세일이 이보다 길게 이어지면 끝난 날을 놓친 것으로 보고 세일 얘기를 하지 않는다
RECENT = 28        # 이보다 오래전에 끝난 세일과는 비교하지 않는다 (기록은 30일치)
# 알리는 다른 할인을 먼저 뺀 금액으로 '얼마 이상 살 때'를 따진다(쿠폰 이용약관 3.4). 첫 구매 할인 약 2달러가 붙은 계정에서
# 63,600원짜리가 60,889원이 되어 61,720원 조건에 걸린 일이 있어(2026-12-28), 이만큼 여유가 없는 상품에는 그 말을 붙인다
FIRST = 3_000


def won(n) -> str:
    return f"{round(n):,}원"


def day_of(s: str) -> date:
    return date.fromisoformat(s)


def ko(s: str) -> str:
    d = day_of(s)
    return f"{d.month}월 {d.day}일"


# ---------------------------------------------------------------- 할인코드
def promo_of(m: dict) -> dict | None:
    """note의 할인코드 칸을 읽는다. 하나라도 이상하면 없는 것으로 본다."""
    code, need, off, end = (m.get(k) for k in ("pc", "pn", "po", "pe"))
    if not (isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{4,20}", code) and isinstance(need, int) and isinstance(off, int)
            and off > 0 and isinstance(end, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end)):
        return None
    return {"code": code, "need": need, "off": off, "end": end}


def code_of(promo: dict | None, price, today: str, book: dict | None = None) -> dict | None:
    """이 상품 하나만 사도 지금 쓸 수 있는 코드. {"c": 코드, "p": 코드 넣은 값, "off": 할인액, "t": 안내, "end": 끝나는 날,
    "ok": 확인한 날(있으면), "tight": 첫 구매 계정은 금액이 모자랄 수 있음(있으면)}. 첫 화면은 이 문구를 그대로 보여 준다. book = 결제 화면에 넣어 본 기록 (codes.read)"""
    if not promo or not price or promo["end"] < today or price < promo["need"] or promo["off"] > price * 0.7:
        return None
    if promo["code"] in (book or {}).get("dead", ()):
        return None
    k = {"c": promo["code"], "p": round(price) - promo["off"], "off": promo["off"], "end": promo["end"]}
    if seen := (book or {}).get("ok", {}).get(promo["code"]):
        k["ok"] = seen
    k["t"] = f"알리 결제 화면의 '프로모션 코드' 칸에 넣으면 {won(promo['off'])} 더 빠집니다. {limits(k)}"
    if price - FIRST < promo["need"] and promo["need"] > FIRST:
        k["tight"] = 1
        k["t"] += f" 이 코드는 {won(promo['need'])} 이상 살 때 쓸 수 있어서, 첫 구매 할인이 붙은 계정은 금액이 모자랄 수 있습니다."
    if (big := site_code_of(book, price)) and big["off"] >= promo["off"] + 1_000:
        k["t"] += f" 아무 상품에나 쓰는 코드({big['c']})는 {about(big['off'])} 할인이라 더 나을 수 있습니다."
    return k


def site_code_of(book: dict | None, price) -> dict | None:
    """아무 상품에나 쓰는 코드 가운데 이 값에서 가장 많이 깎이는 것. 이 상품으로 확인한 것은 아니므로 문구를 조심스럽게 쓴다."""
    fit = [s for s in (book or {}).get("site", ()) if price and price - FIRST >= s["need"]]
    if not fit:
        return None
    s = max(fit, key=lambda x: x["off"])
    return {"c": s["c"], "p": round(price) - s["off"], "off": s["off"], "end": s["end"], "ok": s["ok"], "all": 1,
            "t": f"아무 상품에나 쓰는 알리 할인코드입니다. 결제 화면의 '프로모션 코드' 칸에 넣으세요. {ko(s['ok'])}에 되는 코드임을 확인했고 {ko(s['end'])}까지입니다. "
                 + (f"코드를 넣고 {s['pay']}분 안에 결제해야 합니다. " if s.get("pay") else "")
                 + "행사에서 빠진 상품이거나 수량이 떨어지면 안 될 수 있습니다."}


def about(n) -> str:
    """달러로 정해진 금액은 환율 따라 조금씩 달라지므로 백 원 단위로 '약'을 붙인다."""
    return f"약 {round(n, -2):,}원"


def limits(k: dict) -> str:
    if k.get("ok"):
        return f"{ko(k['ok'])}에 되는 코드임을 확인했고 {ko(k['end'])}까지입니다. 수량이 떨어졌거나 이미 쓴 계정이면 안 될 수 있습니다."
    return f"{ko(k['end'])}까지이고, 아직 결제 화면에서 확인하지 못한 코드라 안 될 수 있습니다."


# ---------------------------------------------------------------- 세일이 시작한 날·끝난 날
def crowd_days(sparks: list) -> list[dict]:
    """기록에서 여러 상품 값이 같이 움직인 날을 찾는다. [{"d": 날, "way": "up"|"down", "n": 움직인 수, "of": 비교한 수, "prev": 바로 앞 기록 날}] 옛날부터."""
    by: dict[str, dict[int, tuple]] = {}
    for i, spark in enumerate(sparks):
        for p in spark or []:
            if p.get("d") and (p.get("p") or 0) > 0:
                by.setdefault(p["d"], {})[i] = (p["p"], p.get("v"))
    days, out, fell = sorted(by), [], set()       # fell = 지금 세일 첫날 내린 상품
    for a, b in zip(days, days[1:]):
        rate = {i: by[b][i][0] / by[a][i][0] for i in by[b] if i in by[a] and by[a][i][1] == by[b][i][1]}     # 같은 옵션끼리만
        r = list(rate.values())
        if len(r) < MIN_ITEMS:
            continue
        up, down = sum(x >= 1 + MOVE for x in r), sum(x <= 1 - MOVE for x in r)
        n = max(up, down)
        if n > len(r) * CROWD:
            # 세일 중에도 몇몇 상품은 값이 오른다. 2027-01-02에 8.05%가 올라 세일이 끝났다고 잘못 적었는데,
            # 세일로 내린 상품은 875개 중 41개만 오른 날이었다
            if up >= down and fell:
                seen = [rate[i] for i in fell if i in rate]
                if sum(x >= 1 + MOVE for x in seen) < len(seen) * BACK:
                    continue
            fell = set() if up >= down else {i for i, x in rate.items() if x <= 1 - MOVE}
            out.append({"d": b, "way": "up" if up >= down else "down", "n": n, "of": len(r), "prev": a})
    return out


def sale_state(events: list[dict], today: str) -> dict | None:
    """지금 세일 중인가, 아니면 지난 세일이 언제 끝났나. 모르면 None.
    {"on": True, "start": 시작한 날} / {"on": False, "start": 비교할 첫날, "end": 마지막 날, "next": 다음 세일 예상일 또는 None}"""
    if not events:
        return None
    last, now = events[-1], day_of(today)
    if last["way"] == "down":
        return {"on": True, "start": last["d"]} if (now - day_of(last["d"])).days <= LONGEST else None
    end = day_of(last["prev"])
    if (now - end).days > RECENT:
        return None
    began = [e["d"] for e in events[:-1] if e["way"] == "down" and 0 <= (end - day_of(e["d"])).days <= LONGEST]
    start = began[-1] if began else (end - timedelta(days=2)).isoformat()      # 시작한 날을 모르면 마지막 사흘만 본다
    return {"on": False, "start": start, "end": end.isoformat(), "next": next_sale(now)}


def next_sale(now: date) -> str | None:
    """다음 초이스데이(매달 1일). 월초 며칠은 세일이 막 시작했는데 아직 기록에 안 잡힌 때일 수 있어 말하지 않는다."""
    if now.day <= 7:
        return None
    return (now.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()


# ---------------------------------------------------------------- 상품 하나의 세일 비교
def sale_of(spark: list, cur, st: dict | None) -> dict | None:
    """{"s": 종류, "p": 견준 값, "h": 제목, "t": 설명}. spark는 지금과 같은 옵션의 기록만.
    세일 뒤: down 더 쌈 / same 같음,  세일 중: cut 세일 전보다 내림 / flat 그대로.
    그때보다 비싸진 상품은 아무 말도 하지 않는다 (2026-12-27 운영자 결정. 값은 그래프와 날짜별 기록에 그대로 나온다)"""
    pts = [p for p in spark or [] if (p.get("p") or 0) > 0]
    if not st or not cur or not pts:
        return None
    if st["on"]:
        before = [p for p in pts if p["d"] < st["start"]]
        if not before or (day_of(st["start"]) - day_of(before[-1]["d"])).days > 10:
            return None
        ref, tail = before[-1]["p"], f"세일 시작 전({ko(before[-1]['d'])})에는 {won(before[-1]['p'])}이었습니다."
        if cur >= ref * (1 + MOVE):
            return None
        if cur <= ref * (1 - MOVE):
            return {"s": "cut", "p": ref, "h": f"세일 전보다 {won(ref - cur)} 내림", "t": tail}
        return {"s": "flat", "p": ref, "h": "세일 중이지만 값은 그대로", "t": tail}
    win = [p["p"] for p in pts if st["start"] <= p["d"] <= st["end"]]
    if not win or cur >= min(win) * (1 + MOVE):
        return None
    ref = min(win)
    tail = f"{ko(st['end'])}에 끝난 세일 때는 {won(ref)}이었습니다."
    if cur <= ref * (1 - MOVE):
        return {"s": "down", "p": ref, "h": f"지난 세일 때보다 {won(ref - cur)} 쌈", "t": tail}
    if abs(cur - ref) < 1:
        return {"s": "same", "p": ref, "h": "지난 세일 때와 같은 값", "t": tail.replace("때는", "때도")}
    return {"s": "same", "p": ref, "h": "지난 세일 때와 거의 같은 값", "t": tail}


# ---------------------------------------------------------------- 표시 할인과 실제로 내린 값 비교
BIG = 50           # 알리 화면에 이만큼(%) 이상 할인한다고 나오는 상품만 모은다
FEW = 100          # 그런 상품이 이보다 적으면 비교를 내지 않는다
REAL = 10          # 이만큼(%) 내려야 '진짜 내린 상품'으로 센다
ODD = 50           # 이보다 많이 내린 상품은 기록 오류나 구성 변경일 수 있어 예로 들지 않는다
PICK = 3           # 예로 보여 줄 상품 수 (거의 그대로인 것, 진짜 내린 것 각각)


def before_sale(spark: list, st: dict | None) -> float | None:
    """세일 시작 전 마지막으로 기록한 값. spark는 지금과 같은 옵션의 기록만."""
    if not st or not st.get("on"):
        return None
    pts = [p for p in spark or [] if (p.get("p") or 0) > 0 and p["d"] < st["start"]]
    return pts[-1]["p"] if pts and (day_of(st["start"]) - day_of(pts[-1]["d"])).days <= 10 else None


def compare(rows: list[dict], st: dict | None) -> dict | None:
    """세일 중일 때, 알리가 BIG% 이상 할인한다고 표시한 상품이 세일 시작 전보다 실제로 내렸는지 센다.
    rows: {"lp": 판매자가 적은 정가, "now": 지금 값, "spark": 같은 옵션 기록, "sure": 예로 보여 줘도 되는 상품인지, "brand", ...} 많이 찾는 상품부터.
    {"n": 표시 할인이 큰 상품 수, "few": 그중 3%도 내리지 않은 수, "many": REAL% 이상 내린 수, "flat": [거의 그대로인 예], "cut": [진짜 내린 예]}"""
    big = []
    for r in rows:
        ref = before_sale(r["spark"], st)
        if ref and r["now"] and r["lp"] and (r["lp"] - r["now"]) * 100 >= r["lp"] * BIG:
            # 기록은 그날 가장 낮은 값이라, 하루에도 오르내리는 지금 값과 바로 견주면 안 내린 상품이 실제보다 많아 보인다
            # (2027-01-02: 지금 값으로 세면 79%, 그날 가장 낮은 값끼리 세면 58%가 3%도 안 내림). 세는 것은 낮은 값끼리, 예는 지금 값으로 고른다
            last = r["spark"][-1]
            low = min(r["now"], last["p"]) if last["d"] >= st["start"] and (last.get("p") or 0) > 0 else r["now"]
            big.append(dict(r, ref=ref, shown=round((r["lp"] - r["now"]) * 100 / r["lp"]), real=(ref - r["now"]) * 100 / ref, best=(ref - low) * 100 / ref))
    if len(big) < FEW:
        return None

    def usual(r) -> bool:      # 세일 바로 전에만 잠깐 올랐던 값과 견주면 실제보다 많이 내린 것처럼 보인다
        was = sorted(p["p"] for p in r["spark"] if (p.get("p") or 0) > 0 and p["d"] < st["start"])
        return len(was) >= 3 and r["ref"] <= was[len(was) // 2] * (1 + MOVE)

    def pick(fits) -> list:
        out, seen = [], set()
        for r in big:
            if len(out) < PICK and r["sure"] and r.get("brand") and r["brand"] not in seen and usual(r) and fits(r):
                seen.add(r["brand"])
                out.append(r)
        return out

    return {"n": len(big), "few": sum(r["best"] < MOVE * 100 for r in big), "many": sum(r["best"] >= REAL for r in big),
            "flat": pick(lambda r: 0 <= r["real"] <= r["best"] < 0.5), "cut": pick(lambda r: REAL <= r["real"] < ODD)}


# ---------------------------------------------------------------- 화면 문구
def hub_line(st: dict | None, kinds: list[str]) -> str:
    """알리 첫 화면 한 줄 (HTML). kinds = 상품마다의 sale_of 종류."""
    if not st:
        return ""
    if st["on"]:
        return f"지금 <b>알리 세일 중</b>입니다({ko(st['start'])} 시작). 세일 전보다 3% 넘게 내린 상품은 <b>{kinds.count('cut'):,}개</b>입니다."
    return f"다음 알리 세일은 <b>{ko(st['next'])}쯤</b> 열립니다." if st.get("next") else ""


def answers(code: dict | None, sale: dict | None, st: dict | None) -> list[tuple[str, str]]:
    """상품 페이지 '자주 묻는 질문'에 넣을 (질문, 답)."""
    out = []
    if code and code.get("all"):
        out.append(("쓸 수 있는 할인코드가 있나요?", f"네. 아무 상품에나 쓰는 코드({code['c']})를 알리 결제 화면의 '프로모션 코드' 칸에 넣으면 {about(code['off'])} 빠집니다. "
                    f"{ko(code['ok'])}에 되는 코드임을 확인했고 {ko(code['end'])}까지입니다. 행사에서 빠진 상품이면 안 될 수 있습니다."))
    elif code:
        out.append(("쓸 수 있는 할인코드가 있나요?", f"네. 할인코드({code['c']})를 알리 결제 화면의 '프로모션 코드' 칸에 넣으면 {won(code['off'])} 더 빠져 "
                    f"{won(code['p'])}이 됩니다. {limits(code)}"))
    if sale and st and not st["on"] and sale["s"] == "same":
        a = (f"{ko(st['end'])}에 끝난 지난 세일 때도 지금과 같은 {won(sale['p'])}이었습니다." if "거의" not in sale["h"]
             else f"{ko(st['end'])}에 끝난 지난 세일 때는 {won(sale['p'])}으로 지금과 거의 같았습니다.")
        out.append(("세일 때까지 기다리는 게 나을까요?", a + " 기다려도 크게 달라지지 않을 수 있습니다."))
    return out
