"""첫 화면이 스크립트 없이도 읽히는지 확인: python -m unittest build/test_first.py (네트워크 안 씀)"""
import re
import tempfile
import unittest
from pathlib import Path

import test_nav as t
from test_nav import ali, b, card


def body(path: Path) -> str:
    return re.sub(r"(?s)<script.*?</script>", "", path.read_text(encoding="utf-8").split("<body>")[1])


class FirstScreen(unittest.TestCase):
    def test_same_numbers_as_script(self):
        h = (b.ROOT / "index.html").read_text(encoding="utf-8")
        for name, val in (("CATS", b.HUB_CATS), ("PER_CAT", b.HUB_PER), ("MIN_FULL", b.HUB_FULL)):
            self.assertEqual(int(re.search(rf"\b{name}: (\d+)", h)[1]), val)

    def test_products_are_written(self):
        cards = [card(f"cp-{i}", f"양파 {i}호", "식품", 8000 + i * 100, 10000) for i in range(5)]
        cards += [card(f"cp-{i}", f"조용한 상품 {i}", "생활용품", 5000) for i in range(5, 9)]
        cards += [ali(i, f"이어폰 {i}", "가전", "이어폰", 70000 + i, 100000) for i in range(4)]
        with tempfile.TemporaryDirectory() as d:
            b.build(cards, {}, "https://x.kr", Path(d))
            for page, word, off in (("index.html", "양파 0호", "조용한 상품"), ("ali/index.html", "이어폰 0", "양파")):
                h = body(Path(d) / page)
                self.assertIn(word, h)
                self.assertNotIn(off, h)
                self.assertNotIn("불러오는 중", h)
                self.assertEqual(h.count('<article class="card"'), 3)       # 카테고리 하나에서 3개
                self.assertIn('rel="sponsored noopener noreferrer"', h)
                for p in re.findall(r'href="(p/[^"]+)"', h):
                    self.assertTrue((Path(d) / page).parent.joinpath(p).exists(), p)
            h = body(Path(d) / "index.html")
            self.assertIn("5개 모두 이름으로 보기", h)
            self.assertIn("쿠팡 가격 추적", h)

    def test_no_drop_keeps_loading_text(self):
        with tempfile.TemporaryDirectory() as d:
            b.build([card("cp-1", "그대로", "식품", 5000)], {}, "https://x.kr", Path(d))
            h = body(Path(d) / "index.html")
            self.assertIn("가격 기록을 불러오는 중입니다", h)
            self.assertNotIn('class="names"', h)


if __name__ == "__main__":
    unittest.main()
