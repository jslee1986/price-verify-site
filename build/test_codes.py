"""할인코드 모음 페이지와 '직접 넣어 본 기록' 확인: python -m unittest build/test_codes.py (네트워크 안 씀)"""
import html
import io
import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site as b  # noqa: E402
import codes  # noqa: E402
import deals  # noqa: E402
from test_nav import CARDS, RATE, ali  # noqa: E402

NOW = datetime.now(b.KST)
DAY = lambda n: (NOW + timedelta(days=n)).strftime("%Y-%m-%d")
TODAY = DAY(0)


def ko(day):
    d = datetime.fromisoformat(day)
    return f"{d.month}월\N{NO-BREAK SPACE}{d.day}일"


class Book(unittest.TestCase):
    """codes.json 읽기"""
    SITE = {"c": "KIPP13", "usd": [123, 13], "need": 169300, "off": 17900, "end": "2027-01-07", "ok": "2027-01-01"}

    def read(self, today="2027-01-02", **kw):
        return codes.read(kw, today)

    def test_good_record(self):
        got = self.read(at="2027-01-01T17:25", site=[self.SITE, dict(self.SITE, c="KIPP04", need=46800, off=5500, usd=[34, 4])],
                        tried={"WOZJN82": "2026-12-28", "KIPP13": "2026-12-28"}, ok={"AF12EDF": "2027-01-01"}, dead={"6DCK9C": "2026-12-28"})
        self.assertEqual([s["c"] for s in got["site"]], ["KIPP04", "KIPP13"])                 # 적은 금액부터
        self.assertEqual(got["tried"], {"WOZJN82": "2026-12-28"})                             # 다시 되는 코드는 '안 되는 코드'에서 뺀다
        self.assertEqual((got["at"], got["ok"], got["dead"]), ("2027-01-01T17:25", {"AF12EDF": "2027-01-01"}, {"6DCK9C": "2026-12-28"}))

    def test_wrong_lines_are_dropped(self):
        bad = [dict(self.SITE, c="<b>"), dict(self.SITE, need="많이"), dict(self.SITE, off=True), dict(self.SITE, off=200000), dict(self.SITE, end="곧"),
               dict(self.SITE, end="2027-01-01"), dict(self.SITE, ok=None), dict(self.SITE, ok="2027-01-03"), "KIPP13", None]
        self.assertEqual(self.read(site=bad)["site"], [])
        self.assertNotIn("usd", self.read(site=[dict(self.SITE, usd=["123", 13])])["site"][0])
        got = self.read(at="어제", tried={"<script>": "2027-01-01", "OK12": "내일", "GOOD12": "2027-01-01"}, ok=["AF12EDF"], dead="6DCK9C")
        self.assertEqual((got["at"], got["tried"], got["ok"], got["dead"]), (None, {"GOOD12": "2027-01-01"}, {}, {}))
        for raw in (None, [], "x", 3):
            self.assertEqual(codes.read(raw, "2027-01-02"), codes.EMPTY)

    def test_old_records_are_not_used(self):
        self.assertEqual(self.read("2027-01-09", site=[dict(self.SITE, end="2027-01-31")])["site"], [])     # 전체 코드는 확인한 지 7일까지
        self.assertEqual(len(self.read("2027-01-08", site=[dict(self.SITE, end="2027-01-31")])["site"]), 1)
        self.assertEqual(self.read("2027-01-16", ok={"AF12EDF": "2027-01-01"})["ok"], {})                    # 상품 코드는 14일까지
        self.assertEqual(self.read("2027-02-01", tried={"WOZJN82": "2027-01-01"})["tried"], {})             # 거절된 코드는 30일까지

    def test_same_code_in_both_lists(self):
        self.assertEqual(self.read(ok={"A123": "2027-01-01"}, dead={"A123": "2027-01-01"})["ok"], {})          # 같은 날이면 안 되는 쪽
        got = self.read(ok={"A123": "2027-01-02"}, dead={"A123": "2027-01-01"})
        self.assertEqual((got["ok"], got["dead"]), ({"A123": "2027-01-02"}, {}))

    def test_file(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            f = Path(d) / "codes.json"
            self.assertIsNone(codes.load(str(f)))
            f.write_text("", encoding="utf-8")                                                       # git show가 실패하면 빈 파일이 남는다
            self.assertIsNone(codes.load(str(f)))
            f.write_text('{"at": null}', encoding="utf-8")
            self.assertEqual(codes.load(str(f)), {"at": None})
            self.assertIsNone(codes.load(None))

    def test_words(self):
        self.assertEqual([codes.when(x) for x in ("2026-12-28T13:16", "2027-01-01T00:05", "2027-01-01T12:00")],
                         ["12월 28일 오후 1시 16분", "1월 1일 오전 12시 5분", "1월 1일 오후 12시"])
        self.assertEqual((codes.about(self.SITE, "need"), codes.about(self.SITE, "off")), ("약 169,000원", "약 17,900원"))
        self.assertEqual(codes.about({"need": 50000}, "need"), "50,000원")


class Page(unittest.TestCase):
    """만든 사이트에서: 되는 코드·안 되는 코드·확인 전 코드·전체 코드"""
    def build(self, book, more=(), **kw):
        note = lambda code, off=4126, need=41250: {"pc": code, "pn": need, "po": off, "pe": DAY(3), "pq": 100}
        cards = json.loads(json.dumps(CARDS)) + [
            ali(900, "Edifier M60 컴팩트 데스크탑 스피커", "가전·전자기기", "스피커", 123568, b="edifier", bn="에디파이어", **note("GOOD1")),
            ali(901, "Edifier MR4 모니터 스피커", "가전·전자기기", "스피커", 42000, b="edifier", bn="에디파이어", **note("GOOD1")),
            ali(902, "ANBERNIC RG35XX Pro 게임기", "가전·전자기기", "게임기", 94000, b="anbernic", bn="앤버닉", **note("BAD1", 1375, 13750)),
            ali(903, "QCY GT2 헤드셋", "가전·전자기기", "휴대용 오디오 & 영상", 49842, b="qcy", bn="QCY", **note("NEW1", 1440, 20570)),
            ali(904, "이름 없는 운동 장갑", "스포츠·레저", "운동", 45000, **note("GOOD2")),
            ali(905, "100% 정품 유명 상표 공구 배터리", "공구", "전동 공구", 12800, **note("GOOD2", 1235, 1230)),
            ali(906, "Lemokey 키보드 큰 것", "컴퓨터·사무", "컴퓨터 주변 장치", 180000)] + list(more)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        out = Path(self.dir.name) / "site"
        with unittest.mock.patch.object(deals, "MIN_ITEMS", 10):
            st = b.build(cards, {}, "https://example.com", out, {}, RATE, book)
        self.page = lambda p: (out / p).read_text(encoding="utf-8")
        self.out = out
        return st

    BOOK = {"at": f"{TODAY}T09:05", "site": [], "tried": {"OLD01": TODAY, "OLD02": TODAY}, "ok": {"GOOD1": TODAY, "GOOD2": TODAY}, "dead": {"BAD1": TODAY}}

    def test_only_what_works(self):
        st = self.build(self.BOOK)
        self.assertEqual((st["links"]["broken"], st["links"]["unreached"], st["buy_links"]["bad"]), (0, 0, 0))
        self.assertEqual(st["ali"]["codes"], 4)                                                     # 900, 901, 903, 904 (안 되는 902와 수상한 905는 빠짐)
        self.assertEqual({k: st["ali"]["code_book"][k] for k in ("checked", "unchecked", "tried", "dead")}, {"checked": 2, "unchecked": ["NEW1"], "tried": 2, "dead": 1})
        page = self.page("ali/c/code.html")
        for f in list(self.out.rglob("*.html")) + [x for x in self.out.rglob("*.json") if x.name not in ("codes.json", "archive.json")]:
            self.assertNotIn("BAD1", f.read_text(encoding="utf-8"), f)                             # 안 되는 코드는 어디에도 안 나온다
        main, later = page.split('<h2 id="item">')[1].split('<h2 id="new">')
        self.assertEqual(re.findall(r'data-copy="(\w+)"', main), ["GOOD1", "GOOD2"])
        self.assertEqual(re.findall(r'data-copy="(\w+)"', later), ["NEW1"])
        self.assertIn(f"{ko(DAY(3))}까지, {ko(TODAY)} 결제 화면에서 확인", main)
        self.assertIn("아직 넣어 보지 못함", later)
        self.assertEqual(re.findall(r"<h3>(.*?)</h3>", main), ["에디파이어 할인코드", "그 밖의 상품 할인코드"])
        self.assertNotIn("정품", page)
        self.assertIn('data-copy="GOOD2"', self.page("ali/p/ali-905.html"))                        # 상품 페이지의 코드는 그대로 둔다
        self.assertEqual(re.findall(r"<li>(OLD\d+)</li>", page), ["OLD01", "OLD02"])
        self.assertNotIn('data-copy="OLD', page)                                                     # 안 되는 코드에는 복사 버튼을 달지 않는다
        self.assertIn("인터넷에 도는 코드 2개를", page)
        self.assertRegex(page, r"<title>\d+월 알리 할인코드, 직접 넣어 보고 되는 것만 \(\d{4}년\) \| PRICE DROP</title>")
        self.assertIn(f'"dateModified": "{TODAY}T09:05:00+09:00"', page)

    def test_money_and_links(self):
        self.build(self.BOOK)
        page = self.page("ali/c/code.html")
        row = re.search(r'<li><a class="it" href="\.\./p/ali-900\.html">.*?</li>', page, re.S)[0]
        self.assertIn('123,568원 <span class="to"><i aria-hidden="true">→</i> <span class="sr">코드 넣으면</span> <b>119,442원</b>', row)
        self.assertIn('href="https://s.click.aliexpress.com/s/ali-900"', row)
        self.assertIn('rel="sponsored nofollow', row)
        self.assertNotIn(codes.TIGHT, row)
        tight = re.search(r'<li><a class="it" href="\.\./p/ali-901\.html">.*?</li>', page, re.S)[0]   # 42,000원: 첫 구매 할인이 붙으면 41,250원이 안 된다
        self.assertIn(codes.TIGHT, tight)
        self.assertLess(page.index("ali-900.html"), page.index("ali-901.html"))                    # 그런 상품은 뒤로
        self.assertIn("41,250원 이상 사면 <b>4,126원</b> 할인", page)

    def test_every_buy_button_is_ours(self):
        self.assertTrue(b.own_link("알리익스프레스", b.ALI_HOME))
        self.build(dict(self.BOOK, site=[{"c": "ANY07", "need": 93600, "off": 9600, "end": DAY(2), "ok": TODAY, "usd": [68, 7]}]))
        page = self.page("ali/c/code.html")
        for tag in re.findall(r'<a [^>]*aliexpress[^>]*>', page):
            self.assertTrue(b.own_link("알리익스프레스", html.unescape(re.search(r'href="([^"]+)"', tag)[1])), tag)
            self.assertRegex(tag, r'data-pid="(home|ali-\d+)" data-slot="code"')

    def test_code_for_any_product(self):
        any_code = [{"c": "ANY07", "need": 93600, "off": 9600, "end": DAY(2), "ok": TODAY, "usd": [68, 7]},
                    {"c": "ANY13", "need": 169300, "off": 17900, "end": DAY(2), "ok": TODAY, "usd": [123, 13]}]
        st = self.build(dict(self.BOOK, site=any_code))
        self.assertEqual((st["ali"]["codes"], st["links"]["broken"]), (4, 0))                      # 할인코드 탭은 상품 코드만 센다
        page = self.page("ali/c/code.html")
        top = page.split('<h2 id="all">')[1].split("<h2 ")[0]
        self.assertEqual(re.findall(r'data-copy="(\w+)"', top), ["ANY07", "ANY13"])
        self.assertIn("약 169,000원 이상 사면 <b>약 17,900원</b> 할인", top)
        self.assertIn(b.ALI_HOME, top)
        self.assertIn("가장 많이 깎이는 것은 <b>ANY13</b>이고", page)
        self.assertNotIn("찾지 못했습니다", page)
        hub = self.page("ali/index.html")
        self.assertIn('<a href="c/code.html">할인코드 2개</a>가 지금 됩니다', hub)
        # 코드가 없던 180,000원 키보드: 상품 페이지에는 나오지만 이 상품으로 확인한 것은 아니라 설명·공유 문구·카드에는 쓰지 않는다
        p = self.page("ali/p/ali-906.html")
        self.assertIn('data-copy="ANY13"', p)
        self.assertIn("코드 넣으면 약 <b>162,100원</b>", p)
        self.assertNotIn("할인코드 넣으면", p)
        cat = self.page("ali/c/computer.html")
        self.assertNotIn("코드 넣으면", cat)
        row = next(c for f in (self.out / "ali/data/c").glob("computer-*.json") for c in json.loads(f.read_text(encoding="utf-8")) if c["id"] == "ali-906")
        self.assertEqual((row["code"]["c"], row["code"]["all"]), ("ANY13", 1))
        self.assertNotIn("data-copy", self.page("ali/p/ali-402.html"))                             # 30,000원 마우스에는 맞는 코드가 없다
        self.assertNotIn("data-copy", self.page("p/cp-7.html"))                                    # 쿠팡 상품에는 없다
        home = self.page("index.html")                                             # 쿠팡 첫 화면과 쿠팡 페이지에서도 할인코드 페이지로 갈 수 있다
        self.assertRegex(home, r'알리에서 쓰는 <a href="ali/c/code\.html">할인코드 \d+개</a>도 지금 됩니다')
        self.assertIn('href="../ali/c/code.html">알리 할인코드</a>', self.page("p/cp-3.html"))

    def test_without_records(self):
        """기록을 전혀 못 받은 날: 되는 코드라고 말하지 않고 '확인 전'으로만 보여 준다. 첫 화면 박스는 전처럼 나온다."""
        st = self.build(None)
        page = self.page("ali/c/code.html")
        self.assertNotIn("되는 것만", page.split("<title>")[1].split("</h1>")[0])
        self.assertNotIn('<h2 id="item">', page)
        self.assertIn("아직 결제 화면에서 확인하지 못했습니다", page)
        self.assertNotIn("dateModified", page)
        self.assertIn('id="codes"', self.page("ali/index.html"))
        self.assertFalse((self.out / "ali/data/codes.json").exists())
        self.assertEqual(st["links"]["broken"], 0)
        self.assertNotIn("알리에서 쓰는", self.page("index.html"))

    def test_first_screen(self):
        self.build(self.BOOK)
        hub = self.page("ali/index.html")
        box = re.search(r'<section class="codes" id="codes".*?</section>', hub, re.S)[0]
        self.assertEqual(re.findall(r'data-detail="(ali-\d+)"', box), ["ali-900"])                  # 확인한 코드만 (QCY는 확인 전, 904는 모르는 상표)
        self.assertIn('<a href="c/code.html">코드만 모아 보기</a>', hub)
        self.assertIn('../../ali/c/code.html">알리 할인코드</a>', self.page("ali/p/ali-906.html"))   # 알리 페이지 바닥 링크
        self.assertIn("../ali/c/code.html\">알리 할인코드</a>", self.page("p/cp-7.html"))      # 쿠팡 페이지 바닥에도 (2027-01-02부터)
        self.assertEqual(json.loads(self.page("ali/data/codes.json")), self.BOOK)                   # 다음에 못 받으면 이것을 쓴다

    def test_nothing_says_dearer(self):
        self.build(self.BOOK)
        self.assertIsNone(re.search("비싸졌|비싸진|최저가", self.page("ali/c/code.html")))


class Main(unittest.TestCase):
    """main(): 받아 온 기록 → 없으면 지금 사이트에 있는 기록"""
    def run_main(self, path, live):
        seen = {}
        asked = []

        def archive(url):
            asked.append(url)
            return live if url.endswith("codes.json") else {}

        def build(cards, arch, site, out, ali_archive=None, rate=None, book=None):
            seen["book"] = book
            return {"buy_links": {"bad": 1, "sample": ["멈춤"], "coupang": 0, "ali": 0}}

        cards = json.loads(json.dumps(CARDS)) * 5
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict(os.environ, {
                "SUPABASE_URL": "https://x", "SUPABASE_KEY": "k", "OUT_DIR": d, "SITE_URL": "https://example.com", "CODES_JSON": path or ""}), \
                unittest.mock.patch.object(b, "fetch_cards", lambda *_: cards), unittest.mock.patch.object(b, "fetch_archive", archive), \
                unittest.mock.patch.object(b.customs, "load_rate", lambda *_: RATE), unittest.mock.patch.object(b, "build", build), \
                redirect_stdout(io.StringIO()) as out:
            os.environ.pop("INPUT_JSON", None)
            b.main()
        return seen["book"], out.getvalue(), asked

    def test_reads_the_file_then_the_live_copy(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "codes.json"
            f.write_text('{"at": "2026-12-28T13:16"}', encoding="utf-8")
            book, said, asked = self.run_main(str(f), {"at": "옛것"})
            self.assertEqual(book, {"at": "2026-12-28T13:16"})
            self.assertFalse(any(u.endswith("codes.json") for u in asked))
            book, said, _ = self.run_main(str(Path(d) / "없음.json"), {"at": "2026-12-27T10:00"})
            self.assertEqual(book, {"at": "2026-12-27T10:00"})
            self.assertIn("::warning::할인코드 확인 기록", said)


if __name__ == "__main__":
    unittest.main()
