"""관부가세 계산 확인: python -m unittest build/test_customs.py (네트워크 안 씀)"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import customs as cu  # noqa: E402

RATE = {"usd": 1337.88, "date": "2026-12-26"}


def est(price, sub="", title="", cat="가전·전자기기", **k):
    return cu.estimate(price, RATE, category=cat, sub=sub, title=title, **k)


class Customs(unittest.TestCase):
    def test_same_as_customs_office_page(self):
        # 관세청 예상세액 조회 화면에서 300,000원으로 확인한 값: 8% → 56,400원, 0% → 30,000원, 13% → 72,900원
        lens = est(300000, "사진기 & 사진", "풀프레임 카메라 렌즈")
        self.assertEqual((lens["duty"], lens["vat"], lens["total"]), (24000, 32400, 356400))
        self.assertEqual(est(300000, "노트북", "노트북")["total"], 330000)
        self.assertEqual(est(300000, "어린이 의류", "패딩", cat="유아·아동")["total"], 372900)
        self.assertEqual(cu.limit_won(RATE), "200,682원")

    def test_free_edge_tax_by_price(self):
        self.assertEqual([est(p, "이동 전화", "폰")["s"] for p in (24300, 194000, 199000, 206000, 207000)],
                         ["free", "free", "edge", "edge", "tax"])
        # 미국 발송은 품목에 따라 150달러 또는 200달러라, 그 사이는 '갈릴 수 있음'
        self.assertEqual([est(p, "노트북", "x", ship_from="US")["s"] for p in (190000, 230000, 280000)], ["free", "edge", "tax"])
        us = est(230000, "노트북", "x", ship_from="US")
        self.assertIn("200달러까지", cu.sentence(us, RATE))
        self.assertIn("200달러까지", cu.answer(us, RATE))
        self.assertNotIn("환율에 따라 관부가세", cu.sentence(us, RATE))

    def test_shipped_from_korea_has_no_tax(self):
        self.assertEqual(est(543400, title="[한국본사정품] 도어락"), {"s": "kr"})
        self.assertEqual(est(543400, title="도어락", ship_from="KR"), {"s": "kr"})
        self.assertEqual(est(543400, "이동 전화", "[한국본사정품] 폰", ship_from="CN")["s"], "tax")   # API가 알려 준 나라가 먼저

    def test_shipping_fee_is_taxed_but_not_counted_for_the_limit(self):
        self.assertEqual(est(193000, "노트북", "x", fee=20000)["s"], "free")
        self.assertEqual(est(300000, "노트북", "x", fee=10000)["total"], 341000)

    def test_came_down_below_the_limit(self):
        t = est(179106, "노트북", "x", past_max=228200)
        self.assertEqual((t["s"], t["from"]), ("free", 228200))
        self.assertEqual(cu.card_text(t), "세금 없는 가격으로 내려옴")
        self.assertNotIn("from", est(179106, "노트북", "x", past_max=203000))

    def test_words_say_what_the_rules_say(self):
        free, tax, edge = est(24300, "노트북", "x"), est(344600, "사진기 & 사진", "렌즈", fee=0), est(199000, "노트북", "x")
        for word in ("내가 쓸 물건", "150달러(지금 환율로 200,682원) 이하", "같은 판매자에게 같은 날", "한 운송장으로 같이"):
            self.assertIn(word, cu.answer(free, RATE))
        self.assertIn("전체 금액에 세금", cu.answer(tax, RATE))
        self.assertIn("통관 방식(특송·우편)", cu.answer(tax, RATE))
        self.assertIn("관세 8% 약 27,600원 + 부가세 10% 약 37,200원", cu.sentence(tax, RATE))
        self.assertEqual(cu.total_text(tax), "약 409,400원")
        self.assertIn("통관하는 날 환율에 따라", cu.sentence(edge, RATE))

    def test_duty_by_name(self):
        for want, sub, title in (
            ((0, 0), "휴대용 오디오 & 영상", "MOONDROP 이어폰"), ((0, 8), "휴대용 오디오 & 영상", "TOPPING 데스크탑 DAC"),
            ((0, 8), "휴대용 오디오 & 영상", "오디오 인터페이스 2입력"), ((0, 0), "홈 오디오 & 비디오 장비", "파워 앰프 140W"),
            ((0, 8), "사진기 & 사진", "ZHIYUN 카메라 짐벌"), ((0, 0), "자동차 전자 제품", "70mai 대시캠 T800"),
            ((8, 8), "사진기 & 사진", "휴대폰 카메라용 어안렌즈"), ((8, 8), "사진기 & 사진", "7artisans 75mm F1.4 풀프레임"),
            ((0, 0), "사진기 & 사진", "액션캠 5K 초광각 렌즈"),
            ((8, 8), "사진기 & 사진", "FIVERAY M60 RGB 조명"), ((0, 8), "컴퓨터 부품", "CPU 쿨러"),
            ((0, 0), "컴퓨터 주변 장치", "27인치 모니터"), ((8, 8), "컴퓨터 주변 장치", "모니터 암"), ((8, 8), "3D 프린트", "3D 프린터"),
            ((0, 8), "액세서리 및 용품", "처음 보는 물건"),
            ((0, 0), "컴퓨터 부품", "Netac DDR4 메모리 32GB"), ((0, 0), "컴퓨터 주변 장치", "Keychron K2 HE 키보드 PBT 키캡"),
            ((0, 0), "휴대용 오디오 & 영상", "FiiO M21 안드로이드 음악 플레이어 DAC 내장"), ((0, 0), "홈 오디오 & 비디오 장비", "SMSL AL400 파워 앰프 DAC 칩"),
            ((0, 8), "휴대용 오디오 & 영상", "포시 오디오 K7 헤드폰 앰프, 플래너형 헤드폰, 하이파이 DAC"),
            ((0, 0), "게임 및 액세서리", "RG 476H 레트로 게임 콘솔")):
            self.assertEqual(cu.duty("가전·전자기기", sub, title), want, title)
        self.assertEqual(cu.duty("스포츠·레저", "자전거", "시마노 구동계"), (8, 8))
        self.assertEqual(cu.duty("스포츠·레저", "캠핑 & 하이킹", "네이처하이크 2인용 텐트"), (13, 13))
        self.assertEqual(cu.duty("스포츠·레저", "캠핑 & 하이킹", "침낭"), (8, 8))
        self.assertEqual(cu.duty("완구·취미", "원격 제어", "카메라 드론"), (0, 0))
        self.assertEqual(cu.duty("완구·취미", "플레이 차량 및 모델", "RC카"), (0, 8))
        self.assertEqual(cu.duty("유아·아동", "유모차 및 액세서리", "접이식 유모차"), (5, 5))
        self.assertEqual(cu.duty("", "", ""), (8, 8))

    def test_reads_rate_from_page(self):
        self.assertEqual(cu.parse_rate('xList["KRW"] = "1.0"; xList["USD"] = "1337.88";'), 1337.88)
        self.assertIsNone(cu.parse_rate("점검 중입니다"))
        self.assertIsNone(cu.parse_rate('xList["USD"] = "0"'))

    def test_rate_falls_back_step_by_step(self):
        page = 'xList["USD"] = "1340.5";'
        avg = '{"rates": {"2026-12-21": {"KRW": 1330}, "2026-12-22": {"KRW": 1340}}}'
        asked = []

        def get(url, wait, customs=None, market=None):
            asked.append(url)
            body = customs if "customs.go.kr" in url else market
            if body is None:
                raise TimeoutError("timed out")
            return body
        day = date(2026, 12, 29)                                       # 화요일. 그 주는 12/27(일)부터
        self.assertEqual(cu.load_rate(None, day, lambda u, w: get(u, w, customs=page)), {"usd": 1340.5, "date": "2026-12-29", "src": "customs"})
        same_week = {"usd": 1335.0, "date": "2026-12-27", "src": "customs"}
        self.assertEqual(cu.load_rate(same_week, day, lambda u, w: get(u, w, market=avg)), same_week)
        old = {"usd": 1300.0, "date": "2026-12-26", "src": "customs"}   # 지난주 값
        asked.clear()
        self.assertEqual(cu.load_rate(old, day, lambda u, w: get(u, w, market=avg)), {"usd": 1335.0, "date": "2026-12-29", "src": "avg"})
        self.assertTrue(asked[-1].endswith("2026-12-21..2026-12-25?base=USD&symbols=KRW"))
        self.assertEqual(cu.load_rate(old, day, get), old)
        self.assertEqual(cu.load_rate({"usd": "x"}, day, get), cu.DEFAULT)
        self.assertIn("지난주 평균 환율", cu.rate_note({"usd": 1335.0, "date": "2026-12-29", "src": "avg"}))


if __name__ == "__main__":
    unittest.main()
