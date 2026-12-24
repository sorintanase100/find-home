"""Air, noise, building density and trees.

- Air: yearly average NO2 and PM2.5, 1 km maps of Europe (Zenodo 19566932, CC BY 4.0).
- Trees: ESA WorldCover 2021, 10 m satellite land cover (CC BY 4.0).
- Buildings: OpenStreetMap building outlines.
- Noise: OUR ESTIMATE from OpenStreetMap roads, trams and railways. Not a measurement.
"""
import io, math, re, urllib.request, zipfile
import numpy as np
import engine as E
import progress

AIR = "https://zenodo.org/records/19566932/files/COGs_{}_1km_annual_eu_v20250306.zip?download=1"
TREES = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N42E024_Map.tif"
PLAUSIBLE = {"no2": (8, 80), "pm2p5": (6, 60)}      # yearly average in a big European city, µg/m³
AGENT = "find-home (open source map)"
NOISE_M, LAND_M = 200, 300      # half-width of the square an area is judged by
BUILT_PX, NOISE_PX = 10, 25     # metres per pixel

# Rough day-evening-night level (dB) 10 m from the middle of the road or track. Tune these if you have better numbers.
SOURCES = {"motorway": 75, "trunk": 74, "primary": 73, "secondary": 70, "tertiary": 66, "tram": 66, "rail": 70}
BACKGROUND_DB, LOSS_DB_PER_M, HEARD_M = 45, 0.03, 500


def _save(path, a):
    with open(path, "wb") as f:
        np.savez_compressed(f, a=a)


def load(path):
    with np.load(path) as z:
        return z["a"]


def _shape(px):
    s, w, n, e = E.BBOX
    return round((n - s) * E.M_LAT / px), round((e - w) * E.M_LON / px)


def _city(src, shape, how, band=1):
    """Cut the city out of any georeferenced map, on a plain lat/lon grid, south row first."""
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    s, w, n, e = E.BBOX
    with WarpedVRT(src, crs="EPSG:4326", transform=from_bounds(w, s, e, n, shape[1], shape[0]), width=shape[1], height=shape[0],
                   resampling=Resampling[how]) as v:
        a = v.read(band, masked=True).astype(float).filled(np.nan)
        return (a * (src.scales[band - 1] or 1) + (src.offsets[band - 1] or 0))[::-1]


# ---------------------------------------------------------------- air
class Remote(io.RawIOBase):
    """A file on the web, read in pieces, so one year can be taken out of a big archive."""

    def __init__(self, url):
        self.url, self.pos, self.cache = url, 0, (0, b"")
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            self.partial = r.status == 206
            self.size = int(r.headers["Content-Range"].rsplit("/", 1)[1]) if self.partial else 0
            self.url = r.geturl()

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos

    def seek(self, k, whence=0):
        self.pos = k + (0, self.pos, self.size)[whence]
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        start, data = self.cache
        if not (start <= self.pos and self.pos + n <= start + len(data)):
            last = min(self.size, self.pos + max(n, 4 << 20)) - 1
            req = urllib.request.Request(self.url, headers={"User-Agent": AGENT, "Range": f"bytes={self.pos}-{last}"})
            with urllib.request.urlopen(req, timeout=180) as r:
                if r.status != 206:
                    raise ValueError("the server stopped sending parts of the file")
                start, data = self.cache = self.pos, r.read()
        out = data[self.pos - start:self.pos - start + n]
        self.pos += len(out)
        return out

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def maps_by_year(z):
    """The maps in an archive, newest year first, without the maps of their error margin."""
    def key(name):
        base = name.rsplit("/", 1)[-1].lower()
        year = max([int(y) for y in re.findall(r"(?<!\d)(20[012]\d)(?:\d{4})?(?!\d)", base) if int(y) < 2025] or [0])
        return year, not re.search(r"(^|[_.-])(pse|se|sd|std|err|error|unc|uncertainty|rmse|var)([_.-]|$)", base)
    names = [n for n in z.namelist() if n.lower().endswith((".tif", ".tiff")) and not n.startswith("__MACOSX")]
    if not names:
        raise ValueError("no maps in the archive")
    values = [n for n in names if key(n)[1]] or names          # leave error margins out, unless there is nothing else
    return [(n, key(n)[0]) for n in sorted(values, key=lambda n: (key(n), n), reverse=True)]


def _pollutant(name):
    import rasterio
    remote = Remote(AIR.format(name))
    if not remote.partial:
        raise ValueError("the archive can't be read in parts right now")
    low, high = PLAUSIBLE[name]
    seen = []
    with zipfile.ZipFile(remote) as z:
        names = z.namelist()
        for member, year in maps_by_year(z)[:4]:
            size, data, bar = z.getinfo(member).file_size, bytearray(), progress.Bar(f"Air, {name} {year}", " MB")
            with z.open(member) as f:
                while block := f.read(1 << 19):
                    data += block
                    bar.at(len(data) / 1e6, size / 1e6)
            bar.done(f"{member}: {size / 1e6:.0f} MB")
            with rasterio.MemoryFile(bytes(data)) as m, m.open() as src:
                for band in range(src.count, 0, -1):        # an archive can also hold the map's error margin: skip it
                    a = _city(src, (121, 131), "bilinear", band)
                    mid = float(np.nanmedian(a)) if not np.isnan(a).all() else float("nan")
                    seen.append(f"{member} band {band} ({src.descriptions[band - 1]}): {mid:.1f}")
                    if low <= mid <= high:
                        print(f"  {name}: {np.nanmin(a):.0f} to {np.nanmax(a):.0f} µg/m³, from {member} band {band}")
                        return a.astype(np.float32)
    raise ValueError(f"no believable {name} values. Tried: " + "; ".join(seen) + ". In the archive: " + ", ".join(names))


def download_air(path):
    _save(path, np.stack([_pollutant("no2"), _pollutant("pm2p5")]))


# ---------------------------------------------------------------- trees
def download_trees(path, url="/vsicurl/" + TREES):
    import rasterio
    try:
        with progress.working("Reading the satellite map"), rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_USERAGENT=AGENT), rasterio.open(url) as src:
            a = _city(src, _shape(10), "nearest")
    except rasterio.errors.RasterioError as e:
        raise ValueError(e) from None
    if np.isnan(a).all() or not (a == 10).any():
        raise ValueError("the tree map came back empty")
    _save(path, (a == 10).astype(np.uint8))


# ---------------------------------------------------------------- buildings and noise, from OpenStreetMap
def _lines(el):
    lines = [el.get("geometry") or []] + [m.get("geometry") or [] for m in el.get("members", [])]
    lines = [np.array([(p["lat"], p["lon"]) for p in g if p]) for g in lines]
    return [g for g in lines if len(g) > 1]


def _pixels(g, px):
    s, w = E.BBOX[:2]
    return np.stack([(g[:, 1] - w) * E.M_LON / px, (g[:, 0] - s) * E.M_LAT / px], 1)      # column, row


def download_built(path):
    import osm
    from homes import _fill
    osm.select_ready()                          # fails here, before the progress line starts, when there is no map
    a = np.zeros(_shape(BUILT_PX), np.uint8)
    bar, n = progress.Bar("Drawing buildings"), 0
    for el in osm.select(lambda kind, t: kind != "node" and "building" in t):
        lines = [_pixels(g, BUILT_PX) for g in _lines(el)]
        if lines:
            _fill(a, np.concatenate([np.hstack([g[:-1], g[1:]]) for g in lines]), 1)
        n += 1
        bar.at(n)
    bar.done(f"{n:,} buildings")
    if not a.any():
        raise ValueError("no buildings found")
    _save(path, a)


def _distance(mask, reach):
    """Exact distance in pixels to the nearest True pixel, up to `reach`."""
    far = reach + 1
    def spread(cost, axis):
        out = np.full(cost.shape, np.inf, np.float32)
        for k in range(-reach, reach + 1):
            to, frm = [slice(None)] * 2, [slice(None)] * 2
            to[axis], frm[axis] = slice(max(0, k), cost.shape[axis] + min(0, k)), slice(max(0, -k), cost.shape[axis] - max(0, k))
            np.minimum(out[tuple(to)], cost[tuple(frm)] + k * k, out=out[tuple(to)])
        return out
    d = np.sqrt(spread(spread(np.where(mask, 0, np.inf).astype(np.float32), 1), 0))
    return np.where(d <= reach, d, far * 1e3)


def estimate_noise(elements):
    """Loudness map in dB: each kind of road or track fades with distance, and they add up."""
    masks = {k: np.zeros(_shape(NOISE_PX), bool) for k in SOURCES}
    for el in elements:
        t = el.get("tags", {})
        kind = (t.get("highway") or t.get("railway") or "").replace("_link", "")
        if kind not in masks or t.get("tunnel") == "yes":
            continue
        for g in _lines(el):
            p = _pixels(g, NOISE_PX)
            for a, b in zip(p, p[1:]):
                q = np.floor(np.linspace(a, b, max(2, math.ceil(2 * np.abs(b - a).max()) + 1))).astype(int)
                q = q[(q >= 0).all(1) & (q[:, 0] < masks[kind].shape[1]) & (q[:, 1] < masks[kind].shape[0])]
                masks[kind][q[:, 1], q[:, 0]] = True
    power = np.full(_shape(NOISE_PX), 10 ** (BACKGROUND_DB / 10))
    for kind, mask in masks.items():
        if mask.any():
            m = np.maximum(10, _distance(mask, HEARD_M // NOISE_PX) * NOISE_PX)
            power += 10 ** ((SOURCES[kind] - 10 * np.log10(m / 10) - LOSS_DB_PER_M * (m - 10)) / 10)
    return (10 * np.log10(power)).astype(np.float32)


def loud(kind, t):
    if kind != "way":
        return False
    return t.get("highway", "").replace("_link", "") in SOURCES or t.get("railway") in ("tram", "rail") and "service" not in t


def download_noise(path):
    import osm
    _save(path, estimate_noise(osm.select(loud)))


# ---------------------------------------------------------------- per area
def _around(a, lat, lon, half_m):
    """Mean of the valid pixels in a square around each point (NaN when there are none)."""
    s, w, n, e = E.BBOX
    h, wd = a.shape
    ok = ~np.isnan(a)
    pad = lambda x: np.pad(x.astype(float).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    total, count = pad(np.where(ok, a, 0)), pad(ok)
    row, col = (lat - s) / (n - s) * h, (lon - w) / (e - w) * wd
    dr, dc = half_m / ((n - s) * E.M_LAT / h), half_m / ((e - w) * E.M_LON / wd)
    r0, r1 = (np.clip(np.round(row + k), 0, h).astype(int) for k in (-dr, dr))
    c0, c1 = (np.clip(np.round(col + k), 0, wd).astype(int) for k in (-dc, dc))
    box = lambda c: c[r1, c1] - c[r0, c1] - c[r1, c0] + c[r0, c0]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(box(count) > 0, box(total) / box(count), np.nan)


def per_area(lat, lon, noise=None, trees=None, built=None, air=None):
    show = lambda v, d=0: [None if math.isnan(x) else round(x, d) if d else round(x) for x in v.tolist()]
    out = dict.fromkeys(("quiet", "trees", "builtUp", "pm25", "no2"))
    if noise is not None:
        out["quiet"] = show(100 * _around((noise < 55).astype(float), lat, lon, NOISE_M))
    if trees is not None:
        out["trees"] = show(100 * _around(trees.astype(float), lat, lon, LAND_M))
    if built is not None:
        out["builtUp"] = show(100 * _around(built.astype(float), lat, lon, LAND_M))
    if air is not None:
        s, w, n, e = E.BBOX
        r = np.clip(((lat - s) / (n - s) * air.shape[1]).astype(int), 0, air.shape[1] - 1)
        c = np.clip(((lon - w) / (e - w) * air.shape[2]).astype(int), 0, air.shape[2] - 1)
        out["no2"], out["pm25"] = (show(a[r, c].astype(float), 1) for a in air)
    return out
