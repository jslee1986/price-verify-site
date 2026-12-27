"""알리 할인코드와 세일 비교 확인: python -m unittest build/test_deals.py (네트워크 안 씀)"""
import html
import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site as b  # noqa: E402
import deals  # noqa: E402
from test_nav import CARDS, RATE, ali  # noqa: E402

NOTE = {"pc": "AF12EDF", "pn": 41250, "po": 4126, "pe": "2026-12-31", "pq": 1993}


def days(prices, last="2026-12-27", v="A"):
    """마지막 날부터 거꾸로 하루씩 붙인 기록."""
    end = datetime.fromisoformat(last)
    return [{"d": (end - timedelta(days=len(prices) - 1 - i)).strftime("%Y-%m-%d"), "p": p, "v": v} for i, p in enumerate(prices)]


class Code(unittest.TestCase):
    def test_price_after_code(self):
        # 2026-12-27 알리 결제 화면에서 확인한 값: 123,568원 + AF12EDF → 119,442원
        k = deals.code_of(deals.promo_of(NOTE), 123568, "2026-12-27")
        self.assertEqual((k["c"], k["p"], k["off"]), ("AF12EDF", 119442, 4126))
        self.assertIn("4,126원 더 빠집니다. 12월 31일까지이고", k["t"])

    def test_only_codes_that_work_for_one_item_today(self):
        p = deals.promo_of(NOTE)
        self.assertIsNone(deals.code_of(p, 41249, "2026-12-27"))                 # 조건 금액이 안 됨
        self.assertIsNotNone(deals.code_of(p, 41250, "2026-12-31"))
        self.assertIsNone(deals.code_of(p, 123568, "2027-01-01"))                # 끝남
        self.assertIsNone(deals.code_of(dict(p, off=9000, need=100), 10000, "2026-12-27"))   # 값의 90%가 빠지는 코드는 믿지 않는다
        self.assertIsNone(deals.code_of(None, 123568, "2026-12-27"))

    def test_broken_note_is_ignored(self):
        for bad in ({}, dict(NOTE, pc="<b>"), dict(NOTE, pn="많이"), dict(NOTE, po=0), dict(NOTE, pe="곧"), dict(NOTE, pc=None)):
            self.assertIsNone(deals.promo_of(bad))


class Sale(unittest.TestCase):
    def crowd(self, *shapes):
        """[(상품 수, 가격 기록)] → 기록 목록"""
        return [days(ps) for n, ps in shapes for _ in range(n)]

    def test_finds_the_day_a_sale_ended(self):
        ev = deals.crowd_days(self.crowd((60, [80, 80, 100, 100]), (340, [50, 50, 50, 50])))
        self.assertEqual([(x["d"], x["way"], x["n"], x["of"], x["prev"]) for x in ev], [("2026-12-26", "up", 60, 400, "2026-12-25")])
        self.assertEqual(deals.sale_state(ev, "2026-12-27"), {"on": False, "start": "2026-12-23", "end": "2026-12-25", "next": "2027-01-01"})

    def test_ordinary_days_are_not_sales(self):
        self.assertEqual(deals.crowd_days(self.crowd((20, [80, 100]), (15, [100, 80]), (365, [50, 50]))), [])
        self.assertEqual(deals.crowd_days(self.crowd((100, [80, 100]))), [])      # 비교할 상품이 너무 적다
        swapped = [[{"d": "2026-12-26", "p": 80, "v": "A"}, {"d": "2026-12-27", "p": 100, "v": "B"}] for _ in range(400)]
        self.assertEqual(deals.crowd_days(swapped), [])                            # 옵션이 바뀐 것은 값이 바뀐 게 아니다
        self.assertIsNone(deals.sale_state([], "2026-12-27"))

    def test_sale_going_on_then_over(self):
        ev = deals.crowd_days(self.crowd((60, [100, 100, 80, 80, 100]), (340, [50] * 5)))
        self.assertEqual([x["way"] for x in ev], ["down", "up"])
        self.assertEqual(deals.sale_state(ev[:1], "2026-12-26"), {"on": True, "start": "2026-12-25"})
        self.assertEqual(deals.sale_state(ev, "2026-12-27"), {"on": False, "start": "2026-12-25", "end": "2026-12-26", "next": "2027-01-01"})
        self.assertIsNone(deals.sale_state(ev[:1], "2027-01-20"))                  # 끝난 날을 놓쳤으면 세일이라고 하지 않는다
        self.assertIsNone(deals.sale_state(ev, "2027-02-10"))                      # 너무 오래전

    def test_next_sale_is_the_first_of_a_month(self):
        d = deals.day_of
        self.assertEqual([deals.next_sale(d(x)) for x in ("2026-12-27", "2027-01-08", "2027-01-31", "2027-11-30")],
                         ["2027-01-01", "2027-02-01", "2027-02-01", "2027-12-01"])
        self.assertIsNone(deals.next_sale(d("2027-01-01")))                         # 막 시작했을 수 있는 월초에는 말하지 않는다
        self.assertIsNone(deals.next_sale(d("2027-01-07")))

    def test_one_product_after_a_sale(self):
        st = {"on": False, "start": "2026-12-21", "end": "2026-12-23", "next": "2027-01-01"}
        f = lambda ps, cur=None: deals.sale_of(days(ps), cur or ps[-1], st)
        up = f([58093, 58093, 126400, 126400, 126400, 126400])                      # 유그린 160W 충전기의 실제 기록
        self.assertEqual((up["s"], up["h"]), ("up", "지난 세일 때 58,093원"))
        self.assertEqual(up["t"], "12월 23일에 끝난 세일 때보다 지금이 68,307원 비쌉니다. 다음 알리 세일은 1월 1일쯤입니다. 차이가 크니 알리 화면에서도 확인해 주세요.")
        self.assertNotIn("차이가 크니", f([90300, 90300, 94000, 94000, 94000, 94000])["t"])
        # 세일이 끝나고 며칠 뒤에 오른 것은 세일 탓으로 말하지 않는다 (8BitDo SN30 Pro: 알리 자료가 틀린 값을 준 경우)
        self.assertIsNone(f([54700, 54700, 54600, 54500, 151400, 151400]))
        self.assertEqual(f([100, 100, 100, 100, 100, 100])["t"], "12월 23일에 끝난 세일 때도 100원이었습니다.")
        self.assertEqual(f([121361, 121361, 123696, 123568, 123568, 123568])["h"], "지난 세일 때와 거의 같은 값")
        self.assertEqual(f([43000, 43000, 43000, 43000, 36700, 36700])["h"], "지난 세일 때보다 6,300원 쌈")
        self.assertIsNone(f([100, 100, 100]))                                        # 세일 때 기록이 없는 상품
        self.assertIsNone(deals.sale_of(days([100, 100]), 100, None))
        self.assertNotIn("다음 알리 세일", deals.sale_of(days([80, 80, 100, 100, 100, 100]), 100, dict(st, next=None))["t"])

    def test_one_product_during_a_sale(self):
        st = {"on": True, "start": "2026-12-26"}
        f = lambda ps: deals.sale_of(days(ps), ps[-1], st)
        self.assertEqual((f([100000, 90000, 88000])["s"], f([100000, 90000, 88000])["h"]), ("cut", "세일 전보다 12,000원 내림"))
        self.assertEqual(f([100000, 90000, 88000])["t"], "세일 시작 전(12월 25일)에는 100,000원이었습니다.")
        self.assertEqual((f([100, 100, 100])["s"], f([100, 100, 110])["s"]), ("flat", "rise"))
        self.assertIsNone(f([88000, 88000]))                                        # 세일 전 기록이 없음

    def test_first_screen_line(self):
        st = {"on": False, "start": "2026-12-21", "end": "2026-12-23", "next": "2027-01-01"}
        self.assertEqual(deals.hub_line(st, ["up", "up", "same"]),
                         "지난 알리 세일은 <b>12월 23일</b>에 끝났습니다. 그때보다 비싸진 상품이 지금 <b>2개</b>입니다. 다음 세일은 <b>1월 1일쯤</b> 열립니다.")
        self.assertIn("실제로 3% 넘게 내린 것은 <b>1개</b>", deals.hub_line({"on": True, "start": "2027-01-01"}, ["cut", "flat", "rise"]))
        self.assertEqual(deals.hub_line(None, []), "")


class Pages(unittest.TestCase):
    """코드와 세일 비교가 상품 페이지·첫 화면 자료·할인코드 모음에 같이 나오는지."""
    def build(self, cards):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        out = Path(self.dir.name) / "site"
        with unittest.mock.patch.object(deals, "MIN_ITEMS", 10):
            st = b.build(json.loads(json.dumps(cards)), {}, "https://example.com", out, {}, RATE)
        self.page = lambda p: (out / p).read_text(encoding="utf-8")
        self.exists = lambda p: (out / p).exists()
        return st["ali"], st

    def setUp(self):
        today = datetime.now(b.KST)
        self.end = (today + timedelta(days=2)).strftime("%Y-%m-%d")
        self.note = dict(NOTE, pe=self.end)

    def cards(self, **extra):
        out = json.loads(json.dumps(CARDS)) + [
            ali(900, "Edifier M60 컴팩트 데스크탑 스피커", "가전·전자기기", "스피커", 123568, b="edifier", bn="에디파이어", lp=140258, **self.note, **extra),
            ali(901, "Edifier X5 이어폰", "가전·전자기기", "휴대용 오디오 & 영상", 36773, b="edifier", bn="에디파이어", **self.note)]
        return out

    def after_sale(self, cards):
        """이틀 전에 세일이 끝난 모양으로: 알리 상품 셋 중 하나가 그날 25% 오름"""
        for i, c in enumerate(x for x in cards if x["id"].startswith("ali-")):
            ps = c["spark"]
            for j, p in enumerate(ps):
                p["p"] = round(c["current_best"] * (.8 if i % 3 == 0 and j < len(ps) - 2 else 1))
        return cards

    def test_code_everywhere(self):
        ali_st, st = self.build(self.cards())
        self.assertEqual((ali_st["codes"], st["links"]["broken"], st["links"]["unreached"], st["buy_links"]["bad"]), (1, 0, 0, 0))
        page = self.page("ali/p/ali-900.html")
        self.assertIn('data-copy="AF12EDF"', page)
        self.assertIn("코드 넣으면 <b>119,442원</b>", page)
        self.assertIn("할인코드 넣으면 119,442원", re.search(r'<meta name="description" content="([^"]*)"', page)[1])
        self.assertIn("쓸 수 있는 할인코드가 있나요?", page)
        self.assertNotIn("data-copy", self.page("ali/p/ali-901.html"))            # 이 상품 하나로는 조건 금액이 안 됨
        hub = self.page("ali/index.html")
        self.assertRegex(hub, r'data-tab="할인코드"[^>]*>할인코드<span>1개</span></a>')
        info = json.loads(re.search(r'id="catData">(.*?)</script>', hub)[1])
        self.assertEqual(info["cats"][0], {"name": "할인코드", "slug": "code", "n": 1, "rest": 1, "code": 1})
        row = json.loads(self.page("ali/data/c/code-1.json"))[0]
        self.assertEqual((row["id"], row["code"]["c"], row["code"]["p"]), ("ali-900", "AF12EDF", 119442))
        listing = self.page("ali/c/code.html")
        self.assertIn("코드 넣으면 <b>119,442원</b>", listing)
        self.assertRegex(listing, r"<title>알리 할인코드 되는 상품 1개 \(\d{4}년 \d+월\)")
        self.assertIn("https://example.com/ali/c/code.html", self.page("sitemap.xml"))
        self.assertNotIn("할인코드", self.page("index.html").split("<body>")[1].split("<script")[0])      # 쿠팡 첫 화면에는 없다

    def test_no_code_no_tab(self):
        cards = [c for c in self.cards() if c["id"] != "ali-900"]
        ali_st, st = self.build(cards)
        self.assertEqual(ali_st["codes"], 0)
        self.assertNotIn('data-tab="할인코드"', self.page("ali/index.html"))
        self.assertIn("지금은 쓸 수 있는 코드가 없습니다", self.page("ali/c/code.html"))      # 주소는 남기되(검색에 올라 있을 수 있다) 사이트맵에서는 뺀다
        self.assertNotIn("0개", re.search(r"<title>.*?</title>", self.page("ali/c/code.html"))[0])
        self.assertNotIn("ali/c/code.html", self.page("sitemap.xml"))
        self.assertFalse(self.exists("ali/data/c/code-1.json"))
        self.assertEqual(st["links"]["broken"], 0)

    def test_share_text_has_the_code_price(self):
        self.build(self.cards())
        text = html.unescape(re.search(r'data-text="([^"]*)"', self.page("ali/p/ali-900.html"))[1])
        self.assertRegex(text, r"^에디파이어 M60 123,568원, 할인코드 넣으면 119,442원 \(\d\d/\d\d 확인\)$")
        self.assertIn("${c.code ? `, 할인코드 넣으면 ${won(c.code.p)}` : ''}", (b.ROOT / "index.html").read_text(encoding="utf-8"))

    def test_after_sale_comparison(self):
        ali_st, _ = self.build(self.after_sale(self.cards()))
        self.assertFalse(ali_st["sale"]["on"])
        self.assertGreater(ali_st["sale"]["n"]["up"], 5)
        self.assertIn("지난 알리 세일은", self.page("ali/index.html"))
        self.assertNotIn("지난 알리 세일은", self.page("index.html"))
        up = next(c for c in json.loads(self.page("ali/data/c/electronics-1.json")) if (c.get("sale") or {}).get("s") == "up")
        page = html.unescape(self.page(f"ali/p/{up['id']}.html"))
        self.assertIn(up["sale"]["h"], page)
        self.assertIn(up["sale"]["t"], page)
        self.assertIn("세일 때까지 기다리는 게 나을까요?", page)
        self.assertNotIn('class="cmp', self.page("p/cp-3.html"))                    # 쿠팡 상품에는 없다

    def test_price_that_rose_after_a_sale_is_explained_once(self):
        cards = self.cards()
        self.after_sale(cards)
        c = next(x for x in cards if x["id"] == "ali-100")
        for j, p in enumerate(c["spark"]):
            p["p"] = 40000 if j < len(c["spark"]) - 2 else c["current_best"]        # 세일이 끝나고 두 배 넘게
        c["note"] = json.dumps({**json.loads(c["note"]), "lp": None})
        self.build(cards)
        page = self.page("ali/p/ali-100.html")
        self.assertIn('class="cmp up"', page)
        self.assertNotIn("small rise", page)


if __name__ == "__main__":
    unittest.main()
