"""Prepare the data the site needs:  python build/build.py

Writes site/data/. After that the site is plain files: no server code, any web host works.
"""
import argparse, gzip, hashlib, json, struct, sys, time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import city, engine, nearby, streets

OUT = HERE.parent / "site" / "data"


def pack(meta, arrays):
    """One binary file: length of the header, a JSON header, then the arrays, 8-byte aligned."""
    kinds = {"i1": "Int8", "u1": "Uint8", "i2": "Int16", "u2": "Uint16", "i4": "Int32", "u4": "Uint32", "f4": "Float32", "f8": "Float64"}
    table, parts, at = {}, [], 0
    for name, a in arrays.items():
        a = np.ascontiguousarray(a)
        raw = a.astype(a.dtype.newbyteorder("<")).tobytes()
        table[name] = [kinds[a.dtype.str[1:]], at, len(a)]
        raw += b"\0" * (-len(raw) % 8)
        parts.append(raw)
        at += len(raw)
    head = json.dumps({"meta": meta, "arrays": table}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-(len(head) + 4) % 8)
    return struct.pack("<I", len(head)) + head + b"".join(parts)


def fit(a, kind):
    a = np.asarray(a)
    out = a.astype(kind)
    if len(a) and not np.array_equal(out, a):
        raise ValueError(f"values do not fit in {kind}")
    return out


def steps(a, starts):
    """Differences inside each run; the first value of a run stays whole. Compresses far better."""
    a = np.asarray(a, np.int64)
    d = np.diff(a, prepend=0)
    first = np.asarray(starts[:-1], np.int64)
    first = first[first < len(a)]
    d[first] = a[first]
    return d.astype(np.int32)


def transit(eng):
    routes = list(eng.routes)
    used = sorted({t[0] for t in eng.trip_info}, key=routes.index)
    route = {r: k for k, r in enumerate(used)}
    heads, shapes, patterns = {}, {}, {}
    trip = {k: [] for k in ("pat", "route", "head", "shape", "start")}
    gap, dur = [], []
    for conns, (rid, head, shape) in zip(eng.trip_conns, eng.trip_info):
        ids = (conns[0][3], *[c[4] for c in conns])
        trip["pat"].append(patterns.setdefault(ids, len(patterns)))
        trip["route"].append(route[rid])
        trip["head"].append(heads.setdefault(head, len(heads)))
        trip["shape"].append(shapes.setdefault(shape, len(shapes)) if shape in eng.shapes else -1)
        trip["start"].append(conns[0][0])
        gap += [0] + [b[0] - a[0] for a, b in zip(conns, conns[1:])]
        dur += [c[2] - c[0] for c in conns]
    pat_start = np.cumsum([0] + [len(p) for p in patterns])
    line = [np.round(eng.shapes[s] * 1e5).astype(np.int64) for s in shapes]
    shape_start = np.cumsum([0] + [len(s) for s in line])
    line = np.concatenate(line) if line else np.zeros((0, 2), np.int64)
    foot = [(a, b, s) for b, x in enumerate(eng.foot_in) for a, s in x]
    foot_start = np.cumsum([0] + [len(x) for x in eng.foot_in])
    kinds = sorted({eng.routes[r]["kind"] for r in used})
    meta = {"stops": eng.names, "heads": list(heads), "routes": [eng.routes[r] for r in used],
            "board": {k: engine.BOARD_S.get(k, engine.BOARD_DEFAULT) for k in kinds}, "alight": {k: engine.ALIGHT_S.get(k, engine.ALIGHT_DEFAULT) for k in kinds}}
    return pack(meta, {
        "stopLat": eng.latlon[:, 0], "stopLon": eng.latlon[:, 1], "stopMetro": eng.is_metro.astype(np.uint8),
        "doorLat": eng.door[:, 0], "doorLon": eng.door[:, 1], "doorStop": fit(eng.door_stop, "i4"),
        "patStart": fit(pat_start, "i4"), "patStops": fit([s for p in patterns for s in p], "u2"),
        "tripPat": fit(trip["pat"], "u2" if len(patterns) < 65536 else "i4"), "tripRoute": fit(trip["route"], "u2"), "tripHead": fit(trip["head"], "u2"),
        "tripShape": fit(trip["shape"], "i4"), "tripStart": fit(trip["start"], "i4"), "gap": fit(gap, "i2"), "dur": fit(dur, "i2"),
        "shapeStart": fit(shape_start, "i4"), "shapeLat": steps(line[:, 0], shape_start), "shapeLon": steps(line[:, 1], shape_start),
        "footStart": fit(foot_start, "i4"), "footFrom": fit([f[0] for f in foot], "u2"), "footSec": fit([f[2] for f in foot], "u2"),
        "accCell": steps(eng.acc_cell, [0, len(eng.acc_cell)]), "accStop": fit(eng.acc_stop, "u2"), "accWalk": fit(eng.acc_walk, "u2"), "accExtra": fit(eng.acc_extra, "u2")})


def street_file(w):
    g = w.raw
    size = np.diff(g["start"])
    return pack({}, {"nodeLat": steps(g["node"][:, 0], [0]), "nodeLon": steps(g["node"][:, 1], [0]), "a": steps(g["ends"][:, 0], [0]), "b": steps(g["ends"][:, 1], [0]),
                     "size": fit(size, "u2"), "lat": steps(g["plat"], [0]), "lon": steps(g["plon"], [0])})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--gtfs", type=Path, help="use this timetable file instead of downloading it")
    p.add_argument("--data", type=Path, default=HERE / "data", help="where downloads are kept")
    p.add_argument("--refresh", action="store_true", help="download again what is old")
    p.add_argument("--strict", action="store_true", help="fail if the streets or places are missing (for publishing)")
    a = p.parse_args()
    eng, around, home, env = city.load(a.data, a.gtfs, a.refresh)
    if a.strict and not (eng.walker.streets and around):
        sys.exit("Streets or places are missing, so this build is not published.")
    city.check_walks(eng)
    _, grid = city.reference(eng, around, home, env)
    grid["built"] = grid.get("built")
    grid["streets"] = eng.walker.streets
    has = {"streets for walking": eng.walker.streets, "shops, schools and neighbourhood names": around, "prices": grid["priceDate"], "rents": grid["rent"], "street addresses": home.addresses, "building years": grid["built"], "main roads": grid["road"],
           "building heights": grid["heights"], "noise": grid["quiet"], "trees": grid["trees"], "building density": grid["builtUp"], "air": grid["no2"]}
    grid["missing"] = [k for k, v in has.items() if not v]
    grid["made"] = time.strftime("%Y-%m-%d", time.gmtime())
    grid["engine"] = {"mLat": engine.M_LAT, "mLon": engine.M_LON, "bbox": engine.BBOX, "walk": engine.WALK_MPS, "detour": engine.DETOUR, "access": engine.ACCESS_M,
                      "metroIn": engine.METRO_IN_S, "metroOut": engine.METRO_OUT_S, "extra": engine.WALK_EXTRA, "maxTrip": engine.MAX_TRIP_S, "step": streets.STEP_M,
                      "far": nearby.FAR_M, "stub": streets.STUB_M, "cats": [[c, label] for c, label, _ in nearby.CATEGORIES]}
    text = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()
    files = {"grid": text(grid), "transit": transit(eng), "homes": text(home.buildings)}
    if eng.walker.streets:
        files["streets"] = street_file(eng.walker)
    if around:
        files["places"] = text([[i["name"], i["brand"], i["what"], i["street"], i["cats"], i["points"], i["also"], int(i["solo"])] for i in around.items])
    if home.addresses:
        files["addresses"] = text(home.addresses)       # the page loads this one only for a search
    OUT.mkdir(exist_ok=True)
    manifest = {}
    for name, raw in files.items():
        z = gzip.compress(raw, 9, mtime=0)
        (OUT / f"{name}.bin").write_bytes(z)
        manifest[name] = {"size": len(z), "v": hashlib.sha1(z).hexdigest()[:10]}
        print(f"  {name}: {len(z) / 1e6:.1f} MB")
    code = hashlib.sha1(b"".join((OUT.parent / f).read_bytes() for f in ("engine.js", "worker.js"))).hexdigest()[:10]
    (OUT / "manifest.json").write_text(json.dumps({"code": code, "files": manifest}))
    if grid["missing"]:
        print("\nWARNING, MISSING DATA: " + ", ".join(grid["missing"]) + ".\nThe ranking is less reliable without it. Run the build again to retry; what is already there is kept.\n")
    print("Done. To see the site:  python -m http.server 8000 -d site   and open http://localhost:8000")


if __name__ == "__main__":
    main()
