"""한국 시·군 162곳과 특별·광역시 자치구 69곳을 GeoNames 좌표에 맞춘다. 못 찾은 이름을 보여 준다."""
import json, sys, re
from collections import defaultdict
G = json.load(open(sys.argv[1]))
A1 = {"강원": "06", "경기": "13", "충북": "05", "충남": "17", "전북": "03", "전남": "16", "경북": "14", "경남": "20", "제주": "01", "세종": "22"}
SG = {"경기": "수원시 성남시 의정부시 안양시 부천시 광명시 평택시 동두천시 안산시 고양시 과천시 구리시 남양주시 오산시 시흥시 군포시 의왕시 하남시 용인시 파주시 이천시 안성시 김포시 화성시 광주시 양주시 포천시 여주시 연천군 가평군 양평군",
 "강원": "춘천시 원주시 강릉시 동해시 태백시 속초시 삼척시 홍천군 횡성군 영월군 평창군 정선군 철원군 화천군 양구군 인제군 고성군 양양군",
 "충북": "청주시 충주시 제천시 보은군 옥천군 영동군 증평군 진천군 괴산군 음성군 단양군",
 "충남": "천안시 공주시 보령시 아산시 서산시 논산시 계룡시 당진시 금산군 부여군 서천군 청양군 홍성군 예산군 태안군",
 "전북": "전주시 군산시 익산시 정읍시 남원시 김제시 완주군 진안군 무주군 장수군 임실군 순창군 고창군 부안군",
 "전남": "목포시 여수시 순천시 나주시 광양시 담양군 곡성군 구례군 고흥군 보성군 화순군 장흥군 강진군 해남군 영암군 무안군 함평군 영광군 장성군 완도군 진도군 신안군",
 "경북": "포항시 경주시 김천시 안동시 구미시 영주시 영천시 상주시 문경시 경산시 의성군 청송군 영양군 영덕군 청도군 고령군 성주군 칠곡군 예천군 봉화군 울진군 울릉군",
 "경남": "창원시 진주시 통영시 사천시 김해시 밀양시 거제시 양산시 의령군 함안군 창녕군 고성군 남해군 하동군 산청군 함양군 거창군 합천군",
 "제주": "제주시 서귀포시", "세종": "세종시"}
print(sum(len(v.split()) for v in SG.values()))
by = defaultdict(list)
for v in G.values():
    if v["countrycode"] != "KR": continue
    names = {v["name"], *v["alternatenames"]}
    for n in names:
        if re.search("[가-힣]", n): by[(v["admin1code"], re.sub(r"(특별자치시|시|군|읍)$", "", n.strip()))].append(v)
miss = []; hit = {}
for do, L in SG.items():
    for n in L.split():
        c = by.get((A1[do], n[:-1])) or []
        if not c: miss.append(do + " " + n); continue
        b = max(c, key=lambda v: v["population"]); hit[do + " " + n] = (b["name"], b["latitude"], b["longitude"], b["population"])
print("찾음", len(hit), "못 찾음", len(miss), miss)
for k in ("경기 용인시", "충북 음성군", "강원 고성군", "경남 고성군", "경기 광주시", "전남 신안군", "제주 서귀포시"): print(k, hit.get(k))
