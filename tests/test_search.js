// node tests/test_search.js
const assert = require("assert"), { createAddresses } = require("../site/engine.js");
const street = (name, area, numbers, rough = []) => [name, area, 4444000, 2610000, numbers, numbers ? numbers.split(" ").flatMap((_, k) => [k * 10, 0]) : [], rough];
const find = createAddresses([street("Strada Florilor", "Berceni", "2 4 10A 11", [1]), street("Strada Florilor", "Voluntari", "2"), street("Calea 13 Septembrie", "Panduri", "90 130 233"), street("Bulevardul 1 Decembrie 1918", "Titan", "12 14"),
  street("Drumul Taberei", "Drumul Taberei", "8 34"), street("Strada Dr. Joseph Lister", "Cotroceni", "5"), street("Piața Victoriei", "Victoriei", "1"), street("Calea Victoriei", "Centru", "1 12 155"), street("Aleea Fără Numere", "", ""), street("Intrarea Moldovei", "", "2 4 6 8"), street("Bulevardul Moldovei", "", "27")]);
const top = q => { const x = find(q).items[0]; return x ? [x.street, x.number || "", x.kind] : null; };
for (const q of ["Strada Florilor 10A", "str. florilor nr. 10 a", "Florilor 10a", "FLORILOR, NR 10A, BL. 5, SC. 1, AP. 12", "Str Florilor 10 A sector 4"]) assert.deepEqual(top(q), ["Strada Florilor", "10A", "exact"], q);
assert.deepEqual(top("Calea 13 Septembrie 130"), ["Calea 13 Septembrie", "130", "exact"]); assert.deepEqual(top("13 septembrie"), ["Calea 13 Septembrie", "", "street"]);
assert.deepEqual(top("bd 1 decembrie 1918 12"), ["Bulevardul 1 Decembrie 1918", "12", "exact"]); assert.deepEqual(top("B-dul 1 Decembrie 1918"), ["Bulevardul 1 Decembrie 1918", "", "street"]);
assert.deepEqual(top("Dr. Taberei 34"), ["Drumul Taberei", "34", "exact"]); assert.deepEqual(top("dr lister 5"), ["Strada Dr. Joseph Lister", "5", "exact"]);
assert.deepEqual(top("Calea Victoriei 1"), ["Calea Victoriei", "1", "exact"]); assert.deepEqual(top("piata victoriei 1"), ["Piața Victoriei", "1", "exact"]);
assert.deepEqual(top("moldovei 34"), ["Bulevardul Moldovei", "27", "near"]);                 // the closest number wins, not the street with most numbers
const near = find("Calea Victoriei 14").items[0]; assert.deepEqual([near.kind, near.number, near.asked], ["near", "12", "14"]);                 // same side of the street, and it says so
assert.deepEqual(top("aleea fara numere 3"), ["Aleea Fără Numere", "", "middle"]); assert.equal(find("florilor 4").items[0].rough, true);
assert.deepEqual(find("Strada Florilor 2").items.map(x => x.area).sort(), ["Berceni", "Voluntari"]);                                       // two streets with one name: both, with their area
assert.equal(find("Lidl").items.length, 0); assert.equal(find("strada").items.length, 0); assert.equal(find("12").items.length, 0); assert.equal(find("").items.length, 0);
assert.equal(find("flor").typed, false); assert.equal(find("str flor").typed, true); assert.equal(find("florilor 2").typed, true);
console.log("search ok");
