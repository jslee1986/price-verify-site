"""텔레그램 채널에 '기록보다 내린 쿠팡·알리 상품'을 하루 한 번 올린다.

- 상품은 사이트가 이미 만들어 둔 '오늘 내린 상품' 데이터(data/cards.json)에서 고른다. 그래서 글과 사이트의 가격·할인율이
  항상 같고, 사이트 빌드·쓰레드 글과 동시에 DB를 읽다가 DB가 멈추는 일(500 오류)도 없다.
- 글에는 쿠팡·알리 링크를 직접 넣지 않고 pricedrop.kr 상품 페이지 주소만 넣는다.
- 업리카에 연결된 텔레그램 채널을 스스로 찾는다. 연결 전이면 아무것도 올리지 않고 끝낸다.
- 밤 9시~아침 8시에는 올리지 않는다(광고성 정보는 그 시간에 따로 동의를 받아야 함).
  새벽 실행은 아침 08:40으로 업리카에 예약해 둔다.

환경 변수: UPLIKA_KEY, SITE_URL, DRY_RUN (뜻은 threads_post.py 와 같음)
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
import build_site as bs  # noqa: E402
import threads_post as tp  # noqa: E402

API = "https://api.uplika.com/v1"
AD_LINE = "(광고) 쿠팡 파트너스·알리 제휴 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
MARKER = "기록보다 내린 상품"
COUNTS = ((bs.COUPANG, 4), (bs.ALI, 2))
MIN_ITEMS = 3            # 이보다 적으면 그날은 쉰다
OPEN_HOUR, CLOSE_HOUR = 8, 21
SCHEDULE_HOUR, SCHEDULE_MINUTE = 8, 40
TITLE_LEN = 40
MAX_DATA_H = 24          # 사이트 데이터가 이보다 오래됐으면 올리지 않는다


def telegram_account(key: str) -> str | None:
    """업리카에 연결된 텔레그램 채널의 연결 id. 없으면 None."""
    req = urllib.request.Request(f"{API}/accounts", headers={"authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.loads(r.read().decode("utf-8"))
    for a in (body.get("data") if isinstance(body, dict) else body) or []:
        if a.get("platform") == "telegram" and a.get("status", "active") == "active":
            return a.get("id")
    return None


def clean_title(t: str, n: int = TITLE_LEN) -> str:
    """앞의 [로켓배송] 같은 말머리를 떼고 길면 낱말 단위로 줄인다. 묶음 수량은 값의 뜻이 달라져서 지우지 않는다."""
    t = re.sub(r"^\s*(\[[^\]]*\]\s*)+", "", t or "")
    t = re.sub(r"\s+", " ", t).strip(" ,")
    if len(t) <= n:
        return t
    cut = t[:n]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp >= n // 2 else cut).rstrip(" ,·-") + "…"


def pick(site: str, mall, n: int, now: datetime, exclude: frozenset = frozenset()) -> list[tuple]:
    """사이트에 지금 떠 있는 그 몰의 내린 상품에서, 많이 내린 순서로 분류가 겹치지 않게 n개."""
    data = bs.http_json(f"{site}/{mall.base}data/cards.json?ts={int(now.timestamp())}")
    made = datetime.fromisoformat(data["generated_at"]).astimezone(bs.KST)
    cards = data.get("cards") or []
    print(f"{mall.short}: 사이트에 뜬 내린 상품 {len(cards)}개 ({made:%m/%d %H:%M} 기준)")
    if now - made > timedelta(hours=MAX_DATA_H):
        print(f"{mall.short}: 데이터가 {MAX_DATA_H}시간 넘게 오래돼 쓰지 않습니다.")
        return []
    bs.CUR = mall
    bs.kst_today = lambda: made.strftime("%Y-%m-%d")     # 사이트를 만든 날 기준으로 판정해야 사이트와 같은 값이 나온다
    found = []
    for c in cards:
        o = bs.mall_offer(c)
        if not o or not o.get("is_fresh") or o.get("in_stock") is False or bs.page_id(c["id"]) in exclude:
            continue
        cv = bs.comparable(c, o)
        d = bs.judge(cv, o["base_price"])
        if d:
            found.append((cv, o, d))
    found.sort(key=lambda x: (-x[2]["pct"], -x[2]["amount"]))
    out, cats = [], set()
    for cv, o, d in found:
        cat = bs.cat_name(cv)
        if cat in cats:
            continue
        cats.add(cat)
        out.append((cv, o, d))
        if len(out) == n:
            break
    return out


def compose(groups: list[tuple], site: str, now: datetime) -> str:
    lines = [AD_LINE, "", f"{now.month}월 {now.day}일({'월화수목금토일'[now.weekday()]}) {MARKER}"]
    i = 0
    for mall, items in groups:
        if not items:
            continue
        lines += ["", f"[{mall.short}]"]
        for cv, o, d in items:
            i += 1
            tax = (cv.get("tax") or {}).get("card") or ""      # 알리만: '세금 포함 약 40.9만원' (사이트가 계산해 둔 문구)
            lines += [f"{i}. {clean_title(cv['title'])}",
                      f"{o['base_price']:,}원 ({tp.basis_short(d['basis'])} -{d['pct']}%){', ' + tax if tax else ''}",
                      f"{site}/{mall.base}p/{bs.page_id(cv['id'])}.html?t", ""]
        lines.pop()
    lines += ["", f"전체 목록 {site}/?t", "가격은 수시로 바뀌니 결제 전에 꼭 확인하세요."]
    return "\n".join(lines)


def ours(posts: list[dict], account: str) -> list[dict]:
    return [p for p in posts if MARKER in (p.get("content") or "") and p.get("status") not in ("failed", "cancelled")
            and any(t.get("connectionId") == account for t in p.get("targets") or [])]


def recent_ids(posts: list[dict]) -> frozenset:
    return frozenset(m for p in posts for m in re.findall(r"/p/([A-Za-z0-9_-]+)\.html", p.get("content") or ""))


def publish(key: str, account: str, text: str, idem: str, at: datetime | None = None) -> dict:
    payload: dict = {"accountIds": [account], "content": text}
    if at:
        payload["scheduledAt"] = at.isoformat(timespec="seconds")
    else:
        payload["wait"] = True
    req = urllib.request.Request(f"{API}/posts", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"authorization": f"Bearer {key}", "content-type": "application/json",
                                          "Idempotency-Key": idem})
    with urllib.request.urlopen(req, timeout=90) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body.get("data") or body


def main() -> int:
    site = (os.environ.get("SITE_URL") or "https://pricedrop.kr").rstrip("/")
    now = datetime.now(bs.KST)
    dry = os.environ.get("DRY_RUN") == "1"
    key = os.environ.get("UPLIKA_KEY")
    account = telegram_account(key) if key else None
    print("텔레그램 채널 연결:", "있음" if account else "아직 없음")
    if not account and not dry:
        print("업리카에 텔레그램 채널이 연결되면 그때부터 올립니다.")
        return 0

    fetched = tp.fetch_posts(key, now - timedelta(days=tp.RECENT_DAYS)) if account else []
    posts = ours(fetched, account) if account else []
    done = tp.posted_today(posts, now)
    if done and not dry:
        print("오늘은 이미 올렸거나 예약했습니다:", done)
        return 0

    exclude = recent_ids(posts)
    groups = [(mall, pick(site, mall, n, now, exclude)) for mall, n in COUNTS]
    total = sum(len(x) for _, x in groups)
    print(f"올릴 상품 {total}개")
    if total < MIN_ITEMS:
        print(f"내린 상품이 {MIN_ITEMS}개 미만이라 오늘은 올리지 않습니다.")
        return 0
    text = compose(groups, site, now)
    print(f"--- 본문 ({len(text)}자) ---\n{text}\n---")
    if dry:
        print("DRY_RUN: 올리지 않았습니다.")
        return 0

    at = None
    if now.hour < OPEN_HOUR:
        at = now.replace(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE, second=0, microsecond=0)
    elif now.hour >= CLOSE_HOUR:
        print(f"지금은 {now:%H:%M}(한국시각)이라 올리지 않습니다. 다음 날 아침 실행에서 올립니다.")
        return 0
    # 같은 날 실패한 적이 있으면 요청 번호를 바꿔야 업리카가 새로 올려 준다
    fails = sum(1 for p in fetched if MARKER in (p.get("content") or "") and p.get("status") == "failed"
                and any(t.get("connectionId") == account for t in p.get("targets") or []))
    res = publish(key, account, text, f"pricedrop-telegram-{now:%Y-%m-%d}" + (f"-r{fails}" if fails else ""), at)
    print("결과:", res.get("status"), res.get("permalink"), f"(예약 {at:%H:%M})" if at else "")
    return 0 if res.get("status") in ("published", "publishing", "scheduled") else 1


if __name__ == "__main__":
    sys.exit(main())
