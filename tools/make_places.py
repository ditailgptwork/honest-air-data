"""places.json 만들기(한 번만 돌림). 한국은 시·군·구를 손으로(경계 검사 통과), 다른 나라는 GeoNames(CC BY 4.0)에서 큰 곳부터.
이미 고른 곳과 너무 가까우면 건너뛴다. 결과: id·이름·위경도·나라·시간대·묶음(k), 한국은 예보 권역(r)과 한글 이름(ko)."""
import json, math, re, sys, unicodedata
from collections import Counter, defaultdict
sys.path.insert(0, "/home/claude/pol/tools"); import kr_list
G = json.load(open(sys.argv[1])); OLD = json.load(open("cities.json")); OUT = sys.argv[2]; CODES = json.load(open("/home/claude/pol/tools/kr_codes.json"))
RULE = defaultdict(lambda: (250000, 35))
for cc in ("US", "CA", "AU"): RULE[cc] = (50000, 22)
for cc in ("GB", "DE", "FR", "ES", "IT", "PL"): RULE[cc] = (50000, 18)
RULE["JP"] = (60000, 14); RULE["TW"] = (80000, 14)
for cc in ("HK", "SG", "KR"): RULE[cc] = (10**9, 1)
RULE["CN"] = (700000, 50); RULE["IN"] = (100000, 30)   # 인도는 공식 측정소가 530곳이라 촘촘하게
for cc in ("BR", "MX", "ID", "PH", "TR", "RU"): RULE[cc] = (150000, 40)
for cc in ("TH", "VN", "MY", "CO", "AR", "CL", "PE", "ZA", "MA", "DZ", "TN", "UA", "IQ", "JO", "LB", "AE", "EG"): RULE[cc] = (100000, 40)
for cc in ("NG", "PK", "IR", "BD"): RULE[cc] = (250000, 40)
# 2026-12-29: 나머지 나라 전부. 스토어에는 176개국에 나가 있는데 자료는 64개국뿐이라 암스테르담에서도 파리 공기가 나왔다.
RICH = "NL BE LU CH AT DK IE PT CZ GR HU IL SK SI HR EE LV LT RO BG MT CY RS".split(); WIDE = "SE NO FI IS NZ".split()
for cc in RICH: RULE[cc] = (30000, 18)
for cc in WIDE: RULE[cc] = (20000, 22)
SKIP = {"KP", "SA", "OM", "AQ", "BV", "HM", "TF", "GS", "PN", "SJ", "CC", "CX", "NF", "NU", "VA", "SH"}   # SA·OM: 기상 자료를 알리는 데 허가가 필요(법을 다 읽을 때까지), KP: 스토어가 없음
def km(a, b, c, d):
    p = math.pi / 180; h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))
def slug(n): return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()).strip("-")
ccs = {c["cc"] for c in OLD}; keep = []; by = defaultdict(list); byid = {}
def add(r): keep.append(r); by[r["cc"]].append(r); byid[r["id"]] = r
for c in OLD: add(dict(id=c["id"], name=c["name"], lat=c["lat"], lon=c["lon"], cc=c["cc"], tz=c["tz"], v1=1))
# ---- 한국
V1KO = {"경기 수원시": "suwon", "경기 성남시": "seongnam", "경기 고양시": "goyang", "경기 의정부시": "uijeongbu", "경기 평택시": "pyeongtaek", "충북 청주시": "cheongju", "충북 충주시": "chungju", "충남 천안시": "cheonan",
        "전북 전주시": "jeonju", "전북 군산시": "gunsan", "경남 창원시": "changwon", "경남 진주시": "jinju", "경북 포항시": "pohang", "경북 안동시": "andong", "강원 춘천시": "chuncheon", "강원 원주시": "wonju", "강원 강릉시": "gangneung",
        "전남 목포시": "mokpo", "전남 여수시": "yeosu", "제주 제주시": "jeju", "세종 세종시": "sejong"}
METRO = {"서울": "seoul", "부산": "busan", "대구": "daegu", "인천": "incheon", "광주": "gwangju", "대전": "daejeon", "울산": "ulsan"}
NORTH = "의정부시 동두천시 고양시 구리시 남양주시 파주시 양주시 포천시 연천군 가평군".split(); EAST = "강릉시 동해시 속초시 삼척시 고성군 양양군".split()
def region(a, b):
    if a in METRO or a in ("세종", "제주", "충북", "충남", "전북", "전남", "경북", "경남"): return a
    if a == "경기": return None if b == "김포시" else "경기북부" if b in NORTH else "경기남부"
    if a == "강원": return None if b == "태백시" else "영동" if b in EAST else "영서"
EXTRA = [("경기", "용인 수지", 37.322, 127.098, "용인시"), ("경기", "용인 기흥", 37.280, 127.115, "용인시"), ("경기", "고양 일산동구", 37.659, 126.775, "고양시"), ("경기", "고양 일산서구", 37.675, 126.750, "고양시"), ("경기", "성남 분당", 37.383, 127.119, "성남시"),
         ("경기", "안산 단원", 37.319, 126.812, "안산시"), ("경기", "수원 권선", 37.258, 126.972, "수원시"), ("경기", "수원 영통", 37.260, 127.046, "수원시"), ("경기", "화성 동탄", 37.200, 127.095, "화성시"), ("경기", "부천 오정", 37.528, 126.795, "부천시"),
         ("경기", "평택 송탄", 37.080, 127.057, "평택시"), ("충북", "청주 흥덕", 36.646, 127.390, "청주시"), ("충북", "청주 오송", 36.620, 127.327, "청주시"), ("충북", "청주 오창", 36.712, 127.427, "청주시"), ("충남", "천안 서북", 36.878, 127.155, "천안시"),
         ("경남", "창원 마산", 35.197, 128.568, "창원시"), ("경남", "창원 진해", 35.133, 128.710, "창원시"), ("인천", "영종도", 37.493, 126.538, ""), ("인천", "청라", 37.538, 126.644, ""), ("인천", "검단", 37.602, 126.660, ""), ("인천", "동인천", 37.474, 126.632, ""), ("인천", "송도", 37.392, 126.640, ""),
         ("경북", "구미 인동", 36.103, 128.420, "구미시"), ("세종", "조치원", 36.601, 127.299, "세종시"), ("충남", "당진 송악", 36.910, 126.790, "당진시"), ("경기", "파주 운정", 37.713, 126.745, "파주시"), ("경기", "하남 미사", 37.563, 127.193, "하남시"), ("경기", "김포 구래", 37.645, 126.628, "김포시"),
         ("인천", "백령도", 37.966, 124.632, ""), ("인천", "연평도", 37.667, 125.697, ""), ("인천", "덕적도", 37.227, 126.146, "")]
for i, m in METRO.items(): byid[m].update(ko=i, r=i)
for a, b, la, lo in kr_list.P:
    if a + " " + b in V1KO: byid[V1KO[a + " " + b]].update(ko=re.sub("시$", "", b), r=region(a, b)); continue
    ko = f"{a} {b}" if a in METRO or b == "고성군" else re.sub("시$", "", b) if b != "광주시" else "경기 광주"
    add(dict(id="kr-" + CODES[a + " " + b], name=ko, ko=ko, lat=la, lon=lo, cc="KR", tz="Asia/Seoul", r=region(a, b)))
for j, (a, n, la, lo, b) in enumerate(EXTRA): ko = f"{a} {n}" if a == "인천" else n; add(dict(id=f"kr-x{j+1:02d}", name=ko, ko=ko, lat=la, lon=lo, cc="KR", tz="Asia/Seoul", r=region(a, b)))
# ---- 다른 나라
NEW = sorted({v["countrycode"] for v in G.values()} - ccs - SKIP); ccs |= set(NEW)
for cc in NEW:
    if cc not in RICH + WIDE: RULE[cc] = (60000, 35)
rows = sorted((v for v in G.values() if v["countrycode"] in ccs), key=lambda v: (v["countrycode"] in NEW, -v["population"]))   # 먼저 있던 나라부터: id가 그대로다
for v in rows:
    for r in by[v["countrycode"]]:
        if r.get("v1") and "g" not in r and km(r["lat"], r["lon"], v["latitude"], v["longitude"]) < 12: r["g"] = v["geonameid"]; break
for v in rows:
    cc = v["countrycode"]; mn, gap = RULE[cc]
    if v["population"] < mn and by[cc]: continue   # 작은 나라도 가장 큰 도시 하나는 넣는다
    la, lo = v["latitude"], v["longitude"]
    if any(km(r["lat"], r["lon"], la, lo) < gap for r in by[cc]): continue
    s = slug(v["name"]) or str(v["geonameid"])
    if s in byid: s = f"{s}-{(v['admin1code'] or cc).lower()}"
    if s in byid: s = f"{s}-{v['geonameid']}"
    add(dict(id=s, name=v["name"], lat=round(la, 2), lon=round(lo, 2), cc=cc, tz=v["timezone"], g=v["geonameid"], a=v["admin1code"]))
DROP = set(json.load(open("/home/claude/pol/tools/drop.json")))   # 모델 값을 못 보여 주는 나라에서 40km 안에 측정소도 없는 곳(12-29 시험 실행으로 확인)
keep = [r for r in keep if r["id"] not in DROP]
for cc in list(by): by[cc] = [r for r in by[cc] if r["id"] not in DROP]
for cc, L in by.items():           # 묶음 하나에 24곳쯤, 가까운 곳끼리
    n = max(1, math.ceil(len(L) / 24)); cols = max(1, round(math.sqrt(n))); L2 = sorted(L, key=lambda r: r["lon"]); w = math.ceil(len(L2) / cols); k = 0
    for i in range(0, len(L2), w):
        col = sorted(L2[i:i + w], key=lambda r: r["lat"]); m = max(1, round(len(col) / 24)); q = math.ceil(len(col) / m)
        for j in range(0, len(col), q):
            for r in col[j:j + q]: r["k"] = k
            k += 1
for r in keep:
    if r.get("r") is None: r.pop("r", None)
json.dump(keep, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
c = Counter(r["cc"] for r in keep); print("places", len(keep), "chunks", len({(r["cc"], r["k"]) for r in keep}), "ids", len(byid)); print(c.most_common())
out = []; T = O = N = 0
for cc in sorted(ccs):
    tot = n30 = o30 = 0
    for v in rows:
        if v["countrycode"] != cc: continue
        d = min(km(r["lat"], r["lon"], v["latitude"], v["longitude"]) for r in by[cc]); o = min(km(r["lat"], r["lon"], v["latitude"], v["longitude"]) for r in by[cc] if r.get("v1") or cc in NEW) if cc not in NEW else 999; p = v["population"]
        tot += p; n30 += p * (d <= 30); o30 += p * (o <= 30)
    if tot: out.append(f"{cc} {100*o30/tot:.0f}→{100*n30/tot:.0f}"); T += tot; O += o30; N += n30
print("30km 안 비율(%) 지금→새로:", " · ".join(out)); print("전체 %.0f → %.0f" % (100 * O / T, 100 * N / T))
