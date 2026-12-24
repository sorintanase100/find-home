// Runs the engine off the main thread, so the page stays smooth. Your places never leave this device.
"use strict";
importScripts("engine.js" + self.location.search);          // same version as this file, never an old stored copy
async function load(name, info, progress) {
  const r = await fetch(`data/${name}.bin?v=${info.v}`); if (!r.ok) throw Error(`${name} is missing (${r.status})`);
  const parts = [], reader = r.body.getReader(); let first;
  for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); progress(value.length); first ??= value; }
  let blob = new Blob(parts); if (first[0] === 0x1f && first[1] === 0x8b) blob = await new Response(blob.stream().pipeThrough(new DecompressionStream("gzip"))).blob();
  return name === "transit" || name === "streets" ? unpack(await blob.arrayBuffer()) : JSON.parse(await blob.text());
}
let streets = null, find = null;                              // street addresses are only loaded for the first search
const ready = (async () => {
  const r = await fetch("data/manifest.json", { cache: "no-cache" }); if (!r.ok) throw Error("The city data is missing. Run build/build.py first.");
  const { addresses, ...list } = (await r.json()).files, total = Object.values(list).reduce((a, f) => a + f.size, 0); let got = 0;
  const files = Object.fromEntries(await Promise.all(Object.entries(list).map(async ([name, info]) => [name, await load(name, info, n => { got += n; postMessage({ progress: Math.min(99, Math.round(100 * got / total)) }); })])));
  streets = () => find ??= addresses ? load("addresses", addresses, () => {}).then(createAddresses).catch(() => { find = null; return null; }) : Promise.resolve(null);
  return { grid: files.grid, api: createEngine(files) };
})();
ready.catch(() => {});
onmessage = async ({ data: { id, path, body } }) => {
  try { const e = await ready; postMessage({ id, ok: path === "grid" ? e.grid : path === "addresses" ? (await streets())?.(body.q) : e.api[path](body) }); }
  catch (x) { postMessage({ id, error: x.message }); }
};
