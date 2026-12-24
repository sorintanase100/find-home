// Two views: "home" (what matters to you + best areas) and "area" (one place in detail).
const $ = id => document.getElementById(id);
document.querySelectorAll("#lang button").forEach(b => {
  b.setAttribute("aria-pressed", b.dataset.l === LANG);
  b.onclick = () => { if (b.dataset.l === LANG) return; const u = new URL(location); try { localStorage.setItem("find-home-lang", b.dataset.l); } catch {} u.searchParams.set("lang", b.dataset.l); location.href = u; };
});
const KEY = "zone-finder", WKEY = "zone-finder-wishes", HKEY = "zone-finder-home", SKEY = "zone-finder-saved";
const MODE = { transit: tr("Transit"), walk: tr("Walk"), car: tr("Car") };
const RULES = { carKmh: 20, parkMin: 6, penalty: 2 };   // car speed in traffic, parking time, extra cost per minute over a limit
const AGES = [[tr("to 1977"), "#b0452f"], [tr("1978 to 1990"), "#d9a441"], [tr("after 1990"), "#2a9187"]], NOYEAR = "#8a93a0";
const ageColour = y => !y ? NOYEAR : AGES[y <= 1977 ? 0 : y <= 1990 ? 1 : 2][1];
const RISK = { RS1: tr("class I, the highest"), RS2: tr("class II"), RS3: tr("class III"), RS4: tr("class IV"), C: tr("strengthened") };
const KIND = { 0: [tr("Tram"), "#b3261e"], 1: [tr("Metro"), "#1d4e9e"], 2: [tr("Train"), "#555555"], 3: [tr("Bus"), "#1f6fb2"], 11: [tr("Trolleybus"), "#2e7d32"] };
const AROUND = [[tr("Kindergartens"), "kindergarten"], [tr("Schools"), "school"], [tr("Food shops"), "grocery"], [tr("Parks"), "park", "playground"], [tr("Eating out"), "restaurant", "fast_food", "cafe"],
  [tr("Malls, cinemas"), "mall", "fun"], [tr("Pools"), "pool"], [tr("Gyms"), "gym"], [tr("Health"), "health", "pharmacy"]];
// Short explanations behind the small "i" icons.
const INFO = {
  score: [tr("The score"), tr("0 to 100. It combines travel, price, surroundings, daily needs and buildings. Going over your limits takes points off. To choose what matters most, open “What counts in the score” below the list of best areas.")],
  budget: [tr("Budget"), tr("Hides areas where a typical home with this many rooms costs more. These are asking prices and partly estimates, so leave some room.")],
  rent: [tr("Budget"), tr("Hides areas where the typical rent for this many rooms is higher. These are asking rents a month for a whole neighbourhood, so single homes can cost less or more.")],
  arrive: [tr("Arrive by"), tr("Trips by public transport are planned to get you there by this time, using a normal weekday timetable.")],
  trip: [tr("Longest trip"), tr("One way, in minutes. Areas further away are not hidden, they lose points.")],
  walk: [tr("Longest walk"), tr("One way, in minutes, to the closest one. Areas further away lose points.")],
  must: [tr("Must have"), tr("Hides every area where the closest one is further than your longest walk.")],
  near: [tr("Near"), tr("Choose a place such as work if one close to there is just as good as one close to home.")],
  home: [tr("The home"), tr("Block height and building year hide areas where most known blocks don't match. The other choices only change the score.")],
  legend: [tr("The colours"), tr("Each square is a small part of the city, compared for your places and wishes. Click one to see why. Squares without colour are hidden by your filters, or can't be reached.")],
  blocks: [tr("Buildings"), tr("Click a number to zoom in, then a dot for its details. The list is not complete and has mistakes, so check a building's papers before buying.")],
};
const info = k => `<span class="i" role="button" tabindex="0" data-i="${k}" aria-expanded="false" aria-label="${tt`About: ${INFO[k][0]}`}">i</span>`;
let asking = null, askedAt = 0;
function explain(b) {
  if (asking) asking.setAttribute("aria-expanded", false); asking = b === asking ? null : b; const box = $("info"); box.hidden = !asking; if (!asking) return;
  const [title, text] = INFO[b.dataset.i], r = b.getBoundingClientRect(); askedAt = r.top; b.setAttribute("aria-expanded", true); box.innerHTML = `<b>${title}</b>${text}`;
  box.style.left = `${Math.max(8, Math.min(innerWidth - box.offsetWidth - 8, r.left - 20))}px`; const under = r.bottom + 8; box.style.top = `${under + box.offsetHeight > innerHeight - 8 ? r.top - box.offsetHeight - 8 : under}px`;
}
// Caught early, because the map keeps clicks on its cards to itself.
document.addEventListener("click", e => { const b = e.target.closest?.("[data-i]"); if (b) { e.preventDefault(); e.stopPropagation(); explain(b); } else if (asking) explain(asking); }, true);
document.addEventListener("keydown", e => { const b = e.target.closest?.("[data-i]"); if (b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); explain(b); } else if (asking && e.key === "Escape") { e.stopPropagation(); explain(asking); } }, true);
document.addEventListener("scroll", () => asking && Math.abs(asking.getBoundingClientRect().top - askedAt) > 4 && explain(asking), true);
const esc = s => String(s).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
const clock = s => `${String(Math.floor(s / 3600) % 24).padStart(2, "0")}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}`;
const mins = sec => Math.max(1, Math.round(sec / 60)), whole = m => Math.max(1, Math.round(m));
const dist = km => km < 1 ? `${Math.round(km * 100) * 10} m` : `${one(km)} km`;
// Every frequency is kept as typed (n per week, month or year) and scored as times per week.
const PER = { week: 1, month: 12 / 52, year: 1 / 52 };
const often7 = x => { if (!PER[x.per]) { const rare = x.days > 0 && x.days < 1; x.per = rare ? "month" : "week"; x.n = rare ? Math.max(1, Math.round(x.days * 52 / 12)) : x.days; } x.days = x.n * PER[x.per]; return x; };
const kind = l => KIND[l.kind] || [tr("Line"), "#555555"], colour = l => l.kind === 1 && l.color || kind(l)[1];
const el = (tag, cls, html) => Object.assign(document.createElement(tag), { className: cls || "", innerHTML: html || "" });
const ink = c => { const [r, g, b] = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)); return r * .3 + g * .59 + b * .11 > 150 ? "#1c2430" : "#fff"; };
const badge = l => `<span class="line" style="background:${colour(l)};color:${ink(colour(l))}">${esc(l.line)}</span>`;
// The card over the map while the city loads. Then only a small note, until the background of the map is there too.
function loading(n) { if (grid) return; $("loadbar").value = n; if (n >= 99) { $("loadbar").removeAttribute("value"); $("loadtext").textContent = tr("Almost ready…"); } }
function loaded(failed) {
  const box = $("loading"); if (failed || drawnOnce) { box.hidden = true; return; }
  box.className = "small"; $("loadtext").textContent = tr("Drawing the map…"); setTimeout(() => box.hidden = true, 15000);
}
let drawnOnce = false;
try { $("guide").hidden = !!((localStorage.getItem(KEY) || "[]") + (localStorage.getItem(WKEY) || "[]")).replace(/[[\]]/g, ""); } catch { $("guide").hidden = false; }      // something to read for a new visitor
// Every question goes to the engine in worker.js, on this device.
const waiting = new Map(); let asked = 0;
const engine = fetch("data/manifest.json", { cache: "no-cache" }).then(r => r.json()).catch(() => ({})).then(m => {
  const w = new Worker(`worker.js?v=${m.code || 0}`);      // a new version of the code is a new address, so it is never stale
  w.onmessage = ({ data: m }) => {
    if ("progress" in m) { loading(m.progress); return; }
    const q = waiting.get(m.id); waiting.delete(m.id); if (m.error) q.no(Error(tr(m.error))); else q.yes(m.ok);
  };
  w.onerror = () => { loaded(true); say(tr("This browser could not start the map. Please try a newer version.")); };
  return w;
});
const post = (path, body) => new Promise((yes, no) => { const id = ++asked; waiting.set(id, { yes, no }); engine.then(w => w.postMessage({ id, path, body })); });

document.querySelectorAll("[data-info]").forEach(x => x.innerHTML = info(x.dataset.info));
// On a phone the map stays on top, settings open as a panel at the bottom, and the filters fold away.
const phone = matchMedia("(max-width:760px)");
const map = L.map("map", { preferCanvas: true }).setView([44.435, 26.10], 12);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors. Data source: TPBI (Transport Public București-Ilfov)' }).once("load", () => { drawnOnce = true; if (grid) $("loading").hidden = true; }).addTo(map);
const layer = () => L.layerGroup().addTo(map);
const heat = layer(), wishDots = layer(), ring = layer(), drawn = layer(), marks = layer(), pins = layer(), blockDots = layer();
let grid, cellAt = new Map(), rects = [], scores = [], every = [], places = [], times = [], wishes = [], near = [], saved = [], parked = [];
let picked = null, turn = 0, adding = false, busy = false, editing = null, moving = null;
let home = { rooms: 2, budget: null, price: null, floors: 0, after: 0, env: [], rent: false, other: null, weights: WEIGHTS };   // other: the budget of the choice that is off (buy or rent)
const HEIGHTS = [tr("up to 4 floors"), tr("5 to 8 floors"), tr("9 floors or more")], rooms = n => n === 1 ? tr("1 room") : tt`${n} rooms`;
const PLAIN = { ...home };
// Filters saved by an earlier version had one "green and quiet" switch.
function tidy(h) { const { calm, ...rest } = h, out = { ...PLAIN, ...rest }; out.env = (rest.env || (calm ? ["noise", "trees", "road"] : [])).filter(k => ENV[k]); out.weights = { ...WEIGHTS, ...rest.weights }; if (out.rent && !grid.rent) Object.assign(out, { rent: false, budget: out.other, other: null }); return out; }
// Everything you asked for, as one copy: saved with an area, and used for undo.
const filters = () => JSON.parse(JSON.stringify({ places, wishes, home }));
const same = f => JSON.stringify(f) === JSON.stringify(filters());
const describe = f => [f.places.length && (f.places.length > 1 ? tt`${f.places.length} places` : tt`${f.places.length} place`), ...f.wishes.map(w => w.label), f.home.rent && tr("rent"), f.home.budget && tt`up to ${cash(f.home.budget, f.home.rent)}`, rooms(f.home.rooms)].filter(Boolean).join(", ");
let before = null, forget = 0;
function offerUndo(text, old) {
  before = old; $("undone").textContent = text; $("undo").hidden = false; clearTimeout(forget);
  forget = setTimeout(noUndo, 15000);
}
function noUndo() { before = null; $("undone").textContent = ""; $("undo").hidden = true; }
async function useFilters(f, text) {
  if (busy) return false; busy = true; const old = filters(), P = f.places.map(p => ({ ...p, modes: { ...p.modes } })), W = f.wishes.map(w => ({ ...w }));
  try {
    const [T, N] = await Promise.all([Promise.all(P.map(loadPlace)), Promise.all(W.map(w => post("nearest", { key: w.key })))]);
    places = P; times = T; wishes = W.filter((_, k) => N[k]); parked = W.filter((_, k) => !N[k]); near = N.filter(Boolean); home = tidy(f.home); editing = null;
    save(); render(); update(); if (text) offerUndo(text, old); else noUndo(); return true;
  } catch { say(tr("Could not load those filters.")); return false; } finally { busy = false; }
}
$("undo").onclick = () => before && useFilters(before);
$("reset").onclick = () => useFilters({ places: [], wishes: [], home: PLAIN }, tr("Filters cleared."));
$("nobudget").onclick = () => { const old = filters(); home.budget = null; save(); render(); update(); offerUndo(tr("Budget removed."), old); };
function chip(main, label, onRemove) {
  const c = el("span", "chip"); c.append(main);
  if (onRemove) { const x = el("button", "x", "×"); x.title = tt`Remove ${label}`; x.setAttribute("aria-label", x.title); x.onclick = () => { const old = filters(); onRemove(); editing = null; save(); render(); update(); offerUndo(tt`${label} removed.`, old); }; c.append(x); }
  return c;
}
// With no filters on, saved areas are the way back in.
function savedList() {
  const box = $("savedlist"), empty = !places.length && !wishes.length; box.innerHTML = ""; box.hidden = !empty || !saved.length; if (box.hidden) return;
  box.append(el("h2", "", tr("Or go back to a saved area")));
  for (const p of saved) {
    const i = cell(p), row = el("div", "savedrow"), b = el("button", "", `<b>${esc(i == null ? tr("Saved area") : areaName(i))}</b><small>${p.filters ? esc(describe(p.filters)) : tr("Saved without filters")}</small>`), x = el("button", "x", "×");
    b.disabled = !p.filters; b.onclick = async () => { if (await useFilters(p.filters) && i != null && look(i)) open(i, true); };
    x.title = tr("Remove this saved area"); x.setAttribute("aria-label", x.title); x.onclick = () => { saved = saved.filter(q => q !== p); save(); savedList(); };
    row.append(b, x); box.append(row);
  }
}
const read = k => { try { return JSON.parse(localStorage.getItem(k)) || []; } catch { return []; } };
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(places)); localStorage.setItem(WKEY, JSON.stringify([...wishes, ...parked])); localStorage.setItem(HKEY, JSON.stringify(home)); localStorage.setItem(SKEY, JSON.stringify(saved)); } catch {} };
const say = t => { $("status").textContent = t; $("status").hidden = !t; };
const pin = (at, cls, html, title, more) => L.marker(at, { icon: L.divIcon({ className: "dot " + cls, html, iconSize: [28, 28] }), title, ...more });

// ---------------------------------------------------------------- ranking
const STOPS = [[0, [0, 68, 27]], [.25, [42, 145, 135]], [.55, [232, 217, 138]], [.8, [217, 139, 74]], [1, [176, 69, 47]]];
function shade(x) {
  let k = 1; while (x > STOPS[k][0]) k++;
  const [a, p] = STOPS[k - 1], [b, q] = STOPS[k], f = (x - a) / (b - a);
  return `rgb(${p.map((c, j) => Math.round(c + (q[j] - c) * f))})`;
}
const thousands = n => LANG === "ro" ? `${int(Math.round(n / 1000) * 1000)} €` : "€" + Math.round(n / 1000) + "k";
const cash = (n, rent = home.rent) => rent ? tt`${euro(Math.round(n / 10) * 10)}/month` : thousands(n);
const costOf = i => flatPrice(grid, i, home.rooms, home.rent);
const euro = n => LANG === "ro" ? `${int(n)} €` : "€" + int(n);
// Where a price comes from: written by the build in English.
const zoneText = s => { const m = /^(in|around) (.*)$/.exec(s), b = /^between (.*) and (.*), an estimate/.exec(s); return b ? tt`between ${b[1]} and ${b[2]}, an estimate because this area has no price of its own` : m ? m[1] === "in" ? tt`in ${m[2]}` : tt`around ${m[2]}` : s; };
const areaName = i => grid.area[i] || grid.stop[i];
function paint() {
  // While one area is open, fade the colours and hide the other markers.
  const all = picked == null && !showing, f = showing ? 0 : all ? .5 : .15; $("legend").hidden = !all || !scores.some(Boolean);
  for (const l of [marks, wishDots]) all ? l.addTo(map) : l.remove();
  $("legend").firstElementChild.textContent = tr("Best"); $("legend").children[2].textContent = tr("Worst"); if (tinted) $("legend").hidden = false; $("legend").lastElementChild.hidden = !!tinted;
  if (tinted) { rects.forEach((r, i) => { const v = grid.empty?.[i] ? null : grid.rank[tinted][i]; r.setStyle({ fillOpacity: v == null ? 0 : .55, fillColor: v == null ? "#000" : shade(1 - v) }); }); return; }
  rects.forEach((r, i) => { const s = scores[i]; r.setStyle({ fillOpacity: s ? f : 0, fillColor: s ? shade(s.rank) : "#000" }); });
}
function update() {
  const any = places.length + wishes.length > 0;
  wishes.forEach((w, k) => {                          // "near home or work": the closest one to that place
    const p = places.find(p => p.id === w.alt); near[k].alt = null; if (!p) return;
    near[k].items.forEach(([n, la, lo]) => { const km = map.distance([p.lat, p.lon], [la, lo]) / 1000 * grid.detour; if (!near[k].alt || km < near[k].alt.km) near[k].alt = { km, name: p.name, at: [p.lat, p.lon], item: [n, la, lo] }; });
  });
  every = grid.lat.map((_, i) => any ? scoreCell(places, times, i, grid, RULES, wishes, near, home, true) : null);
  const scale = scales(every, grid, home); every.forEach(s => { if (s) s.live = liveScore(s, grid, home, scale); });
  scores = every.map(s => s && !s.hidden ? s : null);
  const order = scores.filter(Boolean).sort((a, b) => b.live.total - a.live.total);
  order.forEach((s, k) => s.rank = k / Math.max(1, order.length - 1));
  $("legend").hidden = !order.length; $("top").innerHTML = ""; marks.clearLayers();
  $("guide").hidden = any; $("fold").hidden = !any; $("foldtext").textContent = describe(filters());
  say(!any ? "" :
    !order.length ? tr("No area fits all of this. Try a longer time limit, a higher price, or turn off a must-have.") : "");
  // The five best areas plus the ones you saved, in order.
  const kept = any ? saved.map(at => cell(at)).filter(i => i != null) : [], best = order.length ? topAreas(scores, grid) : [];
  for (const i of new Set(kept)) if (!best.some(s => s.i === i)) { const s = look(i); if (s) best.push(s); }
  best.sort((a, b) => b.live.total - a.live.total); $("results").hidden = !best.length; if (!best.length) panel(false);
  money(); savedList(); $("reset").hidden = !any && same({ places: [], wishes: [], home: PLAIN });
  const twice = s => grid.area[s.i] && best.filter(o => areaName(o.i) === areaName(s.i)).length > 1;
  best.forEach((s, k) => {
    const mine = kept.includes(s.i), gaps = checks(s).filter(c => c.over).sort((a, b) => (b.late || 0) - (a.late || 0)), miss = gaps.slice(0, 2).map(c => `<span class="nowrap">${esc(c.label)} ${c.miss}</span>`).join(", ") + (gaps.length > 2 ? `, <span class="nowrap">${tt`${gaps.length - 2} more over your limits`}</span>` : ""), price = priceOf(s.i);
    const li = el("li"), b = el("button", "", `<span class="dot ${mine ? "saved" : "rank"}">${k + 1}</span><span class="grow"><b>${esc(areaName(s.i))}${twice(s) ? `, ${esc(grid.stop[s.i])}` : ""}</b>${mine ? '<span class="tag">' + tr("Saved") + "</span>" : ""}<small>${price ? `~${price}` : tr("Price ?")}, ${tt`${one(s.hours)} h/week`}${miss ? `<br><span class="over">${miss}</span>` : ""}</small></span><span class="hours score">${Math.round(s.live.total)}<small>${tr("of 100")}</small></span>`);
    b.onclick = () => open(s.i, true); li.append(b); $("top").append(li);
    pin([grid.lat[s.i], grid.lon[s.i]], mine ? "saved" : "rank", k + 1, areaName(s.i)).on("click", () => open(s.i, true)).addTo(marks);
  });
  compare(best, kept); drawBlocks();
  weights();
  if (picked != null && any && look(picked)) open(picked); else close();
}
const look = i => every[i];
const priceOf = i => costOf(i) ? cash(costOf(i)) : "";
const envText = (k, v) => k === "air" ? one(v) : k === "road" ? v >= 600 ? "600 m+" : `${Math.max(10, Math.round(v / 10) * 10)} m` : `${v}%`;
// One entry per requirement: what you asked for, what this area has, and the gap. `num`: lower is better.
function checks(s) {
  const out = [{ label: tr("Score"), want: tr("of 100"), text: Math.round(s.live.total), num: -Math.round(s.live.total) }, { label: tr("Travel"), want: tr("hours a week"), text: one(s.hours), num: +s.hours.toFixed(1) }, ...[...s.legs, ...s.wants].map(x => { const gap = Math.round(x.min) - x.limit; return { label: x.name, want: tt`max ${x.limit} min`, text: whole(x.min), num: whole(x.min), over: x.over, late: gap, gap: `+${gap}`, miss: `+${gap} min` }; })];
  const i = s.i, most = home.rooms ? home.budget : home.price, price = home.rooms ? costOf(i) : grid.price[i];
  const money = n => home.rooms ? cash(n) : euro(n);
  if (grid.priceDate) out.push({ label: home.rooms ? rooms(home.rooms) : tr("Price per m²"), want: most ? tt`max ${money(most)}` : "", text: price ? money(price) : "?", num: price || null, over: !!most && price > most, gap: `+${money(price - most)}`, miss: `+${money(price - most)}` });
  const part = (label, v) => out.push({ label, want: tr("at least 50%"), text: v == null ? "?" : `${Math.round(v * 100)}%`, num: v == null ? null : -Math.round(v * 100), over: v != null && v < .5, gap: "", miss: tt`only ${Math.round(v * 100)}%` });
  if (home.floors && grid.heights) part(HEIGHTS[home.floors - 1].replace(/^./, c => c.toUpperCase()), heightShare(grid, i, home));
  if (home.after && grid.built) part(tt`Built after ${home.after}`, ageShare(grid, i, home));
  const wants = { air: "NO₂, µg/m³", noise: tr("under 55 dB, est."), density: tr("ground built on"), trees: tr("ground covered"), road: tr("to a main road") };
  for (const k of home.env) if (grid.rank[k]) { const v = ENV[k].value(grid)[i]; out.push({ label: tr(ENV[k].label), want: wants[k], text: v == null ? "?" : envText(k, v), num: v == null ? null : ENV[k].up ? -v : v }); }
  return out;
}
// How much each part counts.
function weights() {
  const box = $("weights"); box.innerHTML = "";
  for (const [k, label] of Object.entries(PARTS)) {
    const row = el("label", "", `<span>${tr(label)}</span>`), s = el("select", "", LEVELS.map((l, n) => `<option value="${n}" ${home.weights[k] === n ? "selected" : ""}>${tr(l)}</option>`).join(""));
    s.onchange = () => { home.weights = { ...home.weights, [k]: +s.value }; save(); update(); }; row.append(s); box.append(row);
  }
}
// The three best and the three weakest things about an area, in plain words.
function verdict(s) {
  const i = s.i, p = s.live.parts, good = [], bad = [], metro = grid.metroWalk[i], risky = grid.risky?.[i], needs = grid.needs;
  const far = needs ? needs.kinds.filter((_, k) => needs.min[k][i] > 15) : [];
  checks(s).filter(c => c.over).forEach(c => bad.push(/min$/.test(c.miss) ? tt`${c.label} is ${c.miss.slice(1)} over your limit` : c.miss[0] === "+" ? tt`${c.miss.slice(1)} over your budget` : `${c.label}: ${c.miss}`));
  if (risky) bad.push(risky > 1 ? tt`${risky} known buildings with high seismic risk` : tt`${risky} known building with high seismic risk`);
  if (metro == null) bad.push(tr("No metro within walking distance")); else if (metro <= 8) good.push(tt`Metro ${whole(metro)} min on foot`);
  if (p.travel >= 80) good.push(tt`Short trips: ${one(s.hours)} hours a week in total`); else if (p.travel < 40) bad.push(tt`Long trips: ${one(s.hours)} hours a week in total`);
  if (p.money >= 70) good.push(tr("Cheaper than most of the city")); else if (p.money != null && p.money < 30) bad.push(tr("More expensive than most of the city"));
  if (p.needs >= 85) good.push(tr("Everyday places are close")); else if (far.length) bad.push(tt`More than 15 min walk to a ${far.slice(0, 2).map(tr).join(tr(" and a "))}`);
  const say = { air: [tr("Cleaner air than most areas"), tr("More polluted air than most areas")], noise: [tr("Quieter than most areas"), tr("Noisier than most areas")], density: [tr("Fewer buildings than most areas"), tr("More densely built than most areas")], trees: [tr("More trees than most areas"), tr("Fewer trees than most areas")], road: [tr("Far from main roads"), tr("Close to a main road")] };
  Object.keys(ENV).map(k => [k, grid.rank[k]?.[i]]).filter(([, v]) => v != null).sort((a, b) => home.env.includes(b[0]) - home.env.includes(a[0])).forEach(([k, v]) => { if (v >= .7) good.push(say[k][0]); else if (v <= .3) bad.push(say[k][1]); });
  if (p.building >= 80) good.push(tr("Mostly built after 1977"));
  return { good: good.slice(0, 3), bad: bad.slice(0, 3) };
}
// Five rows: each shows its score and opens its own details, one at a time.
function showScore(box, s, onPick) {
  const i = s.i, p = s.live.parts, v = verdict(s), over = s.legs.filter(l => l.over).length, far = grid.needs ? grid.needs.kinds.filter((_, k) => grid.needs.min[k][i] > 15) : [], newer = share(grid.built?.[i], 1, 3);
  const all = every.filter(Boolean), below = Math.min(99, Math.round(100 * all.filter(o => o.live.total < s.live.total).length / all.length));
  const list = (title, cls, items) => items.length ? `<div class="${cls}"><h2>${title}</h2><ul>${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
  box.append(el("div", "card", `<div class="total"><b>${Math.round(s.live.total)}</b><span>${tt`Better for you than ${below}% of the city`} ${info("score")}${s.live.lost >= 1 ? `<br><small>${tt`${Math.round(s.live.lost)} points lost for limits you set`}</small>` : ""}${s.hidden ? `<br><small>${tr("Hidden by your filters")}</small>` : ""}</span></div>${list(tr("Good"), "good", v.good)}${list(tr("Watch out"), "bad", v.bad)}`));
  const line = { travel: `${tt`${one(s.hours)} hours a week`}${over ? over > 1 ? tt`, ${over} trips over your limit` : tt`, ${over} trip over your limit` : tr(", all within your limits")}`, money: priceOf(i) ? tt`About ${priceOf(i)} for ${rooms(home.rooms)}` : "",
    around: home.env.length ? tt`Scored on: ${home.env.map(k => tr(ENV[k].label).toLowerCase()).join(", ")}` : tr("Air, noise, buildings, trees, traffic"), needs: far.length ? tt`Far: ${far.map(tr).join(", ")}` : tr("Shops, schools, parks within 15 min"), building: newer == null ? tr("Few known buildings") : tt`${Math.round(100 * newer)}% built after 1977` };
  const bodies = {}, wrap = el("div", "parts"); box.append(el("p", "tip", tr("Open a row for the details.")), wrap);
  for (const [k, label] of Object.entries(PARTS)) {
    const x = p[k], b = el("button", "part", `<span class="grow"><b>${tr(label)}</b><small>${x == null ? s.live.exists[k] ? tr("No data here, counted as 50") : tr("This data is missing, not counted") : line[k]}${home.weights[k] ? "" : tr(". Not counted")}</small></span><span class="hours">${x == null ? "?" : Math.round(x)}</span><i class="bar"><i style="width:${x == null ? 0 : Math.max(2, x)}%;background:${shade(1 - (x ?? 0) / 100)}"></i></i>`);
    b.setAttribute("aria-expanded", false); b.onclick = () => onPick(k); bodies[k] = el("div", "body"); bodies[k].hidden = true; wrap.append(b, bodies[k]);
  }
  return bodies;
}
// What the app can't know, and whose data it uses. The same text on the first page and under every area.
const REPO = "https://github.com/xdbr0/find-home";
const LIMITS = [
  [tr("Prices"), tr("Asking prices, not what people paid. Where a local price is missing, it is an estimate from the neighbourhoods around. Rents are per neighbourhood only.")],
  [tr("Buildings"), tr("Only part of the buildings are listed. Some years and places on the map are wrong, and no seismic risk listed does not mean safe: many were never assessed.")],
  [tr("Trips"), tr("Based on timetables for a normal weekday, not on real delays. Only the way there is calculated. Car trips are a rough guess, without live traffic.")],
  [tr("Noise and air"), tr("Noise is our estimate from roads, trams and railways. Air is a yearly average, not today's. Trees are from 2021.")],
  [tr("Shops and schools"), tr("The map can miss some or show closed ones. It does not know whether a school has free places.")],
  [tr("The score"), tr("It compares areas for your life today. It can't know safety, neighbours, the state of a home, or future prices.")],
];
function showSources(box) {
  const link = (u, t) => `<a href="${u}" target="_blank" rel="noopener">${t}</a>`, osm = link("https://www.openstreetmap.org/copyright", "OpenStreetMap contributors");
  const item = (what, text) => `<li><b>${what}</b> ${text}</li>`, date = grid.made && new Date(grid.made).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" });
  box.append(el("details", "sources", `<summary>${tr("Limits and sources")}</summary><p>${tr("Use this to compare areas and decide where to look. Visit the area, and before you sign, check the building's papers and its seismic report.")}</p>
    <h3>${tr("What it can't tell you")}</h3><ul>${LIMITS.map(([k, v]) => item(`${k}.`, v)).join("")}</ul>
    <h3>${tr("Whose data it uses")}</h3><ul>` +
    item(tr("Streets, places, buildings, map:"), `© ${osm}, ${tt`file from ${link("https://download.geofabrik.de/", "Geofabrik")}`} (ODbL)`) +
    item(tr("Timetables:"), `Data source: ${link("https://gtfs.tpbi.ro/regional/", "TPBI (Transport Public București-Ilfov)")}`) +
    item(tr("Prices, rents, building years, seismic risk:"), `${link("https://kingimobiliare.ro/", "King Imobiliare")}, ${link("https://hartablocurilor.ro/", "hartablocurilor.ro")} (CC BY 4.0). ${tr("Seismic list from the Bucharest City Hall (AMCCRS)")}`) +
    item(tr("Air:"), `${link("https://doi.org/10.5281/zenodo.19566932", "Air Quality in Europe, J. Heisig")} (CC BY 4.0). ${tr("Live:")} ${link("https://www.uradmonitor.com/air-quality/ro/bucharest/", "uRADMonitor")}, ${link("https://www.calitateaer.ro/", "calitateaer.ro")}`) +
    item(tr("Trees:"), "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium (CC BY 4.0)") +
    item(tr("Official noise maps:"), link("https://hartiacustice.pmb.ro/page/hstrat", tr("Bucharest City Hall"))) +
    `</ul><p>${date ? tt`Data updated on ${date}.` + " " : ""}${tt`${link(REPO + "#known-limits", tr("All limits"))} and the ${link(REPO, tr("open source code"))} are on GitHub. Found a mistake? ${link(REPO + "/issues", tr("Tell us"))}.`}</p>`));
}
// Budget slider: its range follows the real prices for the chosen number of rooms.
function money() {
  $("money").hidden = !grid.priceDate || !places.length && !wishes.length; if ($("money").hidden) return;
  const all = grid.lat.map((_, i) => costOf(i)).filter(Boolean); if (!all.length) { $("money").hidden = true; return; }
  const s = $("budget"), step = home.rent ? 10 : 5000, lo = Math.floor(Math.min(...all) / step) * step, hi = Math.ceil(Math.max(...all) / step) * step + step;
  s.step = step; $("deal").hidden = !grid.rent; document.querySelectorAll("#deal button").forEach(b => b.setAttribute("aria-pressed", !!b.dataset.r === home.rent)); document.querySelector("#money [data-i]").dataset.i = home.rent ? "rent" : "budget";
  s.min = lo; s.max = hi; s.value = home.budget && home.budget < hi ? home.budget : hi; $("rooms").value = home.rooms;
  const text = home.budget && home.budget < hi ? tt`up to ${cash(home.budget)}` : tr("any"); $("most").textContent = text; $("nobudget").hidden = text === tr("any"); s.setAttribute("aria-valuetext", text);
  const under = all.filter(p => !home.budget || p <= home.budget).length;
  $("fits").textContent = home.budget && home.budget < hi ? tt`${Math.round(100 * under / all.length)}% of areas are within budget` : tr("Drag to set your budget");
}
let sliding = 0;
$("budget").oninput = () => { const s = $("budget"); home.budget = +s.value >= +s.max ? null : +s.value; $("most").textContent = home.budget ? tt`up to ${cash(home.budget)}` : tr("any"); cancelAnimationFrame(sliding); sliding = requestAnimationFrame(update); };
$("budget").onchange = () => save();
// Buying and renting each keep their own budget.
document.querySelectorAll("#deal button").forEach(b => b.onclick = () => { if (!!b.dataset.r === home.rent) return; home = { ...home, rent: !home.rent, budget: home.other, other: home.budget }; save(); render(); update(); });
$("rooms").onchange = () => { home.rooms = +$("rooms").value; save(); update(); };
// The comparison opens beside the sidebar, over the map.
function panel(on) { $("side").hidden = !on; $("showcompare").setAttribute("aria-expanded", on); $("showcompare").textContent = on ? tr("Hide comparison") : tr("Compare these areas"); }
$("showcompare").onclick = () => panel($("side").hidden);
$("hidecompare").onclick = () => { panel(false); if (picked == null) $("showcompare").focus(); };
function compare(best, kept) {
  const order = best.map((s, k) => ({ s, k, mine: kept.includes(s.i) })).sort((a, b) => b.mine - a.mine || a.k - b.k);   // saved ones first
  const cols = order.map(o => checks(o.s)), box = $("compare"); box.innerHTML = ""; if (!cols.length) return;
  const table = el("table", "", `<thead><tr><td></td>${order.map(({ s, k, mine }) => `<th scope="col"><button data-i="${s.i}" title="${esc(areaName(s.i))}" aria-label="${tt`Open ${k + 1}, ${esc(areaName(s.i))}`}"><span class="dot ${mine ? "saved" : "rank"}">${k + 1}</span></button><small>${esc(areaName(s.i))}</small></th>`).join("")}</tr></thead><tbody>` +
    cols[0].map((c, r) => {
      const row = cols.map(x => x[r]), nums = row.map(x => x.num).filter(n => n != null), top = Math.min(...nums), differs = nums.some(n => n !== top);
      return `<tr><th scope="row">${esc(c.label)}<small>${c.want}</small></th>${row.map(x => `<td class="${x.over ? "over" : ""} ${differs && x.num === top ? "best" : ""}">${x.text}${x.over && x.gap ? `<small>${x.gap}</small>` : ""}</td>`).join("")}</tr>`;
    }).join("") + "</tbody>");
  table.querySelectorAll("button").forEach(b => b.onclick = () => open(+b.dataset.i, true)); box.append(table);
}

// ---------------------------------------------------------------- one area
function close() { picked = null; tinted = null; turn++; ring.clearLayers(); drawn.clearLayers(); $("area").hidden = true; $("home").hidden = false; paint(); }
function drawTrip(steps, group, strong) {
  for (const x of steps) {
    if (x.type === "walk") { L.polyline(x.path, { color: "#1c2430", weight: 4, dashArray: "2 8", opacity: strong ? 1 : .6 }).bindTooltip(x.car ? tr("Car (straight line)") : tr("Walk")).addTo(group); continue; }
    L.polyline(x.path, { color: "#fff", weight: strong ? 10 : 7, opacity: .9, interactive: false }).addTo(group);
    L.polyline(x.path, { color: colour(x), weight: strong ? 6 : 4 }).bindTooltip(tt`${kind(x)[0]} ${esc(x.line)} towards ${esc(x.head)}`, { sticky: true }).addTo(group);
    for (const [p, n] of [[x.path[0], x.from], [x.path.at(-1), x.to]]) L.circleMarker(p, { radius: 5, color: colour(x), weight: 3, fillColor: "#fff", fillOpacity: 1 }).bindTooltip(esc(n)).addTo(group);
  }
}
async function open(i, move) {
  if (editing && picked !== i) shut(); picked = i; if (move) panel(false); const me = ++turn, live = () => me === turn, s = look(i), at = [grid.lat[i], grid.lon[i]], box = $("area");
  ring.clearLayers(); drawn.clearLayers(); tinted = null; paint();
  L.circleMarker(grid.spot[i], { radius: 9, color: "#fff", weight: 3, fillColor: "#1c2430", fillOpacity: 1, interactive: false }).addTo(ring);
  if (move) map.setView(at, Math.max(map.getZoom(), 13), { animate: false });
  $("home").hidden = true; box.hidden = false; box.innerHTML = "";
  const back = el("button", "", tr("Back to all areas")); back.onclick = close;
  const here = p => cell(p) === i, keep = el("button", "", saved.some(here) ? tr("Remove from saved") : tr("Save to compare")), bar = el("div", "top"); bar.append(back, keep); box.append(bar);
  keep.onclick = () => { if (saved.some(here)) saved = saved.filter(p => !here(p)); else saved.push({ lat: at[0], lng: at[1], filters: filters() }); save(); update(); if (saved.some(here)) panel(true); };
  const center = () => map.stop().setView(at, 15);
  const title = el("h1"), name = el("button", "name", esc(areaName(i))); name.title = tr("Center the map here"); title.append(name);
  name.onclick = () => { focus = null; show(); center(); };
  box.append(title);
  const mine = saved.find(here);
  if (mine && (!mine.filters || !same(mine.filters))) {
    const k = el("div", "kept", mine.filters ? tt`Saved with other filters: ${esc(describe(mine.filters))}.` : tr("Saved without filters."));
    const now = el("button", "link", tr("Save my current filters with it")); now.onclick = () => { mine.filters = filters(); save(); update(); };
    if (mine.filters) { const go = el("button", "link", tr("Use those filters")); go.onclick = () => useFilters(mine.filters, tr("Switched to the saved filters.")); k.append(go); }
    k.append(now); box.append(k);
  }
  box.parentElement.scrollTop = 0; if (move && phone.matches) scrollTo(0, 0);

  const body = showScore(box, s, k => { focus = null; part = part === k ? null : k; sections(); show(); center(); });
  let part = null;
  const sections = () => { for (const k in body) { body[k].hidden = part !== k; body[k].previousElementSibling.setAttribute("aria-expanded", part === k); } };
  // Trips: one row each; click for the steps.
  const trips = [], rows = []; let focus = null;
  const show = () => {
    drawn.clearLayers(); if (tinted) { tinted = null; paint(); } box.querySelectorAll(".lines button,.around button,.env button,#blocks").forEach(b => b.setAttribute("aria-pressed", false)); $("found")?.remove();
    if (part == null || part === "travel") trips.forEach((t, k) => { if (t && (focus == null || focus === k)) drawTrip(t.steps, drawn, focus === k); });
    rows.forEach((r, k) => { r.lastChild.hidden = focus !== k; r.firstChild.setAttribute("aria-expanded", focus === k); });
  };
  const fit = pts => pts.length && map.stop().fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 16 });
  const row = (x, right, sub) => {
    const k = rows.length, d = el("div", "dest"), b = el("button", "", `<span class="grow"><b>${esc(x.name)}</b><small>${sub}</small></span><span class="hours ${x.over ? "over" : ""}">${right}${x.over ? `<small>${tt`${Math.round(x.min) - x.limit} over`}</small>` : ""}</span>`), steps = el("ol", "steps");
    steps.hidden = true; d.append(b, steps); rows.push(d); body.travel.append(d);
    b.onclick = () => { focus = focus === k ? null : k; show(); if (focus == null) center(); else if (trips[k]) fit(trips[k].steps.flatMap(q => q.path)); };
    return { k, steps, sub: b.querySelector("small") };
  };
  const onFoot = (k, a, b) => post("walk", { homeLat: a[0], homeLon: a[1], lat: b[0], lon: b[1] }).then(path => { if (!live()) return; trips[k].steps[0].path = path; if (focus === k) { show(); fit(path); } }).catch(() => {});
  const jobs = places.map((p, n) => {
    const leg = s.legs[n], r = row(leg, `${whole(leg.min)} min`, leg.mode === "transit" ? tr("Finding the route…") : MODE[leg.mode]), to = [p.lat, p.lon];
    if (leg.mode !== "transit") { trips[r.k] = { steps: [{ type: "walk", car: leg.mode === "car", path: leg.mode === "car" ? [at, to] : [] }] }; r.steps.innerHTML = `<li>${leg.mode === "car" ? tt`About ${whole(leg.min)} min by car in traffic, with parking` : tt`About ${whole(leg.min)} min on foot`}</li>`; return leg.mode === "walk" ? onFoot(r.k, at, to) : null; }
    return post("journeys", { homeLat: at[0], homeLon: at[1], lat: p.lat, lon: p.lon, arrive: p.arrive }).then(opts => {
      if (!live()) return; if (!opts.length) { r.sub.textContent = tr("No route found"); return; }
      const choose = j => {
        const t = trips[r.k] = opts[j], rides = t.steps.filter(x => x.type === "ride");
        r.sub.innerHTML = rides.map(badge).join(" ") || tr("Walk");
        r.steps.innerHTML = t.steps.filter(x => x.type === "ride" || x.sec >= 30).map(x => {
          if (x.type === "walk") return `<li>${x.to ? tt`Walk ${mins(x.sec)} min to ${`<b>${esc(x.to)}</b>`}` : tt`Walk ${mins(x.sec)} min`}</li>`;
          const n = x.lines.reduce((a, l) => a + l.perHour, 0), lines = x.lines.length ? x.lines.slice(0, 5) : [x];
          return `<li>${lines.map(badge).join(" ")} ${tt`towards ${esc(x.head)}`}${n ? tt`, every ${whole(60 / n)} min` : ""}<br>${tt`Get off at ${`<b>${esc(x.to)}</b>`}`} (${x.stops > 1 ? tt`${x.stops} stops` : tt`${x.stops} stop`})</li>`;
        }).join("") + `<li>${tt`Leave at ${clock(t.leave)}, arrive at ${clock(t.arrive)}`}${t.sec - (t.arrive - t.leave) >= 120 ? tt`, ${mins(t.sec - (t.arrive - t.leave))} min early` : ""}</li>`;
        if (opts.length > 1) {
          const li = el("li", "ways", tr("Other ways: "));
          opts.forEach((o, n) => { if (n === j) return; const b = el("button", "", `${o.steps.filter(x => x.type === "ride").map(badge).join(" ")} ${mins(o.sec)} min`); b.onclick = () => { choose(n); show(); }; li.append(b); });
          r.steps.append(li);
        }
      };
      choose(0);
    }).catch(() => { if (live()) r.sub.textContent = tr("Could not load the route"); });
  });
  s.wants.forEach((w, n) => {
    const alt = w.by && near[n].alt, [name, la, lo] = alt ? alt.item : [near[n].items[near[n].who[i]][0], ...near[n].at[i]], r = row(w, `${whole(w.min)} min`, `${tt`${dist(w.km)} on foot`}${alt ? tt` from ${esc(w.by)}` : ""}`);
    trips[r.k] = { steps: [{ type: "walk", path: [] }] }; r.steps.innerHTML = `<li>${tt`Nearest: ${`<b>${esc(name || w.name)}</b>`}`}</li>`;
    jobs.push(onFoot(r.k, alt ? alt.at : at, [la, lo]));
  });
  show();
  await Promise.all(jobs); if (!live()) return; if (focus == null) show();

  // Only one thing is on the map at a time: your trips, a line, or a kind of place.
  const only = (b, on) => { const was = b.getAttribute("aria-pressed") === "true"; focus = null; show(); if (was) return center(); drawn.clearLayers(); b.setAttribute("aria-pressed", true); on(); };
  showEnv(body.around, i, only);
  showHomes(body, i, at, live, only, fit);
  showSources(box);
  let lines = [], cats = null;
  try { [lines, cats] = await Promise.all([post("lines", { lat: at[0], lon: at[1] }), post("nearby", { lat: at[0], lon: at[1] })]); } catch {}
  if (!live()) return;
  if (!cats) body.needs.append(el("p", "tip", tr("The shops, schools and parks are missing from this version, so this part is not counted.")));
  if (cats) {
    const g = el("div", "around"); body.needs.append(el("p", "tip", tt`Places within a ${grid.nearbyMin} min walk. Click one to see them on the map.`), g);
    for (const [label, ...ids] of AROUND) {
      const got = cats.filter(c => ids.includes(c.id)), count = got.reduce((a, c) => a + c.count, 0), first = Math.min(...got.flatMap(c => c.items.map(x => x.min)));
      const items = got.flatMap(c => c.items).filter(x => !count || x.min <= grid.nearbyMin).sort((a, b) => a.min - b.min);
      const b = el("button", count ? "" : "none", `<span>${label}</span><small>${count || (isFinite(first) ? `${first} min` : tr("none"))}</small>`);
      b.disabled = !items.length; g.append(b);
      b.onclick = () => only(b, () => {
        const list = count ? items : items.slice(0, 1);
        list.forEach(x => L.circleMarker([x.lat, x.lon], { radius: 8, color: "#fff", weight: 2, fillColor: "#6b2fa0", fillOpacity: 1 }).bindTooltip(`${esc(x.name || label)}, ${x.min} min`).addTo(drawn));
        const p = el("p", "", tt`Closest: ${list.slice(0, 3).map(x => `${esc(x.name || tr("unnamed"))} (${x.min} min)`).join(", ")}`); p.id = "found"; g.after(p); fit([at, ...list.map(x => [x.lat, x.lon])]);
      });
    }
  }
  if (lines.length) {
    const g = el("div", "lines"); if (!grid.streets) body.travel.append(el("p", "tip over", tr("Walks are straight-line estimates, because the street data is missing.")));
    body.travel.append(el("p", "tip", tr("Lines within a 10 min walk. Click one to see its route.")), g);
    for (const l of lines) {
      const b = el("button", "line", esc(l.line)); b.style.cssText = `background:${colour(l)};color:${ink(colour(l))}`; b.title = `${kind(l)[0]} ${l.line}`; g.append(b);
      b.onclick = () => only(b, async () => {
        const p = el("p", "", tt`${kind(l)[0]} ${esc(l.line)} to ${l.heads.map(esc).join(tr(" or "))}, every ${whole(60 / l.perHour)} min. Stop: ${esc(l.stop)}, ${l.min} min away.`); p.id = "found"; g.after(p);
        const full = await post("line", { id: l.id }); if (!live() || b.getAttribute("aria-pressed") !== "true") return;
        full.ways.forEach(w => { L.polyline(w.path, { color: "#fff", weight: 9, interactive: false }).addTo(drawn); L.polyline(w.path, { color: colour(l), weight: 5 }).addTo(drawn); });
        full.ways.forEach(w => w.stops.forEach(([n, la, lo]) => L.circleMarker([la, lo], { radius: 4, color: colour(l), weight: 2, fillColor: "#fff", fillOpacity: 1 }).bindTooltip(esc(n)).addTo(drawn)));
        fit(full.ways.flatMap(w => w.path));
      });
    }
  }
}

// Air, noise, buildings, trees, traffic. Clicking one colours the whole city by it.
let tinted = null;
function showEnv(box, i, only) {
  const words = { air: v => tt`NO₂ ${v.toFixed(0)}, PM2.5 ${grid.pm25[i]?.toFixed(0) ?? "?"} µg/m³`, noise: v => tt`About ${v}% of the area under 55 dB`, density: v => tt`${v}% built on`, trees: v => grid.trees ? tt`${v}% tree cover` : tt`${v}% green space`, road: v => v >= 600 ? tr("Main road over 600 m away") : tt`Main road ${envText("road", v)} away` };
  const short = { air: tr("Air"), noise: tr("Noise"), density: tr("Buildings"), trees: tr("Trees"), road: tr("Traffic") }, keys = Object.keys(ENV).filter(k => grid.rank[k]); if (!keys.length) return;
  const g = el("div", "env"); box.append(el("p", "tip", tr("Compared with the rest of the city. Click one to colour the map by it.")), g);
  for (const k of keys) {
    const v = ENV[k].value(grid)[i], rank = grid.rank[k][i], word = rank == null ? tr("No data") : [tr("Among the worst"), tr("Worse than most"), tr("Average"), tr("Better than most"), tr("Among the best")][Math.min(4, Math.floor(rank * 5))];
    const b = el("button", "", `<span class="grow"><b>${short[k]}</b><small>${v == null ? "" : words[k](v)}</small></span><span class="word">${word}</span>${rank == null ? "" : `<i class="bar"><i style="width:${Math.max(3, 100 * rank)}%;background:${shade(1 - rank)}"></i></i>`}`);
    g.append(b); b.onclick = () => only(b, () => { tinted = k; paint(); map.setZoom(12); });
  }
}

const blockMap = (lat, lon, zoom) => `https://hartablocurilor.ro/#m=risc&c=${lat.toFixed(5)},${lon.toFixed(5)}&z=${zoom}`;
const highRisk = h => h.risk === "RS1" || h.risk === "RS2";
const fitsHome = h => (!home.floors || h.up != null && h.up >= [2, 5, 9][home.floors - 1] && h.up <= [4, 8, 99][home.floors - 1]) && (!home.after || h.year > home.after);
function houseDot(h) {
  const fits = fitsHome(h), bad = highRisk(h), lines = [`<b>${esc(h.address)}</b>`,
    (h.year ? `${tt`Built ${h.year}`}${h.from ? ` (${esc(tr(h.from))})` : ""}` : h.clash ? tt`Built ${esc(h.clash.replace(" or ", tr(" or ")))}, sources disagree` : tr("Year unknown")) + (h.floors ? `, ${esc(h.floors)}` : ""),
    h.eur && tt`For sale within 300 m: about ${euro(h.eur)}/m²`, h.risk && tt`Seismic risk: ${esc(RISK[h.risk] || h.risk)}`, h.sure === false && tr("Its place on the map is approximate"),
    `<a href="${esc(h.url || blockMap(h.lat, h.lon, 18))}" target="_blank" rel="noopener">${tr("See it on hartablocurilor.ro")}</a>`];
  return L.circleMarker([h.lat, h.lon], { radius: 7, bubblingMouseEvents: false, color: bad ? "#c00000" : "#fff", weight: bad ? 4 : 1.5, fillColor: ageColour(h.year), fillOpacity: fits ? 1 : .2, opacity: fits ? 1 : .3 }).bindPopup(lines.filter(Boolean).join("<br>"));
}

// ---------------------------------------------------------------- all buildings: numbers from afar, dots from close by
let blocks = null, showing = false;
const DOTS_FROM = 16, GROUP_PX = 76;
function drawBlocks() {
  if (!showing || !blocks) return; const zoom = map.getZoom(), view = map.getBounds().pad(.15), seen = blocks.filter(h => fitsHome(h) && view.contains([h.lat, h.lon]));
  blockDots.clearLayers(); if (zoom >= DOTS_FROM) { seen.forEach(h => houseDot(h).addTo(blockDots)); return; }
  const groups = new Map();
  for (const h of seen) {
    const p = map.project([h.lat, h.lon], zoom), k = `${Math.floor(p.x / GROUP_PX)},${Math.floor(p.y / GROUP_PX)}`; let g = groups.get(k); if (!g) groups.set(k, g = { n: 0, x: 0, y: 0, ages: [0, 0, 0, 0], bad: 0 });
    g.n++; g.x += p.x; g.y += p.y; g.ages[!h.year ? 3 : h.year <= 1977 ? 0 : h.year <= 1990 ? 1 : 2]++; g.bad += highRisk(h);
  }
  for (const g of groups.values()) {
    let from = 0; const parts = g.ages.map((n, k) => { const a = from; from += 360 * n / g.n; return `${k < 3 ? AGES[k][1] : NOYEAR} ${a}deg ${from}deg`; }), size = g.n < 10 ? 30 : g.n < 100 ? 38 : 46, at = map.unproject([g.x / g.n, g.y / g.n], zoom);
    const label = `${g.n > 1 ? tt`${g.n} buildings` : tt`${g.n} building`}${g.bad ? tt`, ${g.bad} with high seismic risk` : ""}`;
    L.marker(at, { title: label, alt: label, icon: L.divIcon({ className: "group", iconSize: [size, size], html: `<i style="background:conic-gradient(${parts})"><b>${g.n}</b></i>${g.bad ? `<em>${g.bad}</em>` : ""}` }) })
      .on("click", () => map.setView(at, Math.min(DOTS_FROM, zoom + 2))).addTo(blockDots);
  }
}
$("allblocks").onclick = async () => {
  showing = !showing; const b = $("allblocks"); b.setAttribute("aria-pressed", showing); b.textContent = showing ? tr("Hide buildings") : tr("Show all buildings"); $("blockkey").hidden = !showing;
  if (!showing) blockDots.clearLayers(); else { blocks ??= (await post("buildings")) || []; drawBlocks(); }
  $("blockkey").innerHTML = AGES.map(([w, c]) => `<span style="--c:${c}">${w}</span>`).join("") + `<span style="--c:${NOYEAR}">${tr("year unknown")}</span><span style="--c:#c00000">${tr("red number or ring: high seismic risk")}</span><p>${tr("What is this?")} ${info("blocks")}</p>`; paint();
};
map.on("moveend", drawBlocks);

function showHomes(body, i, at, live, only, fit) {
  const ages = grid.built?.[i], known = ages ? ages[0] + ages[1] + ages[2] : 0, high = grid.heights?.[i], sum = high ? high[0] + high[1] + high[2] : 0;
  const list = rows => el("dl", "facts", rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")), price = home.rent ? grid.rent[i] : grid.price[i];
  if (price && home.rent) body.money.append(list([[rooms(home.rooms), `~${cash(costOf(i))}`], [tr("Per m²"), `~${tt`${LANG === "ro" ? `${one(price)} €` : `€${one(price)}`}/month`}`], ...(home.budget ? [[tr("Your budget"), cash(home.budget)]] : [])]),
    el("p", "tip", `${tt`${home.rooms === 2 && grid.rentTwo[i] ? tr("Middle asking rent") : tt`Estimate for ${ROOM_M2[home.rooms]} m², from the middle asking rent`} ${esc(zoneText(grid.rentZone[i]))}. About half of the listings cost less.`} ${tr("Bills usually come on top.")}`));
  else if (price) body.money.append(list([[rooms(home.rooms), `~${cash(costOf(i))}`], [tr("Per m²"), `~${euro(price)}`], ...(home.budget ? [[tr("Your budget"), thousands(home.budget)]] : [])]),
    el("p", "tip", tt`${home.rooms === 2 && grid.two[i] ? tr("Middle asking price") : tt`Estimate for ${ROOM_M2[home.rooms]} m², from the middle asking price`} ${esc(zoneText(grid.priceZone[i]))}. About half of the listings cost less.`));
  else body.money.append(el("p", "tip", tr("No price data for this area.")));
  const box = body.building, rows = [];
  if (sum) { const k = high.indexOf(Math.max(...high)); rows.push([tr("Height"), tt`Mostly ${HEIGHTS[k]}`]); }
  if (grid.risky) rows.push([tr("High seismic risk"), grid.risky[i] ? tt`${grid.risky[i]} known` : tr("None listed")]);
  if (rows.length) box.append(list(rows));
  if (known) box.append(el("div", "ages", ages.map((n, k) => n ? `<i style="flex:${n};background:${AGES[k][1]}"></i>` : "").join("")),
    el("div", "key", ages.map((n, k) => n ? `<span style="--c:${AGES[k][1]}">${AGES[k][0]}: ${n}</span>` : "").join("")));
  if (!ages && !sum) { box.append(el("p", "tip", tr("No building data for this area."))); return; }
  const b = el("button", "", tr("Show buildings")); b.id = "blocks"; box.append(b);
  b.onclick = () => only(b, async () => {
    const list = (await post("homes", { lat: at[0], lon: at[1] })).buildings; if (!live() || b.getAttribute("aria-pressed") !== "true") return;
    list.forEach(h => houseDot(h).addTo(drawn));
    const p = el("p", "", list.length ? tr("Click a dot for its details. A red ring means high seismic risk, grey means the year is unknown.") + (home.floors || home.after ? tr(" Faded ones don't match your filters, or we don't know.") : "") : tr("No known buildings here.")); p.id = "found"; b.after(p);
    fit([at, ...list.map(h => [h.lat, h.lon])]);
  });
  box.append(el("p", "tip", `${tr("This list has mistakes and gaps. Use it to compare areas, not to judge one block: before buying, check its year in the building's papers and ask for the seismic report.")} <a href="${blockMap(...at, 16)}" target="_blank" rel="noopener">${tr("See this area on hartablocurilor.ro")}</a>.`));
}

// ---------------------------------------------------------------- what matters to you
const loadPlace = p => post("times", { lat: p.lat, lon: p.lon, arrive: p.arrive });
// The settings of a place open on the map, at its point. Other settings open right under what you clicked.
const card = L.popup({ className: "placecard", closeButton: false, closeOnClick: false, autoClose: false, minWidth: 270, maxWidth: 270, offset: [0, -10], autoPanPadding: [16, 16] });
const LOCK = open => `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" fill="currentColor"/><path d="${open ? "M8 11V7a4 4 0 0 1 7.6-1.7" : "M8 11V7a4 4 0 0 1 8 0v4"}"/></svg>`;
const shut = () => { editing = null; render(); };
function cardTop(x, place) {
  const top = el("div", "cardtop", place ? moving === x ? `<b>${tr("Drag the point")}</b>` : `<input class="name" type="text" aria-label="${tr("Name")}" data-f="name" value="${esc(x.name)}">` : `<b>${x.label ? esc(x.label) : `${tr("The home")} ${info("home")}`}</b>`);
  if (place) {
    const free = moving === x, b = el("button", "lock", LOCK(free)); b.title = free ? tr("Lock it here") : tr("Unlock to move it"); b.setAttribute("aria-label", b.title); b.setAttribute("aria-pressed", free);
    b.onclick = () => { moving = free ? null : x; render(); }; top.append(b);
  }
  const no = el("button", "x", "×"); no.title = tr("Close"); no.setAttribute("aria-label", tr("Close")); no.onclick = shut; top.append(no); return top;
}
phone.addEventListener("change", () => grid && render());
$("fold").onclick = () => $("fold").setAttribute("aria-expanded", $("home").classList.toggle("unfolded"));
function render() {
  let onMap = null, inList = null; const old = document.activeElement, last = old?.closest?.(".edit") && ["f", "h", "e", "m"].map(k => old.dataset[k] && `.edit [data-${k}="${old.dataset[k]}"]`).find(Boolean);
  const chips = el("div", "chips"); if (moving !== editing) moving = null; $("mine").innerHTML = ""; $("mine").append(chips); pins.clearLayers(); wishDots.clearLayers();
  const done = () => { save(); render(); update(); };
  const item = (x, dot, title, sub, form) => {
    const b = el("button", "", `${dot}<span>${esc(title)}</span><small>${sub}</small>`); const c = chip(b, title, () => { const [list, data] = places.includes(x) ? [places, times] : [wishes, near], k = list.indexOf(x); list.splice(k, 1); data.splice(k, 1); }); chips.append(c);
    b.setAttribute("aria-expanded", editing === x); b.onclick = () => { editing = editing === x ? null : x; render(); };
    if (editing !== x) return;
    const place = places.includes(x), f = el("div", "edit", form); f.prepend(cardTop(x, place)); if (place) { f.classList.toggle("free", moving === x); onMap = [x, f]; } else inList = [c, f];
    f.querySelectorAll("[data-m]").forEach(m => m.onclick = () => { const on = !x.modes[m.dataset.m]; if (!on && Object.values(x.modes).filter(Boolean).length === 1) return; x.modes[m.dataset.m] = on; done(); });
    f.onchange = async e => {
      const i = e.target, k = i.dataset.f;
      if (k !== "alt" && (i.value === "" || !i.checkValidity())) { i.value = x[k]; return; }
      if (k === "arrive") { try { const r = await loadPlace({ ...x, arrive: i.value }), n = places.indexOf(x); if (n < 0) return; x.arrive = i.value; times[n] = r; } catch (err) { return say(err.message); } }
      else x[k] = i.type === "checkbox" ? i.checked : i.type === "number" ? +i.value : k === "alt" || k === "per" ? i.value : i.value.trim() || x[k];
      often7(x);
      done();
    };
  };
  const often = x => `<label>${tr("How often")} <span class="pair"><input type="number" min="0" max="60" step="0.5" data-f="n" aria-label="${tr("Times")}" value="${x.n}"><select data-f="per" aria-label="${tr("Per")}">${Object.keys(PER).map(p => `<option value="${p}" ${x.per === p ? "selected" : ""}>${tr(`a ${p}`)}</option>`).join("")}</select></span></label>`, short = x => ({ week: tt`${x.n}/week`, month: tt`${x.n}/month`, year: tt`${x.n}/year` })[x.per];
  places.forEach((p, k) => {
    item(p, `<span class="dot">${k + 1}</span>`, p.name, short(p),
      `${often(p)}<label><span>${tr("Arrive by")} ${info("arrive")}</span><input type="time" data-f="arrive" value="${esc(p.arrive)}"></label><label><span>${tr("Longest trip, min")} ${info("trip")}</span><input type="number" min="5" max="120" data-f="limit" value="${p.limit}"></label>
       <div class="modes">${Object.keys(MODE).map(m => `<button data-m="${m}" aria-pressed="${!!p.modes[m]}">${MODE[m]}</button>`).join("")}</div>`);
    // A place stays put. It can be dragged once, after "Move on map", and that can be undone.
    const loose = moving === p;
    pin([p.lat, p.lon], loose ? "loose" : "", k + 1, loose ? tt`Drag ${p.name} to its new spot` : p.name, { draggable: loose, zIndexOffset: loose ? 2000 : 1000 }).on("click", () => { if (moving) return; editing = editing === p ? null : p; render(); }).on("dragstart", () => card.remove()).on("dragend", async e => {
      const q = e.target.getLatLng(), old = filters(); moving = null; say(tr("Calculating travel times…"));
      try { const r = await loadPlace({ ...p, lat: q.lat, lon: q.lng }), at = places.indexOf(p); if (at < 0) return; p.lat = q.lat; p.lon = q.lng; times[at] = r; done(); offerUndo(tt`${p.name} moved.`, old); } catch (x) { render(); say(x.message); }
    }).addTo(pins);
  });
  wishes.forEach((w, k) => {
    item(w, `<span class="dot near"></span>`, w.label, w.must ? tt`must, ${w.limit} min` : `${w.limit} min`,
      `${often(w)}<label><span>${tr("Longest walk, min")} ${info("walk")}</span><input type="number" min="1" max="60" data-f="limit" value="${w.limit}"></label><label><span>${tr("Must have")} ${info("must")}</span><input type="checkbox" data-f="must" ${w.must ? "checked" : ""}></label>` +
      (places.length ? `<label><span>${tr("Near")} ${info("near")}</span><select data-f="alt"><option value="">${tr("home")}</option>${places.map(p => `<option value="${p.id}" ${w.alt === p.id ? "selected" : ""}>${tt`home or ${esc(p.name)}`}</option>`).join("")}</select></label>` : ""));
    near[k].items.slice(0, 500).forEach(([n, la, lo]) => L.circleMarker([la, lo], { radius: 5, color: "#fff", weight: 1.5, fillColor: "#6b2fa0", fillOpacity: 1 }).bindTooltip(esc(n || w.label)).addTo(wishDots));
  });
  if (places.length || wishes.length) inList = renderHome(chips) || inList;
  const sheet = $("sheet"), inSheet = phone.matches && (onMap || inList); sheet.replaceChildren(...(inSheet ? [inSheet[1]] : [])); sheet.hidden = !inSheet;
  document.body.classList.toggle("sheeted", !!inSheet); if (inSheet && onMap) map.panInside([onMap[0].lat, onMap[0].lon], { padding: [40, 40] });
  if (inList && !inSheet) { const [c, f] = inList, row = [...chips.children].filter(o => o.offsetTop === c.offsetTop); row[row.length - 1].after(f); }
  if (onMap && !inSheet) card.setLatLng([onMap[0].lat, onMap[0].lon]).setContent(onMap[1]).openOn(map); else card.remove();
  if (last) document.querySelector(last)?.focus({ preventScroll: true });
}
function renderHome(chips) {
  if (!grid.priceDate && !grid.built && !grid.green && !grid.heights) return;
  const n = [home.floors, home.after, ...home.env].filter(Boolean).length;
  const b = el("button", "", `<span class="dot house"></span><span>${tr("The home")}</span><small>${n ? n > 1 ? tt`${n} wishes` : tt`${n} wish` : tr("height, air, noise…")}</small>`); const c = chip(b, tr("Home wishes"), n && (() => { home = { ...home, floors: 0, after: 0, env: [] }; })); chips.append(c);
  b.setAttribute("aria-expanded", editing === "home"); b.onclick = () => { editing = editing === "home" ? null : "home"; render(); };
  if (editing !== "home") return;
  const f = el("div", "edit", `<label>${tr("Block height, mostly")} <select data-h="floors"><option value="0">${tr("any")}</option>${HEIGHTS.map((h, k) => `<option value="${k + 1}" ${home.floors === k + 1 ? "selected" : ""}>${h}</option>`).join("")}</select></label>
    <label>${tr("Mostly built after")} <select data-h="after"><option value="0">${tr("any year")}</option>${[1977, 1990].map(y => `<option ${home.after === y ? "selected" : ""}>${y}</option>`).join("")}</select></label><p class="ask">${tr("Prefer areas with")}</p><div class="envs">${Object.keys(ENV).filter(k => grid.rank[k]).map(k => `<button data-e="${k}" aria-pressed="${home.env.includes(k)}">${tr(ENV[k].label)}</button>`).join("")}</div>`); f.prepend(cardTop({}, false));
  f.querySelectorAll("[data-e]").forEach(b => b.onclick = () => { const k = b.dataset.e; home.env = Object.keys(ENV).filter(x => home.env.includes(x) !== (x === k)); save(); render(); update(); });
  f.onchange = e => { const i = e.target, k = i.dataset.h; if (!i.checkValidity()) return; home[k] = +i.value; save(); render(); update(); };
  return [c, f];
}
// Found by search: the map goes there and says its name for a moment.
const spot = L.tooltip({ direction: "top", offset: [0, -16], className: "spot" });
let spotOff = 0;
function pointTo(lat, lon, name) {
  map.stop().setView([lat, lon], Math.max(map.getZoom(), 15)); spot.setLatLng([lat, lon]).setContent(`<b>${esc(name)}</b>`).addTo(map);
  clearTimeout(spotOff); spotOff = setTimeout(() => spot.remove(), 5000);
}
async function addPlace(lat, lon, name) {
  if (busy) return; busy = true; mode(false); if (name) pointTo(lat, lon, name); say(tr("Calculating travel times…"));
  const p = { id: newId(), name: name || (places.length ? tt`Place ${places.length + 1}` : tr("Work")), lat, lon, n: places.length ? 1 : 5, per: "week", days: places.length ? 1 : 5, limit: 35, arrive: places.length ? "18:00" : "09:00", modes: { transit: true, walk: true, car: false } };
  try { const t = await loadPlace(p); places.push(p); times.push(t); editing = name ? null : p; save(); render(); update(); } catch (x) { say(x.message); } finally { busy = false; }
}
// "Any pharmacy": found by its Romanian and its English name, shown in the language of the page.
const kindName = key => { const c = key.startsWith("cat:") && grid.engine.cats.find(c => "cat:" + c[0] === key); return c ? tr(c[1]) : ""; };
const plain = s => s.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").trim();
const kindsFor = text => plain(text).length < 3 ? [] : grid.engine.cats.filter(([id]) => ` ${RO_KINDS[id] || ""}`.includes(` ${plain(text)}`)).map(([id, label]) => ({ key: "cat:" + id, label: tr(label) }));
const newId = () => Math.random().toString(36).slice(2, 10);
async function addWish(g) {
  if (wishes.some(w => w.key === g.key)) return say(tt`${g.label} is already on your list.`);
  try { const n = await post("nearest", { key: g.key }); if (!n) throw Error(tr("None found.")); wishes.push({ key: g.key, label: g.label, n: 2, per: "week", days: 2, limit: 10, must: false, alt: g.key === "cat:gym" && places[0]?.id || "" }); near.push(n); save(); render(); update(); } catch (x) { say(x.message); }
}
function mode(on) { adding = on; $("map").classList.toggle("adding", on); $("add").textContent = on ? tr("Cancel") : tr("Pick on map"); if (on) say(tr("Click the spot on the map.")); else if ($("status").textContent === tr("Click the spot on the map.")) say(""); }
$("add").onclick = () => mode(!adding);

// ---------------------------------------------------------------- search
let typed = 0;
$("q").onfocus = () => { if (grid) post("addresses", { q: "" }).catch(() => {}); };      // load the streets before the first letter
$("q").oninput = () => { const me = ++typed; setTimeout(async () => {
  if (me !== typed) return; const text = $("q").value.trim(), box = $("hits"); if (text.length < 2) { box.hidden = true; return; }
  const [r, a] = await Promise.all([post("search", { q: text }).catch(() => null), post("addresses", { q: text }).catch(() => null)]); if (me !== typed) return;
  box.innerHTML = ""; box.hidden = false;
  const add = (title, small, go) => { const b = el("button", "", `<b>${title}</b><small>${small}</small>`); b.onclick = () => { typed++; box.hidden = true; $("q").value = ""; go(); }; box.append(b); };
  const streets = list => list.forEach(x => {
    const title = x.number ? `${x.street} ${x.number}` : x.street, where = x.area ? `, ${x.area}` : "";
    const small = { exact: `${tr("Address")}${where}${x.rough ? tr(", approximate place") : ""}`, near: tt`Closest we have to number ${x.asked}` + where, middle: tt`Middle of the street, number ${x.asked} is not on the map` + where, street: x.empty ? tt`Street${where}, its middle` : tt`Street${where}. Add a number` }[x.kind];
    add(esc(title), esc(small), () => { if (x.kind !== "street" || x.empty) return addPlace(x.lat, x.lon, title); $("q").value = `${x.street} `; $("q").focus(); });
  });
  if (a?.typed) streets(a.items);
  const groups = [...kindsFor(text), ...(r?.groups || []).map(g => ({ ...g, label: kindName(g.key) || g.label }))].filter((g, k, all) => all.findIndex(o => o.key === g.key) === k).slice(0, 3);
  groups.forEach(g => add(tt`Any ${esc(g.label)}`, tr("Have one near home"), () => addWish(g)));
  r?.places.slice(0, groups.length ? 3 : 6).forEach(p => add(esc(p.name), esc([tr(p.what), p.street || areaName(cell({ lat: p.lat, lng: p.lon }))].filter(Boolean).join(", ")), () => addPlace(p.lat, p.lon, p.name)));
  if (a && !a.typed) streets(a.items.slice(0, 3));
  if (!box.children.length) box.innerHTML = `<p>${r || a ? tr("Nothing found. Try “Pick on map”.") : tr("The shops and places are missing from this version, so search is off. You can still use “Pick on map”.")}</p>`;
}, 200); };
document.addEventListener("click", e => { if (!e.target.closest(".search")) $("hits").hidden = true; });
document.addEventListener("keydown", e => { if (e.key !== "Escape") return; if (!$("hits").hidden) $("hits").hidden = true; else if (moving) { moving = null; render(); } else if (editing) shut(); else if (adding) mode(false); else if (!$("side").hidden) panel(false); else if (picked != null) close(); });

// ---------------------------------------------------------------- map
const cell = p => cellAt.get(`${Math.round((p.lat - grid.lat0) / grid.dLat)},${Math.round((p.lng - grid.lon0) / grid.dLon)}`);
map.on("click", e => { if (!grid) return; if (places.includes(editing)) { if (!moving) shut(); return; } if (adding || !showing && !places.length && !wishes.length) return addPlace(e.latlng.lat, e.latlng.lng); const i = cell(e.latlng); if (i != null && !grid.empty?.[i] && look(i)) open(i); });
const tip = L.tooltip({ direction: "top", offset: [0, -8] });
map.on("mousemove", e => { const i = grid && cell(e.latlng), s = scores[i]; if (!s || adding || showing || picked != null) return tip.remove(); tip.setLatLng(e.latlng).setContent(`<b>${esc(areaName(i))}</b>, ${tt`${Math.round(s.live.total)} of 100`}`).addTo(map); });
map.on("mouseout", () => tip.remove());
(async () => {
  try {
    grid = await post("grid"); grid.lat0 = grid.lat[0]; grid.lon0 = grid.lon[0]; rankEnv(grid);
    const [s, w, n, e] = grid.engine.bbox, city = L.latLngBounds([s, w], [n, e]);          // there is no data outside the city, so the map stays on it
    const hold = () => map.setMinZoom(Math.max(9, map.getBoundsZoom(city))); hold(); map.on("resize", hold); map.setMaxBounds(city.pad(.2)); map.options.maxBoundsViscosity = 1;
    grid.lat.forEach((a, i) => cellAt.set(`${Math.round((a - grid.lat0) / grid.dLat)},${Math.round((grid.lon[i] - grid.lon0) / grid.dLon)}`, i));
    rects = grid.lat.map((a, i) => L.rectangle([[a - grid.dLat / 2, grid.lon[i] - grid.dLon / 2], [a + grid.dLat / 2, grid.lon[i] + grid.dLon / 2]], { stroke: false, fillOpacity: 0, interactive: false }).addTo(heat));
    const P = read(KEY), W = read(WKEY);
    const T = await Promise.all(P.map(loadPlace)), N = await Promise.all(W.map(w => post("nearest", { key: w.key })));
    P.forEach(p => p.id ||= newId()); [...P, ...W].forEach(often7); const relabel = list => list.forEach(w => w.label = kindName(w.key) || w.label); relabel(W); saved = read(SKEY); saved.forEach(p => { if (p.filters) { p.filters.home = tidy(p.filters.home); relabel(p.filters.wishes); } }); try { home = tidy(JSON.parse(localStorage.getItem(HKEY)) || {}); } catch {}
    if (!home.rooms) { home.rooms = 2; if (home.price) home.budget = home.price * ROOM_M2[2]; } home.price = null;
    places = P; times = T; wishes = W.filter((_, k) => N[k]); parked = W.filter((_, k) => !N[k]); near = N.filter(Boolean);
    if (grid.missing?.length) { $("missing").hidden = false; $("missing").textContent = tt`Missing in this version: ${grid.missing.map(tr).join(", ")}. Results are less reliable.`; }
    $("about").append(el("p", "", tr("Estimates from open data, to compare areas. Not advice about a home."))); showSources($("about"));
    $("allblocks").hidden = !grid.built && !grid.heights; render(); update(); loaded();
  } catch (x) { loaded(true); say(tt`Could not load: ${x.message}`); }
})();
