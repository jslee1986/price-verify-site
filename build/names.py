"""알리 상품 이름 다듬기.

알리 제목은 "Edifier M60 컴팩트 데스크탑 2.0 스피커 고해상도…"처럼 길고 번역투라 두 가지가 문제였다.
  - 사람들은 "에디파이어 M60"으로 찾는데 제목에 한글 상표가 없는 상품이 많다.
  - 보통 73자라 검색 결과에서 뒷부분의 '가격 기록'이 잘려 안 보인다.
그래서 '상표 + 모델명'을 뽑아 페이지 제목에 쓴다. 원래 제목은 페이지 안에 그대로 보여 준다.

원칙: 틀린 이름보다 이름 없는 쪽이 낫다.
  - 상표마다 확실한 모델 형식(정규식)만 인정한다. 안 맞으면 짧은 이름을 붙이지 않고 원래 제목을 줄여서 쓴다.
  - 부속품·교체품·여러 대 묶음·한정판은 본품으로 보이면 안 되므로 뺀다.
  - 한 상품에 모델이 여럿이면(옵션) 다 적는다. 가격이 어느 옵션 것인지 모르는데 하나만 적으면 틀릴 수 있다.
  - 같은 모델을 파는 상품이 여럿이면 하나만 짧은 이름을 갖는다(제목이 겹치지 않게). 많이 팔린 것들 가운데 가장 싼 것.
"""
from __future__ import annotations

import re
from collections import Counter

HAN = "가-힣"
# 모델 뒤에 붙는 말. 한글로 번역돼 있으면 영문으로 맞춘다("G7 프로" = "G7 Pro")
SUFFIX_KO = {"프로": "Pro", "플러스": "Plus", "맥스": "Max", "울트라": "Ultra", "라이트": "Lite", "네오": "Neo", "마스터": "Master"}
SUF = r"(?:[ -]?(?:(?:Pro|Plus|Max|Ultra|Lite|Neo|Nano|Master|MKII|MK2|Mark ?II|SE|II|III)(?![A-Za-z0-9])\+?|(?:프로|플러스|맥스|울트라|라이트|네오|마스터)(?![가-힣])))*"

# 이 말이 있으면 본품이 아니다. '교체 가능한 케이블', '후지필름 마운트', 'XLR 입력'처럼 본품 설명에 나오는 말은 걸리지 않게 좁혀 적는다
ACCESSORY = re.compile(
    r"교체(?! ?(?:가능|형))|앰프용|예비 ?부품|부속품|부품용|수리|보강판|소모품|액세서리|먼지 ?봉투|먼지 ?커버|걸레|브러시|스트랩|이어 ?팁|귀마개|파우치|(?<!후지)필름|키캡 세트"
    r"|(?:렌즈|UV|ND|CPL|HEPA|보호|이어폰|전원|확산|젤|컬러) ?필터|손목 ?받침|손바닥|팜레스트|메모리 ?카드|micro ?sd|하드와이어|obd|후방 카메라 rc|렌즈 캡|핫슈"
    r"|(?:업그레이드|이어폰|키보드|XLR|밸런스드|에비에이터) 케이블|전원 ?공급 ?(?:장치|플러그)|전원 ?어댑터|어댑터 전원|노즐|전용 연결|여행 케이스|보관함|이어폰 상자"
    r"|럭키백|트레져|번들|디퓨저|소프트박스|스위치 \d+개", re.I)
# 여러 대 묶음·설치 포함·한정판은 그 모델의 보통 가격이 아니다
BUNDLE = re.compile(r"(?<![\d-])[2-9]\s?(?:세트|팩|pcs|개 세트)|설치 ?포함|패키지|에디션|한정판|\bedition\b|콜라보|하츠네|스타레일", re.I)


class Brand:
    """label = 제목에 쓰는 이름(사람들이 찾는 표기), alias = 알리 제목에 나오는 표기들, model = 인정하는 모델 형식,
    line = 상표처럼 쓰이지만 바꿔 적으면 안 되는 하위 상표(샤오미의 포코)"""
    def __init__(self, label: str, alias: str, model: str = "", many: bool = False, fix=None, same: str = "", line: str = ""):
        self.label, self.many, self.fix = label, many, fix      # many: 한 상품에 모델이 여럿일 수 있음
        self.same = re.compile(same) if same else None           # same: 같은 물건의 다른 모델 번호 꼴 (QCY 'N60'과 'HT19')
        def word(text: str):
            any_of = "|".join(re.escape(a.strip()).replace(r"\ ", r"[ -]?") for a in text.split(",") if a.strip())
            return re.compile(rf"(?<![A-Za-z0-9{HAN}])(?:{any_of})(?![A-Za-z0-9{HAN}])", re.I)
        self.name, self.mention = word(alias), word(f"{alias},{line}")
        self.model = re.compile(rf"(?<![A-Za-z0-9.\-])(?:{model})(?![A-Za-z0-9])", re.I) if model else None


def _anbernic(m: str) -> str:
    m = re.sub(r"(?i)^RG\s?", "RG", m)
    m = re.sub(r"(?i)플립|flip", "", m).strip()
    m = re.sub(r"(?i)^RG(DS|DDS|SP|Rotate|로테이트|Cube ?XX|큐빅 ?XX)", lambda x: "RG " + x[1], m)
    m = re.sub(r"(?i)로테이트", "Rotate", re.sub(r"(?i)큐빅 ?XX|cube ?xx", "CubeXX", m))
    return re.sub(r"(?i)(XX)\s?(PRO|H|V|SP)$", lambda x: "XX" + ("SP" if x[2].upper() == "SP" else " " + x[2].upper()), m)


def _moondrop(m: str) -> str:
    k = re.sub(r"\s+", " ", m).upper()
    ko = {"CHU": "츄", "ARIA": "아리아", "LAN": "란", "스타필드": "스타필드", "STARFIELD": "스타필드"}
    n = {"II": "2", "III": "3"}
    x = re.match(r"(\S+) (III|II|\d)( DSP)?$", k)
    return f"{ko[x[1]]}{n.get(x[2], x[2])}{x[3] or ''}" if x and x[1] in ko else m


def _swap(**words):
    def run(m: str) -> str:
        for ko, to in words.items():
            m = re.sub(ko.replace("_", " ?"), to, m, flags=re.I)
        return m
    return run


# 표기는 네이버 자동완성에서 실제로 쓰이는 쪽으로 골랐다(2026-12-27). 예: '피오'가 아니라 'fiio k11', '7장인'이 아니라 '7artisans 35mm f1.4'
BRANDS: dict[str, Brand] = {
    "edifier": Brand("에디파이어", "edifier,에디파이어", rf"(?:MR\d{{1,2}}|M\d0|W\d{{3}}[A-Z]*|WH\d{{3}}NB|ES\d{{2,3}}(?:NB)?|MP\d{{3}}|QR\d{{2}}|P\d{{3}}|X\d|T5s?|H\d|R\d{{4}}[A-Z]*|S\d{{4}}[A-Z]*){SUF}"),
    "qcy": Brand("QCY", "qcy,큐씨와이", r"MeloBuds Pro|(?:H3|H4)(?:S|[ -]?Pro)?|T13(?: ?(?:Pro|X|ANC(?: 2)?))?|HT\d{2}|C\d{2}(?:i|S)?|[ANE]\d{2}|GT2", many=True, same=r"HT\d{2}$"),
    "aqara": Brand("아카라", "aqara,아카라", r"K100|L100|U\d{3}|D\d{3}|FP300|FP2|FP1E|W100|M200|M3|G4"),
    "godox": Brand("고독스", "godox,고독스", rf"(?:IT\d{{2}}R?|A2|C100|V1|V100|V860[A-Z]*|AD\d{{3}}|TT\d{{3}}|X3|SL\d{{2,3}}[A-Z]*|ML\d{{2,3}}[A-Z]*|LC\d{{2,3}}[A-Z]*){SUF}", many=True),
    "fiio": Brand("FiiO", "fiio", rf"(?:KA\d{{1,2}}|K\d{{1,2}}(?: R2R)?|FT\d{{1,2}}|FF\d|FH\d{{1,2}}|FD\d{{1,2}}|JM21|JH\d{{1,2}}|JT\d|EH\d{{2}}|BTR\d{{1,2}}|M\d{{2}}|DM\d{{2}}|DT\d{{2}}|RR\d{{2}}|JD\d{{1,2}}){SUF}"),
    "nitecore": Brand("나이트코어", "nitecore,나이트코어", rf"(?:NU|CW|LR|AP|NWL|TIP|EDC|EMR|UMS|UTL|UT|HC|HA|P|NB|BP|NTP|MH|TM|NSH|NWE)\d{{1,5}}(?:iX|i|r)?{SUF}"),
    "ulanzi": Brand("울란지", "ulanzi,울란지", r"(?:MA|MT|VL|UA|RT|SL|TT|SK|CA|PK|ST|CW|UKA|D|C|M|A)-?\d{2,3}[A-Z]{0,2}", many=True),
    "70mai": Brand("70mai", "70mai", rf"(?:A\d{{3}}(?:SE|S)?|T800E?|X800|M\d{{3}}|F800){SUF}", many=True),
    "ddpai": Brand("DDPAI", "ddpai", rf"(?:Z\d{{2,3}}(?: ?(?:Pro|Master|T))?|N\d(?:T Pro|Q| ?Pro)?(?: 듀얼)?|MINI ?(?:2X|Pro)|A400){SUF}", many=True,
                   fix=_swap(MINI_Pro="MINI Pro", MINI_2X="MINI 2X", Z50_Pro="Z50 Pro", Z60_Pro="Z60 Pro", Z60_Master="Z60 Master")),
    "moondrop": Brand("수월우", "moondrop,수월우,문드롭", rf"(?:CHU|ARIA|LAN|스타필드|STARFIELD) (?:III|II|\d)(?: DSP)?|Space Travel 2{SUF}|Dawn Pro 2|Golden Ages 2|GM 01{SUF}|MM3A", fix=_moondrop),
    "gmktec": Brand("GMKtec", "gmktec", rf"(?:[GKMT]\d{{1,2}}S?|EVO-?X\d){SUF}", many=True),
    "beelink": Brand("비링크", "beelink,비링크", rf"(?:SER\d{{1,2}}|EQ[A-Z]?\d{{0,2}}|GTR\d|GTi\d{{1,2}}|(?:Mini |미니 )?S1[23]){SUF}(?:/Max)?", many=True, fix=_swap(미니_S="Mini S")),
    "gamesir": Brand("게임서", "gamesir,게임서", r"(?:Nova|노바) (?:2 )?(?:Lite|라이트)|Super Nova|Cyclone 2|사이클론 2|G7 (?:SE|Pro|프로)(?: 8K)?|G8\+?|X5s|X5 (?:Lite|라이트)|X2s?|T7",
                     fix=_swap(Super_Nova="슈퍼 노바", Nova="노바", Lite="라이트", Cyclone="사이클론", 프로="Pro")),
    "8bitdo": Brand("8BitDo", "8bitdo", r"(?:Ultimate|얼티밋) (?:\d(?:C\+?|E)?|C)|Pro ?[23]|SN30 Pro\+?|M30|N30|Zero 2|Lite ?2|Retro R8|레트로 R8|Retro 18",
                    fix=_swap(얼티밋="Ultimate", 레트로="Retro")),
    "anbernic": Brand("앤버닉", "anbernic,안베르닉,안버닉,앤버닉", r"RG ?(?:\d{2}XX ?(?:SP|PRO|H|V)?|\d{3}[HVM]?|DS(?: Plus)?|DDS|SP(?: (?:Flip|플립))?|Rotate|로테이트|Cube ?XX|큐빅 ?XX)", fix=_anbernic),
    "miyoo": Brand("미유", "miyoo,미유", r"(?:Mini|미니) (?:Plus|플러스|플립|Flip)|(?:Flip|플립) V2", fix=_swap(Mini="미니", Plus="플러스", Flip="플립")),
    "keychron": Brand("키크론", "keychron,키크론", rf"[KQVC]\d{{1,2}}(?: ?(?:Pro|Max|HE|SE|Ultra|프로|맥스|울트라)(?![{HAN}]))?(?: ?8K)?", fix=_swap(프로="Pro", 맥스="Max", 울트라="Ultra")),
    "akko": Brand("AKKO", "akko,아코", r"TAC75(?: HE)?|FUN6[08]|Verge S9", many=True, fix=lambda m: re.sub(r"(?i)^FUN", "몬스긱 FUN", m)),
    "aula": Brand("독거미(AULA)", "aula,아울라", rf"F\d{{2,3}}{SUF}"),
    "smsl": Brand("SMSL", "smsl", rf"(?:PL|AL|AO|DO|D|A|C|H|SU-)\d{{1,3}}(?: ?PRO| ?MK ?2)?"),
    "topping": Brand("토핑", "topping,토핑,탑핑", r"DX\d(?: ?(?:II|Pro\+?))?|E50 ?II|E30 ?II(?: ?(?:라이트|Lite))?|E70(?: Velvet)?|D\d{2}(?: ?(?:III|II))?|L\d0(?: ?II)?|E\dx\d(?: OTG)?|(?:Mini|미니) [35]00|B200",
                     fix=lambda m: re.sub(r"(?<=\d)(?=II)", " ", _swap(미니="Mini", 라이트="Lite", VELVET="Velvet")(m))),
    "fosi-audio": Brand("포시오디오", "fosi audio,fosi 오디오,포시 오디오,fosi", r"ZH3|ZA3|ZD3|ZP3|DS[23]|SK0[12]|V3(?: ?(?:Mono|모노))?|S3(?: (?:라이트|Lite))?|P[34]|K7|Q6|IM4|MC331|BT[23]0[AD](?: PRO)?|(?:BOX )?X[45]|DAP (?:Neo|네오)|VOL20",
                        fix=_swap(모노="Mono", 라이트="Lite", 네오="Neo")),
    "aiyima": Brand("AIYIMA", "aiyima", rf"(?:A\d{{2}}|T\d{{1,2}}|D\d{{2}}|S\d{{2,4}}|H\d|B01|DAC-A\d){SUF}(?: 모노)?", fix=_swap(모노="Mono")),
    "kz": Brand("KZ", "kz", r"EDX ?(?:PRO(?: X)?|라이트|Lite)|ZS10 ?PRO(?: X)?|ZSN Pro [X2]|AS\d{2}(?: PRO)?(?: X)?|AZ\d{2}|AN01|AE01|PR2",
                fix=lambda m: re.sub(r"(?i)\b(EDX|ZS10) ?pro\b", lambda x: x[1].upper() + " Pro", re.sub("라이트", "Lite", m))),
    "sonoff": Brand("소노프(SONOFF)", "sonoff,소노프", r"SNZB-\d{2}[A-Z0-9]*|S60[A-Z]*|ZBMINI-?[A-Z0-9]*|TRVZB|BASIC-[A-Z0-9]+|MINI-ZB\w+|Dongle-[A-Z]|ZBDongle-[A-Z]|SAWF-08P"),
    "sofirn": Brand("소피른(Sofirn)", "sofirn,소피른,소프른", rf"(?:SC|SP|HS|ST|SK|SR|SD|SE|SF|IF|LT)\d{{1,3}}[A-Z]?{SUF}"),
    "wurkkos": Brand("워코스(Wurkkos)", "wurkkos,워코스,워크코스", rf"(?:HD|TS|FC|DL|TD|CL|WK|K|T)\d{{1,2}}[A-Z]?{SUF}"),
    "redragon": Brand("레드래곤", "redragon,레드래곤", rf"(?:M|K|H|S|GS)\d{{3}}{SUF}"),
    "haylou": Brand("Haylou(하이루)", "haylou,하이루,헤이루", r"(?:Solar|솔라) (?:Lite 2|라이트 2|Ultra|울트라|Neo 2|네오 2)|(?:Watch|워치) (?:4S|3)|S\d{2}|(?:Flowbuds )?N\d{2}|Mori Pro",
                    fix=_swap(솔라="Solar", 워치="Watch", 라이트="Lite", 울트라="Ultra", 네오="Neo", Flowbuds_="")),
    "amazfit": Brand("어메이즈핏", "amazfit,어메이즈핏", r"(?:Balance|밸런스)(?: 2)?|(?:Active|액티브)(?: 2)?|Bip ?\d|T-?Rex ?\d(?: Pro)?|GT[RS] ?\d",
                     fix=_swap(Balance="밸런스", Active="액티브", Bip="빕")),
    "zhiyun": Brand("지윤텍", "zhiyun,지윤", rf"Weebill 3S|위빌 3S|(?:FIVERAY )?M\d{{2}}{SUF}|MOLUS X\d+|(?:스무드|Smooth) Q?\d{SUF}", fix=_swap(Weebill="위빌", 스무드="스무스", Smooth="스무스")),
    "blackview": Brand("블랙뷰", "blackview,블랙뷰", r"BV\d{3,4}|WAVE \d+C?|MEGA \d+|메가 \d+|ROCK \d|포트 \d|파일럿 \d", fix=_swap(메가="MEGA", 포트="Fort", 파일럿="Pilot")),
    "xiaomi": Brand("샤오미", "xiaomi,샤오미", r"(?:레드미|Redmi)(?: (?:노트|Note))? \d{1,2}[AC]?(?: ?(?:Pro|프로))?(?: [45]G)?|M7(?: ?Pro)?", fix=lambda m: ("포코 " + m) if m[:1] == "M" else m, line="포코,poco"),
    "lenovo": Brand("레노버", "lenovo,레노버", r"샤오신 ?패드(?: ?(?:프로|Pro))?(?: ?\d{2}(?:\.\d)?)?|Legion G9|리전 G9|Y700", fix=_swap(Legion="리전")),
    "minisforum": Brand("미니스포럼", "minisforum,미니스포럼", r"AI X1 Pro|MS[ -]?A[12]|MS-?01|UM\d{3}[A-Z]*|V3|N5(?: Pro)?", fix=lambda m: re.sub(r"(?i)^MS[ -]?", "MS-", m)),
    "chuwi": Brand("츄위", "chuwi,츄위", r"Hi10 X\d?|CoreBook (?:Air|X)|(?:MiniBook|미니북) X|AuBox X?|AuBox", fix=_swap(미니북="MiniBook")),
    "teclast": Brand("태클라스트", "teclast,태클라스트,테클라스트", rf"[TPX]\d{{2}}[A-Z]*{SUF}"),
    "doogee": Brand("두지", "doogee,두지", rf"[SVNT]\d{{2,3}}{SUF}"),
    "attack-shark": Brand("어택샤크", "attack shark,어택샤크,어택 샤크", rf"(?:[XRVGA]\d{{1,2}}|CM\d{{2}}){SUF}"),
    "naturehike": Brand("네이처하이크", "naturehike,네이처하이크", r"L150|LW180|C12|CNH?\d{2}[A-Z0-9]*"),
    "netac": Brand("넷탁(Netac)", "netac,넷탁", r"NV\d{4}[A-Z]?"),
    "anker": Brand("앤커", "anker,앤커", r"[PRQC]\d{2}i|Q\d{2}", line="soundcore,사운드코어"),
    # 모델명으로 찾지 않는 상표(케이블·충전기·렌즈·소모품): 표기만 맞춘다. 렌즈는 lens_name()이 따로 본다
    "7artisans": Brand("7artisans", "7artisans,7 artisans,7아티산,7장인"),
    "ttartisan": Brand("티티아티산", "ttartisan,티티아티산"),
    "ugreen": Brand("유그린", "ugreen,유그린"),
    "baseus": Brand("베이스어스", "baseus,베이스어스"),
    "toocki": Brand("투키", "toocki,투키"),
    "essager": Brand("Essager", "essager,에사저"),
    "vention": Brand("벤션", "vention,벤션"),
    "orico": Brand("오리코", "orico,오리코"),
    "hagibis": Brand("하기비스", "hagibis,하기비스"),
    "rockbros": Brand("락브로스", "rockbros,락브로스"),
    "west-biking": Brand("웨스트바이킹", "west biking,웨스트바이킹"),
    "roborock": Brand("로보락", "roborock,로보락"),
    "creality": Brand("크리얼리티", "creality,크리얼리티"),
    "kingston": Brand("킹스톤", "kingston,킹스톤"),
    "trn": Brand("TRN", "trn"),
}
LENS = {"7artisans", "ttartisan"}
ONE = re.compile(r"(?<![\d.\-])(\d{1,3}(?:\.\d)?) ?mm\s*F/? ?(\d(?:\.\d{1,2})?)(?![\d.])((?: (?:Mark II|II|NEO|MAX|Air)(?![A-Za-z]))?)", re.I)

# 네이버 월 검색량을 재 본 모델(2026-12-27, 검색광고 자료). 사이트맵·색인 신청에서 먼저 내보낸다. 띄어쓰기·대소문자는 상관없다
SEARCHED: dict[str, int] = {
    "에디파이어 MR4": 8710, "에디파이어 M60": 5910, "에디파이어 M90": 5620, "에디파이어 MR5": 4930, "QCY C50": 4740, "아카라 K100": 3490,
    "고독스 IT32": 1820, "FiiO K11": 1430, "나이트코어 NU25": 1370, "FiiO KA11": 1270, "아카라 L100": 1170, "울란지 MA38": 1110, "QCY H3": 910,
    "울란지 D200X": 880, "FiiO FT1": 850, "어메이즈핏 밸런스": 770, "70mai A810S": 730, "고독스 V100": 560, "FiiO JM21": 490, "수월우 아리아2": 430,
    "GMKtec G3S": 420, "에디파이어 ES20": 400, "QCY C30": 380, "울란지 D200": 380, "고독스 V1 Pro": 350, "QCY HT21": 320, "70mai A810": 280,
    "FiiO EH11": 280, "미유 미니 플러스": 260, "비링크 SER8": 250, "GMKtec K8 Plus": 210, "FiiO FF1": 190, "아카라 FP300": 190, "아카라 FP2": 170,
    "GMKtec M6 Ultra": 170, "에디파이어 W830NB": 140, "GMKtec G10": 130, "QCY HT05": 100, "KZ EDX PRO": 90,
}


def key(name: str) -> str:
    """같은 모델인지 볼 때 쓰는 꼴: 괄호 안 표기·띄어쓰기·대소문자를 무시한다."""
    return re.sub(r"\([^)]*\)|[\s\-]", "", name).lower()


_SEARCHED = {key(k): v for k, v in SEARCHED.items()}


def searches(name: str | None) -> int:
    """이 이름의 네이버 월 검색량 (재 본 것만, 모델이 여럿이면 가장 많은 것)."""
    if not name:
        return 0
    head, _, rest = name.partition(" ")
    return max((_SEARCHED.get(key(f"{head} {m}"), 0) for m in rest.split("/")), default=0) if "/" in rest else _SEARCHED.get(key(name), 0)


def tidy(title: str | None) -> str:
    """안 보이는 글자와 앞머리 표시([본사정품], 【신제품】, 글로벌 버전 …)를 걷어 낸다."""
    t = re.sub(r"[\u200b\u200c\u200d\ufeff\u00a0]", " ", title or "")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:[\[【][^\]】]{1,20}[\]】]\s*)+", "", t)
    t = re.sub(r"^(?:(?:글로벌 버전|새로운|신형|New|도매|오리지널|공식|AliExpress Collection)\s+|\d(?:[-/]\d+)*\s?(?:PCS|개)\s+(?:Itead )?)+", "", t, flags=re.I)
    return t


def lens_name(t: str) -> str | None:
    """렌즈는 '화각 + 밝기'가 이름이다. 화각이 여럿인 묶음 상품은 뺀다."""
    if "렌즈" not in t or len(set(re.findall(r"(\d{1,3}(?:\.\d)?) ?mm", t[:60]))) != 1:
        return None
    m = ONE.search(t)
    if not m:
        return None
    af = re.search(r"(?<![A-Za-z])AF(?![A-Za-z])|자동 ?초점|오토 ?포커스", t) and not re.search(r"(?<![A-Za-z])MF(?![A-Za-z])|수동", t)
    kind = next((w for w in ("틸트", "매크로", "어안") if w in t), "")
    tail = re.sub(r"(?i)mark ii", "II", m[3].strip())
    return " ".join(x for x in ("AF" if af else "", f"{m[1]}mm F{m[2]}", tail, kind) if x)


def model_of(title: str | None, slug: str | None) -> str | None:
    """제목에서 모델명만. 확실하지 않으면 None."""
    b = BRANDS.get(slug or "")
    t = tidy(title)
    if not b or ACCESSORY.search(t) or BUNDLE.search(t):
        return None
    at = b.mention.search(t)
    if not at:
        return None
    if slug in LENS:
        return lens_name(t)
    if not b.model:
        return None
    found: list[tuple[str, int, int]] = []
    for m in b.model.finditer(t, at.end()):
        name = re.sub(r"\s+", " ", m[0]).strip()
        for ko, en in SUFFIX_KO.items():
            name = re.sub(rf"(?<=[A-Za-z0-9]) ?{ko}$", f" {en}", name)
        name = b.fix(name) if b.fix else name
        name = re.sub(r"\b(?:PRO|PLUS|MAX|ULTRA|LITE|NEO|MASTER)\b", lambda x: x[0].capitalize(), name)
        if not found and m.start() - at.end() > 45:      # 상표에서 너무 멀면 다른 물건 이야기일 수 있다
            return None
        if key(name) not in (key(x[0]) for x in found):
            found.append((name, m.start(), m.end()))
        if not b.many:
            break
    names = [x[0] for x in found]
    names = [x for x in names if not any(y.lower().startswith(x.lower() + " ") for y in names)]   # 'M310 Plus … M310'의 뒤엣것은 같은 물건
    side_by_side = all(q[1] - p[2] <= 3 for p, q in zip(found, found[1:]))
    if not names or len(names) > 3 or (len(names) == 3 and not side_by_side):
        return None
    if len(names) == 2 and b.same and any(map(b.same.match, names)):
        return f"{names[0]}({names[1]})"
    head = names[0].split(" ")[0] + " "                      # '몬스긱 FUN68/몬스긱 FUN60' → '몬스긱 FUN68/FUN60'
    return "/".join([names[0]] + [x[len(head):] if x.startswith(head) else x for x in names[1:]])


def label_of(slug: str | None, fallback: str | None = None) -> str | None:
    b = BRANDS.get(slug or "")
    return b.label if b else (fallback or slug)


def full_name(title: str | None, slug: str | None, short: bool = False) -> str:
    """상표를 사람들이 찾는 표기로 바꾼 제목. 목록에는 그대로, 페이지 제목용(short)은 [본사정품] 같은 앞머리까지 떼고 쓴다."""
    t = tidy(title) if short else re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200d\ufeff\u00a0]", " ", title or "")).strip()
    b = BRANDS.get(slug or "")
    at = b.name.search(t) if b else None
    if not at or at.start() > 16:            # 뒤쪽에 나오는 상표는 'OO용' 설명일 수 있어 건드리지 않는다
        return t
    rest = t[at.end():]
    again = b.name.search(rest[:26])         # "에디파이어 Edifier M90", "아카라 K100 아카라 도어락"처럼 두 번 적은 상표는 하나만 남긴다
    if again and rest[again.start() - 1:again.start()] == " ":
        rest = rest[:again.start()].rstrip() + " " + rest[again.end():].lstrip()
    return f"{t[:at.start()]}{b.label}{rest}"


def width(s: str) -> float:
    """검색 결과에서 차지하는 폭 (한글 한 글자 = 1). 구글은 한 줄에 27쯤 보여 주고 나머지는 자른다(2026-12-27 실제 결과로 잼)."""
    return sum(1 if "가" <= ch <= "힣" else .3 if ch in " .,/|·:;-'()" else .56 for ch in s)


def clip(text: str, room: float) -> str:
    """폭 room 안에서 낱말 단위로 자른다. 끝에 남은 기호·열린 괄호·이음말은 뗀다."""
    if width(text) > room:
        out = ""
        for w in text.split(" "):
            if out and width(f"{out} {w}") > room:
                break
            out = f"{out} {w}".strip()
        text = out
    text = re.sub(r"\s*[(\[][^)\]]*$", "", text) or text
    return re.sub(r"(?:[\s,./|·:;+&\-–]|\s(?:및|용|for|with|and))+$", "", text).strip()


def heads(full: dict[str, str], taken=()) -> dict[str, str]:
    """짧은 이름이 없는 상품의 제목용 이름. 줄여서 다른 상품과 똑같아지면 조금 더 길게 쓴다(원래 제목부터 같으면 짧은 채로 둔다)."""
    out, used, left, same = {}, set(taken), dict(full), Counter(full.values())
    for room in (20, 27, 36, 999):
        got = {i: clip(t, room) for i, t in left.items()}
        n = Counter(got.values())
        for i, t in got.items():
            if n[t] == 1 and t not in used or room == 999:
                out[i] = t if same[full[i]] == 1 else clip(full[i], 20)
        used.update(out.values())
        left = {i: t for i, t in left.items() if i not in out}
    return out


def group(rows: list[dict]) -> dict[str, list[tuple[dict, str]]]:
    """같은 모델끼리 묶는다: {모델: [(상품, '에디파이어 M60'), …]}. rows: {id, title, brand, …}"""
    by: dict[str, list] = {}
    for r in rows:
        m = model_of(r.get("title"), r.get("brand"))
        if m:
            by.setdefault(key(f"{r['brand']} {m}"), []).append((r, f"{label_of(r['brand'])} {m}"))
    return by


def assign(rows: list[dict], held: dict[str, str] | None = None) -> dict[str, str]:
    """상품마다 짧은 이름('에디파이어 M60')을 정한다. rows: {id, title, brand, price, volume, stale}. 돌려주는 값: {id: 짧은 이름}

    같은 모델이 여럿이면 하나만 고른다: 지금 가격이 있는 것 중, 제일 많이 팔린 것의 4분의 1 이상 팔린 것들 가운데 가장 싼 것.
    지난번에 이 이름이던 상품(held)이 그보다 30% 넘게 비싸지 않으면 그대로 둔다(가격이 조금 움직일 때마다 제목이 옮겨 다니지 않게)."""
    held, out = held or {}, {}
    price, sold = (lambda x: x[0].get("price") or 1e12), (lambda x: x[0].get("volume") or 0)
    for model, same in group(rows).items():
        live = [x for x in same if not x[0].get("stale")] or same
        good = [x for x in live if sold(x) >= max(map(sold, live)) / 4]
        low = min(map(price, good))
        keep = [x for x in good if key(held.get(str(x[0]["id"]), "")) == key(x[1]) and price(x) <= low * 1.3]
        r, name = min(keep or good, key=lambda x: (price(x), -sold(x), str(x[0]["id"])))
        out[str(r["id"])] = name
    return out
