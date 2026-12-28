"""앱에 넣을 두 파일: places.tsv(지원하는 곳)와 towns.tsv(그 밖의 동네 → 가장 가까운 곳). 이름 고침표도 여기."""
import json, math, re, sys, unicodedata, importlib.util
from collections import Counter, defaultdict
sys.path.insert(0, "/usr/local/lib/python3.13/site-packages")
G = json.load(open(sys.argv[1])); P = json.load(open("places_raw.json")); OUT = sys.argv[2]
sys.argv = ["x", sys.argv[1], "/tmp/claude-0/s/142600829207/scratchpad/names_auto.json"]
spec = importlib.util.spec_from_file_location("mn", "tools/make_names.py"); mn = importlib.util.module_from_spec(spec)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(mn)
N = json.load(open("/tmp/claude-0/s/142600829207/scratchpad/names_auto.json"))
spec = importlib.util.spec_from_file_location("ma", "tools/make_alias.py"); ma = importlib.util.module_from_spec(spec); spec.loader.exec_module(ma)
from korean_romanizer.romanizer import Romanizer
def rr(w): return Romanizer(w).romanize()
def ascii_(s): return re.sub(r"[‘’ʻ`']", "", unicodedata.normalize("NFKD", s.replace("ʿ", "").replace("ʾ", "")).encode("ascii", "ignore").decode()).strip()
STRIP = {"BY", "KZ", "KG", "UZ", "TJ", "TM", "AM", "AZ", "GE", "SY", "YE", "LY", "SD", "KW", "QA", "BH", "PS", "MR", "DJ", "EH", "MM", "KH", "LA", "LK", "BT", "MV", "MN", "IL", "JP", "IN", "IR", "IQ", "EG", "PK", "BD", "AF", "NP", "MA", "AE", "LB", "JO", "RU", "UA", "TH"}
EN = {"bahraigh": "Bahraich", "eisenzicken": "Oberwart", "klinteby-frihed": "Næstved", "algueirao": "Sintra", "monsanto": "Alcanena", "komarno": "Šurany", "reghin-sat": "Reghin", "velsen-zuid": "Velsen", "suginami": "Ishioka", "shinagawa": "Kumakogen", "aihara": "Sagamihara", "edogawe": "Edogawa", "minamirinkan": "Yamato", "honmachi": "Yatsushiro", "kukichuo": "Kuki", "sekimachi": "Seki", "youkaichi": "Higashiomi", "tondabayashicho": "Tondabayashi", "sandacho": "Sanda", "narutocho-mitsuishi": "Naruto", "niitsu-honcho": "Niitsu",
      "katori-shi": "Katori", "nara-shi": "Nara", "fukui-shi": "Fukui", "kashihara-shi": "Kashihara", "tottori-shi": "Tottori", "chikushino-shi": "Chikushino", "minato": "Wakayama", "guankou": "Liuyang", "heshan": "Yiyang", "puyang": "Pujiang", "zhu-cheng-city": "Zhucheng", "chang-hua": "Changhua", "hualien-city": "Hualien", "chiayi-city": "Chiayi", "danshui": "Tamsui",
      "al-mawsil-al-jadidah": "Mosul", "al-basrah-al-qadimah": "Basra", "al-ashir-min-ramadan": "10th of Ramadan City", "marsa-matruh": "Marsa Matruh", "pravyi-bereh": "Mariupol", "rasapudipalem": "Visakhapatnam", "kanayannur": "Kochi", "chanda": "Chandrapur", "nowrangapur": "Nabarangpur", "teni": "Theni", "tumkur": "Tumakuru", "barddhaman": "Bardhaman", "sholapur": "Solapur",
      "nagar-naluakot": "Saturia", "budta": "Cotabato", "nia-valencia": "Valencia", "magugpo-poblacion": "Tagum", "kota-kuala-muda": "Sungai Petani", "thi-tran-thuan-chau": "Thuận Châu", "ban-i-chang": "Ban Chang", "birganj": "Birgunj", "rayong": "Rayong", "gasteiz-vitoria": "Vitoria-Gasteiz", "donostia-san-sebastian": "San Sebastián"}
LOC = {"ja": {"zurich": "チューリッヒ", "the-hague": "ハーグ", "vienna": "ウィーン", "gothenburg": "ヨーテボリ", "geneva": "ジュネーヴ", "porto": "ポルト", "thessaloniki": "テッサロニキ", "lausanne": "ローザンヌ", "harbin": "ハルビン", "urumqi": "ウルムチ", "hohhot": "フフホト", "xiamen": "厦門", "ordos": "オルドス", "bayan-nur": "バヤンノール", "qiqihar": "チチハル", "aihara": "相模原", "suginami": "石岡", "edogawe": "江戸川区", "shinagawa": "久万高原", "iwaki": "いわき", "tsukuba": "つくば", "minamirinkan": "大和", "matsusaka": "松阪", "ishinomaki": "石巻", "hanamaki": "花巻", "isahaya": "諫早", "honmachi": "八代", "katori-shi": "香取", "ryugasaki": "龍ケ崎", "youkaichi": "東近江", "saitama": "さいたま", "tatsuno": "たつの", "minato": "和歌山", "kure": "呉", "tsu": "津", "kashiwa": "柏", "asahi": "旭"},
       "zh": {"puyang": "浦江", "xiangyang": "襄阳", "zhu-cheng-city": "诸城"},
       "ru": {"saint-petersburg": "Санкт-Петербург", "kazan": "Казань", "rostov-on-don": "Ростов-на-Дону", "perm": "Пермь", "tyumen": "Тюмень", "ulyanovsk": "Ульяновск", "astrakhan": "Астрахань", "stavropol": "Ставрополь", "tver": "Тверь", "ulan-ude": "Улан-Удэ", "orel": "Орёл", "grozny": "Грозный", "bratsk": "Братск", "nalchik": "Нальчик", "yuzhno-sakhalinsk": "Южно-Сахалинск", "pravyi-bereh": "Мариуполь"},
       "uk": {"sevastopol": "Севастополь", "pavlohrad": "Павлоград", "pravyi-bereh": "Маріуполь"},
       "ar": {"al-mawsil-al-jadidah": "الموصل", "al-basrah-al-qadimah": "البصرة", "karbala": "كربلاء", "ramadi": "الرمادي", "as-samawah": "السماوة", "akra": "عقرة", "umm-qasr": "أم قصر", "tuz-khurmatu": "طوز خورماتو", "kom-ombo": "كوم أمبو", "setif": "سطيف", "chlef": "الشلف", "ain-beida": "عين البيضاء", "khemisset": "الخميسات", "ksar-el-kebir": "القصر الكبير", "taourirt": "تاوريرت", "el-kelaa-des-srarhna": "قلعة السراغنة", "sidi-slimane": "سيدي سليمان", "tripoli": "طرابلس", "tyre": "صور", "ras-al-khaimah": "رأس الخيمة", "qalat-sukkar": "قلعة سكر"},
       "fa": {"isfahan": "اصفهان", "kashan": "کاشان", "herat": "هرات"},
       "th": {"hua-hin": "หัวหิน", "ban-i-chang": "บ้านฉาง"},
       "hi": {"ahmedabad": "अहमदाबाद", "surat": "सूरत", "varanasi": "वाराणसी", "prayagraj": "प्रयागराज", "vijayawada": "विजयवाड़ा", "sholapur": "सोलापुर", "nanded": "नांदेड़", "kozhikode": "कोझिकोड", "kalaburagi": "कलबुर्गी", "dehradun": "देहरादून", "mangaluru": "मंगलूरु", "vellore": "वेल्लोर", "jalgaon": "जलगाँव", "korba": "कोरबा", "thoothukudi": "तूतुकुड़ी", "ballari": "बल्लारी", "muzaffarnagar": "मुज़फ़्फ़रनगर", "muzaffarpur": "मुज़फ़्फ़रपुर", "puducherry": "पुडुचेरी", "ranchi": "रांची", "rasapudipalem": "विशाखापत्तनम", "kanayannur": "कोच्चि", "kallakurichi": "कल्लाकुरिची", "rajkot": "राजकोट", "gorakhpur": "गोरखपुर", "nowrangapur": "नबरंगपुर", "gwalior": "ग्वालियर", "teni": "थेनी", "hubballi": "हुबली", "moradabad": "मुरादाबाद", "sangli": "सांगली", "bilimora": "बिलिमोरा", "saharanpur": "सहारनपुर", "malegaon": "मालेगाँव", "gaya": "गया", "ramgundam": "रामगुंडम", "patiala": "पटियाला", "davangere": "दावणगेरे", "jhansi": "झाँसी", "bhagalpur": "भागलपुर", "kakinada": "काकीनाडा", "rajamahendravaram": "राजमहेंद्रवरम", "bilaspur": "बिलासपुर", "bhilwara": "भीलवाड़ा", "punasa": "पुनासा", "kadapa": "कडप्पा", "shahjanpur": "शाहजहाँपुर", "junagadh": "जूनागढ़", "thrissur": "त्रिशूर", "nizamabad": "निज़ामाबाद", "tumkur": "तुमकुरु", "karnal": "करनाल", "barddhaman": "बर्धमान", "birganj": "वीरगंज"},
       "bn": {"mohammadpur": "মোহাম্মদপুর", "bandarban": "বান্দরবান", "shibganj": "শিবগঞ্জ", "brahmanbaria": "ব্রাহ্মণবাড়িয়া", "coxs-bazar": "কক্সবাজার", "comilla": "কুমিল্লা", "nagar-naluakot": "সাটুরিয়া"},
       "ur": {"faisalabad": "فیصل آباد", "rawalpindi": "راولپنڈی", "multan": "ملتان", "quetta": "کوئٹہ", "sargodha": "سرگودھا", "sialkot": "سیالکوٹ", "chunian": "چونیاں", "jhang-sadr": "جھنگ", "sukkur": "سکھر", "sahiwal": "ساہیوال", "rahim-yar-khan": "رحیم یار خان", "jalalpur-pirwala": "جلالپور پیروالا", "pindi-bhattian": "پنڈی بھٹیاں", "mingora": "مینگورہ", "mirpur-khas": "میرپور خاص", "bhawana": "بھوانہ", "bahawalpur": "بہاولپور", "arifwala": "عارف والا", "dera-ismail-khan": "ڈیرہ اسماعیل خان", "battagram": "بٹگرام", "kasur": "قصور", "larkana": "لاڑکانہ", "nawabshah": "نوابشاہ", "burewala": "بورے والا", "hafizabad": "حافظ آباد"}}
DROP = {"maragheh-42"}
# 유럽 수도처럼 나라마다 다르게 부르는 이름(영어 이름 → 말: 이름)
EXO = {"Vienna": "de=Wien;nl=Wenen;fr=Vienne;es=Viena;pt=Viena;pl=Wiedeń;tr=Viyana", "Brussels": "nl=Brussel;fr=Bruxelles;de=Brüssel;es=Bruselas;it=Bruxelles;pt=Bruxelas;pl=Bruksela;tr=Brüksel", "Geneva": "fr=Genève;de=Genf;nl=Genève;es=Ginebra;it=Ginevra;pt=Genebra;pl=Genewa;tr=Cenevre",
       "Zurich": "de=Zürich;fr=Zurich;it=Zurigo", "Lisbon": "pt=Lisboa;es=Lisboa;fr=Lisbonne;de=Lissabon;nl=Lissabon;it=Lisbona;pl=Lizbona;tr=Lizbon", "Prague": "de=Prag;fr=Prague;nl=Praag;es=Praga;it=Praga;pt=Praga;pl=Praga;tr=Prag", "Copenhagen": "de=Kopenhagen;nl=Kopenhagen;fr=Copenhague;es=Copenhague;it=Copenaghen;pt=Copenhaga;pl=Kopenhaga;tr=Kopenhag",
       "Athens": "de=Athen;nl=Athene;fr=Athènes;es=Atenas;it=Atene;pt=Atenas;pl=Ateny;tr=Atina", "The Hague": "nl=Den Haag;de=Den Haag;fr=La Haye;es=La Haya;it=L’Aia;pt=Haia;pl=Haga;tr=Lahey", "Bucharest": "de=Bukarest;nl=Boekarest;fr=Bucarest;es=Bucarest;it=Bucarest;pt=Bucareste;pl=Bukareszt;tr=Bükreş", "Belgrade": "de=Belgrad;nl=Belgrado;es=Belgrado;it=Belgrado;pt=Belgrado;pl=Belgrad;tr=Belgrad",
       "Budapest": "pt=Budapeste;pl=Budapeszt;tr=Budapeşte", "Stockholm": "es=Estocolmo;it=Stoccolma;pt=Estocolmo;pl=Sztokholm", "Gothenburg": "de=Göteborg;nl=Göteborg;fr=Göteborg;es=Gotemburgo;it=Göteborg;pt=Gotemburgo", "Luxembourg": "de=Luxemburg;nl=Luxemburg;es=Luxemburgo;it=Lussemburgo;pt=Luxemburgo;pl=Luksemburg;tr=Lüksemburg", "Vilnius": "pl=Wilno", "Antwerpen": "fr=Anvers;es=Amberes;it=Anversa;pt=Antuérpia;pl=Antwerpia",
       "Havana": "es=La Habana;fr=La Havane;it=L’Avana;de=Havanna;pt=Havana", "Dublin": "es=Dublín;it=Dublino", "Sofia": "es=Sofía;tr=Sofya", "Warsaw": "", "Nicosia": "tr=Lefkoşa;de=Nikosia;fr=Nicosie", "Jerusalem": "fr=Jérusalem;es=Jerusalén;it=Gerusalemme;pt=Jerusalém;tr=Kudüs;pl=Jerozolima", "Guatemala City": "es=Ciudad de Guatemala", "Reykjavík": "es=Reikiavik;pt=Reiquiavique"}
# 한국어 이름: GeoNames에서 고른 것이 틀리거나 옛 이름인 곳
KO = {"bazhong": "바중", "huai-an": "화이안", "liuzhou": "류저우", "xiangyang": "샹양", "taoyuan": "타오위안", "san-diego": "샌디에이고", "las-vegas": "라스베이거스", "dallas": "댈러스", "atlanta": "애틀랜타", "davenport": "대번포트", "santa-fe-nm": "샌타페이", "terre-haute": "테러호트",
      "palma": "팔마", "florence": "피렌체", "turin": "토리노", "batam": "바탐", "petropavlovsk-kamchatsky": "페트로파블롭스크캄차츠키", "greater-noida": "그레이터노이다", "sawai-madhopur": "사와이마도푸르", "durg": "두르그", "purnia": "푸르니아", "anantnag": "아난트나그", "bharatpur": "바라트푸르", "bharatpur-24": "바라트푸르", "darbhanga": "다르방가",
      "pathankot": "파탄코트", "eluru": "엘루루", "palwal": "팔왈", "chanda": "찬드라푸르", "jhang-sadr": "장", "dire-dawa": "디레다와", "geelong": "질롱", "toowoomba": "투움바", "chattogram": "치타공", "odz": "우치", "albuquerque": "앨버커키", "leeds": "리즈", "pittsburgh": "피츠버그", "magugpo-poblacion": "타굼", "worcester": "우스터", "worcester-11": "우스터", "worcester-eng": "우스터",
      "george": "조지", "eugene": "유진", "oceanside": "오션사이드", "greater-sudbury": "서드베리", "cedar-rapids": "시더래피즈", "clearwater": "클리어워터", "tuscaloosa": "터스컬루사", "kalamazoo": "캘러머주", "decatur": "디케이터", "decatur-al": "디케이터", "stargard": "스타르가르트", "waterloo": "워털루", "eau-claire": "오클레어", "cheyenne": "샤이엔", "auburn": "오번",
      "troyes": "트루아", "blois": "블루아", "beauvais": "보베", "chateauroux": "샤토루", "universitats-und-hansestadt-greifswald": "그라이프스발트", "chalons-en-champagne": "샬롱앙샹파뉴", "speyer": "슈파이어", "minoh": "미노", "toyooka": "도요오카", "sendai-18": "사쓰마센다이", "puli": "푸리",
      "zurich": "취리히", "the-hague": "헤이그", "gothenburg": "예테보리", "malmo": "말뫼", "arhus": "오르후스", "thessaloniki": "테살로니키", "porto": "포르투", "braga": "브라가", "coimbra": "코임브라", "leiria": "레이리아", "stavanger": "스타방에르", "kristiansand": "크리스티안산", "lausanne": "로잔", "winterthur": "빈터투어", "sankt-gallen": "장크트갈렌",
      "dunedin": "더니든", "szeged": "세게드", "charleroi": "샤를루아", "leuven": "뢰번", "irakleion": "이라클리오", "patra": "파트라", "larisa": "라리사", "volos": "볼로스", "limerick": "리머릭", "galway": "골웨이", "klagenfurt-am-worthersee": "클라겐푸르트", "maribor": "마리보르", "rijeka": "리예카", "nis": "니시", "ceske-budejovice": "체스케부데요비체",
      "santa-cruz-de-la-sierra": "산타크루스데라시에라", "windhoek": "빈트후크", "misratah": "미스라타", "karagandy": "카라간다", "camaguey": "카마구에이", "guantanamo": "관타나모", "holguin": "올긴", "savannakhet": "사바나케트", "galle": "갈레", "vienna": "빈", "timaru": "티마루", "georgetown": "조지타운", "keng-tung": "켕퉁", "almere-stad": "알메러",
      "s-hertogenbosch": "스헤르토헨보스", "amersfoort": "아메르스포르트", "venlo": "펜로", "dordrecht": "도르드레흐트", "heerlen": "헤이를런", "faro": "파루", "aveiro": "아베이루", "evora": "에보라", "braganca": "브라간사", "chania": "하니아", "rodos": "로도스", "corfu": "코르푸", "kalamata": "칼라마타", "ioannina": "이오안니나", "herning": "헤르닝",
      "fredrikstad": "프레드릭스타", "fribourg": "프리부르", "thun": "툰", "zug": "추크", "bellinzona": "벨린초나", "algueirao": "신트라", "orsha": "오르샤", "ust-kamenogorsk": "외스케멘", "khujand": "후잔트"}
# GeoNames에서 도쿄 23구 몇 곳이 다른 현의 같은 이름 마을에 붙어 있다(스기나미→이바라키, 시나가와→에히메, 고토→구마모토). 23구는 이 표를 쓴다
WARDS = """千代田区 Chiyoda 지요다 35.694 139.754|中央区 Chuo 주오 35.671 139.772|港区 Minato 미나토 35.658 139.752|新宿区 Shinjuku 신주쿠 35.694 139.703|文京区 Bunkyo 분쿄 35.708 139.752|台東区 Taito 다이토 35.713 139.780|墨田区 Sumida 스미다 35.711 139.802|江東区 Koto 고토 35.673 139.817|品川区 Shinagawa 시나가와 35.609 139.730|目黒区 Meguro 메구로 35.641 139.698|大田区 Ota 오타 35.561 139.716|世田谷区 Setagaya 세타가야 35.646 139.653|渋谷区 Shibuya 시부야 35.664 139.698|中野区 Nakano 나카노 35.707 139.664|杉並区 Suginami 스기나미 35.699 139.636|豊島区 Toshima 도시마 35.726 139.717|北区 Kita 기타 35.753 139.734|荒川区 Arakawa 아라카와 35.736 139.783|板橋区 Itabashi 이타바시 35.751 139.709|練馬区 Nerima 네리마 35.736 139.652|足立区 Adachi 아다치 35.775 139.804|葛飾区 Katsushika 가쓰시카 35.743 139.847"""
WARDS = [w.split() for w in WARDS.split("|")]; WN = {w[0] for w in WARDS} | {"七区"}
WRONG = {"suginami", "shinagawa", "eisenzicken", "klinteby-frihed", "algueirao", "monsanto", "komarno"}   # 이름과 좌표가 따로 노는 자료: 이름은 우리 표로, 다른 이름은 안 쓴다
WHERE = {"fuzhou-03": ("Jiangxi", "장시"), "suzhou-01": ("Anhui", "안후이"), "taizhou-02": ("Zhejiang", "저장"), "gorakhpur": ("Haryana", "하리아나"), "aurangabad-34": ("Bihar", "비하르")}   # 같은 나라에 같은 이름이 또 있는 곳
AUTO = {"ko": {}, "ja": {}, "alias": {}}
from opencc import OpenCC
_J, T2S, _S = OpenCC("jp2t").convert, OpenCC("t2s").convert, OpenCC("s2t").convert
_FIX = str.maketrans("戸姫竝呉澁臺", "戶姬並吳澀台")   # 변환표에 없거나 요즘 안 쓰는 글자
J2T = lambda x: _J(x).translate(_FIX)
S2T = lambda x: _S(x).translate(_FIX)
T2J = OpenCC("t2jp").convert
HAN = re.compile(r"[\u4e00-\u9fff々]+")
def scripts(x):   # 한자 이름 하나 → 일본·번체·간체 표기
    t = J2T(x.replace("々", "々")); return [x, t, T2S(t), S2T(T2S(x)), T2S(x)]
for p in P:
    if p["cc"] != "KR":
        k = ma.pick(p, r"[가-힣 ]+", ma.rom_ko, ma.cut_ko); nm = EN.get(p["id"]) or ascii_(p["name"])
        AUTO["ko"][p["id"]] = KO.get(p["id"]) or ma.kana_ko(EN[p["id"]]) if p["id"] in ("suginami", "shinagawa") else KO.get(p["id"]) if p["id"] in WRONG else KO.get(p["id"]) or (k[1] if k and k[0] >= 0.5 and p["id"] not in EN else ma.kana_ko(nm) if p["cc"] == "JP" else None)
    if p["cc"] not in ("KR", "JP", "CN", "TW", "HK"):
        j = ma.pick(p, r"[ァ-ヶー・＝ ]+", ma.rom_ja, ma.cut_ja); AUTO["ja"][p["id"]] = j[1] if j and j[0] >= 0.5 else None
ids = {p["id"] for p in P}
MISS = []
for lg, m in LOC.items():
    for i, v in m.items():
        if i in ids: N.setdefault(i, {})[lg] = v
        else: MISS.append(i)
MISS += [i for i in EN if i not in ids]
def km(a, b, c, d):
    p = math.pi / 180; h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))
KREN = {"kr-11110": "Seoul Jongno-gu", "kr-11260": "Seoul Jungnang-gu", "kr-26260": "Busan Dongnae-gu", "kr-47940": "Ulleung-gun", "kr-x19": "Incheon Cheongna", "kr-x29": "Incheon Baengnyeongdo"}   # 소리가 바뀌는 이름(로마자 표기법)
def en_kr(p):
    if p["id"] in KREN: return KREN[p["id"]]
    out = []
    for w in p["ko"].split():
        m = re.match(r"^(.+)(구|군)$", w); r = rr(m[1]).replace(" ", "") + ("-gu" if m[2] == "구" else "-gun") if m and len(w) > 2 or m and w in ("중구", "동구", "서구", "남구", "북구") else rr(w).replace(" ", "")
        out.append(r[:1].upper() + r[1:])
    return " ".join(out)
P = [p for p in P if p["id"] not in DROP]; rows = []; by = defaultdict(list)
_ar = r"[\u0600-\u06ff\u200c \-]+"; _hi = r"[\u0900-\u097f ]+"
SCRIPT = {**{c: _ar for c in ("EG", "IQ", "MA", "DZ", "TN", "JO", "LB", "AE", "IR", "AF", "PK")}, "TH": r"[\u0e00-\u0e7f ]+", "IN": r"[\u0900-\u097f\u0980-\u09ff ]+", "NP": _hi, "BD": r"[\u0980-\u09ff ]+"}
CAN = {"01": "AB", "02": "BC", "03": "MB", "04": "NB", "05": "NL", "07": "NS", "08": "ON", "09": "PE", "10": "QC", "11": "SK", "12": "YT", "13": "NT", "14": "NU"}
MANY = {k for k, c in Counter((v["name"], v["countrycode"]) for v in G.values() if v["countrycode"] in ("US", "CA")).items() if c > 1}   # 미국·캐나다: 같은 이름이 여럿이면 주를 붙인다
def state(name, cc, a1): return f"{name}, {CAN.get(a1, a1) if cc == 'CA' else a1}" if (name, cc) in MANY and a1 else name
for p in P:
    if p["cc"] == "KR" and not p.get("v1"): p["name"] = en_kr(p)
    elif not p.get("v1"): p["name"] = EN.get(p["id"]) or (ascii_(p["name"]) if p["cc"] in STRIP else p["name"])
    if p["cc"] in ("US", "CA") and not p.get("v1"): p["name"] = state(p["name"], p["cc"], p.get("a"))
    if p["id"] in WHERE: p["name"] += ", " + WHERE[p["id"]][0]
    if p["id"] == "sendai-18": p["name"] = "Satsumasendai"
    for x in filter(None, EXO.get(p["name"], "").split(";")): N.setdefault(p["id"], {}).setdefault(*x.split("=", 1))
    n = {k: v for k, v in N.get(p["id"], {}).items() if v and v != p["name"]}
    if p["cc"] == "JP" and HAN.fullmatch(n.get("ja", "")): n["zh"] = T2S(J2T(n["ja"])); n["zh-Hant"] = J2T(n["ja"])
    if p["cc"] == "CN" and n.get("zh") and S2T(n["zh"]) != n["zh"] and p["id"] != "taizhou-02": n["zh-Hant"] = S2T(n["zh"])
    if p["cc"] in ("TW", "HK") and n.get("zh-Hant") and T2S(n["zh-Hant"]) != n["zh-Hant"]: n["zh"] = T2S(n["zh-Hant"])
    if p["cc"] in ("CN", "TW", "HK") and (n.get("zh-Hant") or n.get("zh")): n.setdefault("ja", T2J(n.get("zh-Hant") or n["zh"]))   # 일본에서는 중국·대만 땅이름을 일본 한자로 적는다
    st = p["name"].rsplit(", ", 1)[1] if ", " in p["name"] and p["cc"] in ("US", "CA") else None
    for lg in ("ko", "ja"):
        v = AUTO[lg].get(p["id"])
        if v and lg not in n: n[lg] = v + (f" ({st})" if st else f" ({WHERE[p['id']][1]})" if lg == "ko" and p["id"] in WHERE else "")
    if p.get("v1"): n = {k: v for k, v in n.items() if k == "ko" and False}
    assert "\t" not in p["name"] and ";" not in p["name"] and "~" not in p["name"]
    rows.append("\t".join([p["id"], p["name"], f"{p['lat']:g}", f"{p['lon']:g}", p["cc"], str(p["k"]), ";".join(f"{k}={v}" for k, v in n.items())])); by[p["cc"]].append(p)
WORD = re.compile(r"[\s\-'’‘`.·・＝=,()]+")
def words(x): return [ma.key(x)] + [ma.key(w) for w in WORD.split(x) if w and w not in ("gu", "gun")]
nl = []
for p, row in zip(P, rows):
    f = row.split("\t"); mine = [f[1]] + [x.split("=", 1)[1] for x in f[6].split(";") if x] + [AUTO[lg].get(p["id"]) for lg in ("ko", "ja")] + [p.get("ko")]
    own = [k for k in dict.fromkeys(k for x in mine if x for k in words(x)) if k]
    a = G[str(p["g"])]["alternatenames"] if p.get("g") and p["id"] not in WRONG else []
    other = [k for k in dict.fromkeys(ma.key(x) for y in a if ma.KEEP.fullmatch(y) for x in (scripts(y) if HAN.fullmatch(y) else [y])) if len(k) > 1 and k not in own and "|" not in k]
    nl.append("|" + "|".join(own) + "||" + "".join(k + "|" for k in other) + "\t" + p["id"])
open(OUT + "/names.tsv", "w", encoding="utf-8", newline="\n").write("\n".join(nl) + "\n")
open(OUT + "/places.tsv", "w", encoding="utf-8", newline="\n").write("\n".join(rows) + "\n")
used = {p.get("g") for p in P}; T = []; seen = set()
for v in sorted(G.values(), key=lambda v: -v["population"]):
    cc = v["countrycode"]
    if cc not in by or cc == "KR" or v["geonameid"] in used: continue
    if cc == "JP" and WN & set(v["alternatenames"]): continue
    d, q = min(((km(p["lat"], p["lon"], v["latitude"], v["longitude"]), p["id"]) for p in by[cc]), key=lambda x: x[0]); nm = ascii_(v["name"]) if cc in STRIP else state(v["name"], cc, v["admin1code"])
    qn = next(p["name"] for p in by[cc] if p["id"] == q)
    if d > 150 or not nm or (nm == qn and d < 8) or (nm, cc, q) in seen: continue
    seen.add((nm, cc, q)); p = {"g": v["geonameid"], "name": v["name"]}; loc = {"JP": lambda: mn.ja(p), "CN": lambda: mn.zh(p, "gb2312"), "TW": lambda: mn.zh(p, "big5"), "RU": lambda: mn.cyr(p, False), "UA": lambda: mn.cyr(p, True)}.get(cc, lambda: None)()
    alt = [x for x in v["alternatenames"] if SCRIPT.get(cc) and re.fullmatch(SCRIPT[cc], x)][:4] if cc in SCRIPT else []
    ko = ma.pick(p, r"[가-힣 ]+", ma.rom_ko, ma.cut_ko); ko = ko[1] if ko and ko[0] >= 0.5 else ma.kana_ko(re.sub(r"(cho|machi)$", "", nm.lower()) if cc == "JP" and len(nm) > 8 else nm) if cc == "JP" else None
    names = list(dict.fromkeys([nm.replace("|", " ")] + [x for x in [loc, ko, *alt] if x and x != nm]))
    ks = [ma.key(x) for x in names]
    if v["population"] >= 200000: ks += [k for k in dict.fromkeys(ma.key(x) for y in v["alternatenames"] if ma.KEEP.fullmatch(y) for x in (scripts(y) if HAN.fullmatch(y) else [y])) if len(k) > 1 and k not in ks and "|" not in k]
    T.append("\t".join(["|".join(names), q, str(round(d)), cc, "|" + "|".join(ks) + "|"]))
import importlib; sys.path.insert(0, "/home/claude/pol/tools"); KT, kmiss = importlib.import_module("kr_towns").build(P); assert not kmiss, kmiss
T = ["\t".join([n, i, "0", "KR", "|" + ma.key(n) + "|" + (n[:-1] + "면|" if n[-1] == "읍" else "")]) for n, i in KT] + T   # 한국 읍·면·동이 맨 앞(찾을 때 400줄에서 끊는다). 읍은 「면」으로 쳐도 찾는다(대소면 → 대소읍)
for ja, en, ko, la, lo in WARDS:
    d, q = min(((km(p["lat"], p["lon"], float(la), float(lo)), p["id"]) for p in by["JP"]), key=lambda x: x[0]); T.append("\t".join([f"{en}|{ja}|{ko}", q, str(round(d)), "JP", "|" + "|".join(ma.key(x) for x in (en, ja, ko, ja[:-1] if len(ja) > 2 else ja)) + "|"]))
open(OUT + "/towns.tsv", "w", encoding="utf-8", newline="\n").write("\n".join(T) + "\n")
json.dump(P, open("places_clean.json", "w"), ensure_ascii=False, separators=(",", ":"))
dup = [k for k, c in Counter((p["name"], p["cc"]) for p in P).items() if c > 1]
lost = [i for i in {**KO, **WHERE} if i not in ids]
import gzip, os
print("고침표에 있지만 목록에 없는 것", MISS, lost, {f: (os.path.getsize(OUT + "/" + f), len(gzip.compress(open(OUT + "/" + f, "rb").read()))) for f in ("places.tsv", "towns.tsv", "names.tsv")}); print("places", len(P), "towns", len(T), "같은 이름", dup[:20]); print([r for r in rows if "\tKR\t" in r][28:34], [r for r in rows if "\tKR\t" in r][150:156]); print(T[:4], [t for t in T if t.endswith("JP")][:4])
