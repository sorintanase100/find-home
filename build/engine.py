"""Travel-time engine: GTFS loading + reverse Connection Scan (CSA).

Question answered: "to be at place P by time T, what is the latest moment I can
leave each cell of the city?"  One backward scan answers it for ALL cells.
"""
import csv, datetime as dt, hashlib, io, math, re, threading, zipfile
from bisect import bisect_left
from collections import Counter, defaultdict
import numpy as np
import progress

# ---- assumptions you may want to tune ---------------------------------------
BBOX = (44.32, 25.93, 44.56, 26.30)   # south, west, north, east (Bucharest + edge)
CELL_M = 250          # grid cell size
WALK_MPS = 1.25       # 4.5 km/h
DETOUR = 1.3          # street distance / straight-line distance
ACCESS_M = 900        # max straight-line walk home<->stop and stop<->place
TRANSFER_M = 300      # max straight-line walk between two stops
LABEL_METRO_S = 8 * 60 # name an area after its metro station up to this walk
WALK_EXTRA = 0.5      # when choosing a route, each minute of the first and last walk counts as 1.5
MAX_TRIP_S = 2 * 3600
METRO_IN_S, METRO_OUT_S = 120, 90   # street -> platform, platform -> street; not paid between metro lines
BOARD_S = {1: 30}     # GTFS route_type 1 = metro
ALIGHT_S = {}
BOARD_DEFAULT, ALIGHT_DEFAULT = 60, 0   # surface: 1 min safety margin
# -----------------------------------------------------------------------------

M_LAT = 111_195.0
M_LON = M_LAT * math.cos(math.radians((BBOX[0] + BBOX[2]) / 2))
NEVER = -1


def xy(lat, lon):
    return lon * M_LON, lat * M_LAT


def walk_s(straight_m):
    return straight_m * DETOUR / WALK_MPS


def _kind(route_type):
    """Fold extended GTFS route types into the basic ones."""
    n = int(route_type)
    return {1: 2, 4: 1, 7: 3, 8: 11, 9: 0}.get(n // 100, n) if n >= 100 else n


def _sec(s):
    s = (s or "").strip()
    if not s:
        return None
    h, m, x = s.split(":")
    return int(h) * 3600 + int(m) * 60 + int(x)


def _rows(z, name):
    match = [n for n in z.namelist() if n.split("/")[-1] == name]
    if not match:
        return
    with z.open(match[0]) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"), skipinitialspace=True)


def _active_services(z, day):
    """service_ids running on `day` (calendar.txt + calendar_dates.txt)."""
    key, col = day.strftime("%Y%m%d"), day.strftime("%A").lower()
    on = {r["service_id"] for r in z["cal"]
          if r["start_date"] <= key <= r["end_date"] and r[col] == "1"}
    for r in z["dates"]:
        if r["date"] == key:
            (on.add if r["exception_type"] == "1" else on.discard)(r["service_id"])
    return on


def pick_day(cal, dates, trips_per_service, today):
    """Busiest Tue/Wed/Thu still ahead in the feed: a normal day, not a holiday."""
    keys = [r["start_date"] for r in cal] + [r["end_date"] for r in cal] + [r["date"] for r in dates]
    if not keys:
        raise ValueError("The feed has no calendar.")
    parse = lambda k: dt.datetime.strptime(k, "%Y%m%d").date()
    lo, hi = parse(min(keys)), parse(max(keys))
    hi = min(hi, max(lo, today) + dt.timedelta(days=120))
    start = today if today <= hi else lo
    best = (0, None)
    for first in (start, lo):                    # fall back to past days if needed
        d = first
        while d <= hi:
            if d.weekday() in (1, 2, 3):
                n = sum(trips_per_service[s] for s in _active_services({"cal": cal, "dates": dates}, d))
                if n > best[0]:
                    best = (n, d)
            d += dt.timedelta(days=1)
        if best[1]:
            return best[1]
    raise ValueError("No weekday service found in the feed.")


class Engine:
    def __init__(self, gtfs_path, today=None, walker=None, cache=None):
        from streets import Straight
        self.walker, self.runs, self.lock = walker or Straight(), {}, threading.Lock()
        with zipfile.ZipFile(gtfs_path) as z:
            self._load(z, today or dt.date.today())
        self._build_walks(cache)

    # ---------------------------------------------------------------- loading
    def _load(self, z, today):
        cal, dates = list(_rows(z, "calendar.txt")), list(_rows(z, "calendar_dates.txt"))
        self.routes = {}
        for r in _rows(z, "routes.txt"):
            color = (r.get("route_color") or "").strip()
            self.routes[r["route_id"]] = {
                "id": r["route_id"], "kind": _kind(r["route_type"]),
                "line": r.get("route_short_name") or r.get("route_long_name") or r["route_id"],
                "color": "#" + color if re.fullmatch("[0-9A-Fa-f]{6}", color) else None}
        rows = [r for r in _rows(z, "trips.txt") if r["route_id"] in self.routes]
        info = {r["trip_id"]: (r["route_id"], r.get("trip_headsign") or "", r.get("shape_id") or "") for r in rows}
        trips = {r["trip_id"]: (r["service_id"], self.routes[r["route_id"]]["kind"]) for r in rows}
        self.day = pick_day(cal, dates, Counter(s for s, _ in trips.values()), today)
        on = _active_services({"cal": cal, "dates": dates}, self.day)
        trips = {t: k for t, (s, k) in trips.items() if s in on}

        meta = {r["stop_id"]: r for r in _rows(z, "stops.txt")}
        doors = defaultdict(list)                   # station -> street entrances
        for r in meta.values():
            if r.get("location_type") == "2" and r.get("stop_lat") and r.get("parent_station"):
                doors[r["parent_station"]].append((float(r["stop_lat"]), float(r["stop_lon"])))
        entrances = []
        times = defaultdict(list)
        for r in _rows(z, "stop_times.txt"):
            if r["trip_id"] in trips:
                times[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"],
                                            _sec(r["arrival_time"]), _sec(r["departure_time"])))
        freqs = defaultdict(list)
        for r in _rows(z, "frequencies.txt"):
            freqs[r["trip_id"]].append((_sec(r["start_time"]), _sec(r["end_time"]), int(r["headway_secs"])))

        index, self.names, pts, self.is_metro = {}, [], [], []

        def stop(sid, kind):
            if sid not in index:
                r = meta[sid]
                lat, lon = r.get("stop_lat"), r.get("stop_lon")
                if not lat and r.get("parent_station") in meta:
                    lat, lon = (meta[r["parent_station"]][k] for k in ("stop_lat", "stop_lon"))
                index[sid] = len(pts)
                pts.append((float(lat), float(lon)))
                self.names.append(r["stop_name"])
                self.is_metro.append(False)
                entrances.append(doors.get(r.get("parent_station") or "") or [pts[-1]])
            if kind == 1:
                self.is_metro[index[sid]] = True
            return index[sid]

        self.trip_conns, self.trip_info = [], []
        conns, n_trip = [], 0        # (dep, seq, arr, from, to, trip, board, alight)
        for tid, st in times.items():
            kind = trips[tid]
            st.sort()
            st = _fill_times(st)
            if len(st) < 2:
                continue
            ids = [stop(s[1], kind) for s in st]
            b, a = BOARD_S.get(kind, BOARD_DEFAULT), ALIGHT_S.get(kind, ALIGHT_DEFAULT)
            base = st[0][3]
            starts = [t - base for s, e, h in freqs[tid] for t in range(s, e, h)] if tid in freqs else [0]
            head = info[tid][1] or self.names[ids[-1]]
            for off in starts:
                own = [(st[i][3] + off, i, max(st[i + 1][2], st[i][3]) + off, ids[i], ids[i + 1], n_trip, b, a)
                       for i in range(len(st) - 1)]
                conns += own
                self.trip_conns.append(own)
                self.trip_info.append((info[tid][0], head, info[tid][2]))
                n_trip += 1
        if not conns:
            raise ValueError(f"No trips found for {self.day}.")
        conns.sort()
        self.conns, self.deps, self.n_trips = conns, [c[0] for c in conns], n_trip
        self.latlon = np.array(pts)
        used, raw = {t[2] for t in self.trip_info} - {""}, defaultdict(list)
        for r in _rows(z, "shapes.txt"):
            if r["shape_id"] in used:
                raw[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
        self.shapes = {k: np.array([p[1:] for p in sorted(v)]) for k, v in raw.items()}
        self.sx, self.sy = xy(self.latlon[:, 0], self.latlon[:, 1])
        self.is_metro = np.array(self.is_metro)
        self.door_stop = np.array([i for i, e in enumerate(entrances) for _ in e])
        door = np.array([p for e in entrances for p in e])
        self.door = door
        self.dx, self.dy = xy(door[:, 0], door[:, 1])
        self.route_of = [t[0] for t in self.trip_info]

    def _build_walks(self, cache):
        """Metres on foot from every stop entrance to the cells and stops around it."""
        s, w, n, e = BBOX
        lat = np.arange(s, n, CELL_M / M_LAT) + CELL_M / M_LAT / 2
        lon = np.arange(w, e, CELL_M / M_LON) + CELL_M / M_LON / 2
        la, lo = (a.ravel() for a in np.meshgrid(lat, lon, indexing="ij"))
        size = len(self.walker.edge) if self.walker.streets else 0
        key = hashlib.sha1(b"2" + self.door.tobytes() + la.tobytes() + self.is_metro.tobytes()
                           + repr((size, ACCESS_M, TRANSFER_M, DETOUR)).encode()).hexdigest()
        got = None
        if cache and cache.exists():
            with np.load(cache) as z:
                if str(z["key"]) == key:
                    got = [z[k] for k in ("ci", "si", "cd", "fa", "fb", "fd")]
        if got is None:
            got = self._measure(la, lo)
            if cache and self.walker.streets:
                with open(cache, "wb") as f:
                    np.savez_compressed(f, key=key, **dict(zip(("ci", "si", "cd", "fa", "fb", "fd"), got)))
        self._build_footpaths(*got[3:])
        self._build_grid(la, lo, *got[:3])

    def _measure(self, la, lo):
        cx, cy = xy(la, lo)
        near = [[] for _ in self.door]
        for i, j, _ in _pairs(self.dx, self.dy, cx, cy, ACCESS_M):
            for a, b in zip(i.tolist(), j.tolist()):
                near[a].append(b)
        hop = [[] for _ in self.door]
        for i, j, _ in _pairs(self.dx, self.dy, self.sx, self.sy, TRANSFER_M):
            for a, b in zip(i.tolist(), j.tolist()):
                if self.door_stop[a] != b and not self.is_metro[b]:
                    hop[a].append(b)
        used = sorted({b for x in near for b in x})
        where = {c: k for k, c in enumerate(used)}
        cells, stops = self.walker.snaps(la[used], lo[used]), self.walker.snaps(self.latlon[:, 0], self.latlon[:, 1])
        out = [[] for _ in range(6)]
        if self.walker.streets:
            bar = progress.Bar("Measuring walks to stops")
        for q in range(len(self.door)):
            if self.walker.streets:
                bar.at(q, len(self.door))
            c, h = near[q], hop[q]
            if not c and not h:
                continue
            lat, lon = np.r_[la[c], self.latlon[h, 0]], np.r_[lo[c], self.latlon[h, 1]]
            snapped = [cells[where[k]] for k in c] + [stops[k] for k in h] if cells is not None else None
            d = self.walker.meters(*self.door[q], lat, lon, ACCESS_M * DETOUR, snapped)
            me = int(self.door_stop[q])
            for k, m in zip(c, d[:len(c)].tolist()):
                if m < math.inf:
                    out[0].append(k); out[1].append(me); out[2].append(m)
            for k, m in zip(h, d[len(c):].tolist()):
                if m <= TRANSFER_M * DETOUR:
                    out[3].append(me); out[4].append(k); out[5].append(m)
        if self.walker.streets:
            bar.done(f"Measured walks around {len(self.door):,} stops")
        return [np.array(v, dtype=float if k in (2, 5) else int) for k, v in enumerate(out)]

    def _build_footpaths(self, fa, fb, fd):
        self.foot = [[] for _ in self.names]        # walks leaving a stop: (stop, seconds)
        self.foot_in = [[] for _ in self.names]     # walks arriving at a stop: (stop, seconds), for the backward scan
        metro, best = self.is_metro.tolist(), {}
        for i, j, d in _pairs(self.sx, self.sy, self.sx, self.sy, TRANSFER_M):    # metro platform to platform, inside
            for a, b, m in zip(i.tolist(), j.tolist(), d.tolist()):
                if a != b and metro[a] and metro[b]:
                    best[a, b] = m * DETOUR / WALK_MPS, 0
        for a, b, m in zip(fa.tolist(), fb.tolist(), fd.tolist()):
            sec = m / WALK_MPS
            for u, v, more in ((a, b, METRO_OUT_S if metro[a] else 0), (b, a, METRO_IN_S if metro[a] else 0)):
                if (u, v) not in best or sec < best[u, v][0]:
                    best[u, v] = sec, more
        for (a, b), (sec, more) in best.items():
            total = math.ceil(sec) + more
            self.foot[a].append((b, total))
            self.foot_in[b].append((a, total))

    def _build_grid(self, la, lo, ci, si, d):
        """Cells whose centre is within walking reach of at least one stop."""
        cx, cy = xy(la, lo)
        keep = np.lexsort((d, si, ci))               # closest entrance of each stop
        ci, si, d = ci[keep], si[keep], d[keep]
        new = np.r_[True, (np.diff(ci) != 0) | (np.diff(si) != 0)]
        ci, si, d = ci[new], si[new], d[new]
        used, ci = np.unique(ci, return_inverse=True)
        self.cell_lat, self.cell_lon = la[used], lo[used]
        self.cx, self.cy = cx[used], cy[used]
        d = d / DETOUR                               # walk_s() below expects a straight line
        self.acc_cell, self.acc_stop, self.acc_walk = ci, si, np.ceil(walk_s(d)) + np.where(self.is_metro[si], METRO_IN_S, 0)
        self.acc_extra = np.ceil(walk_s(d) * WALK_EXTRA)
        self.cell_snaps = self.walker.snaps(self.cell_lat, self.cell_lon)
        # Label = nearest metro station if really close, otherwise nearest stop.
        close = self.is_metro[si] & (walk_s(d) <= LABEL_METRO_S)
        order = np.lexsort((d, ~close, ci))
        first = order[np.unique(ci[order], return_index=True)[1]]
        self.cell_label = [self.names[k] for k in si[first]]
        metro = np.full(len(used), np.inf)
        np.minimum.at(metro, ci[self.is_metro[si]], d[self.is_metro[si]])
        self.cell_metro_walk = [round(walk_s(m) / 60) if np.isfinite(m) else None for m in metro]

    # ---------------------------------------------------------------- routing
    # Walking counts WALK_EXTRA more than it takes, so a short walk to a slightly slower line wins.
    # Only the first and last walk get it: on a transfer it could hide a connection you would catch.
    # Labels keep that surcharge apart ("extra"), so the minutes shown are always real ones.
    def _scan(self, egress, arrive_by):
        """One backward pass. For every stop: latest time to be there (S), and latest time to board
        right there (D) with the surcharge of the last walk (X)."""
        n = len(self.names)
        S, W, SX, D, X = [NEVER] * n, [0] * n, [0] * n, [NEVER] * n, [0] * n
        for i, w, extra in egress:
            S[i], W[i], SX[i] = arrive_by - w - extra, w, extra
        riding, foot_in = {}, self.foot_in
        lo, hi = bisect_left(self.deps, arrive_by - MAX_TRIP_S), bisect_left(self.deps, arrive_by)
        # Latest departure first: whatever happens after a connection is already known.
        for dep, _, arr, u, v, trip, board, alight in reversed(self.conns[lo:hi]):
            on = riding.get(trip)
            if arr + alight <= S[v] and (on is None or W[v] < on[0]):      # get off where the walk is shortest
                on = riding[trip] = (W[v], SX[v])
            if on is None:
                continue
            t = dep - board
            if t > D[u]:
                D[u], X[u] = t, on[1]
            if t > S[u]:
                S[u], W[u], SX[u] = t, 0, on[1]
                for w, sec in foot_in[u]:
                    if t - sec > S[w]:
                        S[w], W[w], SX[w] = t - sec, sec, on[1]
        return S, D, X

    def latest_departures(self, lat, lon, arrive_by):
        """Per stop: latest second you can stand there and still arrive on time."""
        S = self._scan(self._reach(lat, lon, METRO_OUT_S), arrive_by)[0]
        return np.array([t if t >= arrive_by - MAX_TRIP_S else NEVER for t in S], dtype=float)

    def _runs(self, lat, lon, arrive_by, window=1800, step=600):
        """Door-to-door seconds for every cell, for several arrival times around the one asked."""
        key = (lat, lon, arrive_by)
        with self.lock:
            if key in self.runs:
                return self.runs[key]
        egress, times, runs = self._reach(lat, lon, METRO_OUT_S), list(range(arrive_by - window, arrive_by + window + 1, step)), []
        for T in times:
            _, D, X = self._scan(egress, T)
            D = np.array(D, float)
            D[D == NEVER] = -np.inf
            value = D[self.acc_stop] - self.acc_walk - self.acc_extra
            best = np.full(len(self.cx), -np.inf)
            np.maximum.at(best, self.acc_cell, value)
            real = np.where((value == best[self.acc_cell]) & np.isfinite(value), T - D[self.acc_stop] + self.acc_walk - np.array(X, float)[self.acc_stop], np.inf)
            took = np.full(len(self.cx), np.inf)
            np.minimum.at(took, self.acc_cell, real)
            runs.append(took)
        got = times, np.array(runs)
        with self.lock:
            while len(self.runs) > 60:
                self.runs.pop(next(iter(self.runs)))
            self.runs[key] = got
        return got

    def transit_minutes(self, lat, lon, arrive_by):
        """Per cell: median door-to-door minutes over several arrival times.

        The median matters: with one bus every 30 min, a single arrival time can
        look brilliant or awful by luck.
        """
        m = np.median(self._runs(lat, lon, arrive_by)[1], axis=0) / 60
        return np.where(m <= MAX_TRIP_S / 60, m, np.inf)

    def walk_minutes(self, lat, lon, limit=6000):
        """Per cell: minutes on foot to a place."""
        far, _ = self.walker.nearest([(lat, lon)], self.cell_lat, self.cell_lon, limit, self.cell_snaps)
        return far / WALK_MPS / 60

    def _reach(self, lat, lon, metro_extra):
        """Stops within walking reach of a point: (stop, seconds, surcharge)."""
        px, py = xy(lat, lon)
        k = np.nonzero(np.hypot(self.dx - px, self.dy - py) <= ACCESS_M)[0]
        m = self.walker.meters(lat, lon, self.door[k, 0], self.door[k, 1], ACCESS_M * DETOUR) if len(k) else []
        best = {}
        for i, d in zip(self.door_stop[k].tolist(), m):
            if d < best.get(i, math.inf):
                best[i] = d
        return [(i, math.ceil(d / WALK_MPS) + (metro_extra if self.is_metro[i] else 0), math.ceil(d / WALK_MPS * WALK_EXTRA)) for i, d in sorted(best.items())]

    def journeys(self, hlat, hlon, lat, lon, arrive_by, max_rides=4):
        """Real trips home -> place: the best one first, then other ways worth knowing.

        Uses the arrival time whose duration is closest to the median shown on the map.
        """
        access, egress = self._reach(hlat, hlon, METRO_IN_S), self._reach(lat, lon, METRO_OUT_S)
        x, y = xy(hlat, hlon)
        cell = int(np.hypot(self.cx - x, self.cy - y).argmin())
        times, runs = self._runs(lat, lon, arrive_by)
        mid = float(np.median(runs[:, cell]))
        if not math.isfinite(mid):
            return []
        T = times[int(np.abs(np.where(np.isfinite(runs[:, cell]), runs[:, cell], 1e9) - mid).argmin())]
        ends = (hlat, hlon), (lat, lon)
        found = self._rounds(access, egress, T, max_rides, set(), ends)
        if not found:
            return []
        best, ways = found[-1], [found[-1]]
        first = next(s["id"] for s in best["steps"] if s["type"] == "ride")
        other = self._rounds(access, egress, T, max_rides, {first}, ends)      # what if that first line is not there
        for j in found[:-1][::-1] + other[-1:]:
            lines = [s["line"] for s in j["steps"] if s["type"] == "ride"]
            if j["sec"] <= best["sec"] * 1.5 + 300 and all(lines != [s["line"] for s in o["steps"] if s["type"] == "ride"] for o in ways):
                ways.append(j)
        return ways[:3]

    def _rounds(self, access, egress, T, max_rides, ban, ends):
        """Same backward scan, one round per vehicle, remembering how each stop was reached."""
        n = len(self.names)
        S, W, SX = [NEVER] * n, [0] * n, [0] * n
        for i, w, extra in egress:
            S[i], W[i], SX[i] = T - w - extra, w, extra
        rounds, out, last = [(S, W, SX, None, None)], [], -math.inf
        walk_out = {i: w for i, w, _ in egress}
        lo, hi = bisect_left(self.deps, T - MAX_TRIP_S), bisect_left(self.deps, T)
        part = self.conns[lo:hi][::-1]
        if ban:
            part = [c for c in part if self.route_of[c[5]] not in ban]
        for k in range(1, max_rides + 1):
            S0, W0, X0 = rounds[-1][:3]
            S, W, SX, P = [NEVER] * n, [0] * n, [0] * n, [None] * n
            D, DP, riding = [NEVER] * n, [None] * n, {}
            for c in part:
                dep, _, arr, u, v, trip, board, alight = c
                on = riding.get(trip)
                if arr + alight <= S0[v] and (on is None or W0[v] < on[0]):
                    on = riding[trip] = (W0[v], X0[v], c)
                if on is None:
                    continue
                t = dep - board
                if t > D[u]:
                    D[u], DP[u] = t, (c, on[2], on[1])
                if t > S[u]:
                    S[u], W[u], SX[u], P[u] = t, 0, on[1], (c, on[2])
                    for w, sec in self.foot_in[u]:
                        if t - sec > S[w]:
                            S[w], W[w], SX[w], P[w] = t - sec, sec, on[1], (c, on[2])
            rounds.append((S, W, SX, P, DP))
            best = max(((D[i] - w - extra, -w, i) for i, w, extra in access if D[i] != NEVER), default=None)
            if best and best[0] >= last + 60:                # one more vehicle has to be worth it
                last = best[0]
                out.append(self._trip(rounds, k, best[2], -best[1], walk_out, ends, T, DP[best[2]][2]))
        return out

    def _trip(self, rounds, k, stop, walk, walk_out, ends, T, extra):
        home, place = ends
        first, last, _ = rounds[k][4][stop]
        leave = first[0] - first[6] - walk
        steps, here, now, to = [], home, leave, stop
        while True:
            u, v = first[3], last[4]
            steps.append({"type": "walk", "sec": int(walk), "to": self.names[u], "path": self._walk_path(here, u)})
            rid, head, shape = self.trip_info[first[5]]
            ride = self.trip_conns[first[5]][first[1]:last[1] + 1]
            steps.append({"type": "ride", **self.routes[rid], "head": head, "from": self.names[u], "to": self.names[v],
                          "dep": first[0], "arr": last[2], "stops": len(ride), "path": self._path(ride, shape),
                          "lines": self._lines_between(self.names[u], self.names[v], T)})
            now, k = last[2] + last[7], k - 1
            here = v
            if k == 0:
                break
            first, last = rounds[k][3][v]
            walk = 0 if first[3] == v else next(sec for a, sec in self.foot_in[first[3]] if a == v)
        steps.append({"type": "walk", "sec": int(walk_out[v]), "to": "", "path": self._walk_path(v, place)})
        return {"leave": int(leave), "arrive": int(now + walk_out[v]), "sec": int(T - leave - extra), "steps": steps}

    def _walk_path(self, a, b):
        """Line on the map for a walk; a and b are points or stop numbers (a metro stop means its closest entrance)."""
        spot = lambda s: self.door[self.door_stop == s] if isinstance(s, int) else np.array([s])
        p, q = spot(a), spot(b)
        d = np.hypot((p[:, None, 0] - q[None, :, 0]) * M_LAT, (p[:, None, 1] - q[None, :, 1]) * M_LON)
        i, j = np.unravel_index(d.argmin(), d.shape)
        return self.walker.path(p[i].tolist(), q[j].tolist()) if d[i, j] > 1 else [p[i].tolist(), q[j].tolist()]

    def _path(self, ride, shape):
        """Follow the drawn route between two stops, or join the stops if it has none."""
        stops = self.latlon[[ride[0][3]] + [c[4] for c in ride]]
        s = self.shapes.get(shape)
        if s is not None and len(s) > 1:
            sx, sy = xy(s[:, 0], s[:, 1])
            at, cut = 0, []
            for a, b in stops:                       # stop by stop, so loops stay in order
                x, y = xy(a, b)
                d = np.hypot(sx[at:] - x, sy[at:] - y)
                near = np.nonzero(d <= max(60, d.min() + 20))[0]
                run = near[:np.argmax(np.diff(near, append=near[-1] + 99) > 1) + 1]
                at += int(run[np.argmin(d[run])])
                cut.append(at)
            if cut[-1] > cut[0]:
                stops = s[cut[0]:cut[-1] + 1]
        return np.round(stops, 5).tolist()

    def _between(self, start, end):
        return self.conns[bisect_left(self.deps, start):bisect_left(self.deps, end)]

    def _lines_between(self, a, b, T):
        """Every line that goes directly from a to b, with departures in the hour before T."""
        trips = {c[5] for c in self._between(T - 3600, T) if self.names[c[3]] == a
                 and any(self.names[x[4]] == b for x in self.trip_conns[c[5]][c[1]:])}
        n = Counter(self.trip_info[t][0] for t in trips)
        return [{**self.routes[r], "perHour": k} for r, k in n.most_common()]

    def lines_near(self, lat, lon, hour=8, max_walk=600):
        """Lines you can walk to, with departures per hour in the busier direction."""
        near = {i: w for i, w, _ in self._reach(lat, lon, 0) if w <= max_walk}
        found = {}
        for c in self._between(hour * 3600, (hour + 1) * 3600):
            if c[3] in near:
                rid, head, _ = self.trip_info[c[5]]
                f = found.setdefault(rid, {"heads": defaultdict(set), "stop": c[3]})
                f["heads"][head].add(c[5])
                if near[c[3]] < near[f["stop"]]:
                    f["stop"] = c[3]
        out = [{**self.routes[r], "stop": self.names[f["stop"]], "min": max(1, round(near[f["stop"]] / 60)),
                "perHour": max(map(len, f["heads"].values())),
                "heads": sorted(f["heads"], key=lambda h: -len(f["heads"][h]))[:2]} for r, f in found.items()]
        return sorted(out, key=lambda x: (x["kind"] != 1, -x["perHour"]))

    def line(self, rid):
        """Drawing of a line: its most common trip towards each of its two main ends."""
        byhead = defaultdict(Counter)
        for t, (r, head, shape) in enumerate(self.trip_info):
            if r == rid:
                byhead[head][tuple([self.trip_conns[t][0][3]] + [c[4] for c in self.trip_conns[t]]), shape, ] += 1
        out = []
        for head, c in sorted(byhead.items(), key=lambda x: -sum(x[1].values()))[:2]:
            (ids, shape), _ = c.most_common(1)[0]
            ride = [(0, 0, 0, a, b) for a, b in zip(ids, ids[1:])]
            out.append({"head": head, "path": self._path(ride, shape),
                        "stops": [[self.names[i], *self.latlon[i].tolist()] for i in ids]})
        return {**self.routes[rid], "ways": out}

    def summary(self):
        """{"Metro": ["M1", ...]}: which lines run on the timetable day."""
        names = {0: "Tram", 1: "Metro", 2: "Train", 3: "Bus", 11: "Trolleybus"}
        out = defaultdict(set)
        for rid in {t[0] for t in self.trip_info}:
            out[names.get(self.routes[rid]["kind"], "Other")].add(self.routes[rid]["line"])
        return {k: sorted(v) for k, v in out.items()}

    def straight_km(self, lat, lon):
        px, py = xy(lat, lon)
        return np.hypot(self.cx - px, self.cy - py) / 1000


def _fill_times(st):
    """Interpolate missing times between timed stops; drop untimed ends."""
    st = [[q, s, a if a is not None else d, d if d is not None else a] for q, s, a, d in st]
    timed = [i for i, r in enumerate(st) if r[2] is not None]
    if len(timed) < 2:
        return []
    for i, j in zip(timed, timed[1:]):
        for k in range(i + 1, j):
            st[k][2] = st[k][3] = round(st[i][3] + (st[j][2] - st[i][3]) * (k - i) / (j - i))
    return st[timed[0]:timed[-1] + 1]


def _pairs(ax, ay, bx, by, radius, chunk=1000):
    """All (a, b, distance) closer than radius."""
    for k in range(0, len(ax), chunk):
        d = np.hypot(ax[k:k + chunk, None] - bx[None], ay[k:k + chunk, None] - by[None])
        i, j = np.nonzero(d <= radius)
        yield i + k, j, d[i, j]
