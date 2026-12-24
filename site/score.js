// Scoring lives in the browser: moving a slider never needs new routing.
function legTimes(place, transit, km, walk, grid, opts) {
  const street = km * grid.detour, t = {};
  if (place.modes.transit && transit != null) t.transit = transit;
  if (place.modes.walk) t.walk = walk;
  if (place.modes.car) t.car = street / opts.carKmh * 60 + opts.parkMin;
  return t;
}
// wishes = things wanted near home ("any Lidl"): like a place, but the nearest one counts, on foot.
function scoreCell(places, times, i, grid, opts, wishes = [], near = [], home = {}, force = false) {   // force: score it even if a filter hides it
  if (grid.empty?.[i]) return null;                       // forest, park or lake
  let hidden = hiddenByHome(grid, i, home);
  if (hidden && !force) return null;
  let hours = 0, cost = 0; const legs = [];
  for (const [k, p] of places.entries()) {
    const t = legTimes(p, times[k].transit[i], times[k].km[i], times[k].walk[i], grid, opts);
    const mode = Object.keys(t).sort((a, b) => t[a] - t[b])[0];
    if (!mode) return null;                               // some place is unreachable
    const min = t[mode], over = Math.max(0, min - p.limit);
    hours += 2 * p.days * min / 60;                       // real hours per week, both ways
    cost += 2 * p.days * (min + opts.penalty * over) / 60; // minutes over the limit hurt extra
    legs.push({ name: p.name, mode, min, limit: p.limit, days: p.days, over: Math.round(min) > p.limit });
  }
  const wants = [];
  for (const [k, w] of wishes.entries()) {
    const atHome = near[k].km[i], alt = near[k].alt, useAlt = alt && alt.km < atHome;   // the gym may be next to work instead
    const km = useAlt ? alt.km : atHome, min = km / grid.walkKmh * 60, over = Math.max(0, min - w.limit);
    if (w.must && Math.round(min) > w.limit) { if (!force) return null; hidden = true; }
    hours += 2 * w.days * min / 60;
    cost += 2 * w.days * (min + opts.penalty * over) / 60;
    wants.push({ name: w.label, by: useAlt ? alt.name : null, km, min, limit: w.limit, days: w.days, over: Math.round(min) > w.limit });
  }
  return { i, hours, cost, legs, wants, hidden };
}
// Share of an area's known blocks that match the wish, or null when fewer than 5 are known.
function share(counts, from, to) {
  const known = counts ? counts[0] + counts[1] + counts[2] : 0;
  return known < 5 ? null : counts.slice(from, to).reduce((a, b) => a + b, 0) / known;
}
const heightShare = (grid, i, home) => share(grid.heights?.[i], home.floors - 1, home.floors);
const ageShare = (grid, i, home) => share(grid.built?.[i], home.after === 1990 ? 2 : 1, 3);
// Areas where the price or the buildings are unknown stay.
function hiddenByHome(grid, i, home) {
  const price = home.rooms ? flatPrice(grid, i, home.rooms, home.rent) : grid.price?.[i], most = home.rooms ? home.budget : home.price;
  const few = s => s != null && s < .5;
  return !!(most && price > most || home.floors && few(heightShare(grid, i, home)) || home.after && few(ageShare(grid, i, home)));
}
// Typical usable size by number of rooms, m². Two rooms use the real median price where there is one.
const ROOM_M2 = { 1: 38, 2: 52, 3: 70, 4: 90 };
// The price of a home, or its rent a month.
function flatPrice(grid, i, rooms, rent) {
  if (rent) return rooms === 2 && grid.rentTwo[i] ? grid.rentTwo[i] : grid.rent[i] ? grid.rent[i] * ROOM_M2[rooms] : null;
  if (rooms === 2 && grid.two[i]) return grid.two[i];
  return grid.price[i] ? grid.price[i] * ROOM_M2[rooms] : null;
}
// Surroundings. `up`: more is better. `rank` is each area's place in the city, 0 (worst) to 1 (best).
const ENV = {
  air: { label: "Clean air", up: false, value: g => g.no2 || g.pm25 },
  noise: { label: "Low noise", up: true, value: g => g.quiet },
  density: { label: "Few buildings", up: false, value: g => g.builtUp },
  trees: { label: "Trees", up: true, value: g => g.trees || g.green },
  road: { label: "Away from traffic", up: true, value: g => g.road },
};
function rankEnv(grid) {
  grid.rank = {};
  for (const [k, f] of Object.entries(ENV)) {
    const v = f.value(grid); if (!v) continue;
    const seen = v.filter((x, i) => x != null && !grid.empty?.[i]).sort((a, b) => a - b); if (!seen.length || seen[0] === seen.at(-1)) continue;
    const at = new Map(); seen.forEach((x, n) => { const e = at.get(x) || [n, n]; e[1] = n; at.set(x, e); });
    grid.rank[k] = v.map(x => { const e = at.get(x); if (x == null || !e) return null; const r = (e[0] + e[1]) / 2 / (seen.length - 1); return f.up ? r : 1 - r; });
  }
}
function surroundings(grid, i, keys) {
  const r = keys.map(k => grid.rank[k]?.[i]).filter(x => x != null);
  return r.length ? r.reduce((a, b) => a + b) / r.length : null;
}
// ---- The living score, 0 to 100: a weighted average of five parts, minus points for broken limits.
// Without data for one area a part counts as 50, so not knowing is never an advantage.
// A part nobody has data for (a missing download) is left out.
const PARTS = { travel: "Travel", money: "Price", around: "Surroundings", needs: "Daily needs", building: "Buildings" };
const LEVELS = ["Off", "Low", "Medium", "High"], COUNTS = [0, 1, 2, 4], WEIGHTS = { travel: 3, money: 2, around: 2, needs: 2, building: 1 };
const HOUR = 10, UNKNOWN = 50;                 // each hour a week more than the best spot costs 10 travel points
const between = (x, best, worst) => worst === best ? 100 : 100 * Math.max(0, Math.min(1, (worst - x) / (worst - best)));
const at = (sorted, q) => sorted[Math.round(q * (sorted.length - 1))];
// Fixed by the whole city, not by what the filters leave.
function scales(all, grid, home) {
  const known = all.filter(Boolean), price = known.map(s => flatPrice(grid, s.i, home.rooms, home.rent)).filter(Boolean).sort((a, b) => a - b);
  return { best: known.reduce((m, s) => Math.min(m, s.hours), Infinity), money: price.length ? [at(price, .05), at(price, .95)] : null };
}
// Points lost for limits you set: 2 for breaking one, up to 10 when a trip takes half as long again. Rare trips cost less.
function broken(s) {
  return [...s.legs, ...s.wants].filter(x => x.over).reduce((sum, x) => sum + (2 + 8 * Math.min(1, (x.min - x.limit) / (.5 * x.limit))) * Math.min(1, Math.max(.2, x.days)), 0);
}
function liveScore(s, grid, home, scale) {
  const i = s.i, price = flatPrice(grid, i, home.rooms, home.rent), env = home.env?.length ? home.env : Object.keys(ENV), near = surroundings(grid, i, env);
  const newer = share(grid.built?.[i], 1, 3), risky = grid.risky?.[i] || 0;
  const parts = {
    travel: Math.max(0, 100 - HOUR * (s.hours - scale.best)),
    money: price && scale.money ? between(price, ...scale.money) : null,
    around: near == null ? null : 100 * near,
    needs: grid.needs ? grid.needs.min.reduce((a, m) => a + between(m[i], 5, 20), 0) / grid.needs.min.length : null,   // 5 min walk = 100, 20 min = 0
    building: newer == null ? null : Math.max(0, 100 * newer - Math.min(40, 8 * risky)),                               // built after 1977, minus known seismic risk
  };
  const exists = { travel: true, money: scale.money, around: env.some(k => grid.rank[k]), needs: grid.needs, building: grid.built };
  let sum = 0, weight = 0;
  for (const k in parts) { const w = COUNTS[home.weights[k]]; if (!exists[k] || !w) continue; sum += w * (parts[k] ?? UNKNOWN); weight += w; }
  const lost = broken(s);
  return { total: Math.max(0, (weight ? sum / weight : parts.travel) - lost), parts, lost, exists };
}
// Best cell, then the best one at least `gap` km from it, and so on: 5 areas, not 5 neighbours.
function topAreas(scores, grid, n = 5, gap = 1.2) {
  const out = [], kx = 111.195 * Math.cos(44.44 * Math.PI / 180);
  for (const s of scores.filter(Boolean).sort((a, b) => b.live.total - a.live.total)) {
    const far = o => Math.hypot((grid.lat[s.i] - grid.lat[o.i]) * 111.195, (grid.lon[s.i] - grid.lon[o.i]) * kx) >= gap;
    if (out.every(far)) out.push(s);
    if (out.length === n) break;
  }
  return out;
}
if (typeof module !== "undefined") module.exports = { scoreCell, topAreas, scales, liveScore, rankEnv, WEIGHTS };
