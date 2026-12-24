"""What the homes in an area are like: age, seismic risk, asking price, greenery, noise.

Buildings and prices: King Imobiliare (kingimobiliare.ro), CC BY 4.0.
Their coordinates are approximate, so each address is checked against OpenStreetMap (check_places).
Greenery and main roads: OpenStreetMap contributors, ODbL.
"""
import csv, io, json, math, os, re, time, urllib.request
import numpy as np
import engine as E
import osm
import progress
from nearby import norm

BASE = "https://kingimobiliare.ro/date/"
CSVS = {"years": "an-constructie-blocuri", "risk": "risc-seismic-bucuresti", "prices": "indicele-king"}
AROUND_M = 500        # "in this area" for buildings
GREEN_M = 400         # half-width of the square used for the green share
PRICE_REACH_M = 1800  # a price applies up to this far from its neighbourhood's centre
LOCAL_M = 500         # a price asked at a building applies up to this far from it
PX = 25               # land raster, metres
PARK, GRASS, WATER = 1, 2, 4


def download_buildings(path):
    """Three files. The source allows 3 downloads a day (20 with a free key), so each one is kept as soon as it is here."""
    folder, texts, key = path.parent / "king", {}, os.environ.get("KING_KEY", "").strip()
    folder.mkdir(exist_ok=True)
    for name, page in CSVS.items():
        kept = folder / f"{name}.csv"
        if not kept.exists() or time.time() - kept.stat().st_mtime > 86400:
            req = urllib.request.Request(f"{BASE}{page}/?format=csv", headers={"User-Agent": progress.AGENT, **({"X-Api-Key": key} if key else {})})
            try:
                with progress.working(f"Downloading {name}"), urllib.request.urlopen(req, timeout=60) as r:
                    text = r.read()
                if b"latitudine" not in text[:2000] and b"cartier" not in text[:2000]:
                    raise ValueError(f"{name}: not the expected file but {len(text):,} bytes starting with {text[:120]!r}")
                kept.write_bytes(text)
            except (OSError, ValueError) as e:
                why = "today's free downloads are used up, try again tomorrow or use a free key (see README)" if getattr(e, "code", None) == 429 else e
                if not kept.exists():
                    raise ValueError(why) from None
                print(f"  Using the previous {name}: {why}")
        texts[name] = kept.read_text(encoding="utf-8-sig")
    data = parse_csvs(texts)
    if not data["buildings"] or not data["prices"]:
        raise ValueError("unexpected file format")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_previous(path):
    """The building list of an earlier version of this tool: better than none."""
    data = json.loads(path.read_text(encoding="utf-8"))
    data["buildings"] = [{"clash": "", "from": "", **b} for b in data["buildings"]]
    return data


def floors_above(text):
    """Upper floors above the ground floor: "S+P+4E" -> 4. None if the text does not say."""
    m = re.search(r"(?:^|[^A-Za-z])P(?:arter)?(?:\s*\+\s*(\d+))?", text or "", re.I)
    return int(m[1] or 0) if m else None


NOT_FLATS = {"house", "detached", "semidetached_house", "garage", "garages", "shed", "industrial", "warehouse", "school", "hospital", "church"}


def download_levels(path):
    path.write_text(json.dumps(parse_levels(osm.select(lambda kind, t: kind != "node" and ("building:levels" in t and t.get("building", "house") not in NOT_FLATS or t.get("building") == "apartments"), center=True)), ensure_ascii=False), encoding="utf-8")


def parse_levels(elements):
    """Blocks of three levels or more, and blocks of flats of unknown height. OpenStreetMap counts the ground floor as a level."""
    out = []
    for el in elements:
        t, c = el.get("tags", {}), el.get("center")
        n = re.match(r"\s*(\d+)", t.get("building:levels", ""))
        if not c or not n and t.get("building") != "apartments" or n and not 3 <= int(n[1]) <= 45:
            continue
        street = " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber")]))
        out.append({"address": street or t.get("name") or "Block", "lat": c["lat"], "lon": c["lon"], "year": None,
                    "floors": f"P+{int(n[1]) - 1}" if n else "", "risk": "", "zone": "", "url": ""})
    return out


def merge_levels(buildings, levels, reach=15):
    """Give known buildings the missing height; add the blocks nobody else lists.

    A height is only copied to a building whose place was checked, otherwise it could be the neighbour's."""
    if not levels:
        return buildings
    buildings = [dict(b) for b in buildings]
    if not buildings:
        return levels
    bx, by = E.xy(np.array([b["lat"] for b in buildings]), np.array([b["lon"] for b in buildings]))
    lx, ly = E.xy(np.array([b["lat"] for b in levels]), np.array([b["lon"] for b in levels]))
    pairs = [p for i, j, d in E._pairs(lx, ly, bx, by, reach) for p in zip(d.tolist(), i.tolist(), j.tolist())]
    same = set()
    for _, a, b in sorted(pairs):               # closest first
        if a in same:
            continue
        if not buildings[b]["floors"] and buildings[b].get("sure"):
            buildings[b]["floors"] = levels[a]["floors"]
        if buildings[b]["floors"] or not levels[a]["floors"]:
            same.add(a)
    return buildings + [b for k, b in enumerate(levels) if k not in same]


KINDS = {"str": "strada", "bd": "bulevardul", "bdul": "bulevardul", "blvd": "bulevardul", "b dul": "bulevardul", "bulevard": "bulevardul", "cal": "calea", "al": "aleea",
         "alee": "aleea", "sos": "soseaua", "sosea": "soseaua", "intr": "intrarea", "spl": "splaiul", "splai": "splaiul", "pta": "piata", "dr": "drumul", "prel": "prelungirea"}


def address_key(address):
    """One spelling per address: "Str. Unu, nr. 12 A" and "Strada Unu 12A" are the same."""
    s = re.sub(r"\b(nr|numarul)\b ?", "", norm(address))
    s = re.sub(r"\b(\d+) ([a-z])\b", r"\1\2", s)
    for short in sorted(KINDS, key=len, reverse=True):
        if s.startswith(short + " "):
            return KINDS[short] + s[len(short):]
    return s


def street_and_number(address):
    """The address without block and staircase, or "" when it has no number."""
    s = re.split(r"(?i)[ ,]+(?:bl|bloc|blocul|sc|scara|sector|sectorul|et|ap)\b", address or "")[0].strip(" ,")
    return s if not re.match(r"(?i)bl(oc|ocul)?\b", s) and re.search(r"\d+\s?[a-zA-Z]?$", s) and re.search(r"[^\W\d]{3}", s) else ""


# ------------------------------------------------------------------ is each building where the list says?
NEAR_M, FAR_M = 60, 1500        # closer than NEAR: right. Between: moved. Beyond FAR: probably another street with the same name


def download_addresses(path):
    found = osm.select(lambda kind, t: "addr:street" in t and "addr:housenumber" in t, center=True)
    out = []
    for el in found:
        c, t = el.get("center") or el, el["tags"]
        out += [[address_key(f"{t['addr:street']} {n}"), round(c["lat"], 6), round(c["lon"], 6)] for n in re.split(r"[;,]", t["addr:housenumber"]) if n.strip()]
    if not out:
        raise ValueError("the map has no addresses")
    path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


def check_places(buildings, addresses):
    """Compare each building with the same address on OpenStreetMap, and move it there when the list is off."""
    known = {}
    for key, lat, lon in addresses or []:
        known.setdefault(key, []).append((lat, lon))
    count = {"right": 0, "moved": 0, "unknown": 0}
    for b in buildings:
        key = address_key(street_and_number(b["address"]))
        here = E.xy(b["lat"], b["lon"])
        d, spot = min(((math.dist(here, E.xy(*p)), p) for p in known.get(key, [])), default=(math.inf, None))
        b["sure"] = d <= FAR_M
        count["right" if d <= NEAR_M else "moved" if b["sure"] else "unknown"] += 1
        if NEAR_M < d <= FAR_M:
            b["lat"], b["lon"] = spot
    return count


def _same(b, lat, lon, sector):
    """Is this row the building we already have? Bucharest has streets with the same name in different places."""
    d = math.dist(E.xy(b["lat"], b["lon"]), E.xy(lat, lon))
    return d <= 300 or d <= FAR_M and sector != "" and sector == b["sector"]


def parse_csvs(texts):
    rows = lambda k: csv.DictReader(io.StringIO(texts[k].lstrip("\ufeff")))
    found, buildings = {}, []
    for key in ("years", "risk"):
        for r in rows(key):
            try:
                lat, lon = float(r["latitudine"]), float(r["longitudine"])
            except (ValueError, TypeError, KeyError):
                continue
            year = re.fullmatch(r"\s*(1[89]\d\d|20\d\d)\s*", r.get("an_constructie") or "")
            url, sector = r.get("fisa") or r.get("pagina") or "", (r.get("sector") or "").strip()
            twins = found.setdefault(address_key(r["adresa"] or ""), [])
            b = next((b for b in twins if _same(b, lat, lon, sector)), None) if r["adresa"] else None
            if b is None:
                b = {"address": r["adresa"], "lat": lat, "lon": lon, "sector": sector, "years": {}, "floors": "", "risk": "", "tested": 0, "zone": "", "url": ""}
                twins.append(b)
                buildings.append(b)
            if year:
                b["years"].setdefault(int(year[1]), (r.get("sursa_an") or "").strip() or ("the seismic list" if key == "risk" else ""))
            b["floors"] = b["floors"] or r.get("regim_inaltime") or ""
            tested = re.search(r"\d{4}", r.get("an_expertiza") or "")
            tested = int(tested[0]) if tested else 0
            if r.get("clasa_risc") and (not b["risk"] or tested > b["tested"]):       # the latest assessment counts
                b["risk"], b["tested"] = r["clasa_risc"], tested
            b["zone"] = b["zone"] or r.get("zona") or ""
            if re.match(r"https://(www\.)?(hartablocurilor|kingimobiliare)\.ro/", url):
                b["url"] = b["url"] or url
    for b in buildings:
        years = b.pop("years")
        agree = years and max(years) - min(years) <= 5
        b["year"], b["from"] = next(iter(years.items())) if agree else (None, "")
        b["clash"] = "" if agree or not years else " or ".join(map(str, sorted(years)))       # not guessed, so not counted
        del b["tested"], b["sector"]
    prices = [{"zone": r["cartier"], "eur": round(float(r["vanzare_eur_m2_median"])), "two": round(float(r.get("vanzare_2_camere_median_eur") or 0)) or None, "ads": int(r["vanzare_anunturi"] or 0), "date": r["data"],
               "rent": float(r.get("chirie_eur_m2_median") or 0) or None, "rentTwo": round(float(r.get("chirie_2_camere_median_eur_luna") or 0)) or None}
              for r in rows("prices") if r.get("vanzare_eur_m2_median")]
    return {"buildings": buildings, "prices": prices}


# ------------------------------------------------------------------ greenery and roads
LAND = {"leisure": {"park", "garden", "nature_reserve"}, "landuse": {"grass", "forest", "meadow", "village_green", "recreation_ground", "cemetery"},
        "natural": {"wood", "grassland", "scrub", "water"}}


def land_or_road(kind, t):
    if kind == "way" and (t.get("highway") in ("motorway", "trunk", "primary", "secondary") or t.get("railway") in ("tram", "rail")):
        return True
    return kind != "node" and any(t.get(k) in v for k, v in LAND.items())


def download_land(path):
    land, roads = parse_land(osm.select(land_or_road))
    with open(path, "wb") as f:
        np.savez_compressed(f, land=land, roads=roads)


def _raster(lat, lon):
    s, w = E.BBOX[:2]
    return (np.asarray(lon) - w) * E.M_LON / PX, (np.asarray(lat) - s) * E.M_LAT / PX


def _fill(grid, edges, bit):
    """Even-odd scanline fill, so holes in a multipolygon stay empty."""
    x1, y1, x2, y2 = edges.T
    lo, hi = max(0, math.ceil(edges[:, [1, 3]].min() - .5)), min(grid.shape[0] - 1, math.floor(edges[:, [1, 3]].max() - .5))
    for r in range(lo, hi + 1):
        y = r + .5
        k = (y1 <= y) != (y2 <= y)
        xs = np.sort(x1[k] + (y - y1[k]) * (x2[k] - x1[k]) / (y2[k] - y1[k]))
        for a, b in zip(xs[::2], xs[1::2]):
            grid[r, max(0, math.ceil(a - .5)):max(0, math.floor(b - .5) + 1)] |= bit


def parse_land(elements):
    s, w, n, e = E.BBOX
    land = np.zeros((round((n - s) * E.M_LAT / PX), round((e - w) * E.M_LON / PX)), np.uint8)
    roads = []
    for el in elements:
        t = el.get("tags", {})
        lines = [el.get("geometry") or []] + [m.get("geometry") or [] for m in el.get("members", [])]
        lines = [np.array([(p["lat"], p["lon"]) for p in g if p]) for g in lines]
        lines = [g for g in lines if len(g) > 1]
        if not lines:
            continue
        if "highway" in t or "railway" in t:
            if t.get("tunnel") == "yes":
                continue
            for g in lines:
                for a, b in zip(g, g[1:]):
                    k = max(1, math.ceil(math.dist(E.xy(*a), E.xy(*b)) / 40))
                    roads += [a + (b - a) * i / k for i in range(k)]
            continue
        bit = WATER if t.get("natural") == "water" else GRASS if t.get("landuse") in ("grass", "meadow") or t.get("natural") == "grassland" else PARK
        edges = np.concatenate([np.stack([*_raster(g[:-1, 0], g[:-1, 1]), *_raster(g[1:, 0], g[1:, 1])], 1) for g in lines])
        _fill(land, edges, bit)
    return land, np.array(roads, dtype=np.float32).reshape(-1, 2)


def load_land(path):
    with np.load(path) as z:
        return z["land"], z["roads"]


def _share(mask, col, row, half):
    """Share of True pixels in a square around each point."""
    c = np.pad(mask.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    h, w = mask.shape
    r0, r1 = np.clip(np.round(row - half), 0, h).astype(int), np.clip(np.round(row + half), 0, h).astype(int)
    c0, c1 = np.clip(np.round(col - half), 0, w).astype(int), np.clip(np.round(col + half), 0, w).astype(int)
    return (c[r1, c1] - c[r0, c1] - c[r1, c0] + c[r0, c0]) / np.maximum(1, (r1 - r0) * (c1 - c0))


class Homes:
    def __init__(self, data, land, cx, cy, areas, stops, levels=None, ask=None):
        n = len(cx)
        self.grid = {"price": [None] * n, "two": [None] * n, "rent": None, "rentTwo": None, "rentZone": None, "heights": None, "priceZone": [None] * n, "priceDate": None, "built": None, "risky": None,
                     "green": None, "road": None, "empty": None}
        self.buildings = []
        if data or levels:
            self._buildings(merge_levels(data["buildings"] if data else [], levels), cx, cy, bool(data))
        if data:
            self._prices(data, cx, cy, areas, stops, ask)
        if land:
            self._land(*land, cx, cy)

    def _buildings(self, B, cx, cy, has_years):
        self.buildings = B
        for b in B:
            b["up"] = floors_above(b["floors"])
        up = np.array([-1 if b["up"] is None else b["up"] for b in B])
        size = np.select([up < 2, up <= 4, up <= 8], [3, 0, 1], 2)       # houses do not count
        self.bx, self.by = E.xy(np.array([b["lat"] for b in B]), np.array([b["lon"] for b in B]))
        year = np.array([b["year"] or 0 for b in B])
        kind = np.select([year == 0, year <= 1977, year <= 1990], [3, 0, 1], 2)
        risky = np.array([b["risk"] in ("RS1", "RS2") for b in B])
        built, bad, high = np.zeros((len(cx), 4), int), np.zeros(len(cx), int), np.zeros((len(cx), 4), int)
        for i, j, _ in E._pairs(cx, cy, self.bx, self.by, AROUND_M):
            np.add.at(built, (i, kind[j]), 1)
            np.add.at(high, (i, size[j]), 1)
            np.add.at(bad, i[risky[j]], 1)
        self.grid["heights"] = high[:, :3].tolist()
        if has_years:
            self.grid["built"], self.grid["risky"] = built[:, :3].tolist(), bad.tolist()

    def _prices(self, data, cx, cy, areas, stops, ask):
        """The index has names but no coordinates: place each name by OpenStreetMap, then a stop, then its buildings."""
        spots = []
        for p in data["prices"]:
            key = norm(p["zone"])
            pts = [a[1:] for a in areas if norm(a[0]) == key] or \
                  [s[1:] for s in stops if norm(s[0]) == key or re.fullmatch(re.escape(key) + r" \d.*", norm(s[0]))] or \
                  [(b["lat"], b["lon"]) for b in data["buildings"] if norm(b["zone"]) == key]
            if pts:
                spots.append((p, *np.median(np.array(pts, dtype=float), axis=0)))
        self.unplaced = len(data["prices"]) - len(spots)
        if not spots:
            return
        px, py = E.xy(np.array([s[1] for s in spots]), np.array([s[2] for s in spots]))
        eur, two = np.array([s[0]["eur"] for s in spots], float), np.array([s[0].get("two") or 0 for s in spots], float)

        def blend(x, y):
            """Between neighbourhood centres the price changes gradually: the closer a centre, the more it counts."""
            d = np.hypot(x[:, None] - px, y[:, None] - py)
            w = np.where(d <= PRICE_REACH_M, 1 / (d ** 2 + 100 ** 2), 0)
            return d, w / np.maximum(w.sum(1, keepdims=True), 1e-12)

        def doubt(x, y):
            """How far the neighbourhoods around disagree. Highest between a cheap and an expensive one."""
            _, w = blend(x, y)
            return np.sqrt(np.maximum(0, w @ eur ** 2 - (w @ eur) ** 2))

        near = list(ask(self.buildings, doubt).values()) if ask else []
        spot = {(round(p["lat"], 5), round(p["lon"], 5)): p["eur"] for p in near}
        for b in self.buildings:
            b["eur"] = spot.get((round(b["lat"], 5), round(b["lon"], 5)))
        nx, ny = E.xy(np.array([p["lat"] for p in near]), np.array([p["lon"] for p in near])) if near else (np.zeros(0), np.zeros(0))
        d, w = blend(cx, cy)
        mix = lambda i, v: float(w[i][v > 0] @ v[v > 0] / w[i][v > 0].sum()) if w[i][v > 0].sum() > 0 else None
        rent, rent2 = (np.array([s[0].get(k) or 0 for s in spots], float) for k in ("rent", "rentTwo"))
        if rent.any():
            self.grid.update(rent=[None] * len(cx), rentTwo=[None] * len(cx), rentZone=[None] * len(cx))
        for i in np.flatnonzero(d.min(1) <= PRICE_REACH_M).tolist():
            top = np.argsort(-w[i])[:2]
            price, names = float(w[i] @ eur), [spots[k][0]["zone"] for k in top]
            flat = mix(i, two)
            text = f"in {names[0]}" if w[i][top[0]] > .8 or len(names) < 2 else f"between {names[0]} and {names[1]}, an estimate because this area has no price of its own"
            if rent.any():                      # rents are only known by neighbourhood
                a, b = mix(i, rent), mix(i, rent2)
                self.grid["rent"][i], self.grid["rentTwo"][i], self.grid["rentZone"][i] = a and round(a, 1), b and round(b), text
            close = np.hypot(nx - cx[i], ny - cy[i])
            if len(close) and close.min() <= LOCAL_M:
                v = np.where(close <= LOCAL_M, 1 / (close ** 2 + 100 ** 2), 0)
                local = float(v @ np.array([p["eur"] for p in near]) / v.sum())
                flat = flat and flat * local / price
                price, text = local, f"around {near[int(close.argmin())]['address']}"
            self.grid["price"][i], self.grid["priceZone"][i] = round(price), text
            self.grid["two"][i] = round(flat) if flat else None
        self.grid["priceDate"] = data["prices"][0]["date"]

    def _land(self, land, roads, cx, cy):
        s, w = E.BBOX[:2]
        col, row = (cx - w * E.M_LON) / PX, (cy - s * E.M_LAT) / PX
        self.grid["green"] = np.round(100 * _share((land & (PARK | GRASS)) > 0, col, row, GREEN_M / PX)).astype(int).tolist()
        # Mostly forest, park or lake: nobody lives there, so it is left out of the map.
        self.grid["empty"] = (_share((land & (PARK | WATER)) > 0, col, row, E.CELL_M / PX / 2) > .7).tolist()
        if len(roads):
            rx, ry = E.xy(roads[:, 0].astype(float), roads[:, 1].astype(float))
            near = np.full(len(cx), 999.0)
            for i, _, d in E._pairs(cx, cy, rx, ry, 600, chunk=200):
                np.minimum.at(near, i, d)
            self.grid["road"] = np.round(near).astype(int).tolist()

    def around(self, lat, lon, most=800):
        if not self.buildings:
            return {"buildings": []}
        px, py = E.xy(lat, lon)
        d = np.hypot(self.bx - px, self.by - py)
        return {"buildings": [self.buildings[k] for k in np.argsort(d)[:most].tolist() if d[k] <= AROUND_M]}
