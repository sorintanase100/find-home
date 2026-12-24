"""Asking prices close to a building, from King Imobiliare's open API (CC BY 4.0).

A neighbourhood's median hides big differences between its streets. The API gives the price within 300 m of an address.
It allows 30 questions an hour (300 with a free key, KING_KEY), so each run asks where the neighbourhood price is
least certain and keeps every answer in prices-near.json.
"""
import json, math, os, time, urllib.error, urllib.parse, urllib.request
import numpy as np
import engine as E
import progress
from homes import address_key, street_and_number

API = "https://kingimobiliare.ro/api/date/"
FIELD = "pret_cerut_vanzare_eur_m2_300m"
APART_M = 600                   # one known price is enough for this distance
OLD_DAYS = 60


def _records(x):
    """Every building in an answer, wherever it is nested."""
    if isinstance(x, dict):
        if FIELD in x and "adresa" in x:
            yield x
        for v in x.values():
            yield from _records(v)
    elif isinstance(x, list):
        for v in x:
            yield from _records(v)


def ask(address, key):
    url = API + "?" + urllib.parse.urlencode({"q": "bloc", "adresa": address})
    req = urllib.request.Request(url, headers={"User-Agent": progress.AGENT, **({"X-Api-Key": key} if key else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return list(_records(json.load(r)))


def _value(x):
    try:
        return round(float(x)) if 500 <= float(x) <= 15000 else None
    except (TypeError, ValueError):
        return None


def update(path, buildings, doubt, refresh=False):
    """Ask for more local prices. doubt(x, y) says how uncertain the neighbourhood price is, in EUR per m²."""
    key = os.environ.get("KING_KEY", "").strip()
    now, limit = time.time(), 280 if key else 28
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"prices": {}, "asked": {}, "last": 0}
    prices, asked = known["prices"], known["asked"]
    if now - known["last"] < 3600 and not key:
        return prices
    old = lambda t: refresh and now - t > OLD_DAYS * 86400
    B = [b for b in buildings if b.get("sure") and street_and_number(b["address"])]
    if not B:
        return prices
    x, y = E.xy(np.array([b["lat"] for b in B]), np.array([b["lon"] for b in B]))
    names = {}
    for k, b in enumerate(B):
        names.setdefault(address_key(b["address"]), []).append(k)
    free, order = np.ones(len(B), bool), np.argsort(-doubt(x, y), kind="stable")
    for p in prices.values():
        if not old(p["at"]):
            free &= np.hypot(x - E.xy(p["lat"], p["lon"])[0], y - E.xy(p["lat"], p["lon"])[1]) > APART_M
    save = lambda: path.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    known["last"] = now                         # the check after a build must not ask again and get other answers
    save()
    bar, done, tried, failed, stop = progress.Bar("Asking for local prices"), 0, {}, 0, ""
    for k in order.tolist():
        if done >= limit:
            break
        address = street_and_number(B[k]["address"])
        tile = (int(x[k] // APART_M), int(y[k] // APART_M))
        if not free[k] or tried.get(tile, 0) >= 2 or address in asked and not old(asked[address]):
            continue
        bar.at(done, limit)
        try:
            found = ask(address, key)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                stop = "the source's limit was reached"
                break                           # that was the limit, the rest comes next time
            found, failed, stop = [], failed + 1, f"the source gave errors ({e})"
        except (OSError, ValueError) as e:
            found, failed, stop = [], failed + 1, f"the source gave errors ({e})"
        if failed >= 3:
            break
        if found:
            failed, stop = 0, ""                # only errors in a row are a reason to stop
        done += 1
        tried[tile] = tried.get(tile, 0) + 1
        if not stop:
            asked[address] = now                # after an error, ask again next time
        for r in found:
            eur, spots = _value(r[FIELD]), names.get(address_key(r["adresa"] or ""), [])
            if not eur or not spots:
                continue
            j = min(spots, key=lambda j: math.hypot(x[j] - x[k], y[j] - y[k]))
            prices[f"{B[j]['lat']:.5f},{B[j]['lon']:.5f}"] = {"address": B[j]["address"], "lat": B[j]["lat"], "lon": B[j]["lon"], "eur": eur, "at": now}
            free &= np.hypot(x - x[j], y - y[j]) > APART_M
        known["last"] = now
        save()
        time.sleep(.3)
    left = len({(int(a // APART_M), int(b // APART_M)) for a, b in zip(x[free], y[free])})
    bar.done(f"{len(prices):,} local prices known, about {left:,} areas to go" + (f". Stopped after {done} questions: {stop}" if stop else "") + (". Run the build again in an hour for more" if left and not key else ""))
    return prices
