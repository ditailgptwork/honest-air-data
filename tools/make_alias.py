"""다른 나라 말로 적은 이름: 한국어·일본어(가타카나)는 화면 이름으로, 나머지 전부는 찾기에만 쓴다. GeoNames(CC BY 4.0)."""
import difflib, json, re, sys, unicodedata
G = json.load(open(sys.argv[1])); P = json.load(open("places_raw.json"))
I = "g kk n d tt r m b pp s ss  j jj ch k t p h".split(" "); V = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split(" ")
F = " k k k n n n t l l l l l l l l m p p t t ng t t k t p t".split(" ")
def rom_ko(s):
    o = ""
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172: o += I[c // 588] + V[c % 588 // 28] + F[c % 28]
    return o
K1 = dict(zip("アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポヴァィゥェォャュョッー",
 "a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho ma mi mu me mo ya yu yo ra ri ru re ro wa o n ga gi gu ge go za ji zu ze zo da ji zu de do ba bi bu be bo pa pi pu pe po v a i u e o ya yu yo".split() + ["", ""]))
def rom_ja(s): return re.sub(r"(?<=[^aiueo])[iu](?=[aeiou])", "", "".join(K1.get(c, "") for c in s))
def asc(s): return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode())
def skel(s): return re.sub(r"(.)\1+", r"\1", s.replace("ph", "f").replace("c", "k").replace("q", "k").replace("x", "ks").replace("v", "b").replace("w", "u").replace("l", "r").replace("y", "i").replace("eo", "o").replace("eu", "").replace("f", "p").replace("z", "j").replace("th", "s"))
def score(a, b): a, b = skel(a), skel(b); return difflib.SequenceMatcher(None, a, b).ratio()
def pick(p, rx, rom, cut):
    A = G[str(p["g"])]["alternatenames"] if p.get("g") else []; n = asc(p["name"]); best = None
    for a in A:
        if not re.fullmatch(rx, a): continue
        b = cut(a)
        if len(b) < 2: continue
        s = score(rom(b), n)
        if best is None or (s, -len(b)) > (best[0], -len(best[1])): best = (s, b)
    return best
def cut_ko(a):
    b = re.sub(r" (시|군|구|현|주|도|읍|면)$", "", a.strip()); return b
def cut_ja(a): return re.sub(r"(シティー?|市)$", "", a.strip()) if len(a) > 6 else a.strip()
# 외래어 표기법(일본어): 로마자 이름 → 한글. 어두의 k·t·ch는 ㄱ·ㄷ·ㅈ, 나머지는 ㅋ·ㅌ·ㅊ, 겹닿소리는 ㅅ 받침, n은 ㄴ 받침
_S = {"":"아이우에오","s":"사 스세소","n":"나니누네노","h":"하히후헤호","m":"마미무메모","y":"야 유 요","r":"라리루레로","w":"와    ","g":"가기구게고","z":"자 즈제조","d":"다  데도","b":"바비부베보","p":"파피푸페포","k":"카키쿠케코","t":"타  테토"}
SY = {c + v: h[i] for c, h in _S.items() for i, v in enumerate("aiueo") if h[i] != " "}
SY.update({"shi": "시", "chi": "치", "tsu": "쓰", "fu": "후", "ji": "지", "ja": "자", "ju": "주", "jo": "조", "sha": "샤", "shu": "슈", "sho": "쇼", "cha": "차", "chu": "추", "cho": "초"})
for c, h in {"ky": "캬큐쿄", "gy": "갸규교", "ny": "냐뉴뇨", "hy": "햐휴효", "my": "먀뮤묘", "ry": "랴류료", "by": "뱌뷰뵤", "py": "퍄퓨표"}.items(): SY.update({c + v: h[i] for i, v in enumerate("auo")})
FIRST = {"카": "가", "키": "기", "쿠": "구", "케": "게", "코": "고", "캬": "갸", "큐": "규", "쿄": "교", "타": "다", "테": "데", "토": "도", "치": "지", "차": "자", "추": "주", "초": "조"}
def kana_ko(name):
    out = ""
    for w in re.split(r"[\s\-]+", unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()):
        i = 0; o = ""; w = re.sub(r"tch", "cch", w); w = re.sub(r"uu|oo|ou|ii", lambda m: m[0][0], w)
        while i < len(w):
            for n in (4, 3, 2, 1):
                x = w[i:i + n]
                if x in SY: h = SY[x]; o += FIRST.get(h, h) if not o else h; i += len(x); break
            else:
                fin = 4 if w[i] in "nm" else 19 if i + 1 < len(w) and w[i] == w[i + 1] else None   # ㄴ, ㅅ
                if fin is None or not o: return None
                o = o[:-1] + chr(ord(o[-1]) + fin); i += 1
        out += o
    return out
MARK = lambda s: "".join(c for c in s if unicodedata.category(c) != "Mn")
def key(s):
    s = MARK(unicodedata.normalize("NFD", s.lower())).replace("ı", "i").replace("ø", "o").replace("ł", "l").replace("đ", "d").replace("ß", "ss")
    return re.sub(r"[\s\-'’‘`.·・＝=,()]+", "", unicodedata.normalize("NFC", s))
KEEP = re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff\u0370-\u03ff\u1f00-\u1fff\u0400-\u052f\u0530-\u058f\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u10a0-\u10ff\u1200-\u137f\u1780-\u17ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7a3\u200c \-'’.ー・々]+$")
if __name__ == "__main__":
    KO, JA, AL, low = {}, {}, {}, []
    for p in P:
        if p["cc"] != "KR":
            k = pick(p, r"[가-힣 ]+", rom_ko, cut_ko)
            if k and k[0] >= 0.5: KO[p["id"]] = k[1]
            elif k: low.append((p["name"], k[1], round(k[0], 2)))
        if p["cc"] not in ("JP", "CN", "TW", "HK"):
            j = pick(p, r"[ァ-ヶー・＝ ]+", rom_ja, cut_ja)
            if j and j[0] >= 0.5: JA[p["id"]] = j[1]
        a = G[str(p["g"])]["alternatenames"] if p.get("g") else []
        ks = []
        for x in a:
            if not KEEP.fullmatch(x): continue
            y = key(x)
            if len(y) >= 2 and y not in ks: ks.append(y)
        if ks: AL[p["id"]] = ks
    json.dump({"ko": KO, "ja": JA, "alias": AL}, open(sys.argv[2], "w"), ensure_ascii=False, separators=(",", ":"))
    import gzip
    t = "\n".join(k + "\t|" + "|".join(v) for k, v in AL.items()).encode(); print("ko", len(KO), "ja", len(JA), "alias", len(AL), sum(map(len, AL.values())), "raw", len(t), "gz", len(gzip.compress(t)))
    N = {p["id"]: p for p in P}
    for cc in ("JP", "CN", "US"): print("==", cc, " ".join(f"{N[i]['name']}={v}" for i, v in KO.items() if N[i]["cc"] == cc)[:5200])
    print("== low", low[:150])
