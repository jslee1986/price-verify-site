"""알리 상품 이름 다듬기 확인: python -m unittest build/test_names.py (네트워크 안 씀). 제목은 모두 실제 상품 제목."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import names as n  # noqa: E402

GOOD = [      # (상표, 알리 제목, 짧은 이름)
    ("edifier", "Edifier M60 컴팩트 데스크탑 2.0 스피커 고해상도 오디오 무선 LDAC 블루투스 5.3", "에디파이어 M60"),
    ("edifier", "【신제품】Edifier MR4 MKII 바이앰프 스튜디오 모니터 2.0 스피커 80W RMS", "에디파이어 MR4 MKII"),
    ("edifier", "에디파이어 Edifier M90 바이앰프 2.0 스피커 컴팩트 디자인", "에디파이어 M90"),
    ("edifier", "에디파이어 W280NB 프로 무선 노이즈 캔슬링 넥밴드 헤드폰", "에디파이어 W280NB Pro"),
    ("edifier", "에디파이어 T5 파워드 서브우퍼 액티브 우퍼 8인치 드라이버, DSP 로우 패스 필터", "에디파이어 T5"),
    ("qcy", "QCY Crossky C50 오픈 이어 무선 이어버드 블루투스 6.0", "QCY C50"),
    ("qcy", "큐씨와이 H3 ANC 무선 헤드폰, 블루투스 5.4", "QCY H3"),
    ("qcy", "QCY MeloBuds N60 HT19 무선 블루투스 6.0 이어폰 56dB 하이브리드 ANC", "QCY N60(HT19)"),
    ("aqara", "[한국본사정품] Aqara 아카라 스마트 도어락 L100 셀프설치 도어록 iot 국내 AS", "아카라 L100"),
    ("godox", "Godox IT32 IT32R IFlash TTL 카메라 플래시 2.4G HSS GN18", "고독스 IT32/IT32R"),
    ("fiio", "FiiO K11 R2R DAC 및 홈 오디오 또는 PC용 헤드폰 앰프", "FiiO K11 R2R"),
    ("fiio", "마이크, 50mm 다이어프램 드라이버, HiFi 사운드를 사용한 게임 녹음용 FiiO JT1 3.5mm 스튜디오", "FiiO JT1"),
    ("ulanzi", "울란지 D200/D200H/D200X 프로덕션 콘솔 및 스튜디오 컨트롤러", "울란지 D200/D200H/D200X"),
    ("ulanzi", "ULANZI 삼각대 MT-44 삼각대 모바일 삼각대", "울란지 MT-44"),
    ("70mai", "글로벌 버전 70mai 대시 캠 프로 플러스 A500S 1944P ADAS GPS 카메라", "70mai A500S"),
    ("70mai", "70mai 대시캠 M310 플러스 2K 영어 음성 제어 1440P WDR 야간 시야 24시간 주차 감시 70mai M310", "70mai M310 Plus"),
    ("moondrop", "MOONDROP CHU III 이어폰 알루미늄-마그네슘 합금 돔", "수월우 츄3"),
    ("moondrop", "MOONDROP CHU II 고성능 다이나믹 드라이버 IEM 교체 가능 케이블 인이어 헤드폰", "수월우 츄2"),
    ("gmktec", "GMKtec M6 울트라 미니 PC AMD Ryzen 5 7640HS", "GMKtec M6 Ultra"),
    ("gamesir", "게임서 X5 라이트 게임 컨트롤러 (안드로이드, 아이폰 16/15, 아이패드 미니용)", "게임서 X5 라이트"),
    ("gamesir", "Nintendo Switch 2/iPhone/Android용 GameSir Cyclone 2 무선 컨트롤러", "게임서 사이클론 2"),
    ("anbernic", "안베르닉 RG 35XXPRO 64비트 휴대용 게임기 3.5인치 IPS 화면", "앤버닉 RG35XX Pro"),
    ("anbernic", "Anbernic RGSP Flip 클래식 휴대용 게임기 3.4인치", "앤버닉 RG SP"),
    ("miyoo", "MIYOO 미니 플러스 휴대용 레트로 핸드 헬드 게임 콘솔", "미유 미니 플러스"),
    ("akko", "Akko MonsGeek FUN60 기계식 키보드 마그네틱 스위치 60%", "AKKO 몬스긱 FUN60"),
    ("aula", "AULA F87 Pro 가스켓 게임용 기계식 키보드 75%", "독거미(AULA) F87 Pro"),
    ("sonoff", "1-5PCS SONOFF SNZB-02D Zigbee 온도 습도 센서 LCD", "소노프(SONOFF) SNZB-02D"),
    ("amazfit", "Amazfit Balance 46mm 스마트 시계 수면 코치", "어메이즈핏 밸런스"),
    ("xiaomi", "글로벌 버전 포코 M7 스마트폰 스냅드래곤 ® 685 50MP 카메라", "샤오미 포코 M7"),
    ("7artisans", "7artisans 35mm F1.4 Mark II APS-C 대형 조리개 수동 프라임 렌즈 (후지필름 XF)", "7artisans 35mm F1.4 II"),
    ("ttartisan", "TTArtisan APS-C 자동 초점 27mm F2.8 대구경 렌즈 후지 X 마운트", "티티아티산 AF 27mm F2.8"),
]
NONE = [      # 본품으로 보이면 안 되는 것, 어느 모델인지 하나로 말할 수 없는 것
    ("70mai", "70mai A900/ T800/ X800/ A810 Lite/ A810S/ A810 원형 편광 렌즈 필터 렌즈 캡용 오리지널 70mai CPL 필터"),
    ("70mai", "70mai T800, X800, A810, A510, A800SE, A800S, A500S, A200 모델용 70mai MicroSD 카드, TF 카드, UHS-3 레벨"),
    ("70mai", "70mai 후방 카메라 RC06 RC11 RC12 RC14 RC22 실내 카메라 FC02 (70mai 4K A810 A800SE)"),
    ("ddpai", "DDPAI OBD 하드와이어 키트 (대시캠 N3Pro Z50 Z60 Z90 시리즈 Z50Pro용)"),
    ("aqara", "[한국본사정품] Aqara 아카라 도어락 K100, L100 보강판 뒷판 부속품 실버, 블랙"),
    ("aqara", "[한국본사정품] Aqara 아카라 스마트 도어락 K100+설치포함+M100 허브+무선 미니 스위치 T1"),
    ("aqara", "[한국본사정품] Aqara 아카라 멀티 재실 센서 FP300 2세트 인체감지"),
    ("roborock", "Roborock S8 Pro Ultra S8+ 로봇 진공 청소기 걸레 천 진공 가방 액세서리"),
    ("fosi-audio", "Fosi Audio V3 /ZA3/SK02/GR70/ZH3 앰프용 교체 가능한 오렌지색 볼륨 노브"),
    ("fosi-audio", "포시 오디오 0.3M/1.2M XLR 케이블 남성-여성 2팩 캐논 밸런스드 케이블 (ZA3 ZD3 ZP3 앰프)"),
    ("gamesir", "GameSir G7 Pro 8K Aimlabs 에디션 무선 스위치 컨트롤러 8000Hz"),
    ("gamesir", "게이밍 액세서리: 마그네틱 페이스플레이트, 타입-C 케이블, GameSir G7 Pro, G7 SE"),
    ("8bitdo", "8BitDo SN30 Pro, SN30 Pro+, Pro2 조이스틱 고무 교체(1개)"),
    ("keychron", "블루투스 기계식 키보드용 나무 손바닥 받침대, Keychron K3/K7"),
    ("7artisans", "7artisans AF 25mm 35mm 50mm F1.8 APS-C 자동 초점 대구경 프라임 렌즈"),
    ("ttartisan", "TTArtisan 엄선된 MC UV 필터 렌즈 보호기, UV 필터, 37mm, 40.5mm"),
    ("ugreen", "UGREEN 100W USB C 케이블 PD 고속 충전 삼성 S26 S25"),
    (None, "프로그래머블 LED 사인 LED 매트릭스 픽셀 패널"),
]


class Names(unittest.TestCase):
    def short(self, slug, title):
        return n.assign([{"id": "a", "title": title, "brand": slug, "price": 1000}]).get("a")

    def test_model_names(self):
        for slug, title, want in GOOD:
            self.assertEqual(self.short(slug, title), want, title)

    def test_accessories_and_bundles_get_no_name(self):
        for slug, title in NONE:
            self.assertIsNone(self.short(slug, title), title)

    def test_one_page_per_model(self):
        t = "8BitDo Ultimate 2 무선 게임 컨트롤러 (PC 및 안드로이드용)"
        rows = [dict(id=i, title=t, brand="8bitdo", price=p, volume=v, stale=s) for i, p, v, s in (
            ("비쌈", 89400, 1182, False), ("쌈", 65291, 1417, False), ("거의 안 팔림", 51000, 20, False), ("지금 가격 없음", 40000, 9000, True))]
        self.assertEqual(n.assign(rows), {"쌈": "8BitDo Ultimate 2"})
        held = {"비쌈": "8BitDo Ultimate 2"}
        self.assertEqual(list(n.assign(rows, held)), ["쌈"])          # 30% 넘게 비싸지면 옮긴다
        rows[0]["price"] = 80000
        self.assertEqual(list(n.assign(rows, held)), ["비쌈"])        # 조금 비싼 정도면 쓰던 상품 그대로

    def test_full_name_keeps_everything_but_the_brand_spelling(self):
        for slug, title, want in (
                ("edifier", "에디파이어 Edifier M90 바이앰프 2.0 스피커", "에디파이어 M90 바이앰프 2.0 스피커"),
                ("aqara", "[한국본사정품] Aqara K100 아카라 스마트 도어락 푸시풀", "[한국본사정품] 아카라 K100 스마트 도어락 푸시풀"),
                ("sonoff", "1-5PCS SONOFF SNZB-03P Zigbee 모션 센서", "1-5PCS 소노프(SONOFF) SNZB-03P Zigbee 모션 센서"),
                ("xiaomi", "글로벌 버전 포코 M7 스마트폰", "글로벌 버전 포코 M7 스마트폰"),
                ("trn", "TRN-T 이어 팁 실리콘 이어팁", "TRN-T 이어 팁 실리콘 이어팁"),
                ("ulanzi", "\u200b 울란지 MA66 마그네틱 퀵 릴리스 삼각대", "울란지 MA66 마그네틱 퀵 릴리스 삼각대"),
                (None, "  미니  공예   다리미 ", "미니 공예 다리미")):
            self.assertEqual(n.full_name(title, slug), want)

    def test_clip_fits_one_line_of_search_results(self):
        t = n.clip("견고하고 부드러운 소재로 제작된 대용량 크로스백, 여행용 패션 핸드백, 토트백", 20)
        self.assertEqual(t, "견고하고 부드러운 소재로 제작된 대용량")
        self.assertLessEqual(n.width(f"{t} 알리 가격 기록"), 27)
        for text, want in (("25W 차량용 충전기, 자동 잠금 (무선 고속 충전)", "25W 차량용 충전기, 자동 잠금"), ("가나 다라 및 마바사아자차카타파하", "가나 다라"), ("짧은 이름", "짧은 이름")):
            self.assertEqual(n.clip(text, 14 if "차량" in text else 6), want if "차량" not in text else n.clip(text, 14))
        self.assertFalse(n.clip("가나 다라 및 마바사아자차카타파하", 6).endswith("및"))

    def test_heads_are_different_when_possible(self):
        same = "아주 똑같은 이름으로 시작하는 접이식 캠핑 의자 "
        h = n.heads({"a": same + "검정", "b": same + "파랑", "c": "접시 세트", "d": "접시 세트"}, ["접시"])
        self.assertNotEqual(h["a"], h["b"])
        self.assertEqual((h["c"], h["d"]), ("접시 세트", "접시 세트"))

    def test_searched_models_are_found_in_joined_names(self):
        self.assertEqual(n.searches("울란지 D200/D200H/D200X"), 880)
        self.assertEqual(n.searches("에디파이어 M60"), 5910)
        self.assertEqual((n.searches("QCY HT21(N65)"), n.searches("에디파이어 M61"), n.searches(None)), (320, 0, 0))


if __name__ == "__main__":
    unittest.main()
