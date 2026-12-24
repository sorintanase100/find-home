"""Download the city's open data once, keep it in build/data, and load it."""
import json, math, random, sys, time, urllib.request
from functools import lru_cache
import numpy as np
import addresses, engine, environment, homes, nearby, osm, prices, progress, streets

FEED = "https://gtfs.tpbi.ro/regional/BUCHAREST-REGION.zip"


def download_timetables(path):
    progress.download(FEED, path, "Timetables")


STEPS = 11


def fetch(path, what, get, load, max_age=None):
    """Download once, then reuse. With max_age (days), refresh older files; if that fails, keep the old one."""
    fetch.step += 1
    old = path.exists()
    if not old or max_age is not None and time.time() - path.stat().st_mtime > max_age * 86400:
        print(f"[{fetch.step}/{STEPS}] {what[0].upper() + what[1:]}", flush=True)
        try:
            get(path)
        except (OSError, ValueError, KeyError, ImportError) as e:
            print(f"  Could not get {what}: {e}. " + ("Using the previous copy." if old else "Run this again later to retry."))
    try:
        return load(path) if path.exists() else None
    except (OSError, ValueError, KeyError) as e:
        print(f"Could not read {path.name}: {e}. Delete it to download it again.")


fetch.step = 0


def reference(eng, around, home, env):
    """The questions the site can ask, answered in Python. tests/ checks that the browser gives the same answers."""
    cells = eng.cell_lat, eng.cell_lon, eng.cell_snaps

    @lru_cache(maxsize=256)
    def transit(lat, lon, arrive):
        t, walk = eng.transit_minutes(lat, lon, arrive), eng.walk_minutes(lat, lon)
        km = eng.straight_km(lat, lon)
        return {"transit": [round(x, 1) if math.isfinite(x) else None for x in t.tolist()],
                "km": [round(x, 2) for x in km.tolist()], "walk": [round(x, 1) for x in walk.tolist()]}

    @lru_cache(maxsize=64)
    def nearest(key):
        return around.nearest(key, cells)

    def spot(q, a="lat", b="lon"):
        lat, lon = (math.floor(float(q[k]) * 1e5 + .5) / 1e5 for k in (a, b))          # as in site/engine.js
        s, w, n, e = engine.BBOX
        if not (s <= lat <= n and w <= lon <= e):
            raise ValueError("outside the covered area")
        return lat, lon

    def clock(q):
        h, m = map(int, q["arrive"].split(":"))
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError("bad time")
        return h * 3600 + m * 60

    api = {
        "times": lambda q: transit(*spot(q), clock(q)),
        "journeys": lambda q: eng.journeys(*spot(q, "homeLat", "homeLon"), *spot(q), clock(q)),
        "walk": lambda q: eng.walker.path(spot(q, "homeLat", "homeLon"), spot(q)),
        "lines": lambda q: eng.lines_near(*spot(q)),
        "line": lambda q: eng.line(q["id"]),
        "nearby": lambda q: around and around.around(*spot(q)),
        "homes": lambda q: home.around(*spot(q)),
        "search": lambda q: around and around.search(str(q["q"])[:80]),
        "nearest": lambda q: around and nearest(str(q["key"])[:120]),
    }

    areas = around.area_names(eng.cx, eng.cy) if around else [None] * len(eng.cx)
    grid = {
        "day": eng.day.isoformat(), "dLat": engine.CELL_M / engine.M_LAT, "dLon": engine.CELL_M / engine.M_LON,
        "detour": engine.DETOUR, "nearbyM": nearby.RADIUS_M, "nearbyMin": nearby.WALK_MIN,
        "walkKmh": engine.WALK_MPS * 3.6, "lat": [round(x, 9) for x in eng.cell_lat.tolist()],
        "lon": [round(x, 9) for x in eng.cell_lon.tolist()], "area": areas,
        **home.grid, **env, "needs": around.needs(cells) if around else None, "stop": eng.cell_label, "metroWalk": eng.cell_metro_walk}

    return api, grid


def follow_streets(eng, walker):
    """The timetable draws routes roughly; lay buses, trolleybuses and trams on the streets. Metro stays as it is."""
    kind = {t[2]: eng.routes[t[0]]["kind"] for t in eng.trip_info}
    fits, total = 0.0, 0.0
    for key, line in eng.shapes.items():
        if kind.get(key) in (0, 3, 11) and len(line) > 1:
            new, share = walker.follow([tuple(p) for p in line.tolist()])
            eng.shapes[key] = np.array(new)
            fits, total = fits + share, total + 1
    if total:
        print(f"  Bus and tram routes laid on streets: {100 * fits / total:.0f}% of their length")


def check_walks(eng, trials=400):
    """Report how real the walks are: every one should follow streets."""
    w, n = eng.walker, len(eng.cell_lat)
    if not w.streets:
        print("  WARNING: no street data, so walks are STRAIGHT LINES. Run the build again to download the streets.")
        return
    R, good, longest = random.Random(1), 0, 0.0
    for _ in range(trials):
        c, k = R.randrange(n), R.randrange(len(eng.acc_cell))
        a, b = (eng.cell_lat[eng.acc_cell[k]], eng.cell_lon[eng.acc_cell[k]]), tuple(eng.latlon[eng.acc_stop[k]])
        line = [engine.xy(*p) for p in w.path(a, b)]
        jump = max((math.dist(p, q) for p, q in zip(line, line[1:])), default=0)
        good += jump <= streets.STUB_M + 5
        longest = max(longest, jump)
    off = sum(s is None or s[2] > 100 for s in eng.cell_snaps)
    print(f"  Walks that follow streets all the way: {100 * good / trials:.0f}% of {trials} tried (longest straight piece {longest:.0f} m)")
    print(f"  Areas more than 100 m from any street: {off} of {n}")


def load(data, gtfs=None, refresh=False):
    """Everything about the city. refresh: timetables and prices if older than 2 days, the rest if older than 30."""
    data.mkdir(exist_ok=True)
    fetch.step = 0
    often, rarely = (2, 30) if refresh else (None, None)
    osm.setup(data, rarely)
    gtfs = gtfs or fetch(data / "gtfs.zip", "timetables", download_timetables, lambda p: p, often)
    if not gtfs:
        sys.exit(f"The timetables are needed. You can also open {FEED} in a browser and save the file as {data / 'gtfs.zip'}")
    walker = fetch(data / "streets-v2.npz", "streets and paths for walking", streets.download, streets.load, rarely)
    around = fetch(data / "places-v4.json", "shops, schools, parks, institutions and other named places", nearby.download, lambda p: nearby.Nearby(p, walker), rarely)
    land = fetch(data / "land.npz", "greenery and main roads", homes.download_land, homes.load_land, rarely)
    built = fetch(data / "homes-v4.json", "building years, seismic risk, prices and rents from King Imobiliare", homes.download_buildings,
                  lambda p: json.loads(p.read_text(encoding="utf-8")), often)
    older = next((data / f"homes-v{k}.json" for k in (3, 2) if (data / f"homes-v{k}.json").exists()), None)
    if not built and older:
        print("  Using the building list from an earlier build.")
        built = homes.load_previous(older)
    known = fetch(data / "addresses-v2.json", "street addresses", addresses.download, lambda p: json.loads(p.read_text(encoding="utf-8")), rarely)
    if built:
        found, total = homes.check_places(built["buildings"], known and known["addresses"]), len(built["buildings"])
        clash = sum(bool(b["clash"]) for b in built["buildings"])
        print(f"Building list checked against OpenStreetMap: {found['right']:,} of {total:,} are in the right place, {found['moved']:,} were off and are now moved, "
              f"{found['unknown']:,} could not be checked. {clash:,} have contradicting years, which are not used.")
    table = addresses.table(known, built["buildings"] if built else [], around) if known else None
    levels = fetch(data / "levels-v2.json", "blocks of flats and their heights", homes.download_levels,
                   lambda p: json.loads(p.read_text(encoding="utf-8")), rarely)
    env = {k: fetch(data / f"{k}{'-v2' if k == 'air' else ''}.npz", what, get, environment.load, rarely) for k, what, get in (
        ("noise", "noise estimate", environment.download_noise),
        ("trees", "tree cover", environment.download_trees),
        ("built", "building density", environment.download_built),
        ("air", "air quality", environment.download_air))}
    osm.setup(data, rarely)                     # forget the map, it takes a lot of memory
    t = time.time()
    print("Building the network ...")
    eng = engine.Engine(gtfs, walker=walker, cache=data / "walks.npz")
    print(f"{len(eng.names)} stops, {eng.n_trips} trips, {len(eng.cx)} cells, "
          f"timetable day {eng.day} ({time.time() - t:.0f}s)")
    if walker:
        follow_streets(eng, walker)
    for kind, lines in eng.summary().items():
        print(f"  {kind}: {', '.join(lines) if len(lines) < 12 else f'{len(lines)} lines'}")
    home = homes.Homes(built, land, eng.cx, eng.cy, around.areas if around else [],
                       [[n, *p] for n, p in zip(eng.names, eng.latlon.tolist())], levels,
                       lambda buildings, doubt: prices.update(data / "prices-near.json", buildings, doubt, refresh))
    env = environment.per_area(eng.cell_lat, eng.cell_lon, **env)
    home.addresses = table
    if table:
        print(f"  Address search: {len(table):,} streets, {sum(len(s[4].split()) for s in table):,} house numbers, {sum(not s[4] for s in table):,} streets without any")
    return eng, around, home, env
