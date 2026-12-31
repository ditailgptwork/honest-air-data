"""pipeline/pollen_kr.json: when oak, pine and weed pollen are usually high at each Korean place.

From kp.json of the web calendar (05_Ventures/ditail_site_src/v4f/mkdata.py: the KMA's pollen risk index issued at 06 h for
the day, 2017-2026, KOGL type 1). For each kind: the middle day of the ten first days and of the ten last days with an index
of "high" or above, counted from April 1 or August 1 (null where most years had none), and for each week the days in ten at
"high" or above ("a" = ten).

    python tools/make_pollen_kr.py <kp.json> places.json pipeline/pollen_kr.json
"""
import json
import math
import sys

KIND = {"a": "oak", "b": "pine", "c": "weeds"}
WEEKS = {"a": 10, "b": 10, "c": 12}


def main(src, places, out):
    k = json.load(open(src, encoding="utf-8"))
    units = k["u"]
    by_id = {}
    for u in units:
        by_id.setdefault(u["i"], u)
        if u["n"] == "전체":  # a city as a whole goes before its districts
            by_id[u["i"]] = u
    single = [u for u in units if u["n"] != "전체"]

    def near(p):
        return min(single, key=lambda u: math.hypot(u["la"] - p["lat"], (u["lo"] - p["lon"]) * 0.8))

    def week(s, w):
        v = [int(c, 36) / 35 for c in s[w * 7:w * 7 + 7]]
        return "0123456789a"[round(sum(v) / len(v) * 10)] if v else "0"

    rows = {}
    for p in json.load(open(places, encoding="utf-8")):
        if p["cc"] != "KR":
            continue
        u = by_id.get(p["id"]) or near(p)
        rows[p["id"]] = {KIND[s]: [u["r" + s][0], u["r" + s][1], "".join(week(u[s], w) for w in range(WEEKS[s]))] for s in KIND}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"years": [k["y"][0], k["y"][-1]], "p": rows}, separators=(",", ":")) + "\n")
    print(len(rows), "places", rows["seoul"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
