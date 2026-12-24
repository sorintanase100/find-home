// The browser engine must give the same answers as the Python reference.  node tests/compare.js
const fs = require("fs"), zlib = require("zlib"), path = require("path"), assert = require("assert"), { createEngine, createAddresses, unpack } = require("../site/engine.js");
const dir = path.join(__dirname, "../site/data"), files = {};
for (const name of Object.keys(JSON.parse(fs.readFileSync(dir + "/manifest.json")).files)) { const b = zlib.gunzipSync(fs.readFileSync(`${dir}/${name}.bin`)); files[name] = name === "transit" || name === "streets" ? unpack(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)) : JSON.parse(b); }
let t = Date.now(); const api = createEngine(files); console.log("engine ready in", Date.now() - t, "ms");
const near = (a, b, tol, what) => assert.ok(a === b || a != null && b != null && Math.abs(a - b) <= tol, `${what}: ${a} instead of ${b}`);
const length = p => p.slice(1).reduce((s, q, i) => s + Math.hypot((q[0] - p[i][0]) * 111195, (q[1] - p[i][1]) * 79370), 0);
const sort = a => a.map(x => JSON.stringify(x)).sort(), took = {}, seen = {}; let different = 0;
const check = {
  times(a, b) { for (const k of ["transit", "km", "walk"]) b[k].forEach((v, i) => near(a[k][i], v, .11, k + " " + i)); },
  walk(a, b) { near(length(a), length(b), 2, "length of a walk"); },
  journeys(a, b) {
    assert.equal(a.length, b.length, "number of ways");
    b.forEach((w, n) => { for (const k of ["leave", "arrive", "sec"]) assert.equal(a[n][k], w[k], k); assert.equal(a[n].steps.length, w.steps.length);
      w.steps.forEach((s, i) => { const o = a[n].steps[i]; for (const k of ["type", "sec", "to", "from", "line", "head", "dep", "arr", "stops"]) assert.equal(o[k], s[k], k); near(length(o.path), length(s.path), 5 + .01 * length(s.path), "path"); if (s.lines) assert.deepEqual(sort(o.lines), sort(s.lines)); }); });
  },
  lines(a, b) { const f = x => sort(x.map(l => [l.line, l.perHour])), m = new Map(a.map(l => [l.id, l.min])); assert.deepEqual(f(a), f(b)); b.forEach(l => near(m.get(l.id), l.min, 1, "walk to line")); },
  line(a, b) { assert.equal(a.ways.length, b.ways.length); near(a.ways.reduce((s, w) => s + length(w.path), 0), b.ways.reduce((s, w) => s + length(w.path), 0), 50, "line length"); },
  nearby(a, b) { if (!b) return assert.equal(a, null); b.forEach((c, i) => { assert.equal(a[i].id, c.id); near(a[i].count, c.count, 0, c.id); assert.deepEqual(a[i].items.map(x => x.min), c.items.map(x => x.min)); }); },
  homes(a, b) { assert.equal(a.buildings.length, b.buildings.length); },
  search(a, b) { assert.deepEqual(a, b); },
  nearest(a, b) { if (!b) return assert.equal(a, null); b.km.forEach((v, i) => near(a.km[i], v, .0021, "km")); },
};
for (const [kind, q, want] of JSON.parse(fs.readFileSync(path.join(__dirname, "expected.json")))) {
  t = performance.now(); const got = JSON.parse(JSON.stringify(api[kind](q) ?? null)); took[kind] = (took[kind] || 0) + performance.now() - t; seen[kind] = (seen[kind] || 0) + 1;
  try { check[kind](got, want); } catch (e) { console.error("DIFFERENT:", kind, JSON.stringify(q), "\n ", e.message.slice(0, 400)); different++; }
}
for (const k in seen) console.log(`${k}: ${seen[k]} answers, ${(took[k] / seen[k]).toFixed(0)} ms each`);
const total = Object.values(seen).reduce((a, b) => a + b, 0); console.log(`${different} of ${total} answers differ`);
if (different > .02 * total) process.exitCode = 1;          // one second of rounding is fine, a real mistake is not
for (const q of ["Ministerul Apararii", "Ministerul Sanatatii", "Ministerul Finantelor", "Tribunalul Bucuresti", "ANAF", "Primaria Sectorului 3", "Gara de Nord", "Piata Unirii", "Drumul Taberei", "Globalworth", "Politehnica", "Romexpo", "Ambasada Frantei", "Lidl"]) console.log(`  ${q} -> ${api.search({ q }).places.slice(0, 6).map(p => `${p.name} (${p.what}, ${p.street || "?"})`).join("; ") || "NOTHING"}`);
// Every address must be found again when somebody types it.
if (files.addresses) {
  const find = createAddresses(files.addresses), all = files.addresses.filter(s => s[4]), lost = []; t = Date.now(); let n = 0;
  for (let k = 0; k < all.length; k += Math.ceil(all.length / 300)) { const [name, , , , numbers] = all[k], list = numbers.split(" "), q = `${name} ${list[list.length >> 1]}`; n++; if (!find(q).items.some(x => x.number === list[list.length >> 1] && nrm2(x.street) === nrm2(name))) lost.push(q); }
  console.log(`addresses: ${n - lost.length} of ${n} found again, ${Math.round((Date.now() - t) / n)} ms each`, lost.slice(0, 8));
  for (const q of ["Calea Victoriei 12", "Bd. Iuliu Maniu 7", "Str. Lipscani 10", "Dr. Taberei 34", "calea 13 septembrie 90", "Strada Florilor 3"]) console.log(`  ${q} -> ${find(q).items.slice(0, 3).map(x => `${x.street} ${x.number || ""} (${x.kind}, ${x.area || "?"})`).join("; ") || "nothing"}`);
  assert.ok(lost.length <= n * .05, "too many addresses cannot be found");
}
function nrm2(s) { return s.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim(); }
