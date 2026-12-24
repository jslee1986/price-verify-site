"""쓰레드(elena.finds)에 '지금 제일 많이 내린 쿠팡템' 글을 하루 한 번 올린다.

- 판정은 사이트 빌드(build_site.py)와 같은 규칙을 그대로 쓴다.
- 아침에는 그날 수집이 아직 안 끝났을 수 있어서, 데이터에 있는 가장 최근 날짜를 '오늘'로 보고 그 전 기록과 비교한다.
- 본문에는 링크를 넣지 않고, 첫 댓글(이어 쓰기 두 번째 토막)에 pricedrop.kr 링크를 단다.
- 내린 상품이 2개 미만이면 올리지 않는다.

환경 변수
  SUPABASE_URL, SUPABASE_KEY : 공개 읽기 키 (index.html에 이미 들어 있는 값)
  UPLIKA_KEY                 : 업리카 API 키 (GitHub Secrets에만 보관, 발행 권한 필요)
  UPLIKA_ACCOUNT             : 쓰레드 계정 id (업리카 연결 id)
  SITE_URL                   : 사이트 주소
  DRY_RUN=1                  : 올리지 않고 글만 출력
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import sys
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
import build_site as bs  # noqa: E402

LIMIT = 500  # 쓰레드 글자 수 한도
DISCLOSURE = "[광고·쿠팡 파트너스 수수료를 받아요]"

# 날마다 돌아가며 쓰는 첫머리 (C안 말투)
HOOKS = [
    "쿠팡 살 때 이거 하나만 알아도 덜 손해 봄\n→ \"할인율\" 말고 \"어제 가격\"을 봐야 함\n\n"
    "정가를 부풀려서 할인처럼 보이게 하는 경우가 많거든\n그래서 매일 가격 기록해서 진짜 내린 것만 모아둠",
    "쿠팡 \"○○% 할인\" 표시, 그대로 믿으면 손해일 때 많음\n\n"
    "원래 가격을 높게 적어두고 할인처럼 보이게 하는 경우가 있거든\n그래서 난 매일 실제 가격을 기록해서 비교함",
    "장바구니 담아둔 거 바로 결제하지 말고\n어제 가격이랑 한 번만 비교해 봐\n\n"
    "하루 사이에도 몇천 원씩 오르내리는 게 쿠팡이라\n매일 기록해서 진짜 내린 것만 골라둠",
    "쿠팡 가격 매일 찍어보면 재밌는 거 보임\n같은 상품이 하루 만에 10~20%씩 내렸다 올랐다 할 때가 있음\n\n"
    "그래서 진짜 내린 날만 골라서 알려줌",
]

BASIS_SHORT = [("평균가", "평소보다"), ("직전 기록", "직전보다"), ("최고가", "기록 최고가보다")]


def short_name(title: str, n: int = 20) -> str:
    t = re.sub(r"^\s*(\[[^\]]*\]\s*)+", "", title or "").strip()
    t = re.sub(r"\s+", " ", t)
    # 용량·수량 표기(80ml, 400g, 5켤레, x 10개입 …)부터는 빼고 이름만
    t = re.split(r"\s(?:[xX×]\s*)?\d[\d.,]*\s*(?:ml|mL|L|l|g|kg|KG|개입|개|입|매|롤|팩|구|EA|ea|p|P|cm|mm|켤레|장|병|캔|봉|포|박스|세트)(?=\s|$|[,)\]])", t)[0]
    t = re.sub(r"[\s,·\-xX×]+$", "", t).strip() or (title or "").strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp >= 8 else cut).rstrip(" ,·-")


def basis_short(basis: str) -> str:
    for key, label in BASIS_SHORT:
        if key in basis:
            return label
    return "기록보다"


def latest_day(cards: list[dict]) -> str:
    days = [p["d"] for c in cards for p in (c.get("spark") or []) if p and p.get("d")]
    return max(days) if days else bs.kst_today()


def pick(cards: list[dict], n: int = 3, exclude: frozenset = frozenset()) -> list[tuple]:
    # judge()는 '오늘 이전' 기록과 지금 가격을 비교한다. 아침에 그날 수집이 아직이면
    # 지금 가격 = 가장 최근 수집일 가격이므로, 그 날을 '오늘'로 보고 그 전 기록과 비교한다.
    day = latest_day(cards)
    bs.kst_today = lambda: day  # noqa: E731

    newest = bs.newest_check(bs.coupang_offer(c) for c in cards)
    found = []
    for c in cards:
        o = bs.coupang_offer(c)
        if not o or not o.get("is_fresh") or o.get("in_stock") is False:
            continue
        if not bs.checked_recently(o, newest):   # 사이트와 같은 기준: 하루 넘게 다시 못 본 가격은 안 올림
            continue
        s = bs.slim(c)
        cv = bs.comparable(s, s["offers"][0])
        d = bs.judge(cv, o.get("base_price"))
        if d:
            found.append((cv, o, d))
    found.sort(key=lambda x: (-x[2]["pct"], -x[2]["amount"]))

    out, cats = [], set()
    for cv, o, d in found:  # 같은 카테고리만 몰리지 않게
        cat = bs.cat_name(cv)
        if cat in cats or short_name(cv["title"]) in exclude:  # 최근 며칠 안에 올린 상품은 건너뜀
            continue
        cats.add(cat)
        out.append((cv, o, d))
        if len(out) == n:
            break
    return out


def compose(items: list[tuple], site: str, hook_idx: int) -> list[str]:
    lines = [f"· {short_name(cv['title'])} {o['base_price']:,}원 ({basis_short(d['basis'])} -{d['pct']}%)"
             for cv, o, d in items]
    for i in range(len(HOOKS)):
        hook = HOOKS[(hook_idx + i) % len(HOOKS)]
        root = f"{DISCLOSURE}\n\n{hook}\n\n지금 제일 많이 내린 거 👇\n" + "\n".join(lines) + "\n\n전체는 댓글 링크 👇"
        if len(root) <= LIMIT:
            break
    else:
        root = f"{DISCLOSURE}\n\n지금 제일 많이 내린 거 👇\n" + "\n".join(lines) + "\n\n전체는 댓글 링크 👇"
    # 쓰레드 앱 안 브라우저로 들어오면 애널리틱스에 '직접 입력'으로 잡혀서, 출처 표시를 붙인다
    reply = f"가격 내린 쿠팡템 전체 보기 → {site}/?utm_source=threads&utm_medium=social&utm_campaign=daily_drops\n(가격은 계속 바뀌니까 결제 전에 꼭 확인!)"
    return [root[:LIMIT], reply]


def publish(key: str, account: str, parts: list[str], idem: str, at: datetime | None = None) -> dict:
    """at을 주면 업리카에 그 시각으로 예약(업리카 서버가 제시간에 올림). 없으면 바로 올린다."""
    payload = {"accountIds": [account], "threadItems": [{"content": p} for p in parts]}
    if at:
        payload["scheduledAt"] = at.isoformat(timespec="seconds")
    else:
        payload["wait"] = True
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("https://api.uplika.com/v1/posts", data=body, method="POST", headers={
        "authorization": f"Bearer {key}", "content-type": "application/json", "Idempotency-Key": idem})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8"))


MARKER = "지금 제일 많이 내린 거"
RECENT_DAYS = 3  # 이 기간 안에 올린 상품은 다시 올리지 않음
SCHEDULE_HOUR, SCHEDULE_MINUTE = 8, 30  # 새벽 실행이 예약해 둘 시각(한국시각)


def fetch_posts(key: str, since: datetime) -> list[dict]:
    q = urllib.parse.quote(since.strftime("%Y-%m-%dT%H:%M:%S+09:00"))
    req = urllib.request.Request(f"https://api.uplika.com/v1/posts?since={q}&limit=100",
                                 headers={"authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")).get("data") or []


def ours(posts: list[dict], account: str) -> list[dict]:
    """이 계정에 올린 하락 글만 (실패·취소 제외)."""
    return [p for p in posts if MARKER in (p.get("content") or "") and p.get("status") not in ("failed", "cancelled")
            and any(t.get("connectionId") == account for t in p.get("targets") or [])]


def posted_today(posts: list[dict], now: datetime) -> str | None:
    """오늘(한국 날짜) 이미 올린 하락 글이 있으면 그 링크. 예비 실행이 두 번 올리지 않게."""
    for p in posts:
        created = datetime.fromisoformat((p.get("createdAt") or "").replace("Z", "+00:00")).astimezone(bs.KST)
        if created.date() == now.date():
            return p.get("permalink") or p.get("id")
    return None


def recent_names(posts: list[dict]) -> frozenset:
    """최근 글에 올린 상품 이름(글 속 '· 이름 1,234원 (' 줄에서)."""
    names = set()
    for p in posts:
        for line in (p.get("content") or "").splitlines():
            m = re.match(r"^· (.+?) [\d,]+원 \(", line)
            if m:
                names.add(m.group(1))
    return frozenset(names)


def main() -> int:
    site = (os.environ.get("SITE_URL") or "https://pricedrop.kr").rstrip("/")
    now = datetime.now(bs.KST)
    key, account = os.environ.get("UPLIKA_KEY"), os.environ.get("UPLIKA_ACCOUNT")
    posts = None
    if key and account:
        try:
            posts = ours(fetch_posts(key, now - timedelta(days=RECENT_DAYS)), account)
        except Exception as e:  # 확인이 안 되면 같은 날 두 번 올리지 않도록 Idempotency-Key에 맡긴다
            print("최근 게시 확인 실패:", type(e).__name__, str(e)[:120])
    exclude = recent_names(posts or [])
    if exclude:
        print(f"최근 {RECENT_DAYS}일 안에 올린 상품 {len(exclude)}개는 뺍니다:", ", ".join(sorted(exclude)))

    cards = bs.fetch_cards(os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_KEY"])
    items = pick(cards, exclude=exclude)
    print(f"상품 {len(cards)}개 중 올릴 하락 상품 {len(items)}개")
    if len(items) < 2:
        print("내린 상품이 2개 미만이라 오늘은 올리지 않습니다.")
        return 0
    parts = compose(items, site, now.toordinal())
    for i, p in enumerate(parts):
        print(f"--- {'본문' if i == 0 else '댓글'} ({len(p)}자) ---\n{p}")
    if os.environ.get("DRY_RUN") == "1":
        print("DRY_RUN: 올리지 않았습니다.")
        return 0
    at = None
    if os.environ.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_run"):
        if now.hour >= 22:
            print(f"지금은 {now:%H:%M}(한국시각)이라 올리지 않습니다. 다음 날 아침 실행에서 올립니다.")
            return 0
        if now.hour < 8:
            # 깃허브 예약 실행은 몇 시간씩 늦거나 빠진다. 새벽에 도는 실행이 있으면
            # 오늘 아침 08:30 글을 업리카에 예약해 두고, 업리카가 제시간에 올리게 한다.
            at = now.replace(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE, second=0, microsecond=0)
    if not key or not account:
        print("UPLIKA_KEY 또는 UPLIKA_ACCOUNT가 없어 올리지 않았습니다.")
        return 1
    done = posted_today(posts or [], now)
    if done:
        print("오늘은 이미 올렸습니다:", done)
        return 0
    res = publish(key, account, parts, f"pricedrop-threads-{now:%Y-%m-%d}", at)
    print("결과:", res.get("status"), res.get("permalink"), f"(예약 {at:%H:%M})" if at else "")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### 쓰레드 게시\n- 상태: {res.get('status')}{f' (한국시각 {at:%H:%M} 예약)' if at else ''}\n- 링크: {res.get('permalink')}\n\n```\n{parts[0]}\n```\n")
    return 0 if res.get("status") in ("published", "publishing", "scheduled") else 1


if __name__ == "__main__":
    sys.exit(main())
