"""첫 화면에서 모든 상품에 갈 수 있는지 확인: python -m unittest build/test_nav.py (네트워크 안 씀)"""
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site as b  # noqa: E402

RATE = {"usd": 1337.88, "date": "2026-12-26", "src": "customs"}


def card(pid, title, cat, price, was=None, mall="쿠팡", **note):
    now = datetime.now(b.KST)
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(9, -1, -1)]
    ps = [was or price] * 9 + [price]
    return {"id": pid, "title": title, "category": cat, "image_url": "https://example.com/a.jpg", "note": json.dumps(note),
            "spark": [{"d": d, "p": p, "v": "v", "q": 1} for d, p in zip(days, ps)], "days_observed": 10, "observed_since": days[0],
            "window_min": min(ps), "window_max": max(ps), "window_avg": round(sum(ps) / 10), "current_best": price,
            "last_checked": now.isoformat(),
            "offers": [{"mall": mall, "base_price": price, "aff_url": "https://example.com", "is_affiliate": True, "is_fresh": True,
                        "checked_at": now.isoformat(), "vendor_item_id": "v", "unit_qty": 1, "in_stock": True}]}


def ali(n, title, cat, sub, price, was=None, **note):
    return card(f"ali-{n}", title, cat, price, was, "알리익스프레스", c2=sub, vol=n, **note)


CARDS = (
    [card(f"cp-{i}", f"쿠팡 상품 {i}", "주방용품" if i % 2 else "로켓프레시", 10000 + i, 13000 if i < 5 else None) for i in range(30)]
    + [ali(100 + i, f"렌즈 {i}", "가전·전자기기", "사진기 & 사진", 90000 + i, 120000 if i < 3 else None, b="ttartisan", bn="티티아티산") for i in range(14)]
    + [ali(200 + i, f"이어폰 {i}", "가전·전자기기", "휴대용 오디오 & 영상", 20000 + i) for i in range(9)]
    + [ali(300 + i, f"탄약 보관함 {i}", "가전·전자기기", "사냥", 15000) for i in range(9)]
    + [ali(400, "Lemokey P1 HE 키보드", "컴퓨터·사무", "컴퓨터 주변 장치", 252600), ali(401, "노트북", "컴퓨터·사무", "노트북", 199000, b="teclast", bn="태클라스트"),
       ali(402, "마우스", "컴퓨터·사무", "컴퓨터 주변 장치", 30000)]
)


class Nav(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.out = Path(cls.dir.name) / "site"
        cls.st = b.build(json.loads(json.dumps(CARDS)), {}, "https://example.com", cls.out, {}, RATE)
        cls.page = lambda self, p: (self.out / p).read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_every_product_is_reachable_from_the_first_screen(self):
        self.assertEqual((self.st["links"]["broken"], self.st["links"]["unreached"]), (0, 0), self.st["links"])

    def test_checker_notices_missing_ways(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "p").mkdir()
            (out / "p" / "a.html").write_text('<a href="../">첫 화면</a>', encoding="utf-8")
            (out / "p" / "b.html").write_text("", encoding="utf-8")
            (out / "index.html").write_text('<a href="p/a.html">a</a><a href="">빈 주소</a><a href="c/x.html">없음</a><a href="#no">없는 자리</a>'
                                            '<script>`<a href="p/${id}.html">`</script><a href="https://example.com/z">밖</a>', encoding="utf-8")
            self.assertEqual({k: v for k, v in b.check_links(out, {"p/a.html", "p/b.html"}).items() if k != "sample"}, {"broken": 3, "unreached": 1})

    def test_first_screen_links(self):
        hub = self.page("ali/index.html")
        self.assertIn('<a href="#all">전체 상품 보기</a><a href="tax.html">관부가세 포함 가격 보기</a>', hub)
        self.assertIn('<section class="all" id="all">', hub)
        self.assertIn('<a href="c/electronics.html" data-cat="가전·전자기기" data-n="32">', hub)
        self.assertIn('<a href="b/ttartisan.html">티티아티산 <span>14</span></a>', hub)
        self.assertNotIn("teclast", re.sub(r"<script.*?</script>", "", hub, flags=re.S))      # 상품이 적어 페이지가 없는 브랜드
        root = self.page("index.html")
        self.assertIn('<p class="go"><a href="#all">전체 상품 보기</a></p>', root)             # 쿠팡에는 관부가세가 없다
        self.assertIn('data-cat="식품" data-n="15"', root)
        for name in ("HUB_", "SECTION_NAV"):
            self.assertNotIn(f"<!--{name}", hub + root)

    def test_category_page_has_everything_once(self):
        p = self.page("ali/c/electronics.html")
        self.assertEqual(sorted(re.findall(r'href="\.\./p/(ali-\d+)\.html"', p)), sorted(c["id"] for c in CARDS if c["category"] == "가전·전자기기"))
        self.assertEqual(re.findall(r'<h2 id="s\d">(.*?) <span>(.*?)</span>', p),
                         [("오늘 내린 상품", "3개"), ("카메라·렌즈·촬영 용품", "11개"), ("이어폰·휴대용 오디오", "9개"), ("그 밖의 상품", "9개")])
        self.assertNotIn("사냥", p)
        self.assertEqual(self.page("c/kitchen.html").count('class="mini"'), 15)

    def test_tax_page(self):
        p = self.page("ali/tax.html")
        self.assertEqual(sorted(re.findall(r'href="p/(ali-\d+)\.html"', p)), ["ali-400", "ali-401"])
        self.assertIn("세금이 붙는 1개와 기준 금액 근처인 1개", p)
        self.assertIn("https://example.com/ali/tax.html", self.page("sitemap.xml"))

    def test_product_page_links_only_to_real_pages(self):
        self.assertIn('› <a href="../c/computer.html">컴퓨터·사무</a> · 태클라스트</nav>', self.page("ali/p/ali-401.html"))
        self.assertIn('<a href="../b/ttartisan.html">티티아티산</a>', self.page("ali/p/ali-100.html"))

    def test_old_product_does_not_point_to_missing_category(self):
        # 이제 목록에 없는 상품(기록만 남은 것)의 카테고리 페이지가 없으면 화면에도 검색용 정보에도 링크를 넣지 않는다
        old = json.loads(json.dumps(card("cp-900", "예전 상품", "해외여행", 5000)))
        with tempfile.TemporaryDirectory() as d:
            b.build(json.loads(json.dumps(CARDS)), {"items": {"cp-900": dict(old, last_seen=datetime.now(b.KST).strftime("%Y-%m-%d"))}},
                    "https://example.com", Path(d) / "s", {}, RATE)
            p = (Path(d) / "s" / "p" / "cp-900.html").read_text(encoding="utf-8")
        self.assertIn("첫 화면</a> › 해외여행</nav>", p)
        self.assertNotIn("c/travel.html", p)
        self.assertIn('"position": 2, "name": "예전 상품"', p)
        self.assertIn("c/kitchen.html", self.page("p/cp-1.html"))

    def test_about_page_leads_home(self):
        self.assertIn('<a class="logo" href="./">', self.page("about.html"))


if __name__ == "__main__":
    unittest.main()
