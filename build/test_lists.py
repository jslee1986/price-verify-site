"""첫 화면에서 모든 상품에 닿을 수 있는지, 끊긴 링크가 없는지 확인. 실행: python -m unittest build/test_lists.py"""
import html
import json
import os
import posixpath
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site as bs  # noqa: E402

NOW = datetime.now(bs.KST)
RATE = {"usd": 1337.88, "date": "2026-12-26", "src": "customs"}


def raw(pid, mall, cat, prices, **note):
    days = [(NOW - timedelta(days=len(prices) - 1 - i)).strftime("%Y-%m-%d") for i in range(len(prices))]
    return {"id": pid, "title": f"{cat} 상품 {pid}", "category": cat, "image_url": "https://img.example.com/a.jpg",
            "note": json.dumps(note, ensure_ascii=False), "spark": [{"d": d, "p": p} for d, p in zip(days, prices)],
            "days_observed": len(prices), "observed_since": days[0], "window_min": min(prices), "window_max": max(prices),
            "window_avg": round(sum(prices) / len(prices)), "current_best": prices[-1], "last_checked": NOW.isoformat(),
            "offers": [{"mall": mall, "base_price": prices[-1], "aff_url": "https://example.com/x", "is_affiliate": True,
                        "is_fresh": True, "checked_at": NOW.isoformat(), "in_stock": True}]}


def sample():
    cards = []
    for i in range(150):                                    # 쿠팡: 두 분류, 10개 중 1개만 내림
        cards.append(raw(f"cp-{i}", "쿠팡", "식품" if i < 130 else "뷰티", [10000, 10000, 9000 if i % 10 == 0 else 10000]))
    for i in range(140):                                    # 알리: 컴퓨터 140개(세 쪽), 그중 20개는 세금 붙는 값
        p = 400000 if i < 20 else 30000
        cards.append(raw(f"ali-{i}", "알리익스프레스", "컴퓨터·사무", [p, p, round(p * 0.9) if i % 10 == 0 else p],
                         vol=i, c2="노트북", b="ugreen", bn="UGREEN"))
    cards.append(raw("ali-900", "알리익스프레스", "시계 & <선물>", [30000, 30000, 30000], vol=1,
                     b="tiny", bn="Tiny"))      # 안 내린 상품뿐인 분류, 특수문자, 브랜드 페이지가 없는 작은 브랜드
    return cards


def archive():
    old = bs.slim(raw("cp-old", "쿠팡", "지금은 없는 분류", [5000, 5000]))
    old["last_seen"] = (NOW - timedelta(days=5)).strftime("%Y-%m-%d")
    return {"items": {"cp-old": old}}


class Lists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["ALI_PUBLIC"] = "1"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "site"
        cls.stats = bs.build(sample(), archive(), "https://t.example", cls.out, {}, dict(RATE))
        cls.pages = {str(f.relative_to(cls.out)): f.read_text(encoding="utf-8") for f in cls.out.rglob("*.html")
                     if "callback" not in str(f)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def links(self, page):
        """페이지 안의 사이트 내부 링크를 (파일, #조각)으로"""
        src = re.sub(r"<script.*?</script>", "", self.pages[page], flags=re.S)
        for h in re.findall(r'<a\b[^>]*\shref="([^"]*)"', src):
            h = html.unescape(h)
            if re.match(r"[a-z]+:", h):
                continue
            path, _, frag = h.partition("#")
            full = posixpath.normpath(posixpath.join(posixpath.dirname(page), path)) if path else page
            if path.endswith("/") or full in (".", ""):
                full = posixpath.normpath(posixpath.join(full, "index.html"))
            yield full, frag

    def reach(self, start):
        seen, todo = {start}, [start]
        while todo:
            for to, _ in self.links(todo.pop()):
                if to in self.pages and to not in seen and "/p/" not in f"/{to}":     # 상품 페이지에서 또 이어지는 길은 세지 않음
                    todo.append(to)
                if to in self.pages:
                    seen.add(to)
        return seen

    def test_every_product_is_reachable_from_the_first_screen(self):
        live = {f"{'ali/' if c['id'].startswith('ali-') else ''}p/{c['id']}.html" for c in sample()}
        got = self.reach("index.html") | self.reach("ali/index.html")
        self.assertEqual(live - got, set())

    def test_no_broken_links(self):
        bad = set()
        for page in self.pages:
            for to, frag in self.links(page):
                if to not in self.pages or (frag and f'id="{frag}"' not in self.pages[to]):
                    bad.add((page, to, frag))
            for url in re.findall(r'"item": "https://t\.example/([^"]*)"', self.pages[page]):       # 구글이 읽는 경로 정보
                if (url + "index.html" if url in ("", "ali/") else url) not in self.pages:
                    bad.add((page, url, "json"))
        self.assertEqual(sorted(bad)[:5], [])

    def test_counts_and_page_size(self):
        hub = self.pages["ali/index.html"]
        for cat, n in (("컴퓨터·사무", 140), ("시계 &amp; &lt;선물&gt;", 1)):
            self.assertRegex(hub, rf'data-cat="{re.escape(cat)}">{re.escape(cat)} <span>{n}</span>')
        self.assertIn('<a href="#all">141개 모두 보기</a>', hub)
        ids = []
        for name in ("computer", "computer-2", "computer-3"):
            page = re.findall(r'class="mini" href="\.\./p/(ali-\d+)\.html"', self.pages[f"ali/c/{name}.html"])
            ids += page
            self.assertLessEqual(len(page), bs.LIST_SIZE + 14)       # 1쪽에는 오늘 내린 14개가 더 있음
        self.assertEqual((len(ids), len(set(ids))), (140, 140))
        self.assertNotIn("ali/c/computer-4.html", self.pages)
        first = re.findall(r'href="\.\./p/(ali-\d+)\.html"', self.pages["ali/c/computer.html"])
        self.assertTrue(all(int(x[4:]) % 10 == 0 for x in first[:14]))      # 오늘 내린 상품이 먼저
        self.assertEqual(first[14], "ali-139")                              # 그다음 많이 팔린 순

    def test_tax_list(self):
        ids = set(re.findall(r'href="\.\./p/(ali-\d+)\.html"', self.pages["ali/c/tax.html"]))
        self.assertEqual(ids, {f"ali-{i}" for i in range(20)})
        self.assertIn('href="c/tax.html"', self.pages["ali/index.html"])
        self.assertNotIn("관부가세", re.sub(r"<script.*?</script>", "", self.pages["index.html"], flags=re.S))

    def test_sitemap_has_first_pages_only(self):
        sm = (self.out / "sitemap.xml").read_text(encoding="utf-8")
        for path in ("ali/c/computer.html", "ali/c/tax.html", "ali/b/ugreen.html", "c/food.html"):
            self.assertEqual(sm.count(f"<loc>https://t.example/{path}</loc>"), 1)
        self.assertNotIn("computer-2.html", sm)


if __name__ == "__main__":
    unittest.main()
