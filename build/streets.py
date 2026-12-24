"""Walking on real streets and paths (OpenStreetMap), instead of straight lines."""
import heapq, math
import numpy as np
import engine as E

STUB_M = 40            # draw the last bit to a door only if it is this short
STEP_M = 25            # a point at least this often along every street, to join homes and stops to
NO_WALK = "motorway|motorway_link|construction|proposed|raceway|bus_guideway|corridor|platform|abandoned|razed"


class Straight:
    """Fallback without street data: straight line x DETOUR."""
    streets = False

    def snaps(self, lats, lons):
        return None

    def meters(self, lat, lon, lats, lons, limit, snapped=None):
        x, y = E.xy(lat, lon)
        a, b = E.xy(np.asarray(lats, float), np.asarray(lons, float))
        d = np.hypot(a - x, b - y) * E.DETOUR
        return np.where(d <= limit, d, np.inf)

    def nearest(self, points, lats, lons, limit=3000, snapped=None):
        """For each target: metres to the closest of `points`, and which one."""
        p = np.asarray(points, float)
        px, py = (v.astype(np.float32) for v in E.xy(p[:, 0], p[:, 1]))
        x, y = (v.astype(np.float32) for v in E.xy(np.asarray(lats, float), np.asarray(lons, float)))
        far, who = [], []
        for k in range(0, len(x), 200):
            d = (x[k:k + 200, None] - px) ** 2 + (y[k:k + 200, None] - py) ** 2
            j = d.argmin(1)
            far.append(np.sqrt(d[np.arange(len(j)), j]))
            who.append(j)
        return np.concatenate(far).astype(float) * E.DETOUR, np.concatenate(who)

    def path(self, a, b):
        return [list(a), list(b)]


def walkable(kind, t):
    no = ("no", "private")
    return kind == "way" and "highway" in t and t["highway"] not in NO_WALK.split("|") and t.get("foot") not in no and t.get("access") not in no


def download(path):
    import osm
    save(path, build((el["nodes"], [(p["lat"], p["lon"]) for p in el["geometry"]]) for el in osm.select(walkable)))


def build(ways):
    """Cut streets at crossings, keep the connected network, and put a point every STEP_M along it."""
    used = {}
    ways = list(ways)
    for nodes, _ in ways:
        for k, v in enumerate(nodes):
            used[v] = used.get(v, 0) + (2 if k in (0, len(nodes) - 1) else 1)
    ids, node, parent, pieces = {}, [], [], []

    def number(v, at):
        if v not in ids:
            ids[v] = len(node)
            node.append(at)
            parent.append(len(parent))
        return ids[v]

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for nodes, pts in ways:
        first = 0
        for k in range(1, len(nodes)):
            if used[nodes[k]] >= 2:
                a, b = number(nodes[first], pts[first]), number(nodes[k], pts[k])
                pieces.append((a, b, pts[first:k + 1]))
                parent[root(a)] = root(b)
                first = k
    if not pieces:
        raise ValueError("no streets found")
    size = {}
    for a, _, pts in pieces:
        size[root(a)] = size.get(root(a), 0) + len(pts)
    main = max(size, key=size.get)
    ends, start, plat, plon = [], [0], [], []
    for a, b, pts in pieces:
        if root(a) == main:
            ends.append((a, b))
            plat += [p[0] for p in pts]
            plon += [p[1] for p in pts]
            start.append(len(plat))
    whole = lambda v: np.round(np.array(v) * 1e5).astype(np.int32)
    return dict(node=whole(node), ends=np.array(ends, np.int32), start=np.array(start, np.int64), plat=whole(plat), plon=whole(plon))


def densify(g):
    """Metres along every piece of street, with a point at least every STEP_M. site/engine.js does the same."""
    lat, lon, first = (g["plat"] / 1e5).tolist(), (g["plon"] / 1e5).tolist(), g["start"].tolist()
    length, start, glat, glon, off = [], [0], [], [], []
    for lo, hi in zip(first, first[1:]):
        run = 0.0
        glat.append(lat[lo]); glon.append(lon[lo]); off.append(0.0)
        for k in range(lo + 1, hi):
            p, q = (lat[k - 1], lon[k - 1]), (lat[k], lon[k])
            d = math.dist(E.xy(*p), E.xy(*q))
            n = max(1, math.ceil(d / STEP_M))
            for i in range(1, n + 1):
                glat.append(p[0] + (q[0] - p[0]) * i / n); glon.append(p[1] + (q[1] - p[1]) * i / n); off.append(run + d * i / n)
            run += d
        length.append(run); start.append(len(glat))
    return dict(node=g["node"] / 1e5, ends=g["ends"], length=np.array(length), start=np.array(start, np.int64),
                glat=np.array(glat), glon=np.array(glon), off=np.array(off, np.float32))


def save(path, g):
    with open(path, "wb") as f:
        np.savez_compressed(f, **g)


def load(path):
    with np.load(path) as z:
        return Streets({k: z[k] for k in z.files})


class Streets:
    streets = True
    BOX = 100.0            # metres, for looking up the closest street
    TOO_FAR = 300          # no street this close: fall back to a straight line

    def __init__(self, raw):
        self.raw = raw
        self.g = g = densify(raw)
        self.a, self.b, self.len = g["ends"][:, 0].tolist(), g["ends"][:, 1].tolist(), g["length"].tolist()
        self.next = [[] for _ in range(len(g["node"]))]
        for e, (a, b, m) in enumerate(zip(self.a, self.b, self.len)):
            self.next[a].append((b, m, e))
            if a != b:
                self.next[b].append((a, m, e))
        self.nx, self.ny = (v.tolist() for v in E.xy(g["node"][:, 0], g["node"][:, 1]))
        self.edge = np.repeat(np.arange(len(self.a)), np.diff(g["start"]))
        self.gx, self.gy = E.xy(g["glat"], g["glon"])
        key = self._key(np.floor(self.gx / self.BOX), np.floor(self.gy / self.BOX))
        self.order = np.argsort(key, kind="stable")
        self.keys = key[self.order]
        self.fallback = Straight()

    @staticmethod
    def _key(cx, cy):
        return cx.astype(np.int64) * 1_000_003 + cy.astype(np.int64) if isinstance(cx, np.ndarray) else int(cx) * 1_000_003 + int(cy)

    def snap(self, lat, lon):
        """Closest point of the network: (street piece, metres along it, metres to reach it), or None."""
        x, y = E.xy(lat, lon)
        cx, cy = math.floor(x / self.BOX), math.floor(y / self.BOX)
        for ring in (1, 3):
            found = []
            for i in range(cx - ring, cx + ring + 1):
                lo, hi = np.searchsorted(self.keys, [self._key(i, cy - ring), self._key(i, cy + ring) + 1])
                if hi > lo:
                    found.append(self.order[lo:hi])
            if found:
                k = np.concatenate(found)
                d = np.hypot(self.gx[k] - x, self.gy[k] - y)
                j = int(d.argmin())
                if d[j] <= ring * self.BOX:
                    return (int(self.edge[k[j]]), float(self.g["off"][k[j]]), float(d[j])) if d[j] <= self.TOO_FAR else None
        return None

    def snaps(self, lats, lons):
        return [self.snap(a, b) for a, b in zip(np.asarray(lats, float).tolist(), np.asarray(lons, float).tolist())]

    def _spread(self, sources, limit):
        """Metres from the closest source to every crossing within `limit`: {crossing: (metres, source)}."""
        heap, done, nxt = [], {}, self.next
        for k, s in enumerate(sources):
            if s:
                e, off, gap = s
                heap += [(gap + off, self.a[e], k), (gap + self.len[e] - off, self.b[e], k)]
        heapq.heapify(heap)
        while heap:
            d, v, k = heapq.heappop(heap)
            if v in done:
                continue
            if d > limit:
                break
            done[v] = (d, k)
            for w, m, _ in nxt[v]:
                if w not in done:
                    heapq.heappush(heap, (d + m, w, k))
        return done

    def _read(self, done, by_edge, t):
        """(metres, source) for one snapped target."""
        e, off, gap = t
        best = (math.inf, -1)
        for v, extra in ((self.a[e], off), (self.b[e], self.len[e] - off)):
            if v in done:
                best = min(best, (done[v][0] + extra + gap, done[v][1]))
        for k, o, g in by_edge.get(e, ()):                       # same piece of street: no crossing needed
            best = min(best, (abs(o - off) + g + gap, k))
        return best

    def meters(self, lat, lon, lats, lons, limit, snapped=None):
        src = self.snap(lat, lon)
        if src is None:
            return self.fallback.meters(lat, lon, lats, lons, limit)
        done, by_edge = self._spread([src], limit), {src[0]: [(0, src[1], src[2])]}
        targets = snapped if snapped is not None else self.snaps(lats, lons)
        out = np.array([self._read(done, by_edge, t)[0] if t else math.inf for t in targets])
        lost = [k for k, t in enumerate(targets) if t is None]
        if lost:
            out[lost] = self.fallback.meters(lat, lon, np.asarray(lats, float)[lost], np.asarray(lons, float)[lost], limit)
        out[out > limit] = np.inf
        return out

    def nearest(self, points, lats, lons, limit=3000, snapped=None):
        sources = self.snaps(*np.asarray(points, float).T)
        by_edge = {}
        for k, s in enumerate(sources):
            if s:
                by_edge.setdefault(s[0], []).append((k, s[1], s[2]))
        done = self._spread(sources, limit)
        far, who = self.fallback.nearest(points, lats, lons)      # beyond the limit an estimate is enough
        far = np.maximum(far, 0)
        for i, t in enumerate(snapped if snapped is not None else self.snaps(lats, lons)):
            if t:
                m, k = self._read(done, by_edge, t)
                if k >= 0:
                    far[i], who[i] = m, k
                else:
                    far[i] = max(far[i], limit)
        return far, who

    def path(self, a, b):
        """The walk between two points, as coordinates that follow the streets."""
        s, t = self.snap(*a), self.snap(*b)
        if not s or not t:
            return self.fallback.path(a, b)
        line = self._walk(s, t)
        # Join the ends only when they are next to the street: a longer stub would cross buildings.
        line = ([list(a)] if s[2] <= STUB_M or not line else []) + line + ([list(b)] if t[2] <= STUB_M or not line else [])
        return [[round(p, 6), round(q, 6)] for p, q in line]

    def follow(self, line, near=25):
        """Lay a roughly drawn bus or tram route on the streets below it. Returns the line and the share (0-1) that fits."""
        out, fits, total = [line[0]], 0.0, 0.0
        spots = [self.snap(*p) for p in line]
        for p, q, s, t in zip(line, line[1:], spots, spots[1:]):
            (x0, y0), (x1, y1) = E.xy(*p), E.xy(*q)
            d = math.hypot(x1 - x0, y1 - y0)
            total += d
            if s and t and s[2] <= near and t[2] <= near:
                way = self._walk(s, t) if d > 30 else []
                if d > 30 and way:
                    xy = [E.xy(*w) for w in way]
                    long = sum(math.dist(a, b) for a, b in zip(xy, xy[1:]))
                    aside = max(abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / d for x, y in xy)
                    if long <= 1.15 * d + 15 and aside <= max(30, .15 * d):      # same street, not a detour
                        out += [tuple(w) for w in way]
                        fits += d
                        continue
                elif d <= 30:
                    fits += d
            out.append(q)
        return out, (fits / total if total else 1.0)

    def _slice(self, e, o1, o2):
        lo, hi = self.g["start"][e], self.g["start"][e + 1]
        off = self.g["off"][lo:hi]
        k = np.nonzero((off >= min(o1, o2) - .5) & (off <= max(o1, o2) + .5))[0] + lo
        pts = np.stack([self.g["glat"][k], self.g["glon"][k]], 1).tolist()
        return pts if o1 <= o2 else pts[::-1]

    def _walk(self, s, t):
        (e1, o1, _), (e2, o2, _) = s, t
        ends = {self.a[e2]: o2, self.b[e2]: self.len[e2] - o2}
        gx, gy = self.nx[self.a[e2]], self.ny[self.a[e2]]
        slack = self.len[e2]
        guess = lambda v: max(0.0, math.hypot(self.nx[v] - gx, self.ny[v] - gy) - slack)
        best, stop = (abs(o1 - o2), None) if e1 == e2 else (math.inf, None), None
        heap, came, done = [], {}, set()
        for v, d in ((self.a[e1], o1), (self.b[e1], self.len[e1] - o1)):
            if v not in came or d < came[v][0]:
                came[v] = (d, None, None)
                heapq.heappush(heap, (d + guess(v), v))
        while heap:
            f, v = heapq.heappop(heap)
            if f >= best[0]:
                break
            if v in done:
                continue
            done.add(v)
            d = came[v][0]
            if v in ends and d + ends[v] < best[0]:
                best = (d + ends[v], v)
            for w, m, e in self.next[v]:
                if w not in done and (w not in came or d + m < came[w][0]):
                    came[w] = (d + m, v, e)
                    heapq.heappush(heap, (d + m + guess(w), w))
        if best[1] is None:
            return self._slice(e1, o1, o2) if e1 == e2 else []
        v, parts = best[1], []
        from_a = v == self.a[e2] and (v != self.b[e2] or o2 <= self.len[e2] - o2)
        parts.append(self._slice(e2, 0 if from_a else self.len[e2], o2))
        while came[v][1] is not None:
            _, u, e = came[v]
            parts.append(self._slice(e, 0, self.len[e]) if self.a[e] == u else self._slice(e, self.len[e], 0))
            v = u
        from_a = v == self.a[e1] and (v != self.b[e1] or o1 <= self.len[e1] - o1)
        parts.append(self._slice(e1, o1, 0 if from_a else self.len[e1]))
        return [p for part in reversed(parts) for p in part]
