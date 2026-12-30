"""첫 화면에서 모든 상품을 볼 수 있는지 확인: python -m unittest build/test_nav.py (네트워크 안 씀)"""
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

RATE = {"usd": 1337.88, "date": "2026-12-26", "src": "customs"}


def cp_link(pid, partner=b.PARTNER_ID):
    return f"https://link.coupang.com/re/AFFSDP?lptag={partner}&pageKey={pid[3:]}&itemId=1&vendorItemId=2&traceid=V0-1"


def buy_link(pid, mall):
    return cp_link(pid) if mall == "쿠팡" else f"https://s.click.aliexpress.com/s/{pid}"


def card(pid, title, cat, price, was=None, mall="쿠팡", **note):
    now = datetime.now(b.KST)
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(9, -1, -1)]
    ps = [was or price] * 9 + [price]
    return {"id": pid, "title": title, "category": cat, "image_url": "https://example.com/a.jpg", "note": json.dumps(note),
            "spark": [{"d": d, "p": p, "v": "v", "q": 1} for d, p in zip(days, ps)], "days_observed": 10, "observed_since": days[0],
            "window_min": min(ps), "window_max": max(ps), "window_avg": round(sum(ps) / 10), "current_best": price,
            "last_checked": now.isoformat(),
            "offers": [{"mall": mall, "base_price": price, "aff_url": buy_link(pid, mall), "is_affiliate": True, "is_fresh": True,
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

    def lists(self, root=""):
        """첫 화면이 읽는 자료: (오늘 내린 상품, 카테고리 정보, {목록 이름: 상품들})"""
        data = self.out / root / "data"
        hub = self.page(root + "index.html")
        info = json.loads(re.search(r'<script type="application/json" id="catData">(.*?)</script>', hub)[1])
        files = {}
        for f in sorted((data / "c").glob("*.json"), key=lambda f: int(f.stem.rsplit("-", 1)[1])):
            files.setdefault(f.stem.rsplit("-", 1)[0], []).extend(json.loads(f.read_text(encoding="utf-8")))
        return json.loads((data / "cards.json").read_text(encoding="utf-8"))["cards"], info, files

    def test_first_screen_has_every_product_with_box_data(self):
        for root, mine in (("", "cp-"), ("ali/", "ali-")):
            cards, info, files = self.lists(root)
            want = {c["id"] for c in CARDS if c["id"].startswith(mine)}
            got = [c["id"] for c in cards] + [c["id"] for cat in info["cats"] if not cat.get("max") for c in files.get(cat["slug"], [])]
            self.assertEqual((len(got), set(got)), (len(want), want))                 # 빠진 것도 두 번 나오는 것도 없음
            for cat in info["cats"]:
                self.assertEqual(len(files.get(cat["slug"], [])), cat["rest"])
                for j, (label, n, left) in enumerate(cat.get("kinds", []), 1):
                    self.assertEqual(len(files.get(f"{cat['slug']}.{j}", [])), left, label)
                    self.assertEqual(n - left, sum(c.get("kind") == label for c in cards), label)
                self.assertEqual(sum(k[1] for k in cat.get("kinds", [])) or cat["n"], cat["n"])
            for c in cards + [c for v in files.values() for c in v]:                  # 박스에 나올 제휴 링크와 관부가세 문구
                self.assertTrue(c["offers"][0]["aff_url"].startswith("https://"))
                self.assertEqual("tax" in c, root == "ali/", c["id"])

    def test_cheap_tab(self):
        """1만원 이하: 다른 카테고리에 있는 상품을 금액으로 다시 모은 것. 페이지, 탭, 목록 파일의 개수가 맞는다."""
        more = [card(f"cp-{7000 + i}", f"싼 상품 {i}", ("식품", "주방용품")[i % 2], 9000 + 100 * i) for i in range(16)]
        with tempfile.TemporaryDirectory() as d:
            self.out = Path(d) / "s"
            b.build(json.loads(json.dumps(more + CARDS)), {}, "https://example.com", self.out, {}, RATE)
            cards, info, files = self.lists()
            every = {c["id"]: c["offers"][0]["base_price"] for c in cards + [c for v in files.values() for c in v]}
            want = {k for k, p in every.items() if p <= 10000}
            self.assertGreaterEqual(len(want), 10)
            row = [c for c in info["cats"] if c.get("max")][0]
            got = {c["id"] for c in files.get(b.CHEAP_SLUG, [])} | {c["id"] for c in cards if c["offers"][0]["base_price"] <= 10000}
            self.assertEqual((got, row["n"], row["max"]), (want, len(want), 10000))
            self.assertEqual(self.page(f"c/{b.CHEAP_SLUG}.html").count('class="mini"'), len(want))
            self.assertIn(f'href="c/{b.CHEAP_SLUG}.html" data-tab="1만원 이하"', self.page("index.html"))
        del self.out
        self.assertFalse([c for c in self.lists()[1]["cats"] if c.get("max")])        # 10개가 안 되면 탭을 만들지 않는다

    def test_home_screen_files(self):
        m = json.loads(self.page("manifest.webmanifest"))
        for i in m["icons"]:
            self.assertTrue((self.out / i["src"].lstrip("/")).is_file(), i["src"])
        for p in ("index.html", "ali/index.html", "jjim/index.html", "c/food.html"):
            self.assertIn('<link rel="manifest" href="/manifest.webmanifest" />', self.page(p), p)
        self.assertIn("data-install-box hidden", self.page("index.html"))

    def test_box_shows_tax_included_price(self):
        _cards, _info, files = self.lists("ali/")
        by = {c["id"]: c["tax"] for v in files.values() for c in v}
        self.assertEqual((by["ali-400"]["s"], by["ali-400"]["sum"]), ("tax", "약 277,900원"))
        self.assertEqual((by["ali-401"]["s"], by["ali-402"]["s"]), ("edge", "free"))

    def test_list_files_are_split(self):
        self.assertEqual(b.LIST_PART, 48)
        many = [ali(5000 + i, f"상품 {i}", "공구", "전동 공구", 30000 + i) for i in range(100)]
        with tempfile.TemporaryDirectory() as d:
            b.build(json.loads(json.dumps(many + CARDS)), {}, "https://example.com", Path(d) / "s", {}, RATE)
            sizes = [len(json.loads((Path(d) / "s" / "ali" / "data" / "c" / f"tools-{n}.json").read_text(encoding="utf-8"))) for n in (1, 2, 3)]
            self.assertFalse((Path(d) / "s" / "ali" / "data" / "c" / "tools-4.json").exists())
        self.assertEqual(sizes, [48, 48, 4])

    def test_first_screen_tabs(self):
        hub, root = self.page("ali/index.html"), self.page("index.html")
        self.assertIn('href="c/electronics.html" data-tab="가전·전자기기"', hub)
        self.assertIn('href="c/food.html" data-tab="식품"', root)
        self.assertIn("누르면 관부가세까지 더한 예상 금액이 나와요", hub)
        self.assertNotRegex(hub + root, r"<!--(HUB|CAT|SECTION)_")
        self.assertFalse((self.out / "ali" / "tax.html").exists())                    # 따로 만드는 페이지 없이 첫 화면 박스로

    def test_category_page_has_everything_once(self):
        p = self.page("ali/c/electronics.html")
        self.assertEqual(sorted(re.findall(r'href="\.\./p/(ali-\d+)\.html"', p)), sorted(c["id"] for c in CARDS if c["category"] == "가전·전자기기"))
        self.assertEqual(re.findall(r'<h2 id="s\d">(.*?) <span>(.*?)</span>', p),
                         [("오늘 내린 상품", "3개"), ("카메라·렌즈·촬영 용품", "11개"), ("이어폰·휴대용 오디오", "9개"), ("그 밖의 상품", "9개")])
        self.assertNotIn("사냥", p)
        self.assertEqual(self.page("c/kitchen.html").count('class="mini"'), 15)

    def test_short_record_shows_no_verdict_at_all(self):
        """기록이 7일보다 짧으면 '아직 판정하지 않습니다' 같은 말도, 값이 '-'인 줄도 두지 않는다."""
        c = json.loads(json.dumps(CARDS[3]))
        c.update(spark=c["spark"][-4:], days_observed=4)
        self.assertEqual(b.verdict(c, 10003), ("", ""))
        page = b.product_page(b.slim(c), b.slim(c)["offers"][0], None, [], "https://example.com", "", False)
        for gone in ("판정하지 않", 'class="verdict', "<td>-</td>", "지금 사도 될까요?", "최근 30일 평균</th>"):
            self.assertNotIn(gone, page)
        hub = (b.ROOT / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("판정하지 않", hub)
        self.assertIn('class="verdict', self.page("p/cp-3.html"))                 # 10일치 기록이 있으면 판정이 나온다

    def test_flat_price_is_not_called_cheap(self):
        p = self.page("ali/p/ali-402.html")
        self.assertIn("기록하는 동안 가격이 그대로입니다", p)
        self.assertIn("기록하는 동안 30,000원 그대로였습니다", p)
        self.assertNotIn("지금 쌈", p)
        self.assertIn("지금 쌈", self.page("ali/p/ali-100.html"))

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

    KAKAO = {"index.html": ["top", "list"], "ali/index.html": ["top", "list"], "p/cp-1.html": ["product"], "ali/p/ali-100.html": ["product"],
             "c/kitchen.html": ["category"], "ali/c/electronics.html": ["category"], "ali/b/ttartisan.html": ["category"]}

    def test_kakao_button_on_every_kind_of_page(self):
        self.assertRegex(b.KAKAO_ROOM, r"^https://open\.kakao\.com/o/\w+$")
        for path, slots in self.KAKAO.items():
            p = self.page(path)
            self.assertEqual(re.findall(r'class="kko" href="(.*?)" target="_blank" rel="nofollow noopener" data-kakao="(\w+)"', p),
                             [(b.KAKAO_ROOM, s) for s in slots], path)
            self.assertIn("kakao_join", p)                                            # 누른 횟수가 애널리틱스에 남는다
        # 카테고리 페이지에서는 '오늘 내린 상품' 바로 뒤, 나머지 목록 앞
        p = self.page("ali/c/electronics.html")
        self.assertLess(p.index('id="s1"'), p.index('class="kko-box"'))
        self.assertLess(p.index('class="kko-box"'), p.index('id="s2"'))

    def test_kakao_button_can_be_turned_off(self):
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(b, "KAKAO_ROOM", ""):
            b.build(json.loads(json.dumps(CARDS)), {}, "https://example.com", Path(d) / "s", {}, RATE)
            for path in self.KAKAO:
                self.assertNotIn('class="kko', (Path(d) / "s" / path).read_text(encoding="utf-8"), path)

    def test_only_own_affiliate_links_pass(self):
        ok = cp_link("cp-1")
        for url in (ok, ok.replace("AFFSDP", "AFFTDP")):
            self.assertTrue(b.own_link("쿠팡", url), url)
        for url in (cp_link("cp-1", "AF1234567"), ok.replace("&pageKey", "&lptag=AF1234567&pageKey"), ok.replace("lptag=AF8331009&", ""),
                    ok.replace("https:", "http:"), "https://www.coupang.com/vp/products/1", "https://link.coupang.com/a/abc",
                    "https://link.coupang.com.evil.com/re/AFFSDP?lptag=AF8331009", "https://s.click.aliexpress.com/s/x1", "", None):
            self.assertFalse(b.own_link("쿠팡", url), url)
        self.assertTrue(b.own_link("알리익스프레스", "https://s.click.aliexpress.com/s/x1"))
        for url in ("https://ko.aliexpress.com/item/1.html", "http://s.click.aliexpress.com/s/x1", "https://s.click.aliexpress.com/", ok, None):
            self.assertFalse(b.own_link("알리익스프레스", url), url)

    def test_someone_elses_link_never_reaches_the_site(self):
        cards = json.loads(json.dumps(CARDS))
        cards[0]["offers"][0]["aff_url"] = cp_link("cp-0", "AF1234567")
        cards[31]["offers"][0]["aff_url"] = "https://ko.aliexpress.com/item/101.html"
        gone = json.loads(json.dumps(cards[1]))                       # 지난 기록에 남아 있던 남의 링크도 거른다
        gone.update(id="cp-900", last_seen=datetime.now(b.KST).strftime("%Y-%m-%d"))
        gone["offers"][0]["aff_url"] = "https://www.coupang.com/vp/products/900"
        self.assertEqual(b.foreign_links(cards), {"쿠팡": (["cp-0"], 30), "알리익스프레스": ([cards[31]["id"]], 35)})
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "site"
            st = b.build(cards, {"items": {"cp-900": gone}}, "https://example.com", out, {}, RATE)
            self.assertFalse((out / "p" / "cp-0.html").exists() or (out / "p" / "cp-900.html").exists())
            self.assertFalse((out / "ali" / "p" / f"{cards[31]['id']}.html").exists())
            self.assertEqual((st["fresh"], st["ali"]["fresh"], st["buy_links"]["bad"]), (29, 34, 0), st["buy_links"])
            text = "".join(f.read_text(encoding="utf-8") for f in out.rglob("*") if f.suffix in (".html", ".json"))
            self.assertFalse(re.search(r"AF1234567|www\.coupang\.com|ko\.aliexpress\.com", text))

    def test_every_buy_button_is_an_own_link(self):
        self.assertEqual(self.st["buy_links"]["bad"], 0, self.st["buy_links"])
        self.assertGreaterEqual(self.st["buy_links"]["coupang"], 30)
        self.assertGreaterEqual(self.st["buy_links"]["ali"], 35)
        for f in list((self.out / "p").glob("*.html")) + list((self.out / "ali" / "p").glob("*.html")):
            btn = re.search(r'<a class="btn" href="([^"]+)"', f.read_text(encoding="utf-8"))
            self.assertTrue(b.own_link("알리익스프레스" if "ali" in f.parts else "쿠팡", b.html.unescape(btn[1])), f.name)

    def test_checker_notices_a_foreign_link(self):
        for bad in ('<a class="btn" href="https://www.coupang.com/vp/products/1">', '<a href="https://ko.aliexpress.com/item/1.html">',
                    '{"aff_url": "https://link.coupang.com/re/AFFSDP?lptag=AF1234567&amp;pageKey=1"}', '{"url":"https://coupa.ng/abc"}'):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "x.html").write_text(f'<a href="{b.html.escape(cp_link("cp-1"))}">' + bad, encoding="utf-8")
                got = b.check_buy_links(Path(d))
                self.assertEqual((got["bad"], got["coupang"]), (1, 1), bad)

    def _run_main(self, cards):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "in.json", Path(d) / "site"
            src.write_text(json.dumps(cards), encoding="utf-8")
            env = {"INPUT_JSON": str(src), "OUT_DIR": str(out), "SITE_URL": "https://example.com", "GITHUB_STEP_SUMMARY": ""}
            with unittest.mock.patch.dict(b.os.environ, env), unittest.mock.patch("builtins.print") as said:
                return b.main(), " ".join(str(c.args[0]) for c in said.call_args_list), out.exists()

    def test_publishing_stops_when_many_links_are_foreign(self):
        cards = json.loads(json.dumps(CARDS))
        for c in cards[:11]:
            c["offers"][0]["aff_url"] = cp_link(c["id"], "AF1234567")
        code, said, built = self._run_main(cards)
        self.assertEqual((code, built), (1, False))
        self.assertIn("배포를 멈춥니다", said)
        code, said, _ = self._run_main(json.loads(json.dumps(CARDS))[:1] + cards[11:] + [dict(cards[0], id="cp-901")])
        self.assertEqual(code, 0)                                     # 한 개뿐이면 그 상품만 빼고 올린다
        self.assertIn("cp-901", said)

    def test_publishing_stops_when_a_foreign_link_slips_in(self):
        real = b.product_page
        with unittest.mock.patch.object(b, "product_page", lambda *a, **k: real(*a, **k) + '<a href="https://www.coupang.com/">쿠팡</a>'):
            code, said, _ = self._run_main(CARDS)
        self.assertEqual(code, 1)
        self.assertIn("본인 제휴링크가 아닌 링크", said)

    def test_first_screen_uses_the_same_partner_number(self):
        page = self.page("index.html")
        self.assertIn(f"PARTNER_ID: '{b.PARTNER_ID}'", page)
        self.assertIn("ownLink(o.aff_url)", page)

    def test_share_button_on_every_product_page(self):
        today = datetime.now(b.KST).strftime("%m/%d")
        for base, root in (("", "../"), ("ali/", "../../")):
            pages = list((self.out / base / "p").glob("*.html"))
            self.assertGreaterEqual(len(pages), 30)
            for f in pages:
                h = f.read_text(encoding="utf-8")
                self.assertEqual(h.count("data-share="), 1, f.name)
                self.assertIn(f'data-share="{f.stem}.html?s"', h)
                self.assertRegex(h, r'data-text="[^"]+ [\d,]+원[^"]*\(' + today + r' 확인\)"')
                self.assertIn(f'src="{root}assets/share.js"', h)
                self.assertNotIn("og:url", h)              # 카톡 미리보기가 공유 주소(?s)로 뜨게
        self.assertIn('src="assets/share.js"', self.page("index.html"))
        self.assertIn('src="../assets/share.js"', self.page("ali/index.html"))
        self.assertTrue((self.out / "assets" / "share.js").is_file())

    def test_saved_product_can_be_read_again(self):
        """찜: 하트가 있는 상품은 모두 지금 가격을 읽는 파일(data/p)이 있고 값이 같다."""
        for base in ("", "ali/"):
            seen = 0
            for f in (self.out / base / "p").glob("*.html"):
                m = re.search(r'class="heart" type="button" data-save="(.*?)" data-p="(\d+)"', f.read_text(encoding="utf-8"))
                now = self.out / base / "data" / "p" / f"{f.stem}.json"
                self.assertEqual(bool(m), now.is_file(), f.name)
                if m:
                    x = json.loads(now.read_text(encoding="utf-8"))
                    self.assertEqual((str(x["id"]), x["offers"][0]["base_price"]), (m[1], int(m[2])))
                    seen += 1
            self.assertGreaterEqual(seen, 30)
        for p, href in (("index.html", "jjim/"), ("ali/index.html", "../jjim/"), ("jjim/index.html", "../jjim/")):
            self.assertRegex(self.page(p), f'<a href="{href}"[^>]*>찜<span class="cnt" data-jjim-count hidden>')
        j = self.page("jjim/index.html")
        self.assertIn('content="noindex,follow"', j)
        self.assertIn(b.e(b.COUPANG.disclose), j)
        self.assertIn(b.e(b.ALI.disclose), j)
        self.assertNotIn("/jjim/", self.page("sitemap.xml"))

    def test_share_text(self):
        c = card("cp-1", "아주  긴 이름 " * 12, "식품", 9000)
        o = c["offers"][0]
        day = datetime.now(b.KST).strftime("%m/%d")
        name, text = b.share_text(c, o, {"pct": 15, "basis": "최근 30일 평균가 대비"}, None, False)
        self.assertTrue(len(name) <= 40 and name.endswith("…") and "  " not in name, name)
        self.assertEqual(text, f"{name} 9,000원, 최근 30일 평균가 대비 -15% ({day} 확인)")
        self.assertIn("9,000원 + 관부가세 (", b.share_text(c, o, None, {"s": "tax"}, False)[1])
        for old, offer in ((True, o), (False, dict(o, checked_at=None))):      # 지난 가격이거나 확인 시각을 모르면 가격을 적지 않는다
            self.assertEqual(b.share_text(c, offer, None, None, old)[1], f"{name} 가격 기록")

    def test_short_addresses_are_counted(self):
        for text in (self.page("index.html"), self.page("p/cp-1.html")):
            for key, src in (("t", "telegram"), ("k", "kakao"), ("s", "share")):
                self.assertRegex(text, rf"{key}: ?'{src}'")
            self.assertIn("[tks]", text)

    def test_about_page_leads_home(self):
        self.assertIn('<a class="logo" href="./">', self.page("about.html"))


class Unsure(unittest.TestCase):
    """알리 자료가 실제와 다른 값을 준 상품은 사이트에서 빠지거나 안내가 붙는다 (2026-12-27에 실제로 있던 경우들)."""
    def make(self, archive=None, more=()):
        pad = "8BitDo Ultimate 2 무선 게임 컨트롤러"
        cards = json.loads(json.dumps(CARDS)) + [
            ali(901, pad, "가전·전자기기", "게임 및 액세서리", 686400, b="8bitdo", bn="8BitDo", lp=686400),
            ali(902, pad, "가전·전자기기", "게임 및 액세서리", 65291, b="8bitdo", bn="8BitDo", lp=74110),
            ali(903, pad, "가전·전자기기", "게임 및 액세서리", 70200, b="8bitdo", bn="8BitDo", lp=80000),
            ali(910, "8BitDo SN30 Pro 무선 블루투스 게임패드", "가전·전자기기", "게임 및 액세서리", 151400, 54500, b="8bitdo", bn="8BitDo", lp=151400),
            ali(920, "글로벌 버전 샤오미 레드미 17 스마트폰", "휴대폰", "이동 전화", 849600, b="xiaomi", bn="샤오미", lp=849600, sd="2026-12-27"),
            ali(921, "GMKtec G3S 미니 PC 인텔 N95", "컴퓨터·사무", "노트북", 262800, b="gmktec", bn="GMKtec", lp=525471, sd="2026-12-27", sf="CN", fee=0),
            ali(922, "GMKtec K8 Plus 미니 PC AMD R7", "컴퓨터·사무", "노트북", 617200, b="gmktec", bn="GMKtec", lp=771500)] + list(more)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        out = Path(d.name) / "site"
        return b.build(cards, {}, "https://example.com", out, archive or {}, RATE), out

    def test_wrong_prices_are_left_out(self):
        st, out = self.make()
        self.assertEqual(st["ali"]["unsure"], {"far": ["ali-901"], "ship": ["ali-920"]})
        self.assertEqual([(out / f"ali/p/ali-{i}.html").exists() for i in (901, 920, 902, 903, 910, 921, 922)], [False] * 2 + [True] * 5)
        text = "".join(f.read_text(encoding="utf-8") for f in (out / "ali").rglob("*") if f.suffix in (".html", ".json"))
        self.assertFalse(any(x in text for x in ("686,400", "686400", "849,600", "849600")))
        self.assertIn("<title>8BitDo Ultimate 2 알리 가격 변동 기록 | PRICE DROP</title>", (out / "ali/p/ali-902.html").read_text(encoding="utf-8"))
        self.assertEqual((st["links"]["broken"], st["links"]["unreached"]), (0, 0))

    def test_sudden_rise_gets_a_note(self):
        _st, out = self.make()
        note = "할인이 잠깐 빠진 값일 수 있습니다. 알리 화면에서 지금 가격을 확인해 주세요."
        have = [f.relative_to(out / "ali").as_posix() for f in (out / "ali").rglob("*") if f.suffix in (".html", ".json") and note in f.read_text(encoding="utf-8")]
        self.assertIn("p/ali-910.html", have)
        self.assertTrue(any(x.startswith("data/c/electronics") for x in have), have)
        self.assertEqual([x for x in have if x.startswith("p/")], ["p/ali-910.html"])
        self.assertIn("c.warn", (out / "ali/index.html").read_text(encoding="utf-8"))

    def test_last_good_record_stays(self):
        old = ali(901, "8BitDo Ultimate 2 무선 게임 컨트롤러", "가전·전자기기", "게임 및 액세서리", 60457, b="8bitdo", bn="8BitDo", lp=68483)
        old.update(list_price=68483, brand="8bitdo", last_seen=(datetime.now(b.KST) - timedelta(days=1)).strftime("%Y-%m-%d"))
        page = (self.make({"items": {"ali-901": old}})[1] / "ali/p/ali-901.html").read_text(encoding="utf-8")
        self.assertIn("마지막으로 확인한 가격", page)
        self.assertIn("60,457원", page)
        self.assertNotIn("686,400", page)

    def test_rule_is_ignored_when_too_many_match(self):
        many = [ali(1000 + i, f"노트북 {i}", "컴퓨터·사무", "노트북", 300000 + i, sd="2026-12-27") for i in range(30)]
        st, out = self.make(more=many)
        self.assertEqual(st["ali"]["unsure"]["ship"], [])
        self.assertTrue((out / "ali/p/ali-1000.html").exists())


if __name__ == "__main__":
    unittest.main()
