"""Street addresses for the search: every street with its house numbers, split where two streets share a name."""
import json, math, re
from collections import Counter
import numpy as np
import engine as E
import osm
from homes import address_key, street_and_number

LINK_M = 800                    # points of one street are never further apart than this
SAME_M = 60                     # the same number listed twice


def download(path):
    """{"addresses": [[key, lat, lon, street, number]], "streets": [[name, lat, lon]]} from OpenStreetMap."""
    found, streets = [], []
    for el in osm.select(lambda kind, t: "addr:street" in t and "addr:housenumber" in t, center=True):
        c, t = el.get("center") or el, el["tags"]
        for n in re.split(r"[;,]", t["addr:housenumber"]):
            if n.strip():
                found.append([address_key(f"{t['addr:street']} {n}"), round(c["lat"], 6), round(c["lon"], 6), t["addr:street"].strip(), n.strip()])
    for el in osm.select(lambda kind, t: kind == "way" and "highway" in t and "name" in t):
        g = el["geometry"]
        streets += [[el["tags"]["name"].strip(), round(g[k]["lat"], 5), round(g[k]["lon"], 5)] for k in sorted({0, len(g) // 2, len(g) - 1})]
    if not found and not streets:
        raise ValueError("the map has no addresses")
    path.write_text(json.dumps({"addresses": found, "streets": streets}, ensure_ascii=False), encoding="utf-8")


def _parts(xy):
    """Group number per point. Two streets with the same name in different places get different numbers."""
    group, cells = [-1] * len(xy), {}
    for i, (x, y) in enumerate(xy):
        cells.setdefault((int(x // LINK_M), int(y // LINK_M)), []).append(i)
    n = 0
    for start in range(len(xy)):
        if group[start] >= 0:
            continue
        todo, group[start] = [start], n
        while todo:
            i = todo.pop()
            cx, cy = int(xy[i][0] // LINK_M), int(xy[i][1] // LINK_M)
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    for j in cells.get((cx + a, cy + b), ()):
                        if group[j] < 0 and math.dist(xy[i], xy[j]) <= LINK_M:
                            group[j] = n
                            todo.append(j)
        n += 1
    return group


def _number(text):
    """"12 a" -> "12A". Empty when it does not start with a digit."""
    m = re.match(r"\s*(\d+)(?!\d)(?:\s*([a-zA-Z])(?![a-zA-Z]))?", text)
    return m[1] + (m[2] or "").upper() if m else ""


def table(found, buildings, around):
    """[[street, area, lat, lon, "12 14A ...", [lat, lon, ...], [positions that are approximate]]], places in 1/100000 degree from the street's middle."""
    streets = {}
    def put(name, number, lat, lon, sure):
        key = address_key(name)
        if len(key) > 2:
            streets.setdefault(key, []).append((name, number, lat, lon, sure))
    for _, lat, lon, street, number in found["addresses"]:
        put(street, _number(number), lat, lon, True)
    for name, lat, lon in found["streets"]:
        put(name, "", lat, lon, True)
    for b in buildings:                         # the building list knows some numbers that the map does not
        m = re.match(r"(.*?)[\s,]+(?:nr\.?\s*)?(\d+\s?[a-zA-Z]?)$", street_and_number(b["address"]))
        if m and not b.get("sure"):
            put(m[1], _number(m[2]), b["lat"], b["lon"], False)
    out = []
    for points in streets.values():
        xy = [E.xy(p[2], p[3]) for p in points]
        group = _parts(xy)
        for g in range(max(group) + 1):
            mine = [k for k in range(len(points)) if group[k] == g]
            if not any(points[k][4] for k in mine):         # a street the map does not know at all
                continue
            mid = np.median(np.array([points[k][2:4] for k in mine]), axis=0)
            middle = min(mine, key=lambda k: math.dist(xy[k], E.xy(*mid)))
            name = Counter(points[k][0] for k in mine if points[k][4]).most_common(1)[0][0]
            numbers = {}
            for k in sorted(mine, key=lambda k: not points[k][4]):       # sure ones first
                n = points[k][1]
                if n and n not in numbers:
                    numbers[n] = k
            order = sorted(numbers, key=lambda n: (int(re.match(r"\d+", n)[0]), n))
            la, lo = round(points[middle][2] * 1e5), round(points[middle][3] * 1e5)
            spots = [v for n in order for v in (round(points[numbers[n]][2] * 1e5) - la, round(points[numbers[n]][3] * 1e5) - lo)]
            out.append([name, "", la, lo, " ".join(order), spots, [i for i, n in enumerate(order) if not points[numbers[n]][4]]])
    if around and out:
        x, y = E.xy(np.array([s[2] / 1e5 for s in out]), np.array([s[3] / 1e5 for s in out]))
        for a in range(0, len(out), 2000):
            for s, area in zip(out[a:a + 2000], around.area_names(x[a:a + 2000], y[a:a + 2000])):
                s[1] = area or ""
    return sorted(out, key=lambda s: (s[0], s[2]))
