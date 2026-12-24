# Find Home

Which part of Bucharest fits your life now?

### [Open the app](https://xdbr0.github.io/find-home/)

![Demo: adding a place, finding the best areas, seeing the route and the buildings](docs/demo.gif)

<sub>Map © OpenStreetMap contributors. Timetables: TPBI. The numbers are from December 2026 and change with every update.</sub>

For renting, or for buying your first home. Add the places you go to, how often, and your budget. Find Home ranks every part of the city by travel time, price, surroundings, daily needs and buildings, and shows why.

- Real public transport timetables (metro, tram, bus, trolleybus) and walks along real streets
- Asking prices to buy or rent, building years and heights, known seismic risk
- Air, trees, building density and a noise estimate
- It compares areas for today's routine. It does not predict a new job or future prices
- In Romanian and English. It follows the language of the browser, or a link with `?lang=ro` or `?lang=en`
- **Private:** everything is calculated in your browser. There is no server and no account. Your places stay on your device; only map images are loaded from OpenStreetMap.

| Why an area fits, and how you would travel | Buildings by age, with known seismic risk |
|---|---|
| ![An area with its score, good and bad points, and the route on the map](docs/area.jpg) | ![Buildings grouped on the map by age](docs/buildings.jpg) |

**Before you decide:** prices are asking prices and partly estimates, and the building list has gaps and mistakes. Use the app to compare areas. Before buying, check the building's papers and its seismic report.

What comes next is in the [roadmap](ROADMAP.md).

## Run it on your computer

Needs Python 3.10 or newer.

    pip install -r build/requirements.txt
    python build/build.py
    python -m http.server 8000 -d site

Open http://localhost:8000. The first build downloads open data (about 400 MB, mostly the map of Romania, which is deleted after the city is cut out) and keeps the result in `build/data`. It shows how far it is. You can stop it and start again: what is finished, or half downloaded, is kept. Add `--refresh` to update what is old.

## Publish it for free on GitHub Pages

1. Create a public repository on GitHub and push this folder to its `main` branch.
2. In the repository, open **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Open **Actions > Publish > Run workflow**, or push again.

The workflow builds the data, checks it, and publishes the site. It repeats every Monday and Thursday, so timetables and prices stay current. GitHub pauses scheduled runs in repositories without activity for 60 days; one click turns them back on.

Any other host works too: build once, then upload the `site` folder.

## How it is built

    build/   Python: downloads the open data and prepares it
      build.py        writes site/data
      city.py         downloads, caches, and answers questions as the reference for the tests
      engine.py       timetables and routing (backward Connection Scan)
      streets.py      walking on real streets
      osm.py          downloads the map of Romania once and cuts out the city
      prices.py       asking prices close to a building
      progress.py     progress lines, downloads that continue
      addresses.py    street addresses for the search
      nearby.py       shops, schools, parks...
      homes.py        building years, seismic risk, prices, main roads
      environment.py  air, noise, building density, trees
    site/    The website: plain files, no framework
      engine.js       the same routing, search and walks, in the browser
      worker.js       loads the data and runs the engine in the background
      score.js        the living score
      lang.js         the Romanian texts
      app.js          the map and the sidebar
    tests/

Tests:

    python tests/test_engine.py
    node tests/test_score.js
    node tests/test_search.js
    node tests/test_lang.js                              (every text has a Romanian version)
    python tests/compare.py && node tests/compare.js     (the browser gives the same answers as Python)

## The living score

A weighted average of five parts, each from 0 to 100, minus points for limits you set. Change how much each part counts under "What counts in the score" (Low 1, Medium 2, High 4).

- **Travel** (High): the spot with the fewest hours a week gets 100, and every extra hour a week costs 10 points.
- **Price** (Medium): asking price for your number of rooms, from the cheapest to the most expensive parts of the city.
- **Surroundings** (Medium): air, noise, building density, trees and traffic. If you choose some under "The home", only those count.
- **Daily needs** (Medium): walk to the closest food shop, pharmacy, clinic, park, kindergarten, school, place to eat and gym. 5 minutes is 100, 20 minutes is 0.
- **Buildings** (Low): share built after 1977, minus 8 points for each known building with high seismic risk nearby (up to 40).
- **Limits:** each trip over your limit takes off 2 to 10 points, less for trips you rarely make.

An area without data for a part gets 50 for it, so missing data is never an advantage. If a whole source is missing, that part is left out everywhere and the site says so.

## Known limits

- Walks follow OpenStreetMap streets and paths at 4.5 km/h, without waiting at traffic lights. A path missing from the map can cause a detour. Car trips are still a straight line x 1.3.
- Routes prefer less walking: each minute of the first and last walk counts as 1.5 (`WALK_EXTRA` in `engine.py`). The minutes shown are real ones.
- Car speed (20 km/h) and parking time (6 min) are the same everywhere. Change them in `RULES` at the top of `site/app.js`.
- Direct lines show the scheduled frequency, not live positions.
- Search finds places that have a name on OpenStreetMap: shops, institutions, offices, stations, squares, named buildings. If a place has no name there, use its address or "Pick on map". The map is renewed once a month.
- Address search knows the house numbers on OpenStreetMap, plus some from the building list. A missing number gives the closest known one, and the app says so.
- Neighbourhood names are the closest name on OpenStreetMap, so they are approximate near borders.
- Buses are assumed to follow the timetable.
- Only the trip to each place is routed; the way back is assumed to take as long.
- Timetables are for a normal Tuesday to Thursday, also for weekend trips.
- OpenStreetMap can miss places or list closed ones, and does not say whether a school or kindergarten has free spots.
- The building list has mistakes. Its coordinates are approximate, so each address is compared with OpenStreetMap: close ones are kept, wrong ones are moved, the rest are marked approximate. Contradicting years are not used. The build prints how many of each.
- Building years cover only part of the city, and lean towards older buildings because one source is the seismic list.
- Room filters estimate a price from typical sizes (38, 52, 70 and 90 m²); they do not look at apartments for sale. Change the sizes in `ROOM_M2` in `site/score.js`.
- Block heights cover only blocks with a known height, and areas with fewer than 5 are never hidden.
- Rents are asking rents by neighbourhood, blended between neighbourhood centres. There are no local rents, and bills usually come on top.
- Prices are asking prices, not sale prices. Where known, they are for homes within 300 m of a building. Elsewhere they are neighbourhood medians, blended between neighbourhood centres. The source allows 30 questions an hour, so each build adds up to 28 local prices, starting where neighbourhoods disagree most. With a free key from https://kingimobiliare.ro/dezvoltatori/ it adds up to 280: `KING_KEY=... python build/build.py`. The key also raises the limit of 3 file downloads a day to 20. On GitHub, save the key as the secret `KING_KEY`.
- Greenery is what OpenStreetMap has mapped; small green strips between blocks are often missing.
- Noise is an estimate from the type of road, tram or railway and the distance to it (`SOURCES` in `environment.py`). It ignores walls, buildings in between, real traffic, neighbours and bars. Compare it with the official maps: https://hartiacustice.pmb.ro/page/hstrat
- Trees are from 2021 satellite images. Air is a yearly average on a 1 km grid.
- Industrial land is not removed from the map.


## Another city

You need a GTFS timetable and OpenStreetMap. Change `SOURCES` in `osm.py` to your country's file from [Geofabrik](https://download.geofabrik.de/), `BBOX` in `engine.py`, `FEED` in `city.py` and the satellite tile `TREES` in `environment.py`. Prices and building years come from a Bucharest source; without them those parts are left out of the score.

## Credits

Find Home only exists because these people and organisations share their work openly. Thank you.

### Data

| What it is used for | Source | Licence |
|---|---|---|
| Streets, walks, shops, schools, parks, buildings, neighbourhood names, the noise estimate | © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), file prepared by [Geofabrik](https://download.geofabrik.de/) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| Map images | © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) | [Tile usage policy](https://operations.osmfoundation.org/policies/tiles/) |
| Metro, tram, trolleybus and bus timetables | Data source: [TPBI (Transport Public București-Ilfov)](https://gtfs.tpbi.ro/regional/) | Free to use with this credit, no reselling |
| Prices, rents, building years and heights, seismic risk | [King Imobiliare](https://kingimobiliare.ro/dezvoltatori/), the makers of [hartablocurilor.ro](https://hartablocurilor.ro/). Seismic risk comes from the public list of the Bucharest City Hall (AMCCRS) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Air quality | Heisig, J. (2026). *Air Quality in Europe: Daily, Monthly, and Annual Maps of NO2, O3, PM10, and PM2.5 between 2015 and 2023* (v2). Zenodo. [doi:10.5281/zenodo.19566932](https://doi.org/10.5281/zenodo.19566932). Made from European Environment Agency station data | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Trees | © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium. Zanaga, D. et al. (2022). *ESA WorldCover 10 m 2021 v200*. [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

The data was changed for this project: cut to the city, combined, checked against each other and turned into scores. Mistakes in the result are ours, not theirs. None of these organisations endorses Find Home.

### Software and ideas

- [Leaflet](https://leafletjs.com) (BSD 2-Clause) shows the map
- [NumPy](https://numpy.org), [Rasterio](https://rasterio.readthedocs.io) and [pyosmium](https://osmcode.org/pyosmium/) prepare the data
- Routing follows the [Connection Scan Algorithm](https://arxiv.org/abs/1703.05997) by Julian Dibbelt, Thomas Pajor, Ben Strasser and Dorothea Wagner

## Licence

The code is under the [MIT licence](LICENSE). The data is not: each source keeps its own licence, see [DATA-LICENCES.md](DATA-LICENCES.md). If you publish your own version, keep these credits visible.
