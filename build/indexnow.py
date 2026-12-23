"""배포가 끝난 뒤 사이트맵 주소를 IndexNow로 네이버·빙에 알린다 (하루 1번).

IndexNow는 '이 주소가 바뀌었다'고 검색엔진에 알리는 방법이다. 네이버(2023년부터)와 빙이 받는다.
구글은 받지 않으므로 구글은 서치콘솔에서 따로 챙긴다.
알린다고 바로 검색에 나오는 것은 아니고, 검색엔진이 자기 기준으로 가져갈지 정한다.

키는 비밀이 아니다: 사이트 루트의 <키>.txt 파일로 이 사이트 주인이 보낸 요청임을 확인시키는 용도.

환경변수
  SITE_URL : 사이트 주소 (기본 https://pricedrop.kr)
  DRY_RUN  : 1이면 보내지 않고 목록만 출력
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_site import INDEXNOW_KEY  # noqa: E402

ENDPOINTS = ("https://searchadvisor.naver.com/indexnow", "https://api.indexnow.org/indexnow")
MAX_URLS = 10000   # IndexNow 한 번 요청 한도


def get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"user-agent": "pricedrop-indexnow/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def sitemap_urls(site: str) -> list[str]:
    xml = get(f"{site}/sitemap.xml")
    host = urllib.parse.urlparse(site).netloc
    urls = [u for u in re.findall(r"<loc>([^<]+)</loc>", xml) if urllib.parse.urlparse(u).netloc == host]
    return list(dict.fromkeys(urls))[:MAX_URLS]


def submit(endpoint: str, site: str, urls: list[str]) -> tuple[int, str]:
    host = urllib.parse.urlparse(site).netloc
    body = json.dumps({"host": host, "key": INDEXNOW_KEY, "keyLocation": f"{site}/{INDEXNOW_KEY}.txt",
                       "urlList": urls}).encode("utf-8")
    req = urllib.request.Request(endpoint, data=body, method="POST",
                                 headers={"content-type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")[:200]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:200]


def main() -> int:
    site = (os.environ.get("SITE_URL") or "https://pricedrop.kr").rstrip("/")
    if "github.io" in site:
        print("도메인 연결 전(github.io)이라 보내지 않음")
        return 0
    for i in range(4):   # 배포 직후엔 새 파일이 몇십 초 늦게 보일 수 있음
        try:
            if get(f"{site}/{INDEXNOW_KEY}.txt").strip() == INDEXNOW_KEY:
                break
        except urllib.error.URLError:
            pass
        time.sleep(30)
    else:
        print("키 파일이 사이트에 안 보임 — 다음 배포 때 다시 시도")
        return 1
    urls = sitemap_urls(site)
    print(f"알릴 주소 {len(urls)}개")
    if os.environ.get("DRY_RUN") == "1":
        print("\n".join(urls[:20]))
        return 0
    ok = False
    lines = []
    for ep in ENDPOINTS:
        code, text = submit(ep, site, urls)
        good = code in (200, 202)   # 200 = 받음, 202 = 키 확인 중 (둘 다 검색 반영 완료라는 뜻은 아님)
        ok = ok or good
        lines.append(f"- {ep}: {code} {'성공' if good else '실패'} {text}")
        print(lines[-1])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### IndexNow\n- 주소 {len(urls)}개\n" + "\n".join(lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
