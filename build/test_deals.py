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

    def test_checked_codes(self):
        """결제 화면에 넣어 본 기록: 안 되는 코드는 없는 것으로 보고, 되는 코드는 확인한 날을 적는다."""
        p, book = deals.promo_of(NOTE), {"ok": {"AF12EDF": "2026-12-28"}, "dead": {}, "site": []}
        k = deals.code_of(p, 123568, "2026-12-28", book)
        self.assertEqual(k["ok"], "2026-12-28")
        self.assertIn("12월 28일에 되는 코드임을 확인했고 12월 31일까지입니다", k["t"])
        self.assertNotIn("ok", deals.code_of(p, 123568, "2026-12-28", {"ok": {}, "dead": {}, "site": []}))
        self.assertIn("아직 결제 화면에서 확인하지 못한 코드", deals.code_of(p, 123568, "2026-12-28")["t"])
        self.assertIsNone(deals.code_of(p, 123568, "2026-12-28", {"ok": {}, "dead": {"AF12EDF": "2026-12-28"}, "site": []}))

    def test_first_order_discount_can_fall_short(self):
        """63,600원짜리가 첫 구매 할인으로 60,889원이 되어 61,720원 조건에 걸린 일 (2026-12-28 워코스 HD50 결제 화면)"""
        p = {"code": "8LDMWHOXY7BZ", "need": 61720, "off": 7202, "end": "2026-12-31"}
        k = deals.code_of(p, 63600, "2026-12-28")
        self.assertEqual(k["tight"], 1)
        self.assertIn("61,720원 이상 살 때 쓸 수 있어서, 첫 구매 할인이 붙은 계정은 금액이 모자랄 수 있습니다", k["t"])
        self.assertNotIn("tight", deals.code_of(p, 64720, "2026-12-28"))
        self.assertNotIn("tight", deals.code_of(dict(p, need=1230, off=1235), 3000, "2026-12-28"))   # 조건이 사실상 없는 코드

    def test_code_for_any_product(self):
        site = [{"c": "ANY07", "need": 93600, "off": 9600, "end": "2027-01-03", "ok": "2026-12-28", "usd": [68, 7]},
                {"c": "ANY13", "need": 169300, "off": 17900, "end": "2027-01-03", "ok": "2026-12-28", "usd": [123, 13]}]
        book = {"ok": {}, "dead": {}, "site": site}
        self.assertEqual([deals.site_code_of(book, p) and deals.site_code_of(book, p)["c"] for p in (90000, 95000, 96600, 172299, 172300, 900000)],
                         [None, None, "ANY07", "ANY07", "ANY13", "ANY13"])                       # 조건 금액보다 첫 구매 할인만큼은 넉넉해야 한다
        k = deals.site_code_of(book, 200000)
        self.assertEqual((k["p"], k["all"]), (182100, 1))
        self.assertIn("행사에서 빠진 상품이거나", k["t"])
        self.assertIsNone(deals.site_code_of(None, 200000))
        own = deals.code_of(deals.promo_of(NOTE), 200000, "2026-12-28", book)                        # 상품 코드가 있으면 그것을 쓰고, 더 큰 코드는 말로 알린다
        self.assertEqual(own["c"], "AF12EDF")
        self.assertIn("아무 상품에나 쓰는 코드(ANY13)는 약 17,900원 할인이라 더 나을 수 있습니다", own["t"])
        self.assertNotIn("ANY", deals.code_of(deals.promo_of(NOTE), 60000, "2026-12-28", book)["t"])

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

    def test_some_rises_do_not_end_a_sale(self):
        """세일 중 다른 상품 몇 개가 오른 날 (2027-01-02). 세일로 내린 상품이 그대로면 아직 세일 중이다."""
        ev = deals.crowd_days(self.crowd((160, [100, 80, 80]), (8, [100, 80, 100]), (40, [50, 50, 60]), (192, [50] * 3)))
        self.assertEqual([x["way"] for x in ev], ["down"])
        ev = deals.crowd_days(self.crowd((100, [100, 80, 100]), (60, [100, 80, 80]), (240, [50] * 3)))
        self.assertEqual([x["way"] for x in ev], ["down", "up"])

    def test_next_sale_is_the_first_of_a_month(self):
        d = deals.day_of
        self.assertEqual([deals.next_sale(d(x)) for x in ("2026-12-27", "2027-01-08", "2027-01-31", "2027-11-30")],
                         ["2027-01-01", "2027-02-01", "2027-02-01", "2027-12-01"])
        self.assertIsNone(deals.next_sale(d("2027-01-01")))                         # 막 시작했을 수 있는 월초에는 말하지 않는다
        self.assertIsNone(deals.next_sale(d("2027-01-07")))

    def test_one_product_after_a_sale(self):
        st = {"on": False, "start": "2026-12-21", "end": "2026-12-23", "next": "2027-01-01"}
        f = lambda ps, cur=None: deals.sale_of(days(ps), cur or ps[-1], st)
        # 세일 때보다 비싸진 상품은 아무 말도 하지 않는다 (유그린 160W 충전기, 8BitDo SN30 Pro의 실제 기록)
        self.assertIsNone(f([58093, 58093, 126400, 126400, 126400, 126400]))
        self.assertIsNone(f([54700, 54700, 54600, 54500, 151400, 151400]))
        self.assertIsNone(f([90300, 90300, 94000, 94000, 94000, 94000]))
        self.assertEqual(f([100, 100, 100, 100, 100, 100])["t"], "12월 23일에 끝난 세일 때도 100원이었습니다.")
        near = f([121361, 121361, 123696, 123568, 123568, 123568])
        self.assertEqual((near["s"], near["h"], near["t"]), ("same", "지난 세일 때와 거의 같은 값", "12월 23일에 끝난 세일 때는 121,361원이었습니다."))
        down = f([43000, 43000, 43000, 43000, 36700, 36700])
        self.assertEqual((down["s"], down["h"], down["t"]), ("down", "지난 세일 때보다 6,300원 쌈", "12월 23일에 끝난 세일 때는 43,000원이었습니다."))
        self.assertIsNone(f([100, 100, 100]))                                        # 세일 때 기록이 없는 상품
        self.assertIsNone(deals.sale_of(days([100, 100]), 100, None))

    def test_one_product_during_a_sale(self):
        st = {"on": True, "start": "2026-12-26"}
        f = lambda ps: deals.sale_of(days(ps), ps[-1], st)
        self.assertEqual((f([100000, 90000, 88000])["s"], f([100000, 90000, 88000])["h"]), ("cut", "세일 전보다 12,000원 내림"))
        self.assertEqual(f([100000, 90000, 88000])["t"], "세일 시작 전(12월 25일)에는 100,000원이었습니다.")
        self.assertEqual(f([100, 100, 100])["s"], "flat")
        self.assertIsNone(f([100, 100, 110]))                                       # 세일 중에 오히려 비싸진 상품
        self.assertIsNone(f([88000, 88000]))                                        # 세일 전 기록이 없음

    def test_first_screen_line(self):
        st = {"on": False, "start": "2026-12-21", "end": "2026-12-23", "next": "2027-01-01"}
        self.assertEqual(deals.hub_line(st, ["down", "same"]), "다음 알리 세일은 <b>1월 1일쯤</b> 열립니다.")
        self.assertEqual(deals.hub_line(dict(st, next=None), ["same"]), "")
        self.assertEqual(deals.hub_line({"on": True, "start": "2027-01-01"}, ["cut", "flat"]),
                         "지금 <b>알리 세일 중</b>입니다(1월 1일 시작). 세일 전보다 3% 넘게 내린 상품은 <b>1개</b>입니다.")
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
        listing = self.page("ali/c/code.html")                                    # 모음 페이지의 내용은 test_codes.py에서 본다
        self.assertIn("<b>119,442원</b>", listing)
        self.assertIn("https://example.com/ali/c/code.html", self.page("sitemap.xml"))
        self.assertNotIn("할인코드", self.page("index.html").split("<body>")[1].split("<script")[0])      # 쿠팡 첫 화면에는 없다

    def test_no_code_no_tab(self):
        cards = [c for c in self.cards() if c["id"] != "ali-900"]
        ali_st, st = self.build(cards)
        self.assertEqual(ali_st["codes"], 0)
        self.assertNotIn('data-tab="할인코드"', self.page("ali/index.html"))
        page = self.page("ali/c/code.html")                                        # 코드가 없는 날에도 넣는 방법·안 되는 코드가 있어 페이지는 그대로 둔다
        self.assertIn("지금은 되는 것을 확인한 할인코드가 없습니다", page)
        self.assertNotIn("되는 것만", page.split("<title>")[1].split("</h1>")[0])
        self.assertIn("https://example.com/ali/c/code.html", self.page("sitemap.xml"))
        self.assertFalse(self.exists("ali/data/c/code-1.json"))
        self.assertEqual(st["links"]["broken"], 0)

    def test_share_text_has_the_code_price(self):
        self.build(self.cards())
        text = html.unescape(re.search(r'data-text="([^"]*)"', self.page("ali/p/ali-900.html"))[1])
        self.assertRegex(text, r"^에디파이어 M60 123,568원, 할인코드 넣으면 119,442원 \(\d\d/\d\d 확인\)$")
        self.assertIn("${ownCode(c) ? `, 할인코드 넣으면 ${won(c.code.p)}` : ''}", (b.ROOT / "index.html").read_text(encoding="utf-8"))

    def test_after_sale_comparison(self):
        ali_st, _ = self.build(self.after_sale(self.cards()))
        self.assertFalse(ali_st["sale"]["on"])
        self.assertEqual(set(ali_st["sale"]["n"]), {"same"})
        early = b.datetime.now(b.KST).day <= 7                                       # 월초 며칠은 다음 세일을 말하지 않는다 (deals.next_sale)
        (self.assertNotIn if early else self.assertIn)("다음 알리 세일은", self.page("ali/index.html"))
        self.assertNotIn("다음 알리 세일은", self.page("index.html"))
        same = next(c for c in json.loads(self.page("ali/data/c/electronics-1.json")) if c.get("sale"))
        page = html.unescape(self.page(f"ali/p/{same['id']}.html"))
        self.assertIn(same["sale"]["h"], page)
        self.assertIn(same["sale"]["t"], page)
        self.assertIn("세일 때까지 기다리는 게 나을까요?", page)
        self.assertNotIn('class="cmp', self.page("p/cp-3.html"))                    # 쿠팡 상품에는 없다

    def test_nothing_is_said_about_dearer_products(self):
        """비싸진 상품은 세일 비교·판정·첫 화면 어디에서도 비싸졌다고 말하지 않는다 (숫자와 그래프는 그대로 둔다)."""
        cards = self.after_sale(self.cards())
        c = next(x for x in cards if x["id"] == "ali-100")
        for j, p in enumerate(c["spark"]):
            p["p"] = 40000 if j < len(c["spark"]) - 2 else c["current_best"]        # 세일이 끝나고 두 배 넘게
        c.update(window_min=40000, window_avg=50000, note=json.dumps({**json.loads(c["note"]), "lp": None}))
        k = next(x for x in cards if x["id"] == "cp-7")                             # 평균보다 25% 비싼 쿠팡 상품
        k["spark"] = [dict(p, p=8000 if i < 9 else 10007) for i, p in enumerate(k["spark"])]
        k.update(window_min=8000, window_avg=8000)
        self.build(cards)
        told = re.compile("비싸졌|비싸진|더 비쌈|비쌉니다|보다 비쌈|기다려 보세요|기다려보세요|크게 오른|% 높습니다")
        out = Path(self.dir.name) / "site"
        for f in list(out.rglob("*.html")) + list(out.rglob("*.json")):
            self.assertIsNone(told.search(f.read_text(encoding="utf-8")), f)
        for path, low, avg in (("ali/p/ali-100.html", "40,000원", "50,000원"), ("p/cp-7.html", "8,000원", "8,000원")):
            page = self.page(path)
            self.assertNotIn('class="verdict', page)
            self.assertNotIn('class="cmp', page)
            self.assertNotIn("지금 사도 될까요?", page)
            self.assertIn(f"<tr><th>최근 30일 최저</th><td>{low}</td></tr><tr><th>최근 30일 평균</th><td>{avg}</td></tr>", page)
            self.assertIn(f"평균은 {avg}, 가장 높았던 가격은", page)
        self.assertIn("할인이 잠깐 빠진 값일 수 있습니다", self.page("ali/p/ali-100.html"))     # 값을 확인하라는 안내는 남긴다

    def test_code_box_on_the_first_screen(self):
        """넓은 화면 오른쪽 할인코드 박스: 브랜드마다 하나씩, 관부가세가 붙는 상품과 모르는 브랜드는 빼고 네 개까지."""
        more = [ali(910, "Edifier MR4 모니터 스피커", "가전·전자기기", "스피커", 76159, b="edifier", bn="에디파이어", **self.note),
                ali(911, "QCY GT2 헤드셋", "가전·전자기기", "휴대용 오디오 & 영상", 49842, b="qcy", bn="QCY", **self.note),
                ali(912, "이름 없는 손전등", "조명", "손전등", 45000, **self.note),
                ali(913, "Ulanzi 조명", "조명", "손전등", 300000, b="ulanzi", bn="울란지", **self.note)] + [
                ali(920 + i, f"브랜드{i} 충전기", "가전·전자기기", "충전기", 60000 + i, b=f"brand{i}", bn=f"브랜드{i}", **self.note) for i in range(4)]
        ali_st, st = self.build(self.cards() + more)
        self.assertEqual((ali_st["codes"], st["links"]["broken"], st["links"]["unreached"]), (9, 0, 0))
        hub = self.page("ali/index.html")
        box = re.search(r'<section class="codes" id="codes".*?</section>', hub, re.S)[0]
        ids = re.findall(r'<a href="p/(ali-\d+)\.html" data-detail="\1">', box)
        self.assertEqual((len(ids), len(set(ids))), (4, 4))
        self.assertEqual(sum(i in ("ali-900", "ali-910") for i in ids), 1)                # 에디파이어는 둘 다 코드가 되지만 하나만
        self.assertFalse({"ali-912", "ali-913"} & set(ids))
        self.assertIn('<a href="c/code.html" data-tab="할인코드">9개 모두 보기</a>', box)
        self.assertIn('class="wrap intro two"', hub)
        picks = json.loads(re.search(r'id="catData">(.*?)</script>', hub)[1])["picks"]
        self.assertEqual([c["id"] for c in picks], ids)
        for c in picks:                                                                   # 박스에 적힌 값 = 누르면 뜨는 박스의 값
            self.assertIn(f"<b>{c['code']['p']:,}원</b>", box)
            self.assertIn(f"{c['offers'][0]['base_price']:,}원", box)
            self.assertTrue(b.own_link("알리익스프레스", c["offers"][0]["aff_url"]))
        cp = self.page("index.html")
        self.assertNotIn('id="codes"', cp)
        self.assertIn('class="wrap intro"', cp)

    def test_no_box_without_codes(self):
        self.build([c for c in self.cards() if c["id"] != "ali-900"])
        hub = self.page("ali/index.html")
        self.assertNotIn('id="codes"', hub)
        self.assertNotIn("<!--CODE_BOX-->", hub)
        self.assertNotIn('"picks"', hub)


if __name__ == "__main__":
    unittest.main()
