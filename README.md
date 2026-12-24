# riftscan-prices

Daily Riftbound card prices for the Riftscan app, as small static JSON files.

Prices are **TCGplayer market prices**, collected from **[TCGCSV](https://tcgcsv.com)**, a free daily mirror of
TCGplayer's price data. All credit for the data goes to TCGplayer and TCGCSV. This repository only reshapes it.
Riftscan is an unofficial fan project and is not affiliated with TCGplayer, TCGCSV or Riot Games.

## Files

| Path | What |
|---|---|
| `data/index.json` | List of available dates, the newest date, and when TCGCSV last updated. Apps fetch this first. |
| `data/history/YYYY-MM-DD.json` | One day: `prices[id] = [normal market, normal low, foil market, foil low]` in USD (`null` = no price). |
| `data/latest.json` | The newest day, plus TCGplayer product ids for links. |
| `mapping.json` | Riftscan printing id → TCGplayer product id and finishes. |
| `update_prices.py` | The daily update (Python standard library only). |
| `.github/workflows/update-prices.yml` | Runs the update daily at about 20:30 UTC, with a retry at 23:15 UTC. You can also start it by hand. |

Apps download only from this repository, never from TCGCSV, which asks that user-facing apps don't call it.
An app that already has some days fetches `index.json` and then only the days it lacks.

## How the update behaves

- It checks TCGCSV's `last-updated.txt` and stops if that day is already here.
- It makes a few requests in total, at least 100 ms apart, with the User-Agent `RiftscanPrices/1.0`.
- It refuses a bad day and keeps the previous data. A bad day means bad JSON, fewer than 500 printings priced, or over 10% fewer printings priced than the previous day.
- The workflow commits only when files under `data/` changed. Its only permission is `contents: write`.

Older history came once from TCGCSV's daily archive: weekly snapshots up to the last 90 days, daily after that. No missing day is filled in or estimated.

## New sets

New TCGplayer products are ignored until `mapping.json` lists them. Riftscan's own tools regenerate the mapping from its card catalogue.
