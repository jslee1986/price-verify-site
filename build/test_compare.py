"""표시 할인과 실제로 내린 값 비교(deals.compare), 코드를 넣고 몇 분 안에 결제하라는 안내."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import codes    # noqa: E402
import deals    # noqa: E402

ON = {"on": True, "start": "2027-01-01"}


def row(i, was, now, lp=100_000, **kw):
    spark = [{"d": f"2026-12-{d}", "p": was} for d in (28, 29, 30, 31)] + [{"d": "2027-01-01", "p": now}]
    return dict({"id": f"ali-{i}", "nm": f"상품 {i}", "brand": f"b{i}", "lp": lp, "now": now, "spark": spark, "sure": True}, **kw)


class Compare(unittest.TestCase):
    def rows(self):
        return [row(i, 40_000, 40_000) for i in range(70)] + [row(i, 40_000, 30_000) for i in range(70, 120)]

    def test_counts(self):
        got = deals.compare(self.rows() + [row(900, 90_000, 60_000)], ON)      # 표시 할인 40%는 세지 않는다
        self.assertEqual((got["n"], got["few"], got["many"]), (120, 70, 50))
        self.assertEqual((len(got["flat"]), len(got["cut"])), (3, 3))
        self.assertEqual(round(got["cut"][0]["real"]), 25)

    def test_edge(self):
        rows = [row(i, 40_000, 38_800) for i in range(60)] + [row(i, 40_000, 38_801) for i in range(60, 120)]
        self.assertEqual(deals.compare(rows, ON)["few"], 60)                   # 딱 3% 내린 것은 '내림'

    def test_too_good(self):
        rows = self.rows()[:70] + [row(i, 90_000, 40_000) for i in range(70, 120)]
        got = deals.compare(rows, ON)
        self.assertEqual((got["many"], got["cut"]), (50, []))                  # 세기는 해도 예로 들지는 않는다

    def test_lowest_of_the_day(self):
        rows = self.rows()
        for r in rows[:70]:                     # 아침에 내렸다가 지금은 세일 전 값: 내린 것으로 세고 예로는 들지 않는다
            r["spark"][-1]["p"] = 30_000
        got = deals.compare(rows, ON)
        self.assertEqual((got["few"], got["many"], got["flat"]), (0, 120, []))

    def test_says_nothing(self):
        self.assertIsNone(deals.compare(self.rows(), None))
        self.assertIsNone(deals.compare(self.rows(), {"on": False, "start": "2027-01-01", "end": "2027-01-07"}))
        self.assertIsNone(deals.compare(self.rows()[:99], ON))

    def test_examples_are_fair(self):
        rows = self.rows()[:110]
        for r in rows[70:]:                     # 세일 바로 전날에만 올려 둔 값과 견주지 않는다
            r["spark"][3]["p"], r["spark"][0]["p"], r["spark"][1]["p"], r["spark"][2]["p"] = 40_000, 30_000, 30_000, 30_000
        self.assertEqual(deals.compare(rows, ON)["cut"], [])
        same = [dict(r, brand="one") for r in self.rows()]
        self.assertEqual(len(deals.compare(same, ON)["cut"]) + len(deals.compare(same, ON)["flat"]), 2)     # 상표마다 하나
        up = [row(i, 40_000, 45_000) for i in range(100)]
        self.assertEqual(deals.compare(up, ON)["flat"], [])                    # 오른 상품은 예로 들지 않는다


class Pay(unittest.TestCase):
    SITE = {"c": "GONS04", "need": 50000, "off": 6000, "end": "2027-01-07", "ok": "2027-01-01"}

    def test_minutes(self):
        book = codes.read({"site": [dict(self.SITE, pay=15), dict(self.SITE, c="KRNY09", need=100000, off=11500, pay="30")]}, "2027-01-02")
        self.assertEqual([s.get("pay") for s in book["site"]], [15, None])
        html = codes.site_list(book["site"], "https://s.click.aliexpress.com/x")
        self.assertEqual(html.count("15분 안에"), 1)
        self.assertEqual(html.count('class="pay"'), 1)
        self.assertIn("15분 안에 결제", deals.site_code_of(book, 60_000)["t"])
        self.assertNotIn("분 안에", deals.site_code_of(book, 110_000)["t"])


if __name__ == "__main__":
    unittest.main()
