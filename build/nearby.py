"""What is around a zone: kindergartens, schools, shops... from OpenStreetMap.

It is read from the city's map (osm.py) and kept in data/places-v4.json.
"""
import json, math, re, unicodedata
from collections import Counter
import numpy as np
import engine as E
import osm

WALK_MIN = 15
RADIUS_M = WALK_MIN * 60 * E.WALK_MPS / E.DETOUR      # straight-line reach of a 15 min walk
FAR_M = 10_000                                        # "nearest one" is looked up this far

# (id, label, rule). A rule is a list of alternatives; each maps OSM key -> accepted values.
CATEGORIES = [
    ("kindergarten", "Kindergartens", [{"amenity": "kindergarten|childcare"}]),
    ("school", "Schools", [{"amenity": "school"}]),
    ("grocery", "Supermarkets and food shops", [{"shop": "supermarket|convenience|greengrocer|bakery|butcher"}, {"amenity": "marketplace"}]),
    ("park", "Parks", [{"leisure": "park|garden"}]),
    ("playground", "Playgrounds", [{"leisure": "playground"}]),
    ("restaurant", "Restaurants", [{"amenity": "restaurant"}]),
    ("fast_food", "Fast food", [{"amenity": "fast_food"}]),
    ("cafe", "Cafes", [{"amenity": "cafe"}]),
    ("mall", "Malls", [{"shop": "mall"}]),
    ("fun", "Cinemas and theatres", [{"amenity": "cinema|theatre"}, {"leisure": "bowling_alley|escape_game"}]),
    ("pool", "Swimming pools", [{"leisure": "swimming_pool|water_park"}, {"leisure": "sports_centre", "sport": "swimming"}]),
    ("gym", "Gyms and sports centres", [{"leisure": "fitness_centre|sports_centre"}]),
    ("health", "Clinics and hospitals", [{"amenity": "clinic|hospital|doctors"}]),
    ("pharmacy", "Pharmacies", [{"amenity": "pharmacy"}]),
]


AREAS = "suburb|quarter|neighbourhood"


def landmark(t):
    """Named places that are only for search: ministries, offices, stations, squares, named buildings... -> what it is, or None."""
    if "name" not in t or "highway" in t:
        return None
    if t.get("office") == "government" or "government" in t:
        return "institution"
    if t.get("office") == "diplomatic":
        return "embassy"
    if t.get("place") in PLACES:
        return "square" if t["place"] == "square" else "neighbourhood"
    if t.get("railway") in ("station", "halt"):
        return "metro station" if t.get("station") == "subway" or t.get("subway") == "yes" else "train station"
    if t.get("aeroway") in ("aerodrome", "terminal"):
        return "airport"
    for key, what in (("office", "office"), ("military", "military"), ("healthcare", "healthcare"), ("historic", "historic place"), ("craft", "workshop"), ("club", "club")):
        if key in t:
            return what
    if t.get("natural") == "water":
        return "water"
    if "landuse" in t:
        return "area"
    if "building" in t:                         # not "Bloc M12", "C4" or "Corp B"
        words = norm(t["name"]).split()
        return "building" if any(re.fullmatch(r"[^\W\d]{3,}", w) for w in words) and words[0] not in ("bloc", "blocul", "bl", "corp", "corpul", "scara", "tronson", "garaj") else None
    return None


PLACES = {"suburb", "quarter", "neighbourhood", "square", "town", "village", "locality"}


def wanted(kind, t):
    """Shops, facilities and neighbourhood names. Parks come separately, with their outline."""
    if kind == "node" and t.get("place") in AREAS.split("|") and "name" in t:
        return True
    if t.get("leisure") in ("park", "garden"):
        return False
    if any(t.get(k) in v for k, v in UNNAMED.items()):
        return True
    if "shop" in t and ("name" in t or "brand" in t):
        return True
    return "name" in t and ("tourism" in t or "leisure" in t or "amenity" in t and t["amenity"] not in DULL) or landmark(t) is not None


# Kinds that count even without a name, and named ones nobody searches for
UNNAMED = {}
for _, _, _rules in CATEGORIES:
    for _rule in _rules:
        _k = next(iter(_rule))
        UNNAMED.setdefault(_k, set()).update(set(_rule[_k].split("|")) - {"park", "garden", "swimming_pool"})
DULL = {"parking", "parking_space", "bench", "atm", "taxi", "shelter", "waste", "charging_station", "clock", "parking_entrance", "bicycle_parking", "vending_machine", "toilets", "recycling"}


def download(path):
    found = [*osm.select(wanted, center=True),
             *osm.select(lambda kind, t: t.get("leisure") in ("park", "garden") and "name" in t)]      # the centre of a big park can be far from its gate
    path.write_text(json.dumps(parse(found), ensure_ascii=False), encoding="utf-8")


def _matches(tags, rule):
    return all(set(tags.get(k, "").split(";")) & set(v.split("|")) for k, v in rule.items())


def _points(el):
    if "lat" in el:
        return [(el["lat"], el["lon"])]
    if "center" in el:
        return [(el["center"]["lat"], el["center"]["lon"])]
    lines = [el.get("geometry") or []] + [m.get("geometry") or [] for m in el.get("members", [])]
    out = []
    for line in lines:
        line = [(p["lat"], p["lon"]) for p in line if p]
        for a, b in zip(line, line[1:]):            # a point at least every 50 m of outline
            n = max(1, math.ceil(math.dist(E.xy(*a), E.xy(*b)) / 50))
            out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out[::max(1, len(out) // 400)]


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return " ".join("".join(c if c.isalnum() else " " for c in s if not unicodedata.combining(c)).split())


def parse(elements):
    """-> {"items": [{name, brand, what, street, cats, points}], "areas": [[name, lat, lon]]}"""
    items, areas, seen = [], [], {}
    main = lambda t: any(k in t for k in ("shop", "leisure", "tourism")) or "amenity" in t and t["amenity"] not in DULL
    for el in sorted(elements, key=lambda el: not main(el.get("tags", {}))):       # a shop wins over the building with its name
        tags, pts = el.get("tags", {}), _points(el)
        if not pts:
            continue
        name = tags.get("name") or tags.get("brand") or ""
        if tags.get("place") in AREAS.split("|") and "lat" in el:
            areas.append([name, *pts[0]])
        if tags.get("leisure") == "swimming_pool" and not name:
            continue                                # mostly backyard and hotel pools
        solo = not main(tags)
        what = landmark(tags) or "" if solo else next(tags[k] for k in ("shop", "amenity", "leisure", "tourism") if k in tags)
        cats = [c for c, _, rules in CATEGORIES if any(_matches(tags, r) for r in rules)]
        if tags.get("access") in ("private", "no") and (cats or "leisure" in tags or not name):
            continue                                # not for everyone. A ministry is still a place to go to
        x, y = E.xy(*pts[0])                        # same place mapped as a point and as a building
        same = solo and what in ("building", "area", "office", "workshop")       # often drawn around the place itself. A station and a square with one name are two places
        if name and any((w == what or same) and math.dist((x, y), q) < (300 if solo else 150) for w, q in seen.get(norm(name), [])):
            continue
        seen.setdefault(norm(name), []).append((what, (x, y)))
        also = [norm(tags[k]) for k in ("alt_name", "short_name", "official_name", "old_name", "name:ro", "name:en") if tags.get(k)]
        items.append({"name": name, "brand": tags.get("brand", ""), "what": what.replace("_", " "),
                      "street": tags.get("addr:street", ""), "cats": cats, "solo": solo,
                      "also": " | ".join(dict.fromkeys(a for a in also if a and a not in norm(name))), "points": [[round(a, 6), round(b, 6)] for a, b in pts]})
    return {"items": items, "areas": areas}


def _flat(items):
    owner = np.array([i for i, p in enumerate(items) for _ in p["points"]], dtype=int)
    pts = np.array([q for p in items for q in p["points"]], dtype=float).reshape(-1, 2)
    return owner, pts


class Nearby:
    def __init__(self, path, walker=None):
        from streets import Straight
        self.walker = walker or Straight()
        data = json.loads(path.read_text(encoding="utf-8"))
        self.items, self.areas = data["items"], data["areas"]
        for p in self.items:
            p["n"], p["b"] = norm(p["name"]), norm(p["brand"])
        self.cats = []
        for cat, label, _ in CATEGORIES:
            items = [p for p in self.items if cat in p["cats"]]
            self.cats.append((cat, label, [p["name"] for p in items], *_flat(items)))

    def area_names(self, xs, ys, reach=1500):
        """Closest neighbourhood name on OpenStreetMap, for each cell."""
        if not self.areas:
            return [None] * len(xs)
        ax, ay = E.xy(*np.array([a[1:] for a in self.areas], dtype=float).T)
        d = np.hypot(xs[:, None] - ax, ys[:, None] - ay)
        return [self.areas[k][0] if m <= reach else None for k, m in zip(d.argmin(1).tolist(), d.min(1).tolist())]

    def search(self, text):
        """Suggestions: whole groups ("any Lidl", "any school") and single places."""
        q = norm(text)
        if len(q) < 2:
            return {"groups": [], "places": []}
        hit = lambda s: s.startswith(q) or f" {q}" in s
        words = q.split()

        def tier(p):
            """How well a place matches: its name starts like this, contains it, is also called this, or has all the words."""
            if p["n"].startswith(q):
                return 0
            if hit(p["n"]) or hit(p["b"]):
                return 1
            if hit(p["also"]):
                return 2
            text = f' {p["n"]} {p["also"]}'
            return 3 if len(words) > 1 and all(f" {w}" in text for w in words) else None
        groups = [{"key": "cat:" + c, "label": label, "count": len(names)}
                  for c, label, names, *_ in self.cats if hit(norm(label)) and names]
        found = [(t, p) for p in self.items if (t := tier(p)) is not None]
        shown = {}
        for t, p in found:
            if t > 1 or p["solo"]:
                continue
            shown.setdefault(p["b"] or p["n"], Counter())[p["brand"] or p["name"]] += 1
        chains = [(k, c.most_common(1)[0][0], len(self._members(k))) for k, c in shown.items() if k]
        groups += [{"key": k, "label": label, "count": n}
                   for k, label, n in sorted(chains, key=lambda x: (not x[0].startswith(q), -x[2])) if n > 1][:5]
        found.sort(key=lambda x: (x[0], len(x[1]["n"])))
        return {"groups": groups, "places": [{"name": p["name"], "what": p["what"], "street": p["street"],
                "lat": p["points"][0][0], "lon": p["points"][0][1]} for _, p in found[:7]]}

    def _members(self, key):
        if key.startswith("cat:"):
            return [p for p in self.items if key[4:] in p["cats"]]
        return [p for p in self.items if not p["solo"] and (p["b"] == key or p["n"] == key or p["n"].startswith(key + " "))]

    def nearest(self, key, cells):
        """For each cell (lat, lon, snapped points): km on foot to the closest member of the group, and which one."""
        items = self._members(key)
        if not items:
            return None
        owner, pts = _flat(items)
        m, who = self.walker.nearest(pts, cells[0], cells[1], 3000, cells[2])
        return {"km": np.round(m / 1000, 3).tolist(), "who": owner[who].tolist(), "items": [[p["name"], *p["points"][0]] for p in items],
                "at": [pts[k].tolist() for k in who.tolist()]}

    def needs(self, cells):
        """Walking minutes from each cell to the closest place of each everyday kind."""
        kinds = [("food shop", "grocery"), ("pharmacy", "pharmacy"), ("clinic", "health"), ("park", "park"), ("kindergarten", "kindergarten"),
                 ("school", "school"), ("place to eat", "restaurant", "cafe", "fast_food"), ("gym", "gym")]
        out = {"kinds": [], "min": []}
        for label, *cats in kinds:
            pts = np.concatenate([c[4] for c in self.cats if c[0] in cats])
            if not len(pts):
                continue
            m, _ = self.walker.nearest(pts, cells[0], cells[1], 2000, cells[2])
            out["kinds"].append(label)
            out["min"].append(np.round(m / E.WALK_MPS / 60).astype(int).tolist())
        return out if out["kinds"] else None

    def around(self, lat, lon, most=40):
        px, py = E.xy(lat, lon)
        out = []
        for cat, label, names, owner, pts in self.cats:
            x, y = E.xy(pts[:, 0], pts[:, 1])
            d = np.hypot(x - px, y - py)
            order = np.argsort(d, kind="stable")
            close = order[d[order] <= RADIUS_M * 1.3]                    # could be within the walk; measure on the streets
            m = np.full(len(d), np.inf)
            if len(close):
                m[close] = self.walker.meters(lat, lon, pts[close, 0], pts[close, 1], WALK_MIN * 60 * E.WALK_MPS)
            ok = np.nonzero(np.isfinite(m))[0]
            seen, items = set(), []
            for k in ok[np.argsort(m[ok], kind="stable")].tolist():
                if owner[k] not in seen:
                    seen.add(owner[k])
                    if len(items) < most:
                        items.append({"name": names[owner[k]], "min": max(1, round(m[k] / E.WALK_MPS / 60)), "lat": pts[k, 0], "lon": pts[k, 1]})
            count = len(seen)
            if not items and len(d) and d[order[0]] <= FAR_M:             # nothing close: say how far the nearest is
                k = int(order[0])
                items.append({"name": names[owner[k]], "min": max(WALK_MIN + 1, round(E.walk_s(d[k]) / 60)), "lat": pts[k, 0], "lon": pts[k, 1]})
            out.append({"id": cat, "label": label, "count": count, "items": items})
        return out
