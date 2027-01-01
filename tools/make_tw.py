"""Taiwan by township and Hong Kong by district: places for the pipeline (places.json) and the app (places.tsv, names.tsv,
towns.tsv). Names, codes and points of Taiwan: the CWA's own township list in F-D0047-093.zip (Open Government Data License).
usage: make_tw.py <F-D0047-093.zip> <places.json> <assets folder>"""
import io, json, math, re, sys, unicodedata, zipfile
import xml.etree.ElementTree as E
from opencc import OpenCC
ZIP, PJ, AS = sys.argv[1:4]
T2S, _J = OpenCC("t2s").convert, OpenCC("t2jp").convert
T2J = lambda s: _J(s).replace("竜", "龍").replace("芦", "蘆")  # as Japanese print writes these places
NS = {"c": "urn:cwa:gov:tw:cwacommon:0.1"}
ORDER = "63 65 68 66 67 64 10017 10018 10004 10005 10007 10008 10009 10020 10010 10013 10002 10015 10014 10016 09020 09007".split()
SAME = {"桃園區": "taoyuan", "彰化市": "chang-hua", "淡水區": "danshui", "斗六市": "douliu", "南投市": "nantou", "臺東市": "taitung", "花蓮市": "hualien-city",
        "竹東鎮": "zhudong", "宜蘭市": "yilan", "埔里鎮": "puli", "苗栗市": "miaoli"}  # already places of their own, by their plain name
HK = """central|Central and Western|中西區|22.284|114.152;wan-chai|Wan Chai|灣仔|22.277|114.175;eastern|Eastern District|東區|22.284|114.224;southern|Southern District|南區|22.247|114.158
yau-tsim-mong|Yau Tsim Mong|油尖旺|22.311|114.171;sham-shui-po|Sham Shui Po|深水埗|22.331|114.162;kowloon-city|Kowloon City|九龍城|22.328|114.188;wong-tai-sin|Wong Tai Sin|黃大仙|22.342|114.194
kwun-tong|Kwun Tong|觀塘|22.313|114.225;tsuen-wan|Tsuen Wan|荃灣|22.371|114.114;tuen-mun|Tuen Mun|屯門|22.391|113.977;yuen-long|Yuen Long|元朗|22.445|114.022
north|Sheung Shui and Fanling|北區 上水粉嶺|22.498|114.132;tai-po|Tai Po|大埔|22.451|114.165;sai-kung|Sai Kung and Tseung Kwan O|西貢 將軍澳|22.312|114.259;sha-tin|Sha Tin|沙田|22.382|114.188
kwai-tsing|Kwai Chung and Tsing Yi|葵青|22.357|114.125;islands|Tung Chung|離島 東涌|22.289|113.943"""
MARKS, GAPS = re.compile(r"[\u0300-\u036f]+"), re.compile(r"[\s\-'’‘`.·・＝=,()]+")


def key(s):  # the rule of Cities.key and of make_assets.py
    s = MARKS.sub("", unicodedata.normalize("NFD", s.lower()))
    return GAPS.sub("", unicodedata.normalize("NFC", s))


def km(a, b, c, d):
    h = math.sin(math.radians(c - a) / 2) ** 2 + math.cos(math.radians(a)) * math.cos(math.radians(c)) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def line(own, more, i):
    a = list(dict.fromkeys(key(x) for x in own if x))
    b = [x for x in dict.fromkeys(key(x) for x in more if x) if x not in a]
    return "|" + "|".join(a) + "||" + "".join(x + "|" for x in b) + "\t" + i


z = zipfile.ZipFile(ZIP)
places, rows, names, also = [], [], [], {}
k, n_in_k = 1, 0
for code in ORDER:
    a, b = (E.fromstring(z.read(f"{code}_72hr_{x}.xml")) for x in ("CH", "EN"))
    en = {l.findtext("c:Geocode", None, NS): l.findtext("c:LocationName", None, NS) for l in b.iterfind(".//c:Location", NS)}
    county, cen = a.findtext(".//c:LocationsName", None, NS), b.findtext(".//c:LocationsName", None, NS)
    c0, ce = county[:-1].replace("臺", "台"), re.sub(r" (City|County)$", "", cen)
    if c0 == "連江":
        c0, ce = "馬祖", "Matsu"
    locs = a.findall(".//c:Location", NS)
    size = len(locs) if len(locs) <= 30 else math.ceil(len(locs) / 2)
    for j, l in enumerate(locs):
        g, zh = l.findtext("c:Geocode", None, NS), l.findtext("c:LocationName", None, NS)
        la, lo = round(float(l.findtext("c:Latitude", None, NS)), 3), round(float(l.findtext("c:Longitude", None, NS)), 3)
        e = re.sub(r" (Districts?|Distric|Townshipp?|City)$", "", en[g]).replace("WestCentral", "West Central")
        t0 = zh.replace("臺", "台")
        if zh in SAME and not (zh == "信義區"):
            also[SAME[zh]] = [t0, c0 + t0, county + zh, county.replace("臺", "台") + t0, T2S(t0), en[g]]
            continue
        if j and j % size == 0:
            k += 1
        full = f"{e} District, {ce}" if e in ("East", "West", "South", "North", "Central", "West Central") else e if e == ce else f"{e}, {ce}"
        i, show = f"tw-{g}", f"{c0} {t0}"
        places.append({"id": i, "name": full, "lat": la, "lon": lo, "cc": "TW", "tz": "Asia/Taipei", "k": k})
        loc = f"zh-Hant={show};zh={T2S(show)};ja={T2J(show)}"
        rows.append("\t".join([i, full, str(la), str(lo), "TW", str(k), loc]))
        bare = t0[:-1] if len(t0) > 2 else t0
        names.append((i, [full, e, ce, show, c0, t0, bare], [county + zh, county.replace("臺", "台") + t0, zh, c0.replace("台", "臺") + zh, T2S(show), T2S(t0), T2J(show), T2J(t0), e + " District" if e in full else e, f"{ce} {e}"], bare, la, lo))
    k += 1
for r in re.split(r"[;\n]", HK):
    i, e, zh, la, lo = r.split("|")
    i = "hk-" + i
    show = zh.split(" ")[0] if zh.startswith(("北區", "離島", "西貢")) else zh
    show = {"北區": "上水、粉嶺", "離島": "東涌", "西貢": "西貢、將軍澳", "東區": "港島東區", "南區": "港島南區"}.get(show, show)
    places.append({"id": i, "name": e, "lat": float(la), "lon": float(lo), "cc": "HK", "tz": "Asia/Hong_Kong", "k": 1})
    rows.append("\t".join([i, e, la, lo, "HK", "1", f"zh-Hant={show};zh={T2S(show)};ja={T2J(show)}"]))
    names.append((i, [e, show] + e.split(" and ") + re.split(r"[ 、]", zh) + show.split("、"), ["香港" + show, "香港" + zh.split(" ")[0], "Hong Kong " + e, T2S(show), T2S(zh)], show, float(la), float(lo)))

# ---- the app
P = io.open(f"{AS}/places.tsv", encoding="utf-8").read().rstrip("\n").split("\n")
P = [x for x in P if not x.startswith(("tw-", "hk-"))] + rows
old = {x.split("\t")[0]: x.split("\t") for x in P}
N = [x for x in io.open(f"{AS}/names.tsv", encoding="utf-8").read().rstrip("\n").split("\n") if not x.split("\t")[1].startswith(("tw-", "hk-"))]
for n, x in enumerate(N):  # the eleven that are there already answer to their township's name too
    i = x.split("\t")[1]
    if i in also:
        keys, more = x.split("\t")[0], [key(y) for y in also[i]]
        N[n] = keys + "".join(y + "|" for y in dict.fromkeys(more) if f"|{y}|" not in keys) + "\t" + i
for n, x in enumerate(N):  # a city's own name comes before its districts, which carry it as well
    i = x.split("\t")[1]
    for c, w in (("taipei", ("台北", "臺北", "台北市", "臺北市")), ("hong-kong", ("香港",))):
        if i == c:
            own, more = x.split("\t")[0].split("||", 1)
            add = [y for y in map(key, w) if f"|{y}|" not in own + "|"]
            N[n] = own + "".join("|" + y for y in add) + "||" + more + "\t" + i
W, kept, gone = [], 0, 0
HKTO = {"Kowloon": "yau-tsim-mong", "Hong Kong Island": "central", "Victoria": "central", "Tseung Kwan O": "sai-kung", "Kwai Chung": "kwai-tsing", "Tin Shui Wai": "yuen-long", "Fanling": "north", "Ma On Shan": "sha-tin",
        "Kowloon City Centre": "kowloon-city", "Tsing Yi Town": "kwai-tsing", "Aberdeen": "southern", "San Tung Chung Hang": "islands", "Tung Chung": "islands", "Sha Tin Wai": "sha-tin", "Shap Pat Heung": "yuen-long", "Pok Fu Lam": "southern",
        "Nam Cheong": "sham-shui-po", "Kowloon West End": "yau-tsim-mong", "Mong Kok": "yau-tsim-mong", "Siu Lek Yuen": "sha-tin", "Sau Mau Ping": "kwun-tong", "Tiu Keng Leng": "sai-kung", "LOHAS Park": "sai-kung", "Mei Foo": "sham-shui-po",
        "Ping Shan": "yuen-long", "Kai Tak": "kowloon-city", "Jordan": "yau-tsim-mong", "Pat Heung": "yuen-long", "Yuen Long San Hui": "yuen-long", "Yuen Long Kau Hui": "yuen-long",
        "Whampoa": "kowloon-city", "Whampoa Garden": "kowloon-city", "Ma Tau Wai": "kowloon-city", "Choi Wan": "wong-tai-sin", "Choi Wan Estate (I & II)": "wong-tai-sin", "Tsz Wan Shan": "wong-tai-sin", "Tsz Ching Estate": "wong-tai-sin",
        "Lower Wong Tai Sin Estate (I & II)": "wong-tai-sin", "Chuk Yuen": "wong-tai-sin", "Kennedy Town": "central", "Mei Foo Sun Chuen": "sham-shui-po", "Shek Kip Mei Estate": "sham-shui-po", "Hang Hau": "sai-kung", "Sai Kung": "sai-kung",
        "Tai Koo": "eastern", "Taikoo Shing": "eastern", "Yau Tong": "kwun-tong", "Laguna City": "kwun-tong", "Tai Kok Tsui": "yau-tsim-mong", "Yau Ma Tei": "yau-tsim-mong", "Tsim Sha Tsui": "yau-tsim-mong", "Shek Lei": "kwai-tsing",
        "South Horizons": "southern", "South Horizons (Estate)": "southern", "Lei Tung": "southern", "Wah Fu": "southern", "Shek O": "southern", "Chek Chue": "southern", "Leighton Hill": "wan-chai", "Sham Tseng": "tsuen-wan",
        "Tai Wo Hau": "kwai-tsing", "Wu Kai Sha": "sha-tin", "Fo Tan": "sha-tin", "Tai Wai": "sha-tin", "Shuen Wan": "tai-po", "Hong Lok Yuen": "tai-po", "Kam Tin": "yuen-long", "Ha Tsuen": "yuen-long", "Fairview Park": "yuen-long", "Sheung Shui": "north"}
for d, l in {"kowloon-city": "Ho Man Tin;Sung Wong Toi;Kowloon Tong;Tak Long Estate;Hok Yuen;Laguna Verde;Oi Man Estate;To Kwa Wan;Tung Tau Estate", "islands": "Cheung Chau;Discovery Bay", "sha-tin": "Shui Chuen O;Keng Hau;Tai Shui Hang;Wo Che;Kam Ying;Sun Tin Wai;Pok Hong;Lee On;City One",
             "yuen-long": "San Tin", "tuen-mun": "Tuen Mun San Hui;Sam Shing;Butterfly", "yau-tsim-mong": "Olympic;Kadoorie;Prince Edward", "central": "The Peak;Mount Davis;Mid Levels", "sham-shui-po": "So Uk;So Uk Estate;Un Chau Estate;Shek Kip Mei;Pak Tin Estate;Hoi Lai Estate;Fu Cheong Estate",
             "eastern": "Siu Sai Wan Estate;Sai Wan Ho;Heng Fa Chuen;Aldrich Bay;Braemar Hill;Fortress Hill;City Garden;Yiu Tung Estate", "kwun-tong": "Lam Tin", "southern": "Lei Tung Estate;Tin Wan;Wong Chuk Hang", "wong-tai-sin": "San Po Kong;Choi Hung Estate;Chuk Yuen North Estate;Wang Tau Hom;Wang Tau Hom Estate",
             "tai-po": "Tai Mei Tuk", "tsuen-wan": "Discovery Park;Ting Kau"}.items():
    HKTO.update({x: d for x in l.split(";")})
TWTO = {"Neili": ("tw-", "中壢"), "New Taipei City": ("tw-", "板橋")}
extra, left = {}, []
for x in io.open(f"{AS}/towns.tsv", encoding="utf-8").read().rstrip("\n").split("\n"):
    f = x.split("\t")
    if f[0] in ("Chaozhou|潮洲", "Xizhou|溪洲"):  # 潮州 and 溪州, which are places now
        gone += 1
        continue
    if f[3] == "TW":
        zh = next((w for w in f[0].split("|") if re.fullmatch(r"[\u4e00-\u9fff]+", w)), "")
        to = TWTO.get(f[0].split("|")[0])
        if to:
            f[1], f[2] = next(a[0] for a in names if a[0].startswith("tw-") and a[3] == to[1]), "4"
            x = "\t".join(f)
        else:
            near = old[f[1]]
            hit = [a for a in names if a[0].startswith("tw-") and a[3] == zh and abs(km(float(near[2]), float(near[3]), a[4], a[5]) - float(f[2])) < 9]
            if hit:
                extra.setdefault(hit[0][0], []).extend(w for w in f[4].split("|") if w)
                gone += 1
                continue
            left.append(f[0])
    elif f[3] == "HK":
        e = f[0].split("|")[0]
        if e in HKTO:
            f[1], f[2] = "hk-" + HKTO[e], "2"
            x = "\t".join(f)
        else:
            hit = [a for a in names if a[0].startswith("hk-") and a[1][0] == e]
            if hit:
                extra.setdefault(hit[0][0], []).extend(w for w in f[4].split("|") if w)
                gone += 1
                continue
            left.append(f[0])
    W.append(x)
# places travellers type that are no township: name | its township | km
for r in """Jiufen|九份|지우펀:瑞芳:3;Shifen|十分|스펀:平溪:5;Yehliu|野柳|예류:萬里:3;Ximending|西門町|시먼딩:萬華:1;Sun Moon Lake|日月潭|르웨탄:魚池:4;Kenting|墾丁|컨딩:恆春:8;Taroko|太魯閣|타이루거:秀林:8
Yangmingshan|陽明山|양밍산:士林:7;Lukang|鹿港|루강:鹿港:1;Green Island|綠島|뤼다오:綠島:1;Orchid Island|蘭嶼|란위:蘭嶼:1;Xiaoliuqiu|小琉球|샤오류추:琉球:1;Hehuanshan|合歡山|허환산:仁愛:12;Anping|安平|안핑:安平:1""".replace("\n", ";").split(";"):
    n, t, d = r.split(":")
    to = next(a[0] for a in names if a[0].startswith("tw-") and a[3] == t and not (t == "仁愛" and a[0].startswith("tw-10017")))
    W.append("\t".join([n, to, d, "TW", "|" + "|".join(key(x) for x in n.split("|")) + "|"]))
for i, own, more, _, _, _ in names:
    N.append(line(own, more + extra.get(i, []), i))
for name, L in (("places.tsv", P), ("names.tsv", N), ("towns.tsv", W)):
    io.open(f"{AS}/{name}", "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
# ---- the pipeline
J = [p for p in json.load(io.open(PJ, encoding="utf-8")) if not p["id"].startswith(("tw-", "hk-"))] + places
s = io.open(PJ, encoding="utf-8").read()
io.open(PJ, "w", encoding="utf-8", newline="\n").write(json.dumps(J, ensure_ascii=False, separators=(",", ":")) + ("\n" if s.endswith("\n") else ""))
print("places", len(places), "groups", sorted({p["k"] for p in places}), "| app places", len(P), "names", len(N), "towns", len(W), "| towns that became places", gone, "| left as they were", left)
