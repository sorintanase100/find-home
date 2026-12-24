// Every text of the page has a Romanian version, with the same values in it.  node tests/test_lang.js
const fs = require("fs"), path = require("path"), assert = require("assert"), site = f => fs.readFileSync(path.join(__dirname, "../site", f), "utf8");
const lang = site("lang.js"), { RO, RO_KINDS, nr } = new Function(lang.slice(0, lang.indexOf("const LANG =")) + "; return { RO, RO_KINDS, nr };")();
// Read a template from its first backtick; ${...} may hold more templates.
function template(s, i) {
  let key = "", n = 0; const inner = [];
  for (i++; s[i] !== "`"; i++) {
    if (s[i] === "$" && s[i + 1] === "{") { let from = i + 2, depth = 1; for (i += 2; depth; i++) { if (s[i] === "`") i = template(s, i).end - 1; else if (s[i] === '"') { i++; while (s[i] !== '"') i += s[i] === "\\" ? 2 : 1; } else if (s[i] === "{") depth++; else if (s[i] === "}") depth--; } i--; inner.push(s.slice(from, i)); key += `{${n++}}`; }
    else key += s[i];
  }
  return { key, inner, end: i + 1 };
}
const used = new Set();
function scan(s) { for (const m of s.matchAll(/\btt`/g)) used.add(template(s, m.index + 2).key); for (const m of s.matchAll(/\btr\("((?:[^"\\]|\\.)*)"\)/g)) used.add(JSON.parse(`"${m[1]}"`)); }
scan(site("app.js"));
const html = site("index.html").replace(/<script[^>]*>.*?<\/script>/g, ""), body = html.slice(html.indexOf("<body>"));
for (const m of body.matchAll(/>([^<>]+)</g)) if (/\p{L}/u.test(m[1])) used.add(m[1].trim());
for (const m of body.matchAll(/(?:placeholder|aria-label|title)="([^"]+)"/g)) used.add(m[1]);
used.add(/<title>(.*?)<\/title>/.exec(html)[1]); used.delete("Română"); used.delete("RO"); used.delete("EN"); used.delete("×");
const score = site("score.js"); for (const m of score.matchAll(/label: "([^"]+)"/g)) used.add(m[1]); for (const n of ["PARTS = {", "LEVELS = ["]) for (const m of score.slice(score.indexOf(n), score.indexOf(";", score.indexOf(n))).split("COUNTS")[0].matchAll(/"([^"]+)"/g)) used.add(m[1]);
const py = fs.readFileSync(path.join(__dirname, "../build/nearby.py"), "utf8"), cats = [...py.slice(py.indexOf("CATEGORIES = ["), py.indexOf("\n]\n")).matchAll(/\("(\w+)", "([^"]+)"/g)]; cats.forEach(m => used.add(m[2])); assert.ok(cats.length > 10);
for (const m of py.slice(py.indexOf("kinds = ["), py.indexOf("]", py.indexOf("kinds = ["))).matchAll(/\("([^"]+)"/g)) used.add(m[1]);
const marks = py.slice(py.indexOf("def landmark"), py.indexOf("PLACES = {")); for (const m of marks.matchAll(/(?:return|else) "([^"]+)"|\("\w+", "([^"]+)"\)[,)]/g)) used.add(m[1] || m[2]);
const missing = [...used].filter(k => !(k in RO)); assert.deepEqual(missing, [], "no Romanian text");
for (const k of used) { const want = new Set(k.match(/\{\d\}/g)), text = RO[k]; if (typeof text === "string") assert.deepEqual([...new Set(text.match(/\{\d\}/g))].sort(), [...want].sort(), k); }
assert.deepEqual([1, 2, 19, 20, 101, 120].map(n => nr(n, "clădire", "clădiri")), ["1 clădire", "2 clădiri", "19 clădiri", "20 de clădiri", "101 clădiri", "120 de clădiri"]);
for (const [, id] of cats) if (id !== "fast_food" && id !== "mall") assert.ok(RO_KINDS[id], id);
assert.ok(!/[şţŞŢ]/.test(lang), "ș and ț with a comma, not a cedilla");
console.log(`languages ok: ${used.size} texts`);
