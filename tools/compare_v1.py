"""Set the v1 files just built beside the ones on the air: same cities, same fields, same kinds of answers?
Used on the places branch before a merge. Prints a short report; exit code 1 when something is missing."""
import json
import math
import sys
import urllib.request
from collections import Counter
from pathlib import Path

LIVE = "https://ditailgptwork.github.io/honest-air-data/v1"
SITE = Path("site/v1")


def live(name):
    with urllib.request.urlopen(f"{LIVE}/{name}?t=1", timeout=60) as r:  # noqa: S310
        return json.loads(r.read())


def shape(x, depth=0):
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in sorted(x.items())} if depth < 4 else "{}"
    if isinstance(x, list):
        return [shape(x[0], depth + 1)] if x and depth < 4 else []
    return type(x).__name__


def keys(x, pre="", out=None):
    out = set() if out is None else out
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(pre + k)
            keys(v, pre + k + ".", out)
    elif isinstance(x, list) and x and isinstance(x[0], dict):
        for v in x:
            keys(v, pre + "[].", out)
    return out


bad = 0
st_l, st_n = live("status.json"), json.loads((SITE / "status.json").read_text(encoding="utf-8"))
print("live", st_l["generated"], "new", st_n["generated"])
for k in sorted(set(st_l) | set(st_n)):
    a, b = st_l.get(k), st_n.get(k)
    if a != b and k not in ("generated",):
        print(" status", k, "|", json.dumps(a, ensure_ascii=False)[:260], "->", json.dumps(b, ensure_ascii=False)[:260])
idx_l, idx_n = live("index.json"), json.loads((SITE / "index.json").read_text(encoding="utf-8"))
print("index same", {k: v for k, v in idx_l.items() if k != "generated"} == {k: v for k, v in idx_n.items() if k != "generated"})
ccs = sorted(p.stem for p in (SITE / "c").glob("*.json"))
src_l, src_n, wx_l, wx_n, logs, temps, lost, new = Counter(), Counter(), Counter(), Counter(), [], [], Counter(), Counter()
for cc in ccs:
    L = {r["id"]: r for r in live(f"c/{cc}.json")["cities"]}
    N = {r["id"]: r for r in json.loads((SITE / "c" / f"{cc}.json").read_text(encoding="utf-8"))["cities"]}
    if set(L) != set(N):
        bad += 1
        print(" cities differ", cc, sorted(set(L) ^ set(N)))
    for i in sorted(set(L) & set(N)):
        a, b = L[i], N[i]
        src_l[(a.get("air") or {}).get("src")] += 1
        src_n[(b.get("air") or {}).get("src")] += 1
        wx_l[(a.get("wx") or {}).get("src")] += 1
        wx_n[(b.get("wx") or {}).get("src")] += 1
        for k in keys(a) - keys(b):
            lost[k] += 1
        for k in keys(b) - keys(a):
            new[k] += 1
        x, y = (a.get("air") or {}).get("pm25"), (b.get("air") or {}).get("pm25")
        if x and y:
            logs.append((abs(math.log(max(y, 0.5) / max(x, 0.5))), i, x, y))
        t, u = (a.get("wx") or {}).get("temp"), (b.get("wx") or {}).get("temp")
        if t is not None and u is not None:
            temps.append((abs(t - u), i, t, u))
print("air", dict(src_l), "->", dict(src_n))
print("wx", dict(wx_l), "->", dict(wx_n))
print("fields lost", lost.most_common(12))
print("fields new", new.most_common(12))
logs.sort(reverse=True)
temps.sort(reverse=True)
if logs:
    print("pm2.5 median ratio x%.2f, largest" % math.exp(sorted(v[0] for v in logs)[len(logs) // 2]), [v[1:] for v in logs[:6]])
if temps:
    print("temp median diff %.1f, largest" % sorted(v[0] for v in temps)[len(temps) // 2], [v[1:] for v in temps[:4]])
for f in ("quakes", "ledger", "rainbook", "radiation", "radbook"):
    p = SITE / f"{f}.json"
    print(f, p.exists(), p.stat().st_size if p.exists() else 0)
sys.exit(1 if bad or len(ccs) < 40 else 0)
