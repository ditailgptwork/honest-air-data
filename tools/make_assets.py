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
from korean_romanizer.romanizer import Romanizer
def rr(w): return Romanizer(w).romanize()
def ascii_(s): return re.sub(r"[‘’ʻ`']", "", unicodedata.normalize("NFKD", s.replace("ʿ", "").replace("ʾ", "")).encode("ascii", "ignore").decode()).strip()
STRIP = {"JP", "IN", "IR", "IQ", "EG", "PK", "BD", "AF", "NP", "MA", "AE", "LB", "JO", "RU", "UA", "TH"}
EN = {"aihara": "Sagamihara", "edogawe": "Edogawa", "minamirinkan": "Yamato", "honmachi": "Yatsushiro", "kukichuo": "Kuki", "sekimachi": "Seki", "youkaichi": "Higashiomi", "tondabayashicho": "Tondabayashi", "sandacho": "Sanda", "narutocho-mitsuishi": "Naruto", "niitsu-honcho": "Niitsu",
      "katori-shi": "Katori", "nara-shi": "Nara", "fukui-shi": "Fukui", "kashihara-shi": "Kashihara", "tottori-shi": "Tottori", "chikushino-shi": "Chikushino", "minato": "Wakayama", "guankou": "Liuyang", "heshan": "Yiyang", "puyang": "Pujiang", "zhu-cheng-city": "Zhucheng", "chang-hua": "Changhua", "hualien-city": "Hualien", "chiayi-city": "Chiayi", "danshui": "Tamsui",
      "al-mawsil-al-jadidah": "Mosul", "al-basrah-al-qadimah": "Basra", "al-ashir-min-ramadan": "10th of Ramadan City", "marsa-matruh": "Marsa Matruh", "pravyi-bereh": "Mariupol", "rasapudipalem": "Visakhapatnam", "kanayannur": "Kochi", "chanda": "Chandrapur", "nowrangapur": "Nabarangpur", "teni": "Theni", "tumkur": "Tumakuru", "barddhaman": "Bardhaman", "sholapur": "Solapur",
      "nagar-naluakot": "Saturia", "budta": "Cotabato", "nia-valencia": "Valencia", "magugpo-poblacion": "Tagum", "kota-kuala-muda": "Sungai Petani", "thi-tran-thuan-chau": "Thuận Châu", "ban-i-chang": "Ban Chang", "birganj": "Birgunj", "rayong": "Rayong", "gasteiz-vitoria": "Vitoria-Gasteiz", "donostia-san-sebastian": "San Sebastián"}
LOC = {"ja": {"aihara": "相模原", "suginami": "杉並区", "edogawe": "江戸川区", "shinagawa": "品川区", "iwaki": "いわき", "tsukuba": "つくば", "minamirinkan": "大和", "matsusaka": "松阪", "ishinomaki": "石巻", "hanamaki": "花巻", "isahaya": "諫早", "honmachi": "八代", "katori-shi": "香取", "ryugasaki": "龍ケ崎", "youkaichi": "東近江", "saitama": "さいたま", "tatsuno": "たつの", "minato": "和歌山", "kure": "呉", "tsu": "津", "kashiwa": "柏", "asahi": "旭"},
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
def en_kr(p):
    out = []
    for w in p["ko"].split():
        m = re.match(r"^(.+)(구|군)$", w); r = rr(m[1]).replace(" ", "") + ("-gu" if m[2] == "구" else "-gun") if m and len(w) > 2 or m and w in ("중구", "동구", "서구", "남구", "북구") else rr(w).replace(" ", "")
        out.append(r[:1].upper() + r[1:])
    return " ".join(out)
P = [p for p in P if p["id"] not in DROP]; rows = []; by = defaultdict(list)
CAN = {"01": "AB", "02": "BC", "03": "MB", "04": "NB", "05": "NL", "07": "NS", "08": "ON", "09": "PE", "10": "QC", "11": "SK", "12": "YT", "13": "NT", "14": "NU"}
MANY = {k for k, c in Counter((v["name"], v["countrycode"]) for v in G.values() if v["countrycode"] in ("US", "CA")).items() if c > 1}   # 미국·캐나다: 같은 이름이 여럿이면 주를 붙인다
def state(name, cc, a1): return f"{name}, {CAN.get(a1, a1) if cc == 'CA' else a1}" if (name, cc) in MANY and a1 else name
for p in P:
    if p["cc"] == "KR" and not p.get("v1"): p["name"] = en_kr(p)
    elif not p.get("v1"): p["name"] = EN.get(p["id"]) or (ascii_(p["name"]) if p["cc"] in STRIP else p["name"])
    if p["cc"] in ("US", "CA") and not p.get("v1"): p["name"] = state(p["name"], p["cc"], p.get("a"))
    n = {k: v for k, v in N.get(p["id"], {}).items() if v and v != p["name"]}
    if p.get("v1"): n = {k: v for k, v in n.items() if k == "ko" and False}
    assert "\t" not in p["name"] and ";" not in p["name"] and "~" not in p["name"]
    rows.append("\t".join([p["id"], p["name"], f"{p['lat']:g}", f"{p['lon']:g}", p["cc"], str(p["k"]), ";".join(f"{k}={v}" for k, v in n.items())])); by[p["cc"]].append(p)
open(OUT + "/places.tsv", "w", encoding="utf-8", newline="\n").write("\n".join(rows) + "\n")
used = {p.get("g") for p in P}; T = []; seen = set()
for v in sorted(G.values(), key=lambda v: -v["population"]):
    cc = v["countrycode"]
    if cc not in by or cc == "KR" or v["geonameid"] in used: continue
    d, q = min(((km(p["lat"], p["lon"], v["latitude"], v["longitude"]), p["id"]) for p in by[cc]), key=lambda x: x[0]); nm = ascii_(v["name"]) if cc in STRIP else state(v["name"], cc, v["admin1code"])
    qn = next(p["name"] for p in by[cc] if p["id"] == q)
    if d > 150 or not nm or (nm == qn and d < 8) or (nm, cc, q) in seen: continue
    seen.add((nm, cc, q)); p = {"g": v["geonameid"], "name": v["name"]}; loc = {"JP": lambda: mn.ja(p), "CN": lambda: mn.zh(p, "gb2312"), "TW": lambda: mn.zh(p, "big5"), "RU": lambda: mn.cyr(p, False), "UA": lambda: mn.cyr(p, True)}.get(cc, lambda: None)()
    T.append("\t".join([nm.replace("|", " ") + (f"|{loc}" if loc and loc != nm else ""), q, str(round(d)), cc]))
open(OUT + "/towns.tsv", "w", encoding="utf-8", newline="\n").write("\n".join(T) + "\n")
json.dump(P, open("places_clean.json", "w"), ensure_ascii=False, separators=(",", ":"))
dup = [k for k, c in Counter((p["name"], p["cc"]) for p in P).items() if c > 1]
print("고침표에 있지만 목록에 없는 것", MISS); print("places", len(P), "towns", len(T), "같은 이름", dup[:20]); print([r for r in rows if "\tKR\t" in r][28:34], [r for r in rows if "\tKR\t" in r][150:156]); print(T[:4], [t for t in T if t.endswith("JP")][:4])
