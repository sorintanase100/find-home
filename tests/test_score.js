// node tests/test_score.js
const assert = require("assert"), S = require("../site/score.js");
const n = 4, grid = { lat: [44.4, 44.42, 44.44, 44.46], lon: [26, 26, 26, 26], detour: 1.3, walkKmh: 4.5, empty: [false, false, false, false],
  price: [2000, 3000, 4000, null], two: [100000, 150000, 200000, null], quiet: [80, 50, 20, 0], built: [[0, 5, 5], [10, 0, 0], [5, 5, 0], [1, 0, 0]], risky: [0, 0, 3, 0],
  needs: { kinds: ["shop"], min: [[5, 20, 12, 40]] } };
S.rankEnv(grid);
const home = { rooms: 2, budget: null, floors: 0, after: 0, env: [], weights: S.WEIGHTS }, place = { name: "W", days: 5, limit: 30, modes: { transit: true } };
const run = (h, t = [10, 20, 60, 30]) => { const all = grid.lat.map((_, i) => S.scoreCell([place], [{ transit: t, km: [1, 2, 3, 4], walk: [20, 40, 60, 80] }], i, grid, { penalty: 2 }, [], [], h, true)); const k = S.scales(all, grid, h); all.forEach(s => s.live = S.liveScore(s, grid, h, k)); return all; };
const a = run(home);
assert.equal(a[0].live.parts.travel, 100);
assert.ok(Math.abs(a[1].live.parts.travel - (100 - 10 * (a[1].hours - a[0].hours))) < 1e-9);          // 10 points an hour
assert.deepEqual([a[0].live.parts.money, a[2].live.parts.money, a[3].live.parts.money], [100, 0, null]);
assert.deepEqual(a.map(s => Math.round(s.live.parts.around)), [100, 67, 33, 0]);
assert.deepEqual([a[0].live.parts.needs, a[1].live.parts.needs, a[3].live.parts.needs], [100, 0, 0]);
assert.deepEqual([a[0].live.parts.building, a[1].live.parts.building, a[2].live.parts.building, a[3].live.parts.building], [100, 0, 26, null]);
assert.equal(a[0].live.total, 100);
const p = a[3].live.parts; assert.ok(Math.abs(a[3].live.total - (4 * p.travel + 2 * 50 + 2 * p.around + 2 * p.needs + 50) / 11) < 1e-9);      // unknown = 50
assert.equal(a[1].live.lost, 0); assert.equal(a[2].live.lost, 10);                                       // 60 min with a limit of 30
assert.ok(a.every(s => s.live.total >= 0 && s.live.total <= 100));
const only = run({ ...home, weights: { travel: 0, money: 0, around: 0, needs: 3, building: 0 } }); assert.equal(only[0].live.total, 100); assert.equal(only[1].live.total, 0);
Object.assign(grid, { rent: [10, 8, 12, null], rentTwo: [500, 400, null, null] });                    // renting: other prices, other order
const rent = run({ ...home, rent: true, budget: 450 }); assert.deepEqual(rent.map(s => s.hidden), [true, false, true, false]); assert.equal(rent[1].live.parts.money, 100); assert.equal(rent[2].live.parts.money, 0);
const tight = run({ ...home, budget: 120000 }); assert.deepEqual(tight.map(s => s.hidden), [false, true, true, false]); assert.equal(tight[0].live.total, a[0].live.total);   // a filter hides, it does not rescale

// A real case: a quiet, green edge of the city with 20 hours of travel and 8 broken limits must not beat
// a spot with 11.6 hours and 2 small misses. Minutes over the limit are from a user's screenshot.
const trips = [["Work", 5, 35], ["VictoryCup", 1, 35], ["Superliga", 1, 50], ["Plimbare", 1, 35], ["Frizerie", .46, 40], ["Dentist", .46, 40], ["Mall", 1, 30], ["Gym", 3, 25], ["University", 1, 35]];
const over = { Sebastian: [-10, -15, -3, -2, 8, 5, -3, -3, -1], Timisoara: [15, -3, 25, 17, 24, 23, 2, 5, 10], Opris: [10, 8, -5, 1, -5, -5, 9, 4, 11], Pasteur: [18, 17, 22, 17, 6, 11, 3, 10, 4], Bascov: [-2, -5, 19, 11, 15, 18, -2, 1, 9] };
const names = Object.keys(over), city = { lat: names.map((_, i) => 44.4 + i * .02), lon: names.map(() => 26), detour: 1.3, walkKmh: 4.5, price: [1899, null, 1800, 1500, 1817], two: [114000, null, 108000, 90000, 109000],
  quiet: [29, 90, 80, 85, 70], built: names.map(() => [0, 115, 3]), risky: names.map(() => 0) };                 // shops and schools missing, as in the screenshot
S.rankEnv(city);
const mine = trips.map(([name, days, limit]) => ({ name, days, limit, modes: { transit: true } })), all = names.map((n, i) => S.scoreCell(mine, trips.map((t, k) => ({ transit: names.map(m => t[2] + over[m][k]), km: names.map(() => 5), walk: names.map(() => 99) })), i, city, { penalty: 2 }, [], [], home, true));
const k = S.scales(all, city, home); all.forEach(s => s.live = S.liveScore(s, city, home, k));
const table = names.map((n, i) => [n, Math.round(all[i].live.total), all[i].hours.toFixed(1) + " h", "lost " + Math.round(all[i].live.lost)]).sort((x, y) => y[1] - x[1]);
console.log(table.map(r => r.join("  ")).join("\n")); assert.equal(table[0][0], "Sebastian"); assert.ok(table[0][1] - table[1][1] > 15);
console.log("score ok");
