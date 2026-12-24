// Everything the page asks, answered on this device: routes, walks, search, what is nearby.
// A port of build/engine.py, streets.py and nearby.py; tests/compare.js checks that both agree.
"use strict";
const NEVER = -1, nrm = s => s.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const r1 = x => Math.round(x * 10) / 10, r2 = x => Math.round(x * 100) / 100;

function unpack(buffer) {
  const n = new DataView(buffer).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, n))), out = { meta: head.meta };
  const type = { Int8Array, Uint8Array, Int16Array, Uint16Array, Int32Array, Uint32Array, Float32Array, Float64Array };
  for (const [name, [kind, at, len]] of Object.entries(head.arrays)) out[name] = new type[kind + "Array"](buffer, 4 + n + at, len);
  return out;
}
const undo = (a, starts) => { const o = new Int32Array(a.length), first = new Set(starts || [0]); let v = 0; for (let k = 0; k < a.length; k++) { v = first.has(k) ? a[k] : v + a[k]; o[k] = v; } return o; };
const lowerBound = (a, x) => { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < x) lo = m + 1; else hi = m; } return lo; };

class Heap {                                   // smallest distance first
  constructor() { this.d = new Float64Array(1024); this.v = new Int32Array(1024); this.s = new Int32Array(1024); this.n = 0; }
  push(d, v, s) {
    if (this.n === this.d.length) for (const k of ["d", "v", "s"]) { const b = new this[k].constructor(this.n * 2); b.set(this[k]); this[k] = b; }
    let i = this.n++; const { d: D, v: V, s: S } = this;
    while (i) { const p = (i - 1) >> 1; if (D[p] <= d) break; D[i] = D[p]; V[i] = V[p]; S[i] = S[p]; i = p; }
    D[i] = d; V[i] = v; S[i] = s;
  }
  pop() {                                      // result in td, tv, ts
    const { d: D, v: V, s: S } = this; this.td = D[0]; this.tv = V[0]; this.ts = S[0];
    const n = --this.n, d = D[n], v = V[n], s = S[n]; let i = 0;
    for (;;) { let c = 2 * i + 1; if (c >= n) break; if (c + 1 < n && D[c + 1] < D[c]) c++; if (D[c] >= d) break; D[i] = D[c]; V[i] = V[c]; S[i] = S[c]; i = c; }
    D[i] = d; V[i] = v; S[i] = s;
  }
}

class Walker {
  constructor(file, C) {
    this.C = C; this.on = !!file; if (!file) return;
    const nLat = undo(file.nodeLat), nLon = undo(file.nodeLon), lat = undo(file.lat), lon = undo(file.lon), E = file.size.length, N = nLat.length;
    this.a = undo(file.a); this.b = undo(file.b);
    this.nx = Float64Array.from(nLon, v => v / 1e5 * C.mLon); this.ny = Float64Array.from(nLat, v => v / 1e5 * C.mLat);
    // Same points along the streets as in Python: at least one every `step` metres.
    let total = 0; const hyp = Math.hypot;
    const parts = new Uint16Array(lat.length);
    for (let e = 0, k = 0; e < E; e++) { total++; k++; for (let i = 1; i < file.size[e]; i++, k++) { const d = hyp((lon[k] / 1e5 - lon[k - 1] / 1e5) * C.mLon, (lat[k] / 1e5 - lat[k - 1] / 1e5) * C.mLat); parts[k] = Math.max(1, Math.ceil(d / C.step)); total += parts[k]; } }
    this.len = new Float64Array(E); this.start = new Int32Array(E + 1); this.edge = new Int32Array(total);
    this.glat = new Float64Array(total); this.glon = new Float64Array(total); this.off = new Float32Array(total);
    let g = 0;
    for (let e = 0, k = 0; e < E; e++) {
      let run = 0; this.glat[g] = lat[k] / 1e5; this.glon[g] = lon[k] / 1e5; this.edge[g++] = e; k++;
      for (let i = 1; i < file.size[e]; i++, k++) {
        const la = lat[k - 1] / 1e5, lo = lon[k - 1] / 1e5, lb = lat[k] / 1e5, lp = lon[k] / 1e5, n = parts[k], d = hyp((lp - lo) * C.mLon, (lb - la) * C.mLat);
        for (let q = 1; q <= n; q++) { this.glat[g] = la + (lb - la) * q / n; this.glon[g] = lo + (lp - lo) * q / n; this.off[g] = run + d * q / n; this.edge[g++] = e; }
        run += d;
      }
      this.len[e] = run; this.start[e + 1] = g;
    }
    const deg = new Int32Array(N + 1), { a, b } = this;
    for (let e = 0; e < E; e++) { deg[a[e] + 1]++; if (a[e] !== b[e]) deg[b[e] + 1]++; }
    for (let v = 0; v < N; v++) deg[v + 1] += deg[v];
    this.first = deg; const at = deg.slice(); this.to = new Int32Array(deg[N]); this.via = new Int32Array(deg[N]);
    for (let e = 0; e < E; e++) { this.to[at[a[e]]] = b[e]; this.via[at[a[e]]++] = e; if (a[e] !== b[e]) { this.to[at[b[e]]] = a[e]; this.via[at[b[e]]++] = e; } }
    // Lookup boxes of 100 m to find the closest street
    const X = Int32Array.from(this.glon, v => Math.floor(v * C.mLon / 100)), Y = Int32Array.from(this.glat, v => Math.floor(v * C.mLat / 100));
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity; for (let i = 0; i < total; i++) { if (X[i] < x0) x0 = X[i]; if (X[i] > x1) x1 = X[i]; if (Y[i] < y0) y0 = Y[i]; if (Y[i] > y1) y1 = Y[i]; }
    this.x0 = x0; this.y0 = y0; this.w = x1 - x0 + 1; this.h = y1 - y0 + 1;
    this.box = new Int32Array(this.w * this.h + 1); for (let i = 0; i < total; i++) this.box[(Y[i] - y0) * this.w + X[i] - x0 + 1]++;
    for (let i = 0; i < this.box.length - 1; i++) this.box[i + 1] += this.box[i];
    const fill = this.box.slice(); this.item = new Int32Array(total); for (let i = 0; i < total; i++) this.item[fill[(Y[i] - y0) * this.w + X[i] - x0]++] = i;
    this.dist = new Float64Array(N); this.src = new Int32Array(N); this.seen = new Int32Array(N); this.turn = 0;
  }
  straight(lat, lon, la, lo) { return Math.hypot((lo - lon) * this.C.mLon, (la - lat) * this.C.mLat); }
  snap(lat, lon) {
    if (!this.on) return null;
    const x = lon * this.C.mLon, y = lat * this.C.mLat, cx = Math.floor(x / 100) - this.x0, cy = Math.floor(y / 100) - this.y0;
    for (const ring of [1, 3]) {
      let best = Infinity, k = -1;
      for (let j = Math.max(0, cy - ring); j <= Math.min(this.h - 1, cy + ring); j++) for (let i = Math.max(0, cx - ring); i <= Math.min(this.w - 1, cx + ring); i++)
        for (let q = this.box[j * this.w + i]; q < this.box[j * this.w + i + 1]; q++) { const p = this.item[q], d = Math.hypot(this.glon[p] * this.C.mLon - x, this.glat[p] * this.C.mLat - y); if (d < best) { best = d; k = p; } }
      if (best <= ring * 100) return [this.edge[k], this.off[k], best];
    }
    return null;
  }
  spread(sources, limit) {                     // walk outwards from all sources at once
    const h = new Heap(), t = ++this.turn, { a, b, len, first, to, via, dist, src, seen } = this;
    sources.forEach((s, k) => { if (s) { h.push(s[2] + s[1], a[s[0]], k); h.push(s[2] + len[s[0]] - s[1], b[s[0]], k); } });
    while (h.n) {
      h.pop(); const d = h.td, v = h.tv, k = h.ts; if (seen[v] === t) continue; if (d > limit) break;
      seen[v] = t; dist[v] = d; src[v] = k;
      for (let q = first[v]; q < first[v + 1]; q++) if (seen[to[q]] !== t) h.push(d + len[via[q]], to[q], k);
    }
  }
  read(byEdge, [e, off, gap]) {
    let m = Infinity, k = -1;
    for (const [v, more] of [[this.a[e], off], [this.b[e], this.len[e] - off]]) if (this.seen[v] === this.turn && this.dist[v] + more + gap < m) { m = this.dist[v] + more + gap; k = this.src[v]; }
    for (const [j, o, g] of byEdge.get(e) || []) if (Math.abs(o - off) + g + gap < m) { m = Math.abs(o - off) + g + gap; k = j; }
    return [m, k];
  }
  meters(lat, lon, points, limit) {
    const s = this.snap(lat, lon), line = p => this.straight(lat, lon, p[0], p[1]) * this.C.detour, cap = m => m <= limit ? m : Infinity;
    if (!s) return points.map(p => cap(line(p)));
    this.spread([s], limit); const by = new Map([[s[0], [[0, s[1], s[2]]]]]);
    return points.map(p => { const t = this.snap(p[0], p[1]); return cap(t ? this.read(by, t)[0] : line(p)); });
  }
  nearest(points, cells, limit) {
    const sources = points.map(p => this.snap(p[0], p[1])), by = new Map(), far = new Float64Array(cells.length), who = new Int32Array(cells.length);
    sources.forEach((s, k) => { if (s) { if (!by.has(s[0])) by.set(s[0], []); by.get(s[0]).push([k, s[1], s[2]]); } });
    if (this.on) this.spread(sources, limit);
    cells.forEach((c, i) => {
      if (c.snap) { const [m, k] = this.read(by, c.snap); if (k >= 0) { far[i] = m; who[i] = k; return; } }
      let m = Infinity, k = 0; for (let j = 0; j < points.length; j++) { const d = this.straight(c.lat, c.lon, points[j][0], points[j][1]); if (d < m) { m = d; k = j; } }
      far[i] = c.snap ? Math.max(m * this.C.detour, limit) : m * this.C.detour; who[i] = k;       // beyond the limit an estimate is enough
    });
    return [far, who];
  }
  slice(e, o1, o2) {
    const lo = Math.min(o1, o2) - .5, hi = Math.max(o1, o2) + .5, out = [];
    for (let k = this.start[e]; k < this.start[e + 1]; k++) if (this.off[k] >= lo && this.off[k] <= hi) out.push([this.glat[k], this.glon[k]]);
    return o1 <= o2 ? out : out.reverse();
  }
  path(p, q) {
    const s = this.snap(...p), t = this.snap(...q); if (!s || !t) return [p, q];
    const way = this.walk(s, t), near = x => x[2] <= this.C.stub || !way.length;      // a longer stub to the door would cross buildings
    return [...(near(s) ? [p] : []), ...way, ...(near(t) ? [q] : [])].map(([a, b]) => [Math.round(a * 1e6) / 1e6, Math.round(b * 1e6) / 1e6]);
  }
  walk([e1, o1], [e2, o2]) {                   // A*: straight towards the goal first
    const { a, b, len, nx, ny } = this, end = v => Math.min(v === a[e2] ? o2 : Infinity, v === b[e2] ? len[e2] - o2 : Infinity), gx = nx[a[e2]], gy = ny[a[e2]];
    const guess = v => Math.max(0, Math.hypot(nx[v] - gx, ny[v] - gy) - len[e2]), came = new Map(), done = new Set(), h = new Heap();
    let best = e1 === e2 ? Math.abs(o1 - o2) : Infinity, stop = null;
    for (const [v, d] of [[a[e1], o1], [b[e1], len[e1] - o1]]) if (!came.has(v) || d < came.get(v)[0]) { came.set(v, [d, null, null]); h.push(d + guess(v), v, 0); }
    while (h.n) {
      h.pop(); const v = h.tv; if (h.td >= best) break; if (done.has(v)) continue; done.add(v); const d = came.get(v)[0];
      if (d + end(v) < best) { best = d + end(v); stop = v; }
      for (let q = this.first[v]; q < this.first[v + 1]; q++) { const w = this.to[q], m = d + len[this.via[q]]; if (!done.has(w) && (!came.has(w) || m < came.get(w)[0])) { came.set(w, [m, v, this.via[q]]); h.push(m + guess(w), w, 0); } }
    }
    if (stop == null) return e1 === e2 ? this.slice(e1, o1, o2) : [];
    let v = stop; const parts = [], fromA = v === a[e2] && (v !== b[e2] || o2 <= len[e2] - o2); parts.push(this.slice(e2, fromA ? 0 : len[e2], o2));
    while (came.get(v)[1] != null) { const [, u, e] = came.get(v); parts.push(a[e] === u ? this.slice(e, 0, len[e]) : this.slice(e, len[e], 0)); v = u; }
    const toA = v === a[e1] && (v !== b[e1] || o1 <= len[e1] - o1); parts.push(this.slice(e1, o1, toA ? 0 : len[e1]));
    return parts.reverse().flat();
  }
}

class Transit {
  constructor(f, C, walker, grid) {
    Object.assign(this, { f, C, walker, grid }); const m = f.meta, T = f.tripPat.length; this.routes = m.routes; this.names = m.stops; this.S = m.stops.length; this.T = T;
    // Unfold the trips into connections, sorted by departure like in Python
    const total = f.gap.length, dep = new Int32Array(total), arr = new Int32Array(total), from = new Uint16Array(total), to = new Uint16Array(total), trip = new Int32Array(total), seq = new Uint16Array(total);
    this.tripFirst = new Int32Array(T + 1); let k = 0;
    for (let t = 0; t < T; t++) {
      const p = f.patStart[f.tripPat[t]], n = f.patStart[f.tripPat[t] + 1] - p - 1; let at = f.tripStart[t];
      for (let i = 0; i < n; i++, k++) { at += f.gap[k]; dep[k] = at; arr[k] = at + f.dur[k]; from[k] = f.patStops[p + i]; to[k] = f.patStops[p + i + 1]; trip[k] = t; seq[k] = i; }
      this.tripFirst[t + 1] = k;
    }
    let max = 0; for (let i = 0; i < total; i++) if (dep[i] > max) max = dep[i];
    const count = new Int32Array(max + 2); for (let i = 0; i < total; i++) count[dep[i] + 1]++; for (let i = 0; i <= max; i++) count[i + 1] += count[i];
    const at = count.slice(), order = new Int32Array(total); for (let i = 0; i < total; i++) order[at[dep[i]]++] = i;
    const cmp = (x, y) => seq[x] - seq[y] || arr[x] - arr[y] || from[x] - from[y] || to[x] - to[y] || trip[x] - trip[y];
    for (let s = 0; s <= max; s++) if (count[s + 1] - count[s] > 1) order.subarray(count[s], count[s + 1]).sort(cmp);
    // `raw` numbers a connection inside its trip; the sorted copies are what the scan reads
    const pickInt = a => { const o = new a.constructor(total); for (let i = 0; i < total; i++) o[i] = a[order[i]]; return o; };
    this.raw = { dep, arr, from, to }; this.id = order; this.dep = pickInt(dep); this.arr = pickInt(arr); this.from = pickInt(from); this.to = pickInt(to); this.trip = pickInt(trip);
    this.board = new Int16Array(T); this.alight = new Int16Array(T); for (let t = 0; t < T; t++) { const kind = this.routes[f.tripRoute[t]].kind; this.board[t] = m.board[kind]; this.alight[t] = m.alight[kind]; }
    const starts = Array.from(f.shapeStart.subarray(0, -1)); this.shapeLat = undo(f.shapeLat, starts); this.shapeLon = undo(f.shapeLon, starts); this.accCell = undo(f.accCell);
    this.cache = new Map();
  }
  reach(lat, lon, metroExtra) {
    const { f, C } = this, near = [], best = new Map();
    for (let k = 0; k < f.doorLat.length; k++) if (this.walker.straight(lat, lon, f.doorLat[k], f.doorLon[k]) <= C.access) near.push(k);
    const m = near.length ? this.walker.meters(lat, lon, near.map(k => [f.doorLat[k], f.doorLon[k]]), C.access * C.detour) : [];
    near.forEach((k, n) => { const s = f.doorStop[k]; if (m[n] < (best.get(s) ?? Infinity)) best.set(s, m[n]); });
    return [...best].sort((a, b) => a[0] - b[0]).map(([s, d]) => [s, Math.ceil(d / C.walk) + (f.stopMetro[s] ? metroExtra : 0), Math.ceil(d / C.walk * C.extra)]);
  }
  scan(egress, T) {
    const { S: n, dep, arr, from, to, trip, board, alight, f } = this, S = new Int32Array(n).fill(NEVER), W = new Int32Array(n), SX = new Int32Array(n), D = new Int32Array(n).fill(NEVER), X = new Int32Array(n);
    for (const [i, w, x] of egress) { S[i] = T - w - x; W[i] = w; SX[i] = x; }
    const onW = new Int32Array(this.T).fill(-1), onX = new Int32Array(this.T), lo = lowerBound(dep, T - this.C.maxTrip);
    for (let k = lowerBound(dep, T) - 1; k >= lo; k--) {
      const t = trip[k], v = to[k], u = from[k];
      if (arr[k] + alight[t] <= S[v] && (onW[t] < 0 || W[v] < onW[t])) { onW[t] = W[v]; onX[t] = SX[v]; }
      if (onW[t] < 0) continue;
      const q = dep[k] - board[t];
      if (q > D[u]) { D[u] = q; X[u] = onX[t]; }
      if (q > S[u]) { S[u] = q; W[u] = 0; SX[u] = onX[t]; for (let j = f.footStart[u]; j < f.footStart[u + 1]; j++) { const w = f.footFrom[j], sec = f.footSec[j]; if (q - sec > S[w]) { S[w] = q - sec; W[w] = sec; SX[w] = onX[t]; } } }
    }
    return [D, X];
  }
  runs(lat, lon, arrive) {
    const key = [lat, lon, arrive].join(); if (this.cache.has(key)) return this.cache.get(key);
    const { f, accCell, C } = this, N = this.grid.lat.length, egress = this.reach(lat, lon, C.metroOut), times = [], rows = [];
    for (let T = arrive - 1800; T <= arrive + 1800; T += 600) {
      const [D, X] = this.scan(egress, T), best = new Float64Array(N).fill(-Infinity), took = new Float64Array(N).fill(Infinity);
      for (let k = 0; k < accCell.length; k++) { const d = D[f.accStop[k]]; if (d === NEVER) continue; const value = d - f.accWalk[k] - f.accExtra[k], c = accCell[k], real = T - d + f.accWalk[k] - X[f.accStop[k]]; if (value > best[c] || value === best[c] && real < took[c]) { best[c] = value; took[c] = real; } }
      times.push(T); rows.push(took);
    }
    const got = { times, rows }; if (this.cache.size > 60) this.cache.delete(this.cache.keys().next().value); this.cache.set(key, got); return got;
  }
  middle(rows, c) { return rows.map(r => r[c]).sort((a, b) => a - b)[rows.length >> 1]; }
  minutes(lat, lon, arrive) { const { rows } = this.runs(lat, lon, arrive); return this.grid.lat.map((_, c) => { const m = this.middle(rows, c) / 60; return m <= this.C.maxTrip / 60 ? r1(m) : null; }); }
  journeys(home, place, arrive) {
    const { C, grid } = this, access = this.reach(...home, C.metroIn), egress = this.reach(...place, C.metroOut); let cell = 0, near = Infinity;
    grid.lat.forEach((la, i) => { const d = this.walker.straight(...home, la, grid.lon[i]); if (d < near) { near = d; cell = i; } });
    const { times, rows } = this.runs(...place, arrive), mid = this.middle(rows, cell); if (!isFinite(mid)) return [];
    let T = times[0], gap = Infinity; rows.forEach((r, k) => { const d = Math.abs((isFinite(r[cell]) ? r[cell] : 1e9) - mid); if (d < gap) { gap = d; T = times[k]; } });
    const found = this.rounds(access, egress, T, null, home, place); if (!found.length) return [];
    const rides = j => j.steps.filter(s => s.type === "ride"), lines = j => rides(j).map(s => s.line).join("|"), best = found.at(-1), ways = [best];
    const other = this.rounds(access, egress, T, rides(best)[0].id, home, place);      // what if that first line is not there
    for (const j of [...found.slice(0, -1).reverse(), ...other.slice(-1)]) if (j.sec <= best.sec * 1.5 + 300 && ways.every(o => lines(o) !== lines(j))) ways.push(j);
    return ways.slice(0, 3);
  }
  rounds(access, egress, T, ban, home, place) {
    const { S: n, dep, arr, from, to, trip, board, alight, f } = this, fresh = () => new Int32Array(n), none = () => new Int32Array(n).fill(NEVER), out = [], walkOut = new Map(egress.map(e => [e[0], e[1]]));
    let S0 = none(), W0 = fresh(), X0 = fresh(), last = -Infinity; for (const [i, w, x] of egress) { S0[i] = T - w - x; W0[i] = w; X0[i] = x; }
    const labels = [null], lo = lowerBound(dep, T - this.C.maxTrip), hi = lowerBound(dep, T), skip = ban == null ? -1 : this.routes.findIndex(r => r.id === ban);
    for (let round = 1; round <= 4; round++) {
      const S = none(), W = fresh(), SX = fresh(), D = none(), P1 = none(), P2 = none(), D1 = none(), D2 = none(), DX = fresh(), onW = new Int32Array(this.T).fill(-1), onX = new Int32Array(this.T), onC = new Int32Array(this.T);
      for (let k = hi - 1; k >= lo; k--) {
        const t = trip[k]; if (skip >= 0 && f.tripRoute[t] === skip) continue; const v = to[k], u = from[k];
        if (arr[k] + alight[t] <= S0[v] && (onW[t] < 0 || W0[v] < onW[t])) { onW[t] = W0[v]; onX[t] = X0[v]; onC[t] = k; }
        if (onW[t] < 0) continue; const q = dep[k] - board[t];
        if (q > D[u]) { D[u] = q; D1[u] = k; D2[u] = onC[t]; DX[u] = onX[t]; }
        if (q > S[u]) { S[u] = q; W[u] = 0; SX[u] = onX[t]; P1[u] = k; P2[u] = onC[t]; for (let j = f.footStart[u]; j < f.footStart[u + 1]; j++) { const w = f.footFrom[j], sec = f.footSec[j]; if (q - sec > S[w]) { S[w] = q - sec; W[w] = sec; SX[w] = onX[t]; P1[w] = k; P2[w] = onC[t]; } } }
      }
      labels.push({ P1, P2, D1, D2, DX }); let best = null;
      for (const [i, w, x] of access) if (D[i] !== NEVER) { const v = D[i] - w - x; if (!best || v > best[0] || v === best[0] && (w < best[1] || w === best[1] && i > best[2])) best = [v, w, i]; }
      if (best && best[0] >= last + 60) { last = best[0]; out.push(this.trip_(labels, round, best[2], best[1], walkOut, home, place, T)); }      // one more vehicle has to be worth it
      S0 = S; W0 = W; X0 = SX;
    }
    return out;
  }
  trip_(labels, k, stop, walk, walkOut, home, place, T) {
    const { f, names } = this, extra = labels[k].DX[stop]; let c1 = labels[k].D1[stop], c2 = labels[k].D2[stop], here = home, now, v; const t0 = this.trip[c1], leave = this.dep[c1] - this.board[t0] - walk, steps = [];
    for (;;) {
      const t = this.trip[c1], u = this.from[c1], a = this.id[c1], b = this.id[c2]; v = this.to[c2];
      steps.push({ type: "walk", sec: walk, to: names[u], path: this.walkPath(here, u) });
      const ids = []; for (let q = a; q <= b; q++) ids.push(this.raw.from[q]); ids.push(this.raw.to[b]);
      steps.push({ type: "ride", ...this.routes[f.tripRoute[t]], head: f.meta.heads[f.tripHead[t]], from: names[u], to: names[v], dep: this.dep[c1], arr: this.arr[c2], stops: b - a + 1, path: this.shape(ids, f.tripShape[t]), lines: this.between(names[u], names[v], T) });
      now = this.arr[c2] + this.alight[t]; here = v; if (--k === 0) break;
      c1 = labels[k].P1[v]; c2 = labels[k].P2[v]; walk = 0; const w = this.from[c1]; if (w !== v) for (let j = f.footStart[w]; j < f.footStart[w + 1]; j++) if (f.footFrom[j] === v) { walk = f.footSec[j]; break; }
    }
    steps.push({ type: "walk", sec: walkOut.get(v), to: "", path: this.walkPath(v, place) });
    return { leave, arrive: now + walkOut.get(v), sec: T - leave - extra, steps };
  }
  walkPath(a, b) {                             // a stop means its closest entrance
    const f = this.f, spots = s => { if (Array.isArray(s)) return [s]; const o = []; for (let k = 0; k < f.doorStop.length; k++) if (f.doorStop[k] === s) o.push([f.doorLat[k], f.doorLon[k]]); return o; };
    let best = Infinity, pair; for (const p of spots(a)) for (const q of spots(b)) { const d = this.walker.straight(...p, ...q); if (d < best) { best = d; pair = [p, q]; } }
    return best > 1 ? this.walker.path(...pair) : pair;
  }
  shape(ids, s) {                              // the drawn route between stops, stop by stop so loops stay in order
    const { f, C } = this, stops = ids.map(i => [f.stopLat[i], f.stopLon[i]]), round = p => p.map(v => Math.round(v * 1e5) / 1e5);
    if (s >= 0 && f.shapeStart[s + 1] - f.shapeStart[s] > 1) {
      const lo = f.shapeStart[s], n = f.shapeStart[s + 1] - lo, cut = []; let at = 0;
      for (const [la, lon] of stops) {
        const d = new Float64Array(n - at); let min = Infinity; for (let k = at; k < n; k++) { d[k - at] = Math.hypot((this.shapeLon[lo + k] / 1e5 - lon) * C.mLon, (this.shapeLat[lo + k] / 1e5 - la) * C.mLat); if (d[k - at] < min) min = d[k - at]; }
        const cap = Math.max(60, min + 20); let k = 0; while (d[k] > cap) k++; let best = k; for (; k < d.length && d[k] <= cap; k++) if (d[k] < d[best]) best = k;
        at += best; cut.push(at);
      }
      if (cut.at(-1) > cut[0]) { const out = []; for (let k = cut[0]; k <= cut.at(-1); k++) out.push([this.shapeLat[lo + k] / 1e5, this.shapeLon[lo + k] / 1e5]); return out; }
    }
    return stops.map(round);
  }
  between(a, b, T) {                           // every line that goes directly from a to b, in the hour before T
    const { f, names } = this, seen = new Set(), n = new Map();
    for (let k = lowerBound(this.dep, T - 3600); k < lowerBound(this.dep, T); k++) { const t = this.trip[k]; if (names[this.from[k]] !== a || seen.has(t)) continue; for (let q = this.id[k]; q < this.tripFirst[t + 1]; q++) if (names[this.raw.to[q]] === b) { seen.add(t); n.set(f.tripRoute[t], (n.get(f.tripRoute[t]) || 0) + 1); break; } }
    return [...n].sort((x, y) => y[1] - x[1]).map(([r, k]) => ({ ...this.routes[r], perHour: k }));
  }
  linesNear(lat, lon) {
    const f = this.f, near = new Map(this.reach(lat, lon, 0).filter(x => x[1] <= 600).map(x => [x[0], x[1]])), found = new Map();
    for (let k = lowerBound(this.dep, 8 * 3600); k < lowerBound(this.dep, 9 * 3600); k++) {
      const s = this.from[k]; if (!near.has(s)) continue; const t = this.trip[k], r = f.tripRoute[t], h = f.tripHead[t]; if (!found.has(r)) found.set(r, { heads: new Map(), stop: s }); const o = found.get(r);
      if (!o.heads.has(h)) o.heads.set(h, new Set()); o.heads.get(h).add(t); if (near.get(s) < near.get(o.stop)) o.stop = s;
    }
    return [...found].map(([r, o]) => { const heads = [...o.heads].sort((a, b) => b[1].size - a[1].size); return { ...this.routes[r], stop: this.names[o.stop], min: Math.max(1, Math.round(near.get(o.stop) / 60)), perHour: heads[0][1].size, heads: heads.slice(0, 2).map(h => f.meta.heads[h[0]]) }; })
      .sort((a, b) => (a.kind !== 1) - (b.kind !== 1) || b.perHour - a.perHour);
  }
  line(id) {
    const f = this.f, r = this.routes.findIndex(x => x.id === id), by = new Map(); if (r < 0) throw Error("Unknown line");
    for (let t = 0; t < this.T; t++) if (f.tripRoute[t] === r) { const h = f.tripHead[t], key = f.tripPat[t] + "," + f.tripShape[t]; if (!by.has(h)) by.set(h, { n: 0, ways: new Map() }); const o = by.get(h); o.n++; o.ways.set(key, (o.ways.get(key) || 0) + 1); }
    return { ...this.routes[r], ways: [...by].sort((a, b) => b[1].n - a[1].n).slice(0, 2).map(([h, o]) => {
      const [p, s] = [...o.ways].sort((a, b) => b[1] - a[1])[0][0].split(",").map(Number), ids = Array.from(f.patStops.subarray(f.patStart[p], f.patStart[p + 1]));
      return { head: f.meta.heads[h], path: this.shape(ids, s), stops: ids.map(i => [this.names[i], f.stopLat[i], f.stopLon[i]]) };
    }) };
  }
}

class Places {
  constructor(rows, C, walker, cells, grid) {
    Object.assign(this, { C, walker, cells, grid }); this.items = rows.map(([name, brand, what, street, cats, points, also, solo]) => ({ name, brand, what, street, cats, points, also: also || "", solo, n: nrm(name), b: nrm(brand) })); this.cache = new Map();
    this.cats = C.cats.map(([id, label]) => ({ id, label, items: this.items.filter(p => p.cats.includes(id)) }));
  }
  members(key) { return key.startsWith("cat:") ? this.items.filter(p => p.cats.includes(key.slice(4))) : this.items.filter(p => !p.solo && (p.b === key || p.n === key || p.n.startsWith(key + " "))); }
  search(text) {
    const q = nrm(text); if (q.length < 2) return { groups: [], places: [] }; const hit = s => s.startsWith(q) || s.includes(" " + q);
    const groups = this.cats.filter(c => hit(nrm(c.label)) && c.items.length).map(c => ({ key: "cat:" + c.id, label: c.label, count: c.items.length })), words = q.split(" "), shown = new Map();
    // How well a place matches: its name starts like this, contains it, is also called this, or has all the words
    const tier = p => p.n.startsWith(q) ? 0 : hit(p.n) || hit(p.b) ? 1 : hit(p.also) ? 2 : words.length > 1 && words.every(w => ` ${p.n} ${p.also}`.includes(" " + w)) ? 3 : 9, found = this.items.map(p => [tier(p), p]).filter(x => x[0] < 9);
    for (const [t, p] of found) { if (t > 1 || p.solo) continue; const k = p.b || p.n; if (!k) continue; if (!shown.has(k)) shown.set(k, new Map()); const m = shown.get(k), l = p.brand || p.name; m.set(l, (m.get(l) || 0) + 1); }
    const chains = [...shown].map(([key, m]) => ({ key, label: [...m].sort((a, b) => b[1] - a[1])[0][0], count: this.members(key).length })).sort((a, b) => !a.key.startsWith(q) - !b.key.startsWith(q) || b.count - a.count).filter(c => c.count > 1).slice(0, 5);
    const rank = found.map(([t, p], i) => [t, [...p.n].length, i, p]).sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
    return { groups: [...groups, ...chains], places: rank.slice(0, 7).map(r => ({ name: r[3].name, what: r[3].what, street: r[3].street, lat: r[3].points[0][0], lon: r[3].points[0][1] })) };
  }
  nearest(key) {
    if (this.cache.has(key)) return this.cache.get(key); const items = this.members(key); if (!items.length) return null;
    const pts = items.flatMap(p => p.points), owner = items.flatMap((p, i) => p.points.map(() => i)), [m, who] = this.walker.nearest(pts, this.cells, 3000);
    const got = { km: Array.from(m, x => Math.round(x) / 1000), who: Array.from(who, k => owner[k]), items: items.map(p => [p.name, ...p.points[0]]), at: Array.from(who, k => pts[k]) }; this.cache.set(key, got); return got;
  }
  around(lat, lon) {
    const { C, walker } = this, reach = this.grid.nearbyMin * 60 * C.walk, radius = this.grid.nearbyM * 1.3;
    const all = this.cats.map(c => { const near = []; let first = null, d1 = Infinity; c.items.forEach((p, i) => p.points.forEach(q => { const d = walker.straight(lat, lon, q[0], q[1]); if (d <= radius) near.push([d, i, q]); if (d < d1) { d1 = d; first = [i, q]; } })); return { c, near: near.sort((a, b) => a[0] - b[0]), first, d1 }; });
    const m = walker.meters(lat, lon, all.flatMap(a => a.near.map(x => x[2])), reach); let k = 0;
    return all.map(({ c, near, first, d1 }) => {
      const ok = near.map(x => [m[k++], x[1], x[2]]).filter(x => isFinite(x[0])).sort((a, b) => a[0] - b[0]), seen = new Set(), items = [];
      const put = (i, min, q) => items.push({ name: c.items[i].name, min, lat: q[0], lon: q[1] });
      for (const [d, i, q] of ok) if (!seen.has(i)) { seen.add(i); if (items.length < 40) put(i, Math.max(1, Math.round(d / C.walk / 60)), q); }
      if (!items.length && d1 <= C.far) put(first[0], Math.max(this.grid.nearbyMin + 1, Math.round(d1 * C.detour / C.walk / 60)), first[1]);      // nothing close: say how far the nearest is
      return { id: c.id, label: c.label, count: seen.size, items };
    });
  }
}

// Search by street address. Data: build/addresses.py. "Str. Unu nr 12a" and "Strada Unu 12A" are the same.
const STREET = { str: "strada", bd: "bulevardul", bdul: "bulevardul", blvd: "bulevardul", bulevard: "bulevardul", cal: "calea", al: "aleea", alee: "aleea", sos: "soseaua", sosea: "soseaua", intr: "intrarea", spl: "splaiul", splai: "splaiul", pta: "piata", prel: "prelungirea" };
const TYPES = new Set([...Object.values(STREET), "drumul", "fundatura", "pasajul"]);
function createAddresses(data) {
  const streets = data.map(([name, area, lat, lon, numbers, spots, rough]) => {
    const words = nrm(name).split(" "); words[0] = STREET[words[0]] || words[0]; const type = TYPES.has(words[0]) && words.length > 1 ? words[0] : "";
    return { name, area, lat, lon, spots, rough, numbers: numbers ? numbers.split(" ") : [], type, words: type ? words.slice(1) : words };
  });
  function read(text) {
    let q = nrm(text).replace(/ (bl|bloc|blocul|sc|scara|et|etaj|ap|apartament|sector|sectorul)( .*|$)/, "").replace(/\b(nr|numarul|numar)\b/g, " ").replace(/^b dul /, "bdul ").replace(/ +/g, " ").trim();
    q = q.replace(/ (\d+) ([a-z])$/, " $1$2"); const words = q.split(" "); let type = STREET[words[0]] || (TYPES.has(words[0]) ? words[0] : ""); if (type && words.length > 1) words.shift(); else type = "";
    return { type, words: words.filter(Boolean) };
  }
  // Which words of the street were typed. One number that is not part of the name is the house number.
  function match(s, words) {
    const left = [...s.words]; let number = "", part = 0, hits = 0;
    for (const [i, w] of words.entries()) {
      let k = left.indexOf(w); if (k < 0 && !/^\d/.test(w)) { k = left.findIndex(x => x.startsWith(w)); if (k >= 0) part++; }
      if (k >= 0) { left.splice(k, 1); if (!/^\d/.test(w)) hits += w.length; continue; }
      if (/^\d+[a-z]?$/.test(w) && !number && i === words.length - 1) number = w.toUpperCase(); else return null;
    }
    return hits >= 3 ? { number, off: part + left.length } : null;
  }
  return text => {
    let { type, words } = read(text); const got = []; if (!words.length) return { typed: false, items: [] };
    if (words[0] === "dr" && words.length > 1 && !streets.some(s => match(s, words))) { type = "drumul"; words = words.slice(1); }      // "Dr. Taberei", but also "Strada Dr. Lister"
    for (const s of streets) { const m = match(s, words); if (m) got.push({ s, ...m, wrong: type && s.type !== type ? 1 : 0 }); }
    const num = x => parseInt(x), items = got.map(({ s, number, off, wrong }) => {
      const one = { street: s.name, area: s.area, off, wrong, size: s.numbers.length }; if (!number) return { ...one, kind: "street", lat: s.lat / 1e5, lon: s.lon / 1e5, empty: !s.numbers.length };
      let k = s.numbers.indexOf(number), exact = k >= 0;
      if (!exact) { let best = Infinity; s.numbers.forEach((n, i) => { const d = Math.abs(num(n) - num(number)) + (num(n) % 2 !== num(number) % 2 ? 1.5 : 0); if (d < best) { best = d; k = i; } }); }      // same side of the street first
      if (k < 0) return { ...one, kind: "middle", asked: number, lat: s.lat / 1e5, lon: s.lon / 1e5 };
      return { ...one, gap: Math.abs(num(s.numbers[k]) - num(number)), kind: exact ? "exact" : "near", asked: number, number: s.numbers[k], rough: s.rough.includes(k), lat: (s.lat + s.spots[2 * k]) / 1e5, lon: (s.lon + s.spots[2 * k + 1]) / 1e5 };
    });
    const rank = { exact: 0, near: 1, middle: 2, street: 0 };
    items.sort((a, b) => a.wrong - b.wrong || a.off - b.off || rank[a.kind] - rank[b.kind] || (a.gap || 0) - (b.gap || 0) || b.size - a.size);
    return { typed: !!type || items.some(x => x.asked), items: items.slice(0, 5) };      // typed: this looks like an address, so it goes first
  };
}

function createEngine({ grid, transit, streets, places, homes }) {
  const C = grid.engine, walker = new Walker(streets, C), cells = grid.lat.map((lat, i) => ({ lat, lon: grid.lon[i], snap: walker.snap(lat, grid.lon[i]) })), T = new Transit(transit, C, walker, grid), near = places && new Places(places, C, walker, cells, grid);
  const spot = (q, a = "lat", b = "lon") => { const p = [Math.round(q[a] * 1e5) / 1e5, Math.round(q[b] * 1e5) / 1e5], [s, w, n, e] = C.bbox; if (!(s <= p[0] && p[0] <= n && w <= p[1] && p[1] <= e)) throw Error("That spot is outside the covered area."); return p; };
  const clock = q => { const m = /^(\d\d?):(\d\d)$/.exec(q.arrive); if (!m || m[1] > 23 || m[2] > 59) throw Error("That is not a valid time."); return m[1] * 3600 + m[2] * 60; };
  // Show each area by a point on its closest street, not by its middle, which may be inside a building.
  grid.spot = cells.map(c => { if (!c.snap) return [c.lat, c.lon]; const [e, off] = c.snap; let k = walker.start[e]; while (k + 1 < walker.start[e + 1] && walker.off[k] < off) k++; return [walker.glat[k], walker.glon[k]]; });
  return {
    times: q => { const p = spot(q), walk = walker.nearest([p], cells, 6000)[0]; return { transit: T.minutes(...p, clock(q)), km: cells.map(c => r2(walker.straight(...p, c.lat, c.lon) / 1000)), walk: Array.from(walk, m => r1(m / C.walk / 60)) }; },
    journeys: q => T.journeys(spot(q, "homeLat", "homeLon"), spot(q), clock(q)), walk: q => walker.path(spot(q, "homeLat", "homeLon"), spot(q)),
    lines: q => T.linesNear(...spot(q)), line: q => T.line(q.id), nearby: q => near && near.around(...spot(q)), search: q => near && near.search(String(q.q).slice(0, 80)), nearest: q => near && near.nearest(q.key),
    buildings: () => homes,
    homes: q => { const p = spot(q); return { buildings: homes.map(b => [walker.straight(...p, b.lat, b.lon), b]).filter(x => x[0] <= 500).sort((a, b) => a[0] - b[0]).slice(0, 800).map(x => x[1]) }; },
  };
}
if (typeof module !== "undefined") module.exports = { createEngine, createAddresses, unpack };
