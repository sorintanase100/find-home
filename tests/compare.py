"""Answers from the Python reference, for tests/compare.js.  Run build/build.py first, with the same options."""
import argparse, json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))
import city

p = argparse.ArgumentParser(); p.add_argument("--gtfs", type=Path); p.add_argument("--data", type=Path, default=ROOT / "build" / "data"); a = p.parse_args()
eng, around, home, env = city.load(a.data, a.gtfs)
api, grid = city.reference(eng, around, home, env)
R, ask = random.Random(9), []
n = len(grid["lat"]); cell = lambda: R.randrange(n)
for _ in range(6):
    c = cell(); q = {"lat": grid["lat"][c] + R.uniform(-.001, .001), "lon": grid["lon"][c] + R.uniform(-.001, .001), "arrive": R.choice(["09:00", "18:00", "20:30"])}
    ask.append(("times", q))
    for _ in range(25):
        h = cell(); ask.append(("journeys", {**q, "homeLat": grid["lat"][h], "homeLon": grid["lon"][h]}))
    for _ in range(8):
        h = cell(); ask.append(("walk", {**q, "homeLat": grid["lat"][h], "homeLon": grid["lon"][h]}))
for _ in range(12):
    c = cell(); ask += [(k, {"lat": grid["lat"][c], "lon": grid["lon"][c]}) for k in ("lines", "nearby", "homes")]
ask += [("line", {"id": r}) for r in R.sample(sorted({t[0] for t in eng.trip_info}), 15)]
if around:
    names = [p["name"] for p in around.items if p["name"]]
    ask += [("search", {"q": R.choice(names)[:R.randint(2, 8)]}) for _ in range(25)] + [("search", {"q": q}) for q in ("lidl", "scho", "ș", "Păcii", "zz", "ministerul apararii", "apararii ministerul", "titan", "gara", "tower")]
    ask += [("nearest", {"key": k}) for k in ("lidl", "cat:school", "cat:park", "nothing")]
out = Path(sys.argv[0]).with_name("expected.json")
out.write_text(json.dumps([[k, q, api[k](q)] for k, q in ask], ensure_ascii=False))
print(len(ask), "answers")
