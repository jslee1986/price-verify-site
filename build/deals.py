"""알리 할인코드와 세일 비교 (알리 구역에서만 쓴다).

할인코드: 알리가 제휴 파트너에게 홍보하라고 주는 상품별 코드. 수집기(price-verify)가 가격과 함께 하루 2번 받아 note에 남긴다.
  pc 코드 / pn 이 금액 이상 살 때 / po 할인액 / pe 끝나는 날 / pq 남은 수량
  2026-12-27 에디파이어 M60 결제 화면에서 확인: 123,568원 + AF12EDF → 119,442원 (자료의 po 4,126원과 같음)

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
MIN_ITEMS = 300    # 전날과 비교할 상품이 이보다 적은 날은 판단하지 않는다
LONGEST = 20       # 세일이 이보다 길게 이어지면 끝난 날을 놓친 것으로 보고 세일 얘기를 하지 않는다
RECENT = 28        # 이보다 오래전에 끝난 세일과는 비교하지 않는다 (기록은 30일치)
BIG = 1.8          # 세일 때의 이 배수 이상이면 알리 화면에서도 확인하라고 적는다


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


def code_of(promo: dict | None, price, today: str) -> dict | None:
    """이 상품 하나만 사도 지금 쓸 수 있는 코드. {"c": 코드, "p": 코드 넣은 값, "off": 할인액, "t": 안내}. 첫 화면은 이 문구를 그대로 보여 준다."""
    if not promo or not price or promo["end"] < today or price < promo["need"] or promo["off"] > price * 0.7:
        return None
    return {"c": promo["code"], "p": round(price) - promo["off"], "off": promo["off"],
            "t": f"알리 결제 화면의 '프로모션 코드' 칸에 넣으면 {won(promo['off'])} 더 빠집니다. {limits(promo['end'])}", "end": promo["end"]}


def limits(end: str) -> str:
    return f"{ko(end)}까지이고, 수량이 떨어졌거나 이미 쓴 계정이면 안 될 수 있습니다."


# ---------------------------------------------------------------- 세일이 시작한 날·끝난 날
def crowd_days(sparks: list) -> list[dict]:
    """기록에서 여러 상품 값이 같이 움직인 날을 찾는다. [{"d": 날, "way": "up"|"down", "n": 움직인 수, "of": 비교한 수, "prev": 바로 앞 기록 날}] 옛날부터."""
    by: dict[str, dict[int, tuple]] = {}
    for i, spark in enumerate(sparks):
        for p in spark or []:
            if p.get("d") and (p.get("p") or 0) > 0:
                by.setdefault(p["d"], {})[i] = (p["p"], p.get("v"))
    days, out = sorted(by), []
    for a, b in zip(days, days[1:]):
        r = [by[b][i][0] / by[a][i][0] for i in by[b] if i in by[a] and by[a][i][1] == by[b][i][1]]     # 같은 옵션끼리만
        if len(r) < MIN_ITEMS:
            continue
        up, down = sum(x >= 1 + MOVE for x in r), sum(x <= 1 - MOVE for x in r)
        n = max(up, down)
        if n > len(r) * CROWD:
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
    세일 뒤: up 더 비쌈 / same 같음 / down 더 쌈,  세일 중: cut 세일 전보다 내림 / flat 그대로 / rise 더 비쌈"""
    pts = [p for p in spark or [] if (p.get("p") or 0) > 0]
    if not st or not cur or not pts:
        return None
    if st["on"]:
        before = [p for p in pts if p["d"] < st["start"]]
        if not before or (day_of(st["start"]) - day_of(before[-1]["d"])).days > 10:
            return None
        ref, when = before[-1]["p"], ko(before[-1]["d"])
        gap, tail = abs(cur - ref), f"세일 시작 전({when})에는 {won(ref)}이었습니다."
        if cur <= ref * (1 - MOVE):
            return {"s": "cut", "p": ref, "h": f"세일 전보다 {won(gap)} 내림", "t": tail}
        if cur >= ref * (1 + MOVE):
            return {"s": "rise", "p": ref, "h": f"세일 중인데 {won(gap)} 더 비쌈", "t": tail}
        return {"s": "flat", "p": ref, "h": "세일 중이지만 값은 그대로", "t": tail}
    win = [p for p in pts if st["start"] <= p["d"] <= st["end"]]
    if not win:
        return None
    ref, end = min(p["p"] for p in win), ko(st["end"])
    gap = abs(cur - ref)
    if cur >= ref * (1 + MOVE):
        after = next((p for p in pts if p["d"] > st["end"]), None)      # 세일이 끝나자마자 오른 것만 세일 탓으로 본다
        if not after or (day_of(after["d"]) - day_of(st["end"])).days > 2 or after["p"] < ref * (1 + MOVE):
            return None
        text = f"{end}에 끝난 세일 때보다 지금이 {won(gap)} 비쌉니다."
        if st.get("next"):
            text += f" 다음 알리 세일은 {ko(st['next'])}쯤입니다."
        if cur >= ref * BIG:
            text += " 차이가 크니 알리 화면에서도 확인해 주세요."
        return {"s": "up", "p": ref, "h": f"지난 세일 때 {won(ref)}", "t": text}
    if cur <= ref * (1 - MOVE):
        return {"s": "down", "p": ref, "h": f"지난 세일 때보다 {won(gap)} 쌈", "t": f"{end}에 끝난 세일 때는 {won(ref)}이었습니다."}
    if gap < 1:
        return {"s": "same", "p": ref, "h": "지난 세일 때와 같은 값", "t": f"{end}에 끝난 세일 때도 {won(ref)}이었습니다."}
    return {"s": "same", "p": ref, "h": "지난 세일 때와 거의 같은 값", "t": f"{end}에 끝난 세일 때는 {won(ref)}으로, 지금과 {won(gap)} 차이입니다."}


# ---------------------------------------------------------------- 화면 문구
def hub_line(st: dict | None, kinds: list[str]) -> str:
    """알리 첫 화면 한 줄 (HTML). kinds = 상품마다의 sale_of 종류."""
    if not st:
        return ""
    if st["on"]:
        n = kinds.count("cut")
        return (f"지금 <b>알리 세일 중</b>입니다({ko(st['start'])} 시작). 세일 전 값을 아는 상품 {len(kinds):,}개 가운데 "
                f"실제로 3% 넘게 내린 것은 <b>{n:,}개</b>입니다.")
    text = f"지난 알리 세일은 <b>{ko(st['end'])}</b>에 끝났습니다. 그때보다 비싸진 상품이 지금 <b>{kinds.count('up'):,}개</b>입니다."
    return text + (f" 다음 세일은 <b>{ko(st['next'])}쯤</b> 열립니다." if st.get("next") else "")


def answers(code: dict | None, sale: dict | None, st: dict | None) -> list[tuple[str, str]]:
    """상품 페이지 '자주 묻는 질문'에 넣을 (질문, 답)."""
    out = []
    if code:
        out.append(("쓸 수 있는 할인코드가 있나요?", f"네. 할인코드 {code['c']}를 알리 결제 화면의 '프로모션 코드' 칸에 넣으면 {won(code['off'])} 더 빠져 "
                    f"{won(code['p'])}이 됩니다. {limits(code['end'])}"))
    if sale and st and not st["on"] and sale["s"] in ("up", "same"):
        nxt = f" 알리는 보통 매달 1일에 세일을 여니 급하지 않다면 {ko(st['next'])}쯤 다시 확인해 보세요." if st.get("next") else ""
        if sale["s"] == "up":
            a = f"{ko(st['end'])}에 끝난 지난 세일 때는 {won(sale['p'])}이었습니다.{nxt} 다음 세일에서 같은 값이 된다는 보장은 없습니다."
        else:
            a = (f"{ko(st['end'])}에 끝난 지난 세일 때도 지금과 같은 {won(sale['p'])}이었습니다." if "거의" not in sale["h"]
                 else f"{ko(st['end'])}에 끝난 지난 세일 때는 {won(sale['p'])}으로 지금과 거의 같았습니다.") + " 기다려도 크게 달라지지 않을 수 있습니다."
        out.append(("세일 때까지 기다리는 게 나을까요?", a))
    return out
