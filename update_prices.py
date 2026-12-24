#!/usr/bin/env python3
"""Daily Riftbound price snapshot from TCGCSV (a free daily mirror of TCGplayer prices, category 89).

Python standard library only. Follows TCGCSV's rules (https://tcgcsv.com/docs): one sync after their daily
update, at least 100 ms between requests, a custom User-Agent, and no requests from user-facing apps
(apps download the files this script writes, never TCGCSV).

  python3 update_prices.py              fetch today's prices if TCGCSV has updated since the last run
  python3 update_prices.py --reindex    rebuild data/index.json from data/history/ (no network)

Writes (only when the data changed, and only after sanity checks pass):
  data/history/YYYY-MM-DD.json   one day: {"date", "updated", "prices": {id: [normal market, normal low, foil market, foil low]}}
  data/latest.json               the newest day plus product ids (for links)
  data/index.json                list of available dates; apps fetch this first, then only the days they lack
"""
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
HISTORY = os.path.join(DATA, "history")
MAPPING = os.path.join(ROOT, "mapping.json")
CATEGORY = 89
BASE = os.environ.get("TCGCSV_BASE", "https://tcgcsv.com")  # override only for local tests
USER_AGENT = "RiftscanPrices/1.0"
PAUSE_S = 0.15          # TCGCSV asks for >= 100 ms between requests
MIN_PRICED = 500        # a normal day prices ~1,400 printings; far fewer means a broken upstream day
MAX_DROP = 0.10         # refuse a day that prices >10% fewer printings than the previous one
SCHEMA = 1


class Rejected(Exception):
    """The new data failed a sanity check; nothing was written."""


def fetch(path):
    time.sleep(PAUSE_S)
    req = urllib.request.Request(BASE + path, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def fetch_json(path):
    raw = fetch(path)
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Rejected(f"bad JSON from {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise Rejected(f"unexpected shape from {path}")
    return data["results"]


def money(v):
    """A price as a number rounded to cents, or None if missing/invalid."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        return None
    return round(float(v), 2)


def write_json(path, obj):
    """Atomic write: a crash never leaves a half-written file behind."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_mapping():
    m = read_json(MAPPING)
    if not m or "cards" not in m:
        raise SystemExit("mapping.json missing or unreadable")
    by_product = {}
    for card_id, e in m["cards"].items():
        by_product.setdefault(int(e["product"]), []).append(card_id)
    return m["cards"], by_product


def build_day(price_rows, by_product):
    """TCGplayer price rows -> {id: [normal market, normal low, foil market, foil low]} (only priced printings)."""
    out = {}
    for row in price_rows:
        ids = by_product.get(row.get("productId"))
        if not ids:
            continue
        sub = str(row.get("subTypeName", "")).lower()
        col = {"normal": 0, "foil": 2}.get(sub)
        if col is None:
            continue
        market, low = money(row.get("marketPrice")), money(row.get("lowPrice"))
        if market is None and low is None:
            continue
        for card_id in ids:
            entry = out.setdefault(card_id, [None, None, None, None])
            entry[col], entry[col + 1] = market, low
    return out


def check_day(prices, previous):
    n = len(prices)
    if n < MIN_PRICED:
        raise Rejected(f"only {n} printings priced (minimum {MIN_PRICED})")
    if previous:
        before = len(previous.get("prices", {}))
        if before and n < before * (1 - MAX_DROP):
            raise Rejected(f"priced printings dropped from {before} to {n}")


def history_dates():
    if not os.path.isdir(HISTORY):
        return []
    return sorted(f[:-5] for f in os.listdir(HISTORY) if len(f) == 15 and f.endswith(".json"))


def reindex(updated=None):
    dates = history_dates()
    old = read_json(os.path.join(DATA, "index.json"), {}) or {}
    index = {
        "schema": SCHEMA,
        "source": "TCGplayer market prices via TCGCSV (tcgcsv.com)",
        "currency": "USD",
        "columns": ["normalMarket", "normalLow", "foilMarket", "foilLow"],
        "latest": dates[-1] if dates else None,
        "updated": updated if updated is not None else old.get("updated"),
        "dates": dates,
    }
    if index != old:
        write_json(os.path.join(DATA, "index.json"), index)
        return True
    return False


def run():
    updated = fetch("/last-updated.txt").decode("utf-8").strip()
    if not updated[:10].count("-") == 2:
        raise Rejected(f"unexpected last-updated.txt: {updated!r}")
    index = read_json(os.path.join(DATA, "index.json"), {}) or {}
    if index.get("updated") == updated:
        print(f"TCGCSV last updated {updated}; already have it. Nothing to do.")
        return False

    cards, by_product = load_mapping()
    groups = fetch_json(f"/tcgplayer/{CATEGORY}/groups")
    rows, unmapped = [], 0
    for g in groups:
        gid = int(g["groupId"])
        got = fetch_json(f"/tcgplayer/{CATEGORY}/{gid}/prices")
        unmapped += sum(1 for r in got if r.get("productId") not in by_product)
        rows += got
    prices = build_day(rows, by_product)

    date = updated[:10]
    dates = history_dates()
    previous = read_json(os.path.join(HISTORY, dates[-1] + ".json")) if dates else None
    check_day(prices, previous)

    day = {"date": date, "updated": updated, "prices": prices}
    path = os.path.join(HISTORY, date + ".json")
    changed = read_json(path) != day
    if changed:
        write_json(path, day)
        latest = dict(day, schema=SCHEMA, currency="USD",
                      products={cid: e["product"] for cid, e in cards.items()})
        write_json(os.path.join(DATA, "latest.json"), latest)
    changed = reindex(updated) or changed
    print(f"{date}: {len(prices)} of {len(cards)} mapped printings priced; "
          f"{unmapped} price rows for products not in mapping.json; {'written' if changed else 'no change'}")
    return changed


def main(argv):
    if "--reindex" in argv:
        print("index changed" if reindex() else "index unchanged")
        return 0
    try:
        run()
    except Rejected as e:
        print(f"REJECTED, kept previous data: {e}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"network error, kept previous data: {e}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
