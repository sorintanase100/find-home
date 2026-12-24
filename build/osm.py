"""OpenStreetMap for the city, from one ready-made file of the country (Geofabrik).

The country is downloaded once, the city is cut out into osm-v3.jsonl.gz, and everything else reads that.
"""
import gzip, json, time
from pathlib import Path
import engine as E
import progress

SOURCES = ["https://download.geofabrik.de/europe/romania/romania-latest.osm.pbf", "https://download.geofabrik.de/europe/romania-latest.osm.pbf"]
KEYS = ("highway", "building", "shop", "amenity", "leisure", "tourism", "landuse", "natural", "railway", "place", "addr:housenumber",
        "office", "historic", "military", "craft", "healthcare", "club", "aeroway")
SHAPES = ("building", "shop", "amenity", "leisure", "tourism", "landuse", "natural", "office", "historic", "military", "healthcare", "place", "aeroway")      # what a relation can be used for
MARGIN = .15                                    # degrees around the city, so shapes that cross the edge stay whole
folder, max_age, _items, _failed = None, None, None, None


def setup(data, age):
    global folder, max_age, _items, _failed
    folder, max_age, _items, _failed = Path(data), age, None, None


def cut(pbf, out):
    """Keep what is in the city: tagged points, ways with their shape, and areas made of several ways."""
    import osmium
    s, w, n, e = E.BBOX
    inside = lambda la, lo: s <= la <= n and w <= lo <= e
    around = lambda la, lo: s - MARGIN <= la <= n + MARGIN and w - MARGIN <= lo <= e + MARGIN
    bar, seen = progress.Bar("Reading the map, a few minutes"), 0
    bar.at(0)
    try:
        _cut(osmium, pbf, out, bar, inside, around)
    finally:
        bar.stop()


def _cut(osmium, pbf, out, bar, inside, around):
    from osmium.osm import NODE, WAY, RELATION
    seen = 0
    areas, parts = [], {}
    for r in osmium.FileProcessor(str(pbf), RELATION).with_filter(osmium.filter.KeyFilter(*SHAPES)):
        ways = [m.ref for m in r.members if m.type == "w"]
        if ways and r.tags.get("type") in ("multipolygon", None):
            areas.append((r.id, {t.k: t.v for t in r.tags}, ways))
            for k in ways:
                parts[k] = None
        seen += 1
        if not seen % 5000:
            bar.at(seen, note="areas")
    tmp, kept, seen = out.with_suffix(".tmp"), 0, 0
    reader = osmium.FileProcessor(str(pbf), NODE | WAY).with_locations("flex_mem").with_filter(osmium.filter.EmptyTagFilter().enable_for(NODE))
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=4) as f:
        put = lambda x: f.write(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n")
        for o in reader:
            seen += 1
            if not seen % 20000:
                bar.at(seen, note=f"points and streets read, {kept:,} are in the city")
            if o.is_node():
                if inside(o.lat, o.lon) and any(k in o.tags for k in KEYS):
                    put(["node", o.id, {t.k: t.v for t in o.tags}, o.lat, o.lon])
                    kept += 1
                continue
            member = o.id in parts
            if not member and not any(k in o.tags for k in KEYS) or len(o.nodes) < 2:
                continue
            first = next((x for x in o.nodes if x.location.valid()), None)
            if first is None or not around(first.lat, first.lon):
                continue
            spots = [(x.ref, round(x.lat, 7), round(x.lon, 7)) for x in o.nodes if x.location.valid()]
            shape = [p for _, a, b in spots for p in (a, b)]
            if member:
                parts[o.id] = shape
            if any(k in o.tags for k in KEYS) and any(inside(a, b) for _, a, b in spots):
                put(["way", o.id, {t.k: t.v for t in o.tags}, [r for r, _, _ in spots] if "highway" in o.tags else None, shape])
                kept += 1
        for k, tags, ways in areas:
            shapes = [parts[x] for x in ways if parts[x]]
            if any(inside(a, b) for g in shapes for a, b in zip(g[::2], g[1::2])):
                put(["relation", k, tags, shapes])
                kept += 1
    if kept < 10:
        tmp.unlink()
        raise ValueError("this map does not cover the city")
    tmp.replace(out)
    bar.done(f"Cut out the city: {kept:,} places, streets and buildings")


def _load():
    """All items of the city, downloading and cutting first when needed."""
    global _items, _failed
    if _items is not None:
        return _items
    if _failed:
        raise ValueError(_failed)               # one clear reason, not a long wait for every part
    city = folder / "osm-v3.jsonl.gz"
    if not city.exists() or max_age is not None and time.time() - city.stat().st_mtime > max_age * 86400:
        pbf = folder / "romania.osm.pbf"
        try:
            import osmium                       # before 300 MB are downloaded for nothing
        except ImportError:
            raise SystemExit("One package is missing. Run this, then build again:\n    python -m pip install -r build/requirements.txt") from None
        try:
            if not pbf.exists():
                for k, url in enumerate(SOURCES):
                    try:
                        progress.download(url, pbf, "OpenStreetMap, Romania")
                        break
                    except OSError as e:
                        if getattr(e, "code", None) != 404 or k == len(SOURCES) - 1:
                            raise
            cut(pbf, city)
            pbf.unlink()                        # 300 MB that are no longer needed
            (folder / "osm-v2.jsonl.gz").unlink(missing_ok=True)
        except (OSError, ValueError, RuntimeError) as e:
            if not isinstance(e, OSError):
                pbf.unlink(missing_ok=True)     # damaged: get a new one next time
            if not city.exists():
                _failed = f"the OpenStreetMap file could not be prepared ({e})"
                raise ValueError(_failed) from None
            print(f"  Using the previous map: {e}")
    with gzip.open(city, "rt", encoding="utf-8") as f:
        _items = [json.loads(line) for line in f]
    return _items


def select_ready():
    _load()


def select(wanted, center=False):
    """Items for which wanted(kind, tags) is true. center=True gives one point instead of the outline."""
    pair = lambda g: [{"lat": a, "lon": b} for a, b in zip(g[::2], g[1::2])]
    for kind, k, tags, *rest in _load():
        if not wanted(kind, tags):
            continue
        el = {"type": kind, "id": k, "tags": tags}
        if kind == "node":
            el["lat"], el["lon"] = rest
        else:
            shapes = [rest[1]] if kind == "way" else rest[0]
            if center:
                la, lo = [x for g in shapes for x in g[::2]], [x for g in shapes for x in g[1::2]]
                el["center"] = {"lat": (min(la) + max(la)) / 2, "lon": (min(lo) + max(lo)) / 2}
            elif kind == "way":
                el["geometry"] = pair(rest[1])
                if rest[0]:
                    el["nodes"] = rest[0]
            else:
                el["members"] = [{"geometry": pair(g)} for g in shapes]
        yield el
