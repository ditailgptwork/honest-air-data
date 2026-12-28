"""그 나라 말로 적은 이름을 GeoNames 다른 이름에서 고른다. 말 표시가 없어서 글자와 규칙으로 고르고, 이상한 것은 표로 고친다."""
import json, re, sys, difflib, unicodedata
G = json.load(open(sys.argv[1])); P = json.load(open("places_raw.json")); OUT = sys.argv[2]
def alts(p): return [x for x in G[str(p["g"])]["alternatenames"]] if p.get("g") else []
def enc(x, c):
    try: x.encode(c); return True
    except UnicodeEncodeError: return False
def ja(p):
    A = [x for x in alts(p) if re.fullmatch(r"[\u4e00-\u9fff々ヶケノ之がつ\u3040-\u30ff]+", x) and re.search(r"[\u4e00-\u9fff]", x) or re.fullmatch(r"[\u3040-\u309f]+[市町]", x)]
    B = [x for x in A if re.search(r"(市|町|都|区|村)$", x) and enc(x, "cp932")]
    B = [x for x in B if not re.fullmatch(r"[\u3040-\u309f\u30a0-\u30ff]+", x[:-1]) or x[:-1] in ("さいたま", "いわき", "つくば", "うるま", "むつ")] or B
    if B:
        b = min(B, key=lambda x: (len(x), x)); return b[:-1] if b[-1] in "市都町" and len(b) > 2 else b
    C = [x for x in A if enc(x, "cp932")]; return min(C, key=len) if C else None
def zh(p, codec):
    A = [x for x in alts(p) if re.fullmatch(r"[\u4e00-\u9fff]+", x) and enc(x, codec)]
    B = [x for x in A if x.endswith("市") and len(x) > 2]
    if B: return min(B, key=lambda x: (len(x), x))[:-1]
    A = [re.sub(r"(县|縣|区|區|镇|鎮)$", "", x) if len(x) > 2 else x for x in A if 2 <= len(x) <= 5]; return min(A, key=lambda x: (len(x), x)) if A else None
TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ", ["a","b","v","g","d","e","yo","zh","z","i","y","k","l","m","n","o","p","r","s","t","u","f","kh","ts","ch","sh","shch","","y","","e","yu","ya","i","yi","ye","g"]))
def lat(x, uk): return "".join(("h" if ch == "г" and uk else "y" if ch == "и" and uk else TR.get(ch, "")) for ch in x.lower())
def cyr(p, uk):
    okc = r"[А-ЩЬЮЯІЇЄҐа-щьюяіїєґ' \-]+" if uk else r"[А-ЯЁа-яё \-]+"
    A = [x for x in alts(p) if re.fullmatch(okc, x) and len(x) > 2 and x[0].isupper()]
    n = unicodedata.normalize("NFKD", p["name"]).encode("ascii", "ignore").decode().lower().replace("'", "")
    return max(A, key=lambda x: (round(difflib.SequenceMatcher(None, lat(x, uk), n).ratio(), 3), -len(x))) if A else None
def ar(p, fa):
    good = r"[\u0621-\u063a\u0641-\u064a \-]+" if not fa else r"[\u0622-\u063a\u0641\u0642\u0644-\u0648\u067e\u0686\u0698\u06a9\u06af\u06cc\u200c \-]+"
    A = [x for x in alts(p) if re.fullmatch(good, x)]
    if not A: return None
    return max(A, key=lambda x: ((x.endswith("ة") + x.startswith("ال") + ("أ" in x or "إ" in x)) if not fa else 0, -len(x)))
def plain(p, rx): A = [x for x in alts(p) if re.fullmatch(rx, x)]; return min(A, key=len) if A else None
LATIN = {"de": {"munich": "München", "nuremberg": "Nürnberg"}, "it": {"rome": "Roma", "milan": "Milano", "naples": "Napoli", "turin": "Torino", "genoa": "Genova", "florence": "Firenze", "padua": "Padova", "syracuse": "Siracusa", "mestre": "Venezia-Mestre"},
         "pl": {"warsaw": "Warszawa"}, "es": {"seville": "Sevilla", "gasteiz-vitoria": "Vitoria-Gasteiz", "donostia-san-sebastian": "San Sebastián", "castello-de-la-plana": "Castellón de la Plana", "lleida": "Lleida"}, "fr": {}, "pt": {}, "tr": {}, "vi": {}}
R = {}; miss = []
for p in P:
    cc = p["cc"]; o = {}
    if p.get("ko"): o["ko"] = p["ko"]
    if p.get("v1") and cc != "KR": continue                 # 108곳은 앱 안에 이미 이름표가 있다
    if cc == "JP": o["ja"] = ja(p)
    if cc in ("CN",): o["zh"] = zh(p, "gb2312")
    if cc in ("TW", "HK", "MO"): o["zh-Hant"] = zh(p, "big5")
    if cc in ("RU", "BY", "KZ", "KG", "UZ", "TJ", "TM", "AM", "AZ", "GE", "MD", "LV", "LT", "EE"): o["ru"] = cyr(p, False)
    if cc == "UA": o["uk"] = cyr(p, True); o["ru"] = cyr(p, False)
    if cc in ("EG", "IQ", "MA", "DZ", "TN", "JO", "LB", "AE", "SY", "YE", "LY", "SD", "KW", "QA", "BH", "PS", "MR", "DJ", "EH"): o["ar"] = ar(p, False)
    if cc in ("IR", "AF"): o["fa"] = ar(p, True)
    if cc == "TH": o["th"] = plain(p, r"[\u0e00-\u0e7f]+")
    if cc in ("IN", "NP"): o["hi"] = plain(p, r"[\u0900-\u097f ]+")
    if cc == "BD": o["bn"] = plain(p, r"[\u0980-\u09ff ]+")
    if cc == "PK": o["ur"] = plain(p, r"[\u0600-\u06ff ]+")
    for lg, m in LATIN.items():
        if p["id"] in m: o[lg] = m[p["id"]]
    for k in [k for k, v in o.items() if not v]: miss.append(f"{cc}:{p['name']}:{k}"); del o[k]
    if o: R[p["id"]] = o
json.dump(R, open(OUT, "w"), ensure_ascii=False, separators=(",", ":")); print("이름 있는 곳", len(R), "못 찾음", len(miss)); print(miss[:60])
for cc, k in (("JP", "ja"), ("CN", "zh"), ("TW", "zh-Hant"), ("RU", "ru"), ("UA", "uk"), ("EG", "ar"), ("IQ", "ar"), ("MA", "ar"), ("DZ", "ar"), ("IR", "fa"), ("TH", "th"), ("IN", "hi"), ("BD", "bn"), ("PK", "ur")):
    print("==", cc, " ".join(f"{p['name']}={R[p['id']][k]}" for p in P if p["cc"] == cc and k in R.get(p["id"], {})))
