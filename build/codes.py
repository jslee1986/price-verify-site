"""알리 할인코드를 결제 화면에 직접 넣어 본 기록(codes.json)을 읽고, 할인코드 모음 페이지(/ali/c/code.html)의 내용을 만든다.

알리 제휴 자료에 있는 코드라고 다 되는 것이 아니다. 2026-12-28에 18개를 모두 넣어 보니 한국에서 못 쓰는 코드와 이미 다 나간 코드가
하나씩 있었고, 이 둘이 상품 9개에 붙어 있었다. 그래서 넣어 본 결과를 적어 두고 안 되는 코드는 사이트에서 빼고, 되는 코드에는 확인한 날짜를 붙인다.

codes.json은 main이 아니라 codes 브랜치에 있다. 세일 때는 코드가 하루에도 바뀌어서 합치기(머지)를 기다리지 않고 고칠 수 있어야 하기 때문이다.
빌드할 때 받아 오고, 못 받으면 지금 사이트에 올라가 있는 기록을 쓴다. 틀린 줄은 버리고 빌드는 멈추지 않는다.
  at     마지막으로 넣어 본 시각 "2026-12-28T13:24" (한국 시각)
  site   아무 상품에나 쓰는 코드 중 되는 것 [{"c": 코드, "need": 이 금액 이상, "off": 할인액, "end": 끝나는 날, "ok": 확인한 날, "usd": [달러 조건, 달러 할인], "pay": 코드를 넣고 몇 분 안에 결제해야 하는지}]
  tried  인터넷에 도는 코드 중 '코드가 잘못되었거나, 비활성화되었거나…'로 거절된 것 {코드: 넣어 본 날}
  ok     상품에 붙는 코드 중 되는 것 {코드: 확인한 날}
  dead   상품에 붙는 코드 중 안 되는 것 {코드: 넣어 본 날}
"""
from __future__ import annotations

import json
import re
from datetime import date
from html import escape as e
from pathlib import Path

CODE, DAY = re.compile(r"[A-Za-z0-9]{4,20}"), re.compile(r"\d{4}-\d{2}-\d{2}")
# 넣어 본 지 이만큼(일) 지난 기록은 쓰지 않는다. 전체 코드는 선착순이라 금방 없어지고, 거절된 코드는 오래 두어도 틀릴 일이 없다
KEEP = {"site": 7, "ok": 14, "tried": 30, "dead": 90}
TIGHT = "첫 구매 계정은 금액이 모자랄 수 있음"
SHOW = 4                     # 코드마다 먼저 보여 줄 상품 수 (나머지는 '더 보기'로 편다)
EMPTY = {"at": None, "site": [], "tried": {}, "ok": {}, "dead": {}}


# ---------------------------------------------------------------- 기록 읽기
def _whole(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def read(raw, today: str) -> dict:
    """codes.json의 내용을 검사해서 쓸 수 있는 것만 남긴다."""
    if not isinstance(raw, dict):
        return dict(EMPTY)
    now = date.fromisoformat(today)

    def recent(day, key) -> bool:
        try:
            return bool(isinstance(day, str) and DAY.fullmatch(day)) and 0 <= (now - date.fromisoformat(day)).days <= KEEP[key]
        except ValueError:
            return False

    def dated(key) -> dict[str, str]:
        got = raw.get(key)
        return {c: d for c, d in got.items() if CODE.fullmatch(c) and recent(d, key)} if isinstance(got, dict) else {}

    site = []
    for s in raw.get("site") if isinstance(raw.get("site"), list) else ():
        if not isinstance(s, dict) or not (isinstance(s.get("c"), str) and CODE.fullmatch(s["c"]) and _whole(s.get("need")) and _whole(s.get("off"))):
            continue
        end, usd = s.get("end"), s.get("usd")
        if s["off"] >= s["need"] or not (isinstance(end, str) and DAY.fullmatch(end)) or end < today or not recent(s.get("ok"), "site"):
            continue
        site.append({"c": s["c"], "need": s["need"], "off": s["off"], "end": end, "ok": s["ok"],
                     **({"usd": usd} if isinstance(usd, list) and len(usd) == 2 and all(map(_whole, usd)) else {}),
                     **({"pay": s["pay"]} if _whole(s.get("pay")) else {})})
    ok, dead = dated("ok"), dated("dead")
    both = ok.keys() & dead.keys()                       # 두 곳에 다 있으면 나중에 넣어 본 쪽, 같은 날이면 안 되는 쪽
    at = raw.get("at")
    live = {s["c"] for s in site}
    return {"at": at if isinstance(at, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", at) else None,
            "site": sorted(site, key=lambda s: (s["need"], -s["off"])),
            "tried": {c: d for c, d in dated("tried").items() if c not in live},
            "ok": {c: d for c, d in ok.items() if c not in both or d > dead[c]},
            "dead": {c: d for c, d in dead.items() if c not in both or d >= ok[c]}}


def load(path: str | None) -> dict | None:
    """받아 온 파일. 없거나 깨졌으면 None."""
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8")) if path else None
        return got if isinstance(got, dict) else None
    except (OSError, ValueError) as ex:
        print("할인코드 확인 기록을 읽지 못함:", type(ex).__name__)
        return None


# ---------------------------------------------------------------- 글자
def won(n) -> str:
    return f"{round(n):,}원"


def ko(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}월 {d.day}일"


def when(at: str) -> str:
    """2026-12-28T13:24 → 12월 28일 오후 1시 24분"""
    h, m = int(at[11:13]), int(at[14:16])
    return f"{ko(at[:10])} {'오후' if h >= 12 else '오전'} {h % 12 or 12}시" + (f" {m}분" if m else "")


def about(s: dict, key: str) -> str:
    """전체 코드의 금액. 달러 코드는 환율 따라 달라지므로 '약'을 붙여 백 원 단위로 적는다."""
    return f"약 {round(s[key], -3 if key == 'need' else -2):,}원" if s.get("usd") else won(s[key])


def some(names: list[str], n: int = 3) -> str:
    """앞의 몇 개만 적고 더 있으면 '등'"""
    seen = list(dict.fromkeys(x for x in names if x))
    return ", ".join(seen[:n]) + (" 등" if len(seen) > n else "")


# ---------------------------------------------------------------- 페이지
def head_text(rows: list[dict], book: dict, today: str) -> tuple[str, str]:
    """(제목, 설명)"""
    y, m = int(today[:4]), int(today[5:7])
    sure = [r for r in rows if r["code"].get("ok")]
    if not sure and not book["site"]:
        return (f"{m}월 알리 할인코드 되는 상품 모음 ({y}년) | PRICE DROP",
                f"{y}년 {m}월 알리익스프레스 상품별 할인코드(프로모션 코드)를 하루 2번 확인해서 모읍니다. 넣는 방법과 안 될 때 확인할 것도 적어 두었습니다.")
    day = ko(max([r["code"]["ok"] for r in sure] + [s["ok"] for s in book["site"]]))
    parts = [f"{day} 알리 결제 화면에 직접 넣어 보고 되는 할인코드(프로모션 코드)만 모았습니다."]
    if book["site"]:
        parts.append(f"아무 상품에나 쓰는 코드 {len(book['site'])}개" + (f", {some([r['brand'] for r in sure])} {len(sure)}개 상품에 쓰는 코드가 있습니다." if sure else "가 있습니다."))
    elif sure:
        parts.append(f"{some([r['brand'] for r in sure])} {len(sure)}개 상품에 쓸 수 있습니다.")
    if book["tried"]:
        parts.append(f"안 되는 코드 {len(book['tried'])}개와 넣는 방법도 적어 두었습니다.")
    return f"{m}월 알리 할인코드, 직접 넣어 보고 되는 것만 ({y}년) | PRICE DROP", " ".join(parts)


def answer(rows: list[dict], book: dict, state: dict | None) -> str:
    """맨 위 답: 지금 되는 것 → 안 되는 것 → 다음 세일."""
    sure = [r for r in rows if r["code"].get("ok")]
    n, site, tried, out = len({r["code"]["c"] for r in sure}), book["site"], book["tried"], []
    if site:
        best = max(site, key=lambda s: s["off"])
        out.append(f"아무 상품에나 쓰는 알리익스프레스 할인코드는 지금 <b>{len(site)}개</b>가 됩니다. 가장 많이 깎이는 것은 <b>{e(best['c'])}</b>이고, "
                   f"{about(best, 'need')} 이상 사면 {about(best, 'off')}이 빠집니다.")
    if sure:
        out.append((f"상품마다 따로 나오는 코드도 <b>{n}개</b>가 됩니다. " if site else f"지금 되는 알리익스프레스 할인코드는 <b>상품마다 따로 나오는 코드 {n}개</b>입니다. ")
                   + f"{e(some([r['brand'] for r in sure]))} {len(sure)}개 상품에 쓸 수 있습니다.")
    if not site and tried:
        days = sorted(set(tried.values()))
        out.append(f"아무 상품에나 쓰는 코드는 지금 되는 것을 찾지 못했습니다. 인터넷에 도는 코드 {len(tried)}개를 "
                   f"{ko(days[-1])}{'까지' if len(days) > 1 else '에'} 넣어 봤지만 모두 거절됐습니다.")
    if not site and not sure:
        new = len({r["code"]["c"] for r in rows})
        out.append(f"상품마다 따로 나오는 코드 {new}개가 있지만 아직 결제 화면에서 확인하지 못했습니다." if new else "지금은 되는 것을 확인한 할인코드가 없습니다.")
    if state and state.get("on") and (site or rows):
        out.append("지금은 세일 중이라 코드가 일찍 없어질 수 있습니다.")
    elif state and state.get("next"):
        out.append(f"다음 알리 세일은 {ko(state['next'])}쯤 시작합니다. 새 코드가 나오면 넣어 보고 되는 것만 올립니다.")
    else:
        out.append("새 코드가 나오면 넣어 보고 되는 것만 올립니다.")
    at = f'<p class="small">{when(book["at"])}에 알리 결제 화면에서 확인 (<a href="../../about.html#code">확인 방법</a>)</p>' if book["at"] and (site or sure or tried) else ""
    return '<div class="ans">' + "".join(f"<p>{x}</p>" for x in out) + at + "</div>"


def copy_button(code: str) -> str:
    return (f'<button class="cpy" type="button" data-copy="{e(code)}" data-id="{e(code)}" data-slot="code" '
            f'aria-label="할인코드 {e(code)} 복사하기"><span>복사</span></button>')


def site_list(site: list[dict], home: str) -> str:
    """아무 상품에나 쓰는 코드"""
    if not site:
        return ""
    li = "".join(
        f'<li class="cpn"><div class="top2"><b>{e(s["c"])}</b>{copy_button(s["c"])}</div>'
        f'<p class="cond">{about(s, "need")} 이상 사면 <b>{about(s, "off")}</b> 할인</p>'
        f'<p class="how">{f"{s["usd"][0]}달러 이상 {s["usd"][1]}달러 할인. " if s.get("usd") else ""}{ko(s["end"])}까지, {ko(s["ok"])} 결제 화면에서 확인</p>'
        + (f'<p class="pay">코드를 넣고 <b>{s["pay"]}분 안에</b> 결제하세요</p>' if s.get("pay") else "") + "</li>" for s in site)
    return (f'<h2 id="all">아무 상품에나 쓰는 할인코드 <span>{len(site)}개</span></h2>\n'
            f'<p class="lead">살 금액에 맞는 것 하나만 넣으세요. 행사에서 빠진 상품이면 안 될 수 있습니다.</p>\n<ul class="sc">{li}</ul>\n'
            f'<a class="btn home2" href="{e(home)}" target="_blank" rel="sponsored nofollow noopener noreferrer" data-pid="home" data-slot="code">알리익스프레스 열기</a>\n')


def item(r: dict) -> str:
    img = f'<img src="{e(r["img"])}" alt="" loading="lazy" referrerpolicy="no-referrer">' if r["img"] else ""
    notes = "".join(f'<span class="tx">{e(x)}</span>' for x in (r["tx"], TIGHT if r["code"].get("tight") else "") if x)
    return (f'<li><a class="it" href="{e(r["page"])}">{img}<span class="tt"><span class="n">{e(r["name"])}</span>'
            f'<span class="w">{won(r["now"])} <span class="to"><i aria-hidden="true">→</i> <span class="sr">코드 넣으면</span> <b>{won(r["code"]["p"])}</b></span></span>{notes}</span></a>'
            f'<a class="go" href="{e(r["buy"])}" target="_blank" rel="sponsored nofollow noopener noreferrer" data-pid="{e(r["id"])}" data-slot="code" '
            f'aria-label="{e(r["name"])} 알리에서 보기">알리에서 보기</a></li>')


def groups(rows: list[dict]) -> str:
    """상표 → 코드 → 상품 순서로 묶는다. rows는 많이 찾는 것부터 온다. 상표를 모르는 상품은 맨 뒤 '그 밖의 상품'에 모은다."""
    by: dict[str, dict[str, list]] = {}
    for r in rows:
        by.setdefault(r["brand"] or "", {}).setdefault(r["code"]["c"], []).append(r)
    out = []
    for brand in sorted(by, key=lambda k: not k):        # 순서는 그대로 두고 이름 없는 묶음만 뒤로
        part = [f'<section class="cg"><h3>{e(brand) + " 할인코드" if brand else "그 밖의 상품 할인코드"}</h3>']
        for code, items in by[brand].items():
            items = sorted(items, key=lambda r: bool(r["code"].get("tight")))      # 첫 구매 계정에서 안 될 수 있는 상품은 뒤로
            k, need = items[0]["code"], items[0]["need"]
            cond = "" if need < min(r["now"] for r in items) / 2 else f"{won(need)} 이상 사면 "      # 값의 절반도 안 되는 조건은 말할 필요가 없다
            seen = f'{ko(k["ok"])} 결제 화면에서 확인' if k.get("ok") else "아직 넣어 보지 못함"
            part.append(f'<div class="cgb"><div class="cpn"><div class="top2"><b>{e(code)}</b>{copy_button(code)}</div>'
                        f'<p class="cond">{cond}<b>{won(k["off"])}</b> 할인</p><p class="how">{ko(k["end"])}까지, {seen}</p></div>'
                        f'<div><ul class="ci">{"".join(map(item, items[:SHOW]))}</ul>')
            if rest := items[SHOW:]:
                part.append(f'<details class="more"><summary>{f"{e(brand)} " if brand else ""}상품 {len(rest)}개 더 보기</summary><ul class="ci">{"".join(map(item, rest))}</ul></details>')
            part.append("</div></div>")
        out.append("".join(part) + "</section>")
    return "\n".join(out)


HOW = """<h2 id="how">할인코드 넣는 방법</h2>
<ol class="steps">
<li>살 상품에서 '바로 구매'를 누릅니다. 코드 칸은 장바구니가 아니라 결제 화면에 있습니다.</li>
<li>결제 화면의 '결제 내역'에서 '프로모션 코드'를 누릅니다.</li>
<li>복사한 코드를 붙여 넣고 '적용'을 누릅니다.</li>
<li>'할인 금액'이 늘어난 것을 보고 결제합니다.</li>
</ol>
<p class="small">휴대폰 앱도 결제 화면에서 넣습니다. 칸이 안 보이면 화면을 아래로 내려 보세요.</p>
<h2 id="why">코드가 안 될 때 나오는 말과 뜻</h2>
<div class="faq"><dl>
<dt>"코드가 잘못되었거나, 비활성화되었거나, 이미 사용된 것일 수 있습니다"</dt><dd>기간이 끝났거나 내가 이미 쓴 코드입니다. 코드는 한 사람이 한 번만 쓰는 것이 기본입니다.</dd>
<dt>"최소 주문 금액에 미달합니다"</dt><dd>배송비는 빼고, 다른 할인을 먼저 뺀 금액으로 따집니다. 첫 구매 할인이 붙은 계정은 그만큼 모자랄 수 있으니 하나 더 담아 보세요.</dd>
<dt>"현재 해당 국가 또는 지역에서는 이 쿠폰을 사용할 수 없습니다"</dt><dd>한국에서는 못 쓰는 코드입니다. 이 페이지에는 올리지 않습니다.</dd>
<dt>"다른 쇼퍼가 이미 받은 쿠폰입니다"</dt><dd>준비된 수량이 먼저 나간 코드입니다. 다시 넣어도 되지 않습니다.</dd>
</dl></div>
"""


def tried_list(tried: dict[str, str]) -> str:
    if not tried:
        return ""
    by: dict[str, list[str]] = {}
    for c, d in tried.items():
        by.setdefault(d, []).append(c)
    rows = "".join(f'<p class="small">{ko(d)}에 넣어 본 코드</p><ul class="dead">{"".join(f"<li>{e(c)}</li>" for c in sorted(by[d]))}</ul>' for d in sorted(by, reverse=True))
    return (f'<h2 id="no">넣어 봤지만 안 되는 코드 <span>{len(tried)}개</span></h2>\n'
            '<p class="lead">다른 글에 아직 올라와 있어도 지금은 할인되지 않습니다. 대부분 지난 세일 때 쓰던 코드입니다.</p>\n' + rows + "\n")


def faq(state: dict | None) -> str:
    new = "세일이 시작할 때 많이 나옵니다."
    if state and state.get("on"):
        new += f" 지금은 {ko(state['start'])}에 시작한 세일 중입니다."
    elif state:
        new += f" 지난 세일은 {ko(state['start'])}부터 {ko(state['end'])}까지였습니다." + (f" 다음 세일은 {ko(state['next'])}쯤입니다." if state.get("next") else "")
    qa = [("새 할인코드는 언제 나오나요?", new + " 새 코드가 나오면 결제 화면에 넣어 보고 되는 것만 올립니다."),
          ("코드를 두 개 같이 넣을 수 있나요?", "같은 종류는 한 주문에 하나만 됩니다. 알리익스프레스 쿠폰 이용약관(2026년 10월 23일 시행)에 알리가 내는 프로모션 코드와 판매자가 내는 코드 모두 주문당 하나라고 적혀 있습니다."),
          ("할인코드와 쿠폰은 다른가요?", "쿠폰은 '받기'를 눌러 계정에 담아 두는 것이고, 할인코드(프로모션 코드)는 결제 화면에 글자로 적어 넣는 것입니다."),
          ("주문을 취소하면 코드를 다시 쓸 수 있나요?", "알리가 내는 프로모션 코드는 주문 전체를 취소하거나 전액 환불받았고 코드 기간이 남아 있을 때만 계정으로 돌아옵니다. 쿠폰 이용약관 4.2에 적힌 내용입니다.")]
    return '<section class="faq"><h2>자주 묻는 질문</h2><dl>' + "".join(f"<dt>{q}</dt><dd>{a}</dd>" for q, a in qa) + "</dl></section>"


def body(rows: list[dict], book: dict, state: dict | None, today: str, home: str, kakao: str) -> str:
    """rows: {"id", "name", "brand", "img", "page", "buy", "now", "need", "code", "tx"} 많이 찾는 상품부터. home = 알리 첫 화면 제휴링크."""
    sure, later = [r for r in rows if r["code"].get("ok")], [r for r in rows if not r["code"].get("ok")]
    codes = len({r["code"]["c"] for r in sure})
    sure_any = bool(sure or book["site"])
    jump = [("all", "전체 코드", len(book["site"])), ("item", "상품 코드", codes), ("new", "확인 전 코드", len({r["code"]["c"] for r in later})), ("no", "안 되는 코드", len(book["tried"]))]
    nav = "".join(f'<a href="#{k}">{label} <span>{n}</span></a>' for k, label, n in jump if n) + '<a href="#how">넣는 방법</a><a href="#why">안 될 때</a>'
    out = [f'<h1>{int(today[5:7])}월 알리 할인코드{", 되는 것만" if sure_any else ""}</h1>', answer(rows, book, state),
           f'<nav class="jump" aria-label="바로 가기">{nav}</nav>', site_list(book["site"], home)]
    if sure:
        out.append(f'<h2 id="item">상품마다 나오는 할인코드 <span>{codes}개</span></h2>\n'
                   "<p class=\"lead\">판매자가 자기 상품에만 붙이는 코드입니다. 복사한 뒤 '알리에서 보기'를 눌러 결제 화면에 넣으세요.</p>\n" + groups(sure))
    if later:
        out.append(f'<h2 id="new">아직 넣어 보지 못한 코드 <span>{len({r["code"]["c"] for r in later})}개</span></h2>\n'
                   '<p class="lead">알리 제휴 자료에 올라온 코드입니다. 결제 화면에서 확인하기 전이라 안 될 수 있습니다.</p>\n' + groups(later))
    text = "\n".join(x for x in out + [kakao, tried_list(book["tried"]), HOW, faq(state)] if x) + "\n"
    return re.sub(r"(\d월) (\d{1,2}일)", "\\1\N{NO-BREAK SPACE}\\2", text)            # '12월'과 '28일'이 다른 줄로 갈라지지 않게


def json_ld(title: str, url: str, book: dict, site: str) -> str:
    """검색엔진이 '언제 확인했는지'를 읽는 자료. 확인한 시각이 있을 때만 날짜를 적는다."""
    page = {"@context": "https://schema.org", "@type": "WebPage", "name": title.split(" | ")[0], "url": url, "inLanguage": "ko",
            **({"dateModified": book["at"] + ":00+09:00"} if book["at"] else {})}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "알리 가격 내린 상품", "item": f"{site}/ali/"},
        {"@type": "ListItem", "position": 2, "name": "알리 할인코드", "item": url}]}
    return "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("</", "<\\/")}</script>\n' for x in (page, crumbs))
