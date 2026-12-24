"""python tests/test_engine.py : checks the router against an independent forward search."""
import datetime as dt, heapq, os, random, sys, tempfile, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "build"))
import engine as E

DAY = dt.date(2026, 11, 3)


def hms(s): return f"{s//3600:02}:{s//60%60:02}:{s%60:02}"


def feed(path, seed, stops=40, lines=9, headway=(300, 1500)):
    """Synthetic network (NOT real Bucharest data)."""
    R = random.Random(seed); s, w, n, e = E.BBOX
    P = [(R.uniform(s + .07, n - .07), R.uniform(w + .1, e - .1)) for _ in range(stops)]
    trips, st, routes = [], [], []
    for l in range(lines):
        kind = 1 if l % 4 == 0 else 3; routes.append(f"r{l},{kind}")
        order = R.sample(range(stops), min(stops, R.randint(5, 14)))
        if stops > 200: order.sort(key=lambda i: P[i][l % 2])
        for k, seq in enumerate((order, order[::-1])):
            t, trip = 6 * 3600 + R.randrange(600), 0
            hw = R.randrange(*headway)
            while t < 20 * 3600:
                tid, u = f"t{l}_{k}_{trip}", t; trips.append(f"r{l},wk,{tid}")
                for q, i in enumerate(seq):
                    if q: u += R.choice((0, 60, 120, 240))
                    st.append(f"{tid},{hms(u)},{hms(u+20)},s{i},{q}"); u += 20
                t += hw; trip += 1
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, head, rows in [
            ("routes.txt", "route_id,route_type", routes), ("trips.txt", "route_id,service_id,trip_id", trips),
            ("stop_times.txt", "trip_id,arrival_time,departure_time,stop_id,stop_sequence", st),
            ("stops.txt", "stop_id,stop_name,stop_lat,stop_lon", [f"s{i},Test stop {i},{a},{b}" for i, (a, b) in enumerate(P)]),
            ("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
             ["wk,1,1,1,1,1,0,0,20261001,20261231"])]:
            z.writestr(name, "\n".join([head, *rows]))


def forward(eng, src, t0, lat, lon):
    """Earliest arrival at the place, leaving stop `src` at t0 (label-setting search)."""
    egress, out = {i: w for i, w, _ in eng._reach(lat, lon, E.METRO_OUT_S)}, {}
    trip = {}
    for c in eng.conns: trip.setdefault(c[5], []).append(c)
    for t in trip.values(): t.sort(key=lambda c: c[1])
    for t in trip.values():
        for c in t: out.setdefault(c[3], []).append((t, c[1]))
    # state: ("s", stop, walked): a second walk in a row is not allowed, as in the engine
    best, end, heap = {}, float("inf"), [(t0, src, 0)]
    while heap:
        t, u, walked = heapq.heappop(heap)
        if best.get((u, walked), 1e18) <= t: continue
        best[u, walked] = t
        if u in egress and not walked: end = min(end, t + egress[u])
        if not walked:
            for v, s in eng.foot[u]: heapq.heappush(heap, (t + s, v, 1))
        for T, i in out.get(u, []):
            if T[i][0] - T[i][6] >= t:
                for c in T[i:]: heapq.heappush(heap, (c[2] + c[7], c[4], 0))
    return end


def test_router():
    checked, E.WALK_EXTRA = 0, 0          # plain fastest routes, to compare with the forward search
    with tempfile.TemporaryDirectory() as d:
        for seed in range(12):
            f = Path(d) / f"{seed}.zip"; feed(f, seed); eng = E.Engine(f, DAY)
            R = random.Random(seed); k = R.randrange(len(eng.names)); lat, lon = eng.latlon[k]
            T = 9 * 3600 + R.randrange(3600); S = eng.latest_departures(lat, lon, T)
            for u in range(len(S)):
                t = int(S[u])
                if t == E.NEVER:
                    assert forward(eng, u, T - E.MAX_TRIP_S, lat, lon) > T, ("missed a route", seed, u)
                else:
                    assert forward(eng, u, t, lat, lon) <= T, ("arrives late", seed, u)
                    assert forward(eng, u, t + 1, lat, lon) > T, ("could leave later", seed, u)
                checked += 1
    E.WALK_EXTRA = 0.5
    print(f"router ok: {checked} stops checked")


def test_small_parts():
    assert [r[2] for r in E._fill_times([(1, "a", 0, 0), (2, "b", None, None), (3, "c", 100, 100)])] == [0, 50, 100]
    cal = [dict(service_id="wk", start_date="20261101", end_date="20261130", monday="1", tuesday="1",
                wednesday="1", thursday="1", friday="1", saturday="0", sunday="0")]
    off = [dict(service_id="wk", date="20261103", exception_type="2")]
    assert E.pick_day(cal, off, {"wk": 5}, DAY) == dt.date(2026, 11, 4)      # skips the holiday
    print("calendar and interpolation ok")


def test_journeys():
    """Trips must be rideable, end on time, and be as fast as the map says."""
    n, gap = 0, []
    with tempfile.TemporaryDirectory() as d:
        for seed in range(12):
            f = Path(d) / f"{seed}.zip"; feed(f, seed); eng = E.Engine(f, DAY)
            R = random.Random(seed); lat, lon = eng.latlon[R.randrange(len(eng.names))]
            med = eng.transit_minutes(lat, lon, 9 * 3600)
            for c in R.sample(range(len(eng.cx)), 15):
                got = eng.journeys(eng.cell_lat[c], eng.cell_lon[c], lat, lon, 9 * 3600, max_rides=7)
                if not got:
                    assert med[c] == float("inf"); continue
                for j in got:
                    now, at = j["leave"], None
                    for s in j["steps"]:
                        if s["type"] == "walk":
                            assert s["sec"] >= 0; now += s["sec"]
                        else:
                            board, alight = E.BOARD_S.get(s["kind"], 60), E.ALIGHT_S.get(s["kind"], 0)
                            assert now + board <= s["dep"] < s["arr"] + 1 and s["lines"], (seed, c)
                            now = s["arr"] + alight
                    assert now == j["arrive"]
                gap.append(abs(got[0]["sec"] / 60 - med[c])); n += 1
    assert sorted(gap)[int(.9 * len(gap))] < 1 and max(gap) < 8, sorted(gap)[-20:]      # same minutes as the map
    print(f"journeys ok: {n} homes checked, differ from the map by {sum(gap) / len(gap):.2f} min on average")


def test_metro():
    """Changing metro lines inside a station is quick; entrances, not platforms, count for walking."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "m.zip"; off = lambda m: 44.44 + m / E.M_LAT
        with zipfile.ZipFile(f, "w") as z:
            for name, text in {
                "routes.txt": "route_id,route_type,route_short_name\na,1,M1\nb,401,M2\nc,3,9",
                "trips.txt": "route_id,service_id,trip_id\na,wk,a\nb,wk,b\nc,wk,c",
                "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
                    f"S,Big,{off(0)},26.1,1,\nP1,Big 1,{off(0)},26.1,0,S\nP2,Big 2,{off(20)},26.1,0,S\nD,Big door,{off(200)},26.1,2,S\n"
                    f"A,Start,{off(-4000)},26.1,0,\nB,End,{off(4000)},26.1,0,\nC,Street,{off(210)},26.1,0,",
                "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\na,08:00:00,08:00:00,A,1\na,08:06:00,08:06:00,P1,2\n"
                    "b,08:07:00,08:07:00,P2,1\nb,08:13:00,08:13:00,B,2\nc,08:07:00,08:07:00,C,1\nc,08:20:00,08:20:00,A,2",
                "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nwk,1,1,1,1,1,0,0,20261001,20261231"}.items():
                z.writestr(name, text)
        eng = E.Engine(f, DAY); at = {n: i for i, n in enumerate(eng.names)}
        S = eng.latest_departures(off(4000), 26.1, 8 * 3600 + 16 * 60)
        assert S[at["Start"]] == 8 * 3600 - 30, "a one-minute change between metro lines should work"
        assert dict(eng.foot[at["Big 1"]])[at["Street"]] == E.math.ceil(E.walk_s(10)) + E.METRO_OUT_S
        assert {i: w for i, w, _ in eng._reach(off(200), 26.1, 0)}[at["Big 1"]] <= 1
        assert eng.summary() == {"Metro": ["M1", "M2"], "Bus": ["9"]}
    print("metro ok")


def test_streets():
    """A street grid with a wall in it: walks follow streets, and match a plain search on every point."""
    import streets as T, numpy as np
    at = lambda i, j: (44.44 + j * 100 / E.M_LAT, 26.1 + i * 100 / E.M_LON)
    R, ways, links = random.Random(4), [], {}
    for i in range(12):
        for j in range(12):
            for a, b in (((i, j), (i + 1, j)), ((i, j), (i, j + 1))):
                if max(b) < 12 and R.random() < .8:
                    ways.append(([a, b], [at(*a), at(*b)])); links.setdefault(a, []).append(b); links.setdefault(b, []).append(a)
    ways.append((["x", "y"], [at(30, 30), at(31, 30)]))                               # an island is dropped
    s = T.Streets(T.build(ways)); assert len(s.a) < len(ways)
    def steps(a):
        d, todo = {a: 0}, [a]
        for v in todo:
            for w in links.get(v, []):
                if w not in d: d[w] = d[v] + 1; todo.append(w)
        return d
    pts = [(i, j) for i in range(12) for j in range(12)]; home = (5, 5); want = steps(home)
    pts = [q for q in pts if q in want]
    lat, lon = np.array([at(*q) for q in pts]).T
    got = s.meters(*at(*home), lat, lon, 5000); assert np.allclose(got, [100 * want[q] for q in pts], atol=9), "distances"      # corners are stored to about a metre
    shops = [(0, 0), (11, 11), (3, 8)]; shops = [q for q in shops if q in want]; far, who = s.nearest([at(*q) for q in shops], lat, lon)
    dist = [steps(q) for q in shops]; assert np.allclose(far, [100 * min(d[q] for d in dist) for q in pts], atol=9)
    for q in pts:
        line = s.path(at(*home), at(*q)); xy = [E.xy(*p) for p in line]
        assert abs(sum(E.math.dist(a, b) for a, b in zip(xy, xy[1:])) - 100 * want[q]) < 9 and max([E.math.dist(a, b) for a, b in zip(xy, xy[1:])] or [0]) < 27, q
    # A roughly drawn bus route is laid on the street next to it, and left alone where there is none
    full = T.Streets(T.build([([(i, 0), (i + 1, 0)], [at(i, 0), at(i + 1, 0)]) for i in range(10)] + [([(10, j), (10, j + 1)], [at(10, j), at(10, j + 1)]) for j in range(5)]))
    line, share = full.follow([at(0, .1), at(5, -.12), at(10, 0), at(10, 4)]); assert share == 1 and all(full.snap(*p)[2] < 13 for p in line) and len(line) > 40
    line, share = full.follow([at(0, 3), at(6, 3)]); assert share == 0 and len(line) == 2
    # Never a line across a block: the stub to a door is drawn only when it is short
    deep = full.path(at(3, .9), at(8, 0)); assert abs(deep[0][0] - at(3, 0)[0]) < 2e-5 and len(deep) > 15
    assert s.snap(44.6, 26.3) is None and np.isfinite(s.meters(44.6, 26.3, [44.6001], [26.3], 500)).all()     # far from any street: straight line
    # Preferring short walks: a 15 min walk to a fast bus loses to a 2 min walk to a bus that is 4 min slower
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "w.zip"; off = lambda m: 44.44 + m / E.M_LAT
        with zipfile.ZipFile(f, "w") as z:
            for name, text in {"routes.txt": "route_id,route_type,route_short_name\nfar,3,63\nnear,3,139", "trips.txt": "route_id,service_id,trip_id\n" + "\n".join(f"far,wk,f{k}\nnear,wk,n{k}" for k in range(40)),
                "stops.txt": f"stop_id,stop_name,stop_lat,stop_lon\nF,Far,{off(850)},26.1\nN,Near,{off(-120)},26.1\nX,End,{off(6000)},26.1",
                "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + "\n".join(f"f{k},{hms(28800 + k * 180)},{hms(28800 + k * 180)},F,1\nf{k},{hms(28800 + k * 180 + 600)},{hms(28800 + k * 180 + 600)},X,2\nn{k},{hms(28800 + k * 180)},{hms(28800 + k * 180)},N,1\nn{k},{hms(28800 + k * 180 + 1500)},{hms(28800 + k * 180 + 1500)},X,2" for k in range(40)),
                "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nwk,1,1,1,1,1,0,0,20261001,20261231"}.items(): z.writestr(name, text)
        eng = E.Engine(f, DAY); c = int(np.hypot(eng.cx - E.xy(44.44, 26.1)[0], eng.cy - E.xy(44.44, 26.1)[1]).argmin())
        ways = eng.journeys(eng.cell_lat[c], eng.cell_lon[c], off(6000), 26.1, 9 * 3600)
        assert [[s["line"] for s in w["steps"] if s["type"] == "ride"] for w in ways] == [["139"], ["63"]], ways
        assert abs(ways[0]["sec"] / 60 - eng.transit_minutes(off(6000), 26.1, 9 * 3600)[c]) < .1
    print("streets ok")


def test_shapes():
    """A ride is cut out of its route drawing, also when the route passes a stop twice."""
    import numpy as np
    eng = E.Engine.__new__(E.Engine)
    m = lambda x, y: (44.44 + y / E.M_LAT, 26.1 + x / E.M_LON)
    xs = [(i * 50, 0) for i in range(21)] + [(1000, 50 * i) for i in range(1, 21)] + [(1000 - 50 * i, 1000 - 50 * i) for i in range(1, 21)]
    eng.shapes = {"loop": np.array([m(*q) for q in xs])}
    eng.latlon = np.array([m(0, 10), m(500, 10), m(1000, 1010), m(5, 0)])
    ride = lambda *ids: [(0, 0, 0, a, b) for a, b in zip(ids, ids[1:])]
    assert len(eng._path(ride(0, 1), "loop")) == 11
    assert len(eng._path(ride(0, 1, 2, 3), "loop")) == len(xs)
    assert len(eng._path(ride(0, 1), "none")) == 2
    print("route drawing ok")


def test_homes():
    import homes as H, numpy as np
    csvs = {
        "years": "\ufeffadresa,sector,zona,an_constructie,sursa_an,regim_inaltime,latitudine,longitudine,fisa\n"
                 "Strada Unu nr. 1,1,Zona,1965,OpenStreetMap,P+4,44.44,26.1,https://hartablocurilor.ro/x\nStrada Unu nr. 2,1,Zona,1985,,P+8,44.4401,26.1,javascript:x\nBad,,,,,,,,\n",
        "risk": "adresa,clasa_risc,an_constructie,regim_inaltime,latitudine,longitudine,pagina\nStrada UNU 1,RS1,1965,P+4,44.44,26.1,\nStrada Doi 3,RS2,1930,,44.4402,26.1,\n",
        "prices": "cartier,vanzare_eur_m2_median,vanzare_anunturi,vanzare_2_camere_median_eur,chirie_eur_m2_median,chirie_anunturi,chirie_2_camere_median_eur_luna,data\nZona,2000,50,90000,9.4,7,500,2026-12-23\nPiața X,3000,9,,,,,2026-12-23\nNicăieri,1,1,,,,,2026-12-23\n"}
    data = H.parse_csvs(csvs)
    H.check_places(data["buildings"], [["strada doi 3", 44.4402, 26.1]])
    assert len(data["buildings"]) == 3 and data["buildings"][0]["risk"] == "RS1" and data["buildings"][1]["url"] == ""
    x, y = E.xy(np.array([44.44, 44.46, 44.30]), np.array([26.1, 26.1, 26.1]))
    h = H.Homes(data, None, x, y, [["Zona", 44.44, 26.1]], [["Piata X 2", 44.46, 26.1]])
    assert h.grid["rent"] == [9.4, None, None] and h.grid["rentTwo"] == [500, None, None] and h.grid["rentZone"][0] == "in Zona"
    assert h.grid["price"] == [2000, 3000, None] and h.grid["built"][0] == [2, 1, 0] and h.grid["risky"][0] == 2
    assert len(h.around(44.44, 26.1)["buildings"]) == 3
    sq = lambda a, b, r: [{"lat": a + s * r / E.M_LAT, "lon": b + t * r / E.M_LON} for s, t in ((-1, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))]
    els = [{"type": "relation", "tags": {"leisure": "park"}, "members": [{"geometry": sq(44.44, 26.1, 1000)}, {"geometry": sq(44.44, 26.1, 200)}]},
           {"type": "way", "tags": {"highway": "primary"}, "geometry": [{"lat": 44.46, "lon": 26.0}, {"lat": 44.46, "lon": 26.2}]}]
    land, roads = H.parse_land(els)
    assert abs((land > 0).sum() * H.PX ** 2 / (2000 ** 2 - 400 ** 2) - 1) < .03
    h = H.Homes(None, (land, roads), *E.xy(np.array([44.44, 44.4445, 44.461]), np.array([26.1, 26.1, 26.1])), [], [])
    assert h.grid["empty"] == [False, True, False] and h.grid["green"][1] > 60 and abs(h.grid["road"][2] - 111) < 30, h.grid
    assert [H.floors_above(x) for x in ("S+P+4E", "P+8", "P", "2S+P+10E+M", "Parter+2", "", "SP5")] == [4, 8, 0, 10, 2, None, None]
    lv = H.parse_levels([{"tags": {"building:levels": n}, "center": {"lat": a, "lon": 26.1}} for n, a in (("5", 44.4402), ("11", 44.4430), ("2", 44.44), ("x", 44.44))])
    assert [b["floors"] for b in lv] == ["P+4", "P+10"]
    h = H.Homes(data, None, x, y, [["Zona", 44.44, 26.1]], [], lv)
    assert h.grid["heights"][0] == [2, 1, 1] and len(h.buildings) == 4 and h.buildings[2]["floors"] == "P+4", h.grid["heights"]
    assert h.grid["built"][0] == [2, 1, 0] and h.grid["two"][0] == 90000
    assert len({H.address_key(x) for x in ("Str. Unu, nr. 12 A", "Strada UNU 12A", "strada Unu nr 12a")}) == 1 and H.address_key("Bd. B 2") != H.address_key("Bd. A 2")
    head = "adresa,sector,clasa_risc,an_constructie,an_expertiza,regim_inaltime,latitudine,longitudine,pagina\n"
    data = H.parse_csvs({**csvs, "years": csvs["years"].split("\n")[0] + "\nStrada Unu 1,1,Zona,1965,OpenStreetMap,,44.44,26.1,\nStrada Unu 1,4,Zona,1985,,,44.38,26.1,\nStrada Rea 7,1,Zona,1960,,,44.45,26.1,\n",
                         "risk": head + "Str. Unu nr. 1,1,RS2,1965,1995,,44.4405,26.1,\nStr. Unu nr. 1,1,RS3,1966,2020,,44.4405,26.1,\nStrada Rea 7,1,,1990,,,44.45,26.1,\n"})["buildings"]
    assert [(b["year"], b["risk"], b["clash"]) for b in data] == [(1965, "RS3", ""), (1985, "", ""), (None, "", "1960 or 1990")], data      # same street name in two sectors stays two buildings
    n = H.check_places(data, [["strada unu 1", 44.4430, 26.1], ["strada rea 7", 44.4501, 26.1]])
    assert n == {"right": 1, "moved": 1, "unknown": 1} and data[0]["lat"] == 44.4430 and [b["sure"] for b in data] == [True, False, True], (n, data)
    lv = H.parse_levels([{"tags": {"building:levels": "5"}, "center": {"lat": a, "lon": 26.1}} for a in (44.4430, 44.38)])
    assert [b["floors"] for b in H.merge_levels(data, lv)] == ["P+4", "", "", "P+4"]       # no height for the unchecked one
    lv = H.parse_levels([{"tags": {"building": "apartments"}, "center": {"lat": 44.4430, "lon": 26.1}}, {"tags": {"building": "yes"}, "center": {"lat": 44.44, "lon": 26.1}}]); assert [b["floors"] for b in lv] == [""] and len(H.merge_levels(data, lv)) == 3
    import urllib.request, urllib.error, io                    # the third download is refused: the first two are kept, and the next build only asks for the third
    asked, old, refuse, key = [], urllib.request.urlopen, [True], os.environ.get("KING_KEY"); os.environ["KING_KEY"] = "k"
    def web(req, timeout):
        name = next(k for k, v in H.CSVS.items() if v in req.full_url); asked.append(name); assert req.get_header("X-api-key") == "k"
        if name == "prices" and refuse[0]: raise urllib.error.HTTPError("", 429, "", {}, None)
        return io.BytesIO(csvs[name].encode())
    urllib.request.urlopen = web
    try:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.json"
            try: H.download_buildings(p); assert False
            except ValueError as e: assert "tomorrow" in str(e)
            refuse[0] = False; H.download_buildings(p); assert asked == ["years", "risk", "prices", "prices"] and p.exists()
    finally:
        urllib.request.urlopen = old; os.environ.pop("KING_KEY"); key and os.environ.update(KING_KEY=key)
    print("homes ok")


def test_prices():
    """Local prices replace the neighbourhood's, stay within the limit and are kept."""
    import homes as H, prices as P, numpy as np, urllib.error
    assert [H.street_and_number(a) for a in ("Calea 13 Septembrie 130, bl. A2, sc. 1", "Strada Unu nr. 5B", "Strada Unu", "Bloc 5")] == ["Calea 13 Septembrie 130", "Strada Unu nr. 5B", "", ""]
    B = [{"address": f"Strada Unu {k}", "lat": 44.43 + k * .0072, "lon": 26.1, "year": 1980, "floors": "", "risk": "", "zone": "", "url": "", "sure": True} for k in range(1, 5)]
    zones = [{"zone": z, "eur": e, "two": e * 50, "ads": 9, "date": "2026-12-24"} for z, e in (("A", 2000), ("B", 3000))]
    areas = [["A", 44.44, 26.1], ["B", 44.45, 26.1]]
    x, y = E.xy(np.array([44.44, 44.445, 44.45]), np.full(3, 26.1))
    make = lambda ask=None: H.Homes({"buildings": [dict(b) for b in B], "prices": zones}, None, x, y, areas, [], ask=ask)
    g = make().grid; assert g["price"][1] == 2500 and "between" in g["priceZone"][1] and g["priceZone"][0] == "in A" and abs(g["price"][0] - 2000) < 20, g["price"]
    asked, old, pause, key = [], P.ask, P.time.sleep, os.environ.pop("KING_KEY", None); P.time.sleep = lambda s: None
    def answer(address, k):
        asked.append(address)
        if len(asked) == 3: raise urllib.error.HTTPError("", 429, "", {}, None)
        return list(P._records({"ok": True, "x": [{"adresa": address.replace("Strada", "Str."), P.FIELD: 4000}, {"adresa": "Other 1", P.FIELD: 1}, {"adresa": address, P.FIELD: None}]}))
    P.ask = answer
    try:
        with tempfile.TemporaryDirectory() as d:
            ask = lambda b, doubt: P.update(Path(d) / "p.json", b, doubt)
            h = make(ask); assert len(asked) == 3 and asked[0] == "Strada Unu 2", asked            # asks first where A and B disagree most
            assert h.grid["price"][1] == 4000 and h.grid["two"][1] == 200000 and h.grid["priceZone"][1] == "around Strada Unu 2" and h.buildings[1]["eur"] == 4000, h.grid
            h = make(ask); assert len(asked) == 3 and h.grid["price"][1] == 4000                       # kept, and no new questions within the hour
    finally:
        P.ask, P.time.sleep = old, pause
        if key: os.environ["KING_KEY"] = key
    print("prices ok")


def test_environment():
    import environment as V, numpy as np, io, http.server, os, threading, rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import transform
    s, w, n, e = E.BBOX
    def tif(path, a, crs, tr, **k):
        with rasterio.open(path, "w", driver="GTiff", width=a.shape[1], height=a.shape[0], count=1, dtype=a.dtype, crs=crs, transform=tr, **k) as f: f.write(a, 1)
    class Web(http.server.SimpleHTTPRequestHandler):       # a small server that can send parts of a file
        def do_HEAD(self): self.do_GET(False)
        def do_GET(self, body=True):
            data = open(os.path.join(folder, os.path.basename(self.path.split("?")[0])), "rb").read(); r = self.headers.get("Range")
            lo, hi = 0, len(data) - 1
            if r: x, y = r[6:].split("-"); lo, hi = int(x), min(int(y or hi), hi)
            self.send_response(206 if r else 200); self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", hi - lo + 1)
            if r: self.send_header("Content-Range", f"bytes {lo}-{hi}/{len(data)}")
            self.end_headers(); sent.append(hi - lo + 1); body and self.wfile.write(data[lo:hi + 1])
        def log_message(self, *a): pass
    with tempfile.TemporaryDirectory() as folder:
        sent, web = [], http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web); threading.Thread(target=web.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{web.server_port}/"
        # air: Europe-like grid in EPSG:3035, one map per year; pollution rises towards the east
        (x,), (y,) = transform("EPSG:4326", "EPSG:3035", [26.1], [44.44])
        g = np.tile(np.arange(80, dtype=np.float32), (80, 1)); tr = from_origin(x - 40500, y + 40500, 1000, 1000)
        for name in ("no2", "pm2p5"):
            with zipfile.ZipFile(f"{folder}/COGs_{name}_1km_annual_eu_v20250306.zip", "w") as z:
                for year in (2021, 2023, 2022): tif(f"{folder}/t.tif", g if year == 2023 else g * 0 + 5, "EPSG:3035", tr, compress="deflate"); z.write(f"{folder}/t.tif", f"air_quality.{name}_1km_s_{year}0101_{year}1231_eu_epsg.3035_v20250306.tif")
                tif(f"{folder}/t.tif", g * 0 + 4, "EPSG:3035", tr); z.write(f"{folder}/t.tif", f"air_quality.pse_{name}_1km_s_20230101_20231231_eu_epsg.3035_v20250306.tif")
        old, V.AIR = V.AIR, base + "COGs_{}_1km_annual_eu_v20250306.zip?download=1"
        try: V.download_air(Path(folder) / "air.npz")
        finally: V.AIR = old
        air = V.load(Path(folder) / "air.npz")
        lat, lon = np.array([44.44, 44.44]), np.array([26.1, 26.15]); got = V.per_area(lat, lon, air=air)
        assert abs(got["no2"][0] - 40) < 1 and 3 < got["no2"][1] - got["no2"][0] < 5, got
        # trees: read through the web, northern half is forest
        a = np.full((600, 800), 50, np.uint8); a[:300] = 10
        tif(f"{folder}/wc.tif", a, "EPSG:4326", from_origin(25.8, 44.74, .001, .001), tiled=True, compress="deflate")
        V.download_trees(Path(folder) / "tr.npz", "/vsicurl/" + base + "wc.tif"); got = V.per_area(np.array([44.5, 44.38]), np.array([26.1, 26.1]), trees=V.load(Path(folder) / "tr.npz"))
        assert got["trees"] == [100, 0], got
        web.shutdown()
        # buildings: a 100 m block in a 600 m square covers 1/36 of it
        import nearby as N
        def sq(la, lo, r): return [{"lat": la + i * r / E.M_LAT, "lon": lo + j * r / E.M_LON} for i, j in ((-1, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))]
        import osm
        ready, osm.select_ready = osm.select_ready, lambda: None
        old, osm.select = osm.select, lambda want, center=False: [{"geometry": sq(44.44, 26.1, 150)}]
        try: V.download_built(Path(folder) / "b.npz")
        finally: osm.select, osm.select_ready = old, ready
        assert abs(V.per_area(np.array([44.44]), np.array([26.1]), built=V.load(Path(folder) / "b.npz"))["builtUp"][0] - 25) <= 2
    # noise: loud next to the boulevard, quiet far away, and distances are exact
    m = np.zeros((30, 40), bool); m[5, 7] = m[20, 30] = True; yy, xx = np.mgrid[:30, :40]
    want = np.minimum(np.hypot(yy - 5, xx - 7), np.hypot(yy - 20, xx - 30)); d = V._distance(m, 12); assert np.allclose(d[want <= 12], want[want <= 12], atol=1e-4) and (d[want > 12] > 100).all()
    road = [{"tags": {"highway": "primary"}, "geometry": [{"lat": 44.44, "lon": 26.0}, {"lat": 44.44, "lon": 26.2}]}]
    z = V.estimate_noise(road); at = lambda meters: z[int((44.44 - s) * E.M_LAT / V.NOISE_PX + meters / V.NOISE_PX), z.shape[1] // 2]
    assert 71 < at(0) < 74 and at(0) > at(50) > at(150) > at(400) and at(450) < 55 and at(1500) == 45, [at(k) for k in (0, 50, 150, 400)]
    q = V.per_area(np.array([44.44, 44.47]), np.array([26.1, 26.1]), noise=z)["quiet"]; assert q[0] < 30 and q[1] == 100, q
    assert V.per_area(lat, lon) == dict.fromkeys(("quiet", "trees", "builtUp", "pm25", "no2"))
    print("environment ok")


def test_osm():
    """A small map file: cut out the city, and each part picks the right things from it."""
    import osmium, osm, streets as T, nearby as N, homes as H, environment as V, json
    from osmium.osm import mutable as M
    with tempfile.TemporaryDirectory() as d:
        d, ids, nodes, ways = Path(d), iter(range(1, 10**6)), [], []
        def node(la, lo, **t): k = next(ids); nodes.append(M.Node(id=k, location=(lo, la), tags=t)); return k
        def way(pts, **t): k = next(ids); ways.append(M.Way(id=k, nodes=[node(*p) for p in pts], tags=t)); return k
        box = lambda la, lo, r=.001: [(la - r, lo - r), (la - r, lo + r), (la + r, lo + r), (la + r, lo - r), (la - r, lo - r)]
        node(44.44, 26.1, shop="supermarket", brand="Lidl"); node(44.45, 26.1, amenity="bench", name="x"); node(44.44, 26.11, place="suburb", name="Zona"); node(46.7, 23.6, shop="supermarket", name="Cluj")
        way(box(44.45, 26.12), amenity="school"); way(box(44.46, 26.12), building="apartments", **{"building:levels": "9"}); way(box(44.47, 26.12), building="house", **{"building:levels": "5"})
        a, b, c = node(44.40, 26.10), node(44.40, 26.11), node(44.40, 26.12)
        for pts, t in (((a, b), {"highway": "residential"}), ((b, c), {"highway": "primary"}), ((a, c), {"highway": "service", "access": "private"}), ((a, c), {"highway": "motorway"})): ways.append(M.Way(id=next(ids), nodes=pts, tags=t))
        outer, hole = way(box(44.42, 26.05, .01)), way(box(44.42, 26.05, .004))
        with osmium.SimpleWriter(str(d / "romania.osm.pbf")) as f:
            for x in nodes: f.add_node(x)
            for x in ways: f.add_way(x)
            f.add_relation(M.Relation(id=1, members=[("w", outer, "outer"), ("w", hole, "inner")], tags={"type": "multipolygon", "leisure": "park", "name": "Ring"}))
        osm.setup(d, None); got = list(osm.select(lambda k, t: True)); assert not (d / "romania.osm.pbf").exists() and len(got) == 11, [(x["type"], x["tags"]) for x in got]
        T.download(d / "s.npz"); s = T.load(d / "s.npz"); assert len(s.a) == 2 and abs(sum(s.len) - 2 * .01 * E.M_LON) < 3
        N.download(d / "p.json"); p = json.loads((d / "p.json").read_text()); assert sorted(i["what"] for i in p["items"]) == ["neighbourhood", "park", "school", "supermarket"] and p["areas"][0][0] == "Zona"
        H.download_levels(d / "l.json"); assert [b["floors"] for b in json.loads((d / "l.json").read_text())] == ["P+8"]
        H.download_land(d / "g.npz"); land, roads = H.load_land(d / "g.npz"); ring = (.02 ** 2 - .008 ** 2) * E.M_LAT * E.M_LON; assert len(roads) and abs((land > 0).sum() * H.PX ** 2 / ring - 1) < .06
        V.download_built(d / "b.npz"); assert abs(V.load(d / "b.npz").sum() * V.BUILT_PX ** 2 / (2 * .002 ** 2 * E.M_LAT * E.M_LON) - 1) < .15
        V.download_noise(d / "n.npz"); assert V.load(d / "n.npz").max() > 70
        osm.setup(d / "nowhere", None); osm.progress.download, old = (lambda *a: (_ for _ in ()).throw(ConnectionError("offline"))), osm.progress.download
        (d / "nowhere").mkdir()
        try:
            for _ in range(2):
                try: T.download(d / "x"); assert False
                except ValueError as e: assert "offline" in str(e)
        finally: osm.progress.download = old
    print("map file ok")


def test_addresses():
    """Streets with the same name stay apart, numbers are clean, the building list only fills gaps."""
    import addresses as A, osm, nearby as N
    assert [A._number(x) for x in ("12", " 12 a", "12-14", "12bis", "12 bis", "FN", "7B")] == ["12", "12A", "12", "12", "12", "", "7B"]
    p = lambda la, street, n: [H.address_key(f"{street} {n}"), la, 26.1, street, n]
    import homes as H
    found = {"addresses": [p(44.4400, "Strada Florilor", "2"), p(44.4410, "Strada Florilor", "10 a"), p(44.5000, "Str. Florilor", "2")], "streets": [["Strada Florilor", 44.4405, 26.1], ["Aleea Fără Numere", 44.46, 26.1]]}
    B = [{"address": a, "lat": la, "lon": 26.1, "sure": s} for a, la, s in (("Strada Florilor nr. 4, bl. A2", 44.4403, False), ("Strada Florilor nr. 2", 44.4430, False), ("Strada Florilor 6", 44.4404, True), ("Strada Necunoscută 1", 44.45, False))]
    class Around: area_names = staticmethod(lambda x, y: ["Nord" if v > E.xy(44.47, 26.1)[1] else None for v in y])
    out = A.table(found, B, Around)
    assert [(s[0], s[1], s[4], s[6]) for s in out] == [("Aleea Fără Numere", "", "", []), ("Strada Florilor", "", "2 4 10A", [1]), ("Str. Florilor", "Nord", "2", [])] or sorted((s[0], s[1], s[4]) for s in out) == sorted([("Aleea Fără Numere", "", ""), ("Strada Florilor", "", "2 4 10A"), ("Str. Florilor", "Nord", "2")]), out
    s = next(s for s in out if s[4] == "2 4 10A"); at = [(s[2] + s[5][2 * k]) / 1e5 for k in range(3)]; assert at == [44.44, 44.4403, 44.441] and s[6] == [1], s
    old, osm.select = osm.select, lambda want, center=False: iter([{"type": "node", "lat": 44.44, "lon": 26.1, "tags": {"addr:street": "Strada Unu", "addr:housenumber": "3;5"}}] if center else [{"type": "way", "tags": {"highway": "residential", "name": "Strada Unu"}, "geometry": [{"lat": 44.44, "lon": 26.1}, {"lat": 44.441, "lon": 26.1}]}])
    try:
        with tempfile.TemporaryDirectory() as d:
            import json; A.download(Path(d) / "a"); got = json.loads((Path(d) / "a").read_text()); assert [a[0] for a in got["addresses"]] == ["strada unu 3", "strada unu 5"] and len(got["streets"]) == 2, got
    finally: osm.select = old
    print("addresses ok")


def test_download():
    """A cut connection continues; a changed file starts again."""
    import http.server, threading, progress
    data, asked = [bytes(range(256)) * 8000], []
    class Web(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body, r = data[0], self.headers.get("Range"); tag = str(hash(body)); lo = int(r[6:-1]) if r and self.headers.get("If-Range") == tag else 0; asked.append(lo)
            if len(asked) == 2: self.send_response(502); self.end_headers(); return
            self.send_response(206 if lo else 200); self.send_header("ETag", tag); self.send_header("Content-Length", len(body) - lo); self.end_headers()
            self.wfile.write(body[lo:lo + 700_000] if len(asked) < 4 else body[lo:])       # hangs up early at first
        def log_message(self, *a): pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web); threading.Thread(target=web.serve_forever, daemon=True).start(); url = f"http://127.0.0.1:{web.server_port}/x"
    sleep, progress.time.sleep = progress.time.sleep, lambda s: None
    try:
        with tempfile.TemporaryDirectory() as d:
            progress.download(url, Path(d) / "f", "Test"); assert (Path(d) / "f").read_bytes() == data[0] and asked[0] == 0 and asked[2] == 700_000 and asked[3] == 1_400_000, asked
            (Path(d) / "f.part").write_bytes(b"old" * 9); (Path(d) / "f.part.json").write_text('{"tag": "old"}'); data[0] = b"new" * 1000
            progress.download(url, Path(d) / "f", "Test"); assert (Path(d) / "f").read_bytes() == data[0]
    finally: progress.time.sleep = sleep; web.shutdown()
    print("download ok")


def test_nearby():
    import json, numpy as np, nearby as N
    lat, lon = 44.44, 26.10
    at = lambda m: {"lat": lat + m / E.M_LAT, "lon": lon}
    node = lambda m, **t: {"type": "node", **at(m), "tags": t}
    data = N.parse([
        node(100, amenity="school", name="Ș A"), {"type": "way", "center": at(150), "tags": {"amenity": "school", "name": "Ș A"}},
        node(400, amenity="school", name="B"), node(3000, amenity="cinema", name="Far"),
        node(50, leisure="swimming_pool"), node(60, leisure="swimming_pool", name="Hotel", access="private"),
        node(500, leisure="sports_centre", sport="tennis;swimming", name="Pool"),
        node(300, shop="supermarket", name="Lidl"), node(2000, shop="supermarket", name="LIDL Titan"),
        node(2500, shop="supermarket", name="x", brand="Lidl"), node(0, place="suburb", name="Zona"),
        {"type": "way", "tags": {"leisure": "park", "name": "Big"}, "geometry": [at(200), at(2200)]}])
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.json"; f.write_text(json.dumps(data)); near = N.Nearby(f)
    got = {c["id"]: c for c in near.around(lat, lon)}
    assert [i["name"] for i in got["school"]["items"]] == ["Ș A", "B"] and got["school"]["count"] == 2
    assert got["fun"]["count"] == 0 and got["fun"]["items"][0]["name"] == "Far"
    assert [i["name"] for i in got["pool"]["items"]] == ["Pool"] and got["gym"]["count"] == 1
    assert got["park"]["items"][0]["min"] == round(E.walk_s(200) / 60) and got["mall"]["items"] == []
    s = near.search("lidl"); assert s["groups"][0]["count"] == 3 and s["groups"][0]["key"] == "lidl" and len(s["groups"]) == 1, s
    assert near.search("s a")["places"][0]["name"] == "Ș A" and near.search("scho")["groups"][0]["key"] == "cat:school"
    x, y = E.xy(np.array([lat, lat + 1900 / E.M_LAT]), np.array([lon, lon]))
    cells = N.E.np.array([lat, lat + 1900 / E.M_LAT]), N.E.np.array([lon, lon]), None
    r = near.nearest("lidl", cells); assert np.allclose(r["km"], [.39, .13], atol=.002) and [r["items"][k][0] for k in r["who"]] == ["Lidl", "LIDL Titan"]
    assert near.nearest("nope", cells) is None and near.area_names(x, y) == ["Zona", None]
    need = near.needs(cells); assert need["kinds"] == ["food shop", "park", "school", "gym"] and need["min"][0] == [round(E.walk_s(300) / 60), round(E.walk_s(100) / 60)], need
    # Everything with a name can be found, but only shops and other daily places count as "any X near home"
    way = lambda m, **t: {"type": "way", "center": at(m), "tags": t}
    tags = [dict(office="government", name="Ministerul Apărării Naționale", short_name="MApN", building="yes", access="private"), dict(building="yes", name="Bloc M12"), dict(building="yes", name="C4"), dict(building="office", name="Lidl Tower"),
            dict(railway="station", station="subway", name="Eroilor"), dict(place="square", name="Piața Operei"), dict(highway="primary", name="Bulevardul Lung"), dict(shop="supermarket", name="Lidl"), dict(building="retail", name="LIDL"), dict(office="company")]
    assert [N.wanted("way", t) for t in tags] == [True, False, False, True, True, True, False, True, True, False]
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.json"; f.write_text(json.dumps(N.parse([way(1000 * k if t["name"] != "LIDL" else 7100, **t) for k, t in enumerate(tags) if N.wanted("way", t)]))); near = N.Nearby(f)
    gara = N.parse([way(0, place="quarter", name="Gara"), way(50, railway="station", name="Gara"), way(60, building="yes", name="Gara"), *[x for x in [way(20, amenity="clock", name="Gara")] if N.wanted("way", x["tags"])]])["items"]
    assert sorted(i["what"] for i in gara) == ["neighbourhood", "train station"], gara
    for q in ("Ministerul Apararii", "ministerul apărării naționale", "mapn", "apararii ministerul"): assert [p["name"] for p in near.search(q)["places"]] == ["Ministerul Apărării Naționale"], q
    assert near.search("ministerul")["groups"] == [] and near.search("eroilor")["places"][0]["what"] == "metro station" and near.search("operei")["places"][0]["what"] == "square"
    assert [p["name"] for p in near.search("lidl")["places"]] == ["Lidl", "Lidl Tower"] and len(near._members("lidl")) == 1
    print("nearby places ok")


if __name__ == "__main__":
    if len(sys.argv) > 1: feed(sys.argv[1], 1, 4300, 200, (300, 900))        # big synthetic feed
    else: test_small_parts(); test_metro(); test_homes(); test_prices(); test_environment(); test_streets(); test_shapes(); test_osm(); test_addresses(); test_download(); test_nearby(); test_router(); test_journeys()
