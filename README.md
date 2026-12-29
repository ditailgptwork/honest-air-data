# honest-air-data

Hourly open-data pipeline for the Honest Air app (Ditail Labs). It turns public air quality, weather, UV and earthquake feeds into small static JSON files. The app downloads one small file and picks the nearest place on the phone, so user location never leaves the device: up to version 0.8 the file of a country (v1), from 0.9 the file of about twenty places around the chosen one (v2).

Files (published every hour):

- `v1/index.json`: cities and countries
- `v1/c/{CC}.json`: air, 30 h model forecast (the app shows the 24 h from the hour it is opened, so a late run still fills the day), weather. Air is a ground station read within 3 h (`src: station`); otherwise the CAMS model at this hour, fitted to a station read within 6 h when there is one (`src: fit`, the reading in `ref`), or the raw model (`src: model`). Reference monitors come before low-cost sensors, and a low-cost reading more than 5 times off the model is set aside as a likely fault. The forecast is scaled by the reading's ratio to the model, moving over about 12 h toward the city's steady ratio (median of the last 48 h).
- `v1/bias.json`: station / model ratios per city for the last 72 h, carried from run to run
- `v1/ledger.json`: forecast ledger for honest probabilities (shadow mode, the app does not read it). Four times a local day the corrected PM forecast of each city fitted to a station of its own is written down, and later runs fill in 100 × ln(reading / forecast) for every hour the same station reports. Kept 60 days; a copy travels in the Actions cache so a failed read never publishes an empty ledger. Countries with `forecast: false` are never written down.
- `v1/rainbook.json`: forecast scoring for Korean cities. From the first run at or after 18 h KST, the KMA village forecast's call for tomorrow 06-21 h (rain or snow in any hour = 1) is written down once; from the next day the nearest ASOS station's hourly precipitation (data.go.kr 15057210, 0.1 mm or more in any hour = 1) is set beside it. Each Korean city's `wx.verify` carries the last 30 days (`said` = days the KMA said rain, `came` = of those, days it came) and today's and tomorrow's calls. Kept 45 days; a copy travels in the Actions cache. We issue no forecast of our own.
- `v1/radiation.json` and `v1/radbook.json`: KHNP real-time ambient dose around the nuclear plants (data.go.kr 15157701, licence: no restriction) for the Korean cities within 30 km of one (today Busan and Ulsan). The answer's fields are documented in the portal's Swagger (GET /getradiorate: item expl, name, time and value in uSv/h; read 2026-12-04) and are read by name; another shape falls back to a generic reading (the numeric field in the ambient range: 0.01-5 uSv/h or 10-5000 nSv/h). Nothing is shown when the dose is unclear, and radiation.json keeps the first items so a real answer can be checked. A city gets `rad` = plant, distance, the median of the posts in uSv/h, their number and time, and, once three days are in radbook.json, the area's own range over the last seven days. No national threshold is quoted and no alarm word is used.
- `v1/quakes.json`: M4.5+ earthquakes in the last 24 h
- `v1/status.json`: what worked in the last run
- `v2/c/{CC}/{k}.json`: the same record as v1 for about 4,300 places in 231 countries and territories (`places.json`), up to 35 places a file; `k` is the file a place is in and never changes for a place once an app version has shipped with it. The 108 cities of v1 are copied from v1, so both versions say the same thing, except where v2 has an official station that v1 does not (the six countries below). Built by `pipeline/places.py` after v1; when it fails, v1 is not touched and the last v2 is published again.
  In Europe a place may carry `pollen` = `{"d0": today there, "l": {"alder": [1, 3, 4]}}`: levels (0 hardly any, 1 low, 2 moderate, 3 high, 4 very high) for today and the next two days, from the daily means of the CAMS European air quality forecast (0.1 degree, once a day, `pipeline/pollen.py`). Class limits: MeteoSwiss (alder, hazel, birch, grass, mugwort, ragweed), Spanish Aerobiology Network (olive, three classes). CAMS calls its pollen fields unvalidated and experimental, so no grain counts are published and the app says it is a forecast. Kinds below the first class are left out.
- `v2/status.json`: counts per country, notes of the last run (one line says how many stations each agency gave and how old they are)

When it runs: `.github/workflows/clock.yml` asks for a build about every 56 minutes. It waits on the `clock` environment (a 55-minute wait timer, so no runner is held), dispatches `hourly.yml` and winds itself again with the built-in token; a schedule every 6 hours restarts it if it ever stops. GitHub's own hourly schedule ran only 3-5 times a day (Nov 2026).

Data sources and attribution:

- Generated using Copernicus Atmosphere Monitoring Service information 2026 (CAMS global forecasts, CC-BY).
- OpenAQ (openaq.org); per-provider licenses apply. v2 also shows three official networks whose terms were read at the source on 2026-12-29 (`stations.MORE`):
  - Central Pollution Control Board (CPCB), India: Real time Air Quality Index, data.gov.in, published under the Government Open Data License - India (GODL).
  - 環境部 (Ministry of Environment, Taiwan), 空氣品質指標(AQI), Open Government Data License 1.0 (https://data.gov.tw/license).
  - Environmental Protection Department, HKSAR Government, via DATA.GOV.HK (https://data.gov.hk/en/terms-and-conditions). Shown exactly as published, never used to fit the model.
- Official stations read at the agency itself, v2 only (`pipeline/official.py`, terms read at the source on 2026-12-29). OpenAQ carried no reading of the European Environment Agency that day (the agency's services were down), which left most of Europe with low-cost sensors or the model. Readings are preliminary, are shown as published and also correct the CAMS forecast. When OpenAQ has the same station again, only one of the two is used.
  - Germany: Umweltbundesamt mit Daten der Messnetze der Länder und des Bundes, [Datenlizenz Deutschland - Namensnennung - Version 2.0](https://www.govdata.de/dl-de/by-2-0), Air Data API v4 (hours in CET all year).
  - Poland: Źródło danych: GIOŚ - EKOINFONET, CC BY 4.0 (hours in local time; at most 1,500 calls a minute, we stay under 400 an hour).
  - Czechia: Český hydrometeorologický ústav, opendata.chmi.cz, CC BY 4.0.
  - Belgium: IRCEL-CELINE (Belgian Interregional Environment Agency), CC BY 4.0.
  - Netherlands: bron www.luchtmeetnet.nl, reuse allowed with the source named (at most 100 calls in 5 minutes).
  - Finland: Finnish Meteorological Institute open data, air quality observations of the cities and networks listed at https://www.ilmatieteenlaitos.fi/liite-2, CC BY 4.0.
  - United Kingdom: © Crown copyright Defra via uk-air.defra.gov.uk, licenced under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/), UK-AIR SOS API (one call per pollutant; -99 is a missing hour).
- Place names and positions of v2: GeoNames (geonames.org), CC BY 4.0, some names corrected; Korean districts are our own table (a point near each district office).
- MET Norway Locationforecast (api.met.no), CC BY 4.0.
- 기상청 단기예보 조회서비스 (공공누리 제1유형). Official forecasts are relayed as issued.
- 出典：気象庁ホームページ. Official forecasts are relayed as issued.
- 한국환경공단 에어코리아 (공공누리 제3유형: 출처표시·변경금지). The latest hour of the station shown comes straight from AirKorea's real-time API (data.go.kr 15073861, one call per run for the whole country) when it is at least as new as the OpenAQ copy, with its 1-hour grades as published (`air.kr`: 1 좋음, 2 보통, 3 나쁨, 4 매우나쁨). Values are shown exactly as published and are never used to fit the model or kept in `bias.json`; the forecast for Korean cities stays the raw CAMS model (`calib_fit: false`): the open low-cost sensors nearby read too far from the official monitors (Nov 2026 check over 28 cities: mean |ln| error against AirKorea 0.51 after fitting to them, 0.31 for the raw model).
- U.S. Geological Survey earthquake feeds.

Licence and country rules (pre-launch review, 2026-11-04):

- A station is used only when OpenAQ lists a reviewed licence for it that allows commercial use. No licence, non-commercial or unreviewed custom terms: not used. No-derivatives (AirKorea) or share-alike: shown exactly as published, never used to fit the model.
- Countries added on 2026-12-29 show only the air of this hour (`model_now`) until their weather law has been read; six of them (NL, BE, SE, NO, CH, NZ) have the full service.
- A low-cost sensor that reads below 1 ug/m3 goes behind the next stations when at least two of them read clearly more (`Stations.off_the_floor`, Tel Aviv 2026-12-29: 0.2 against 2.9 to 3.5 around it).
- Weather in v2 is on only where the rule of the country was read; each entry of `policy.json` says what was read and when. Read on 2026-12-29 and switched on: Austria, Bulgaria, Costa Rica, Croatia, Czech Republic, Denmark, Dominican Republic, Ecuador, Finland, Greece, Iceland, Ireland, Israel, Paraguay, Portugal, Slovakia, Slovenia, Uruguay, with the territories that follow the United States, France, Denmark and Finland. Read and left off: China (only the meteorological stations may publish forecasts), Hungary (a graduate meteorologist on staff), Kazakhstan (state monopoly on general services), Morocco (a bill before parliament), Romania (authorisation), Serbia (registration), Tunisia (a ban announced), Uzbekistan (the authorised state body).
- `policy.json` turns off forecasts, weather or earthquakes per country where a local licence is needed (Japan, Taiwan, Vietnam, Indonesia, Kenya) and limits Türkiye to government monitors. Earthquakes in and around Korea are left out (지진관측법 §16).
- Korea (review 2026-11-09): the PM outlook stays (미세먼지 is not a 기상현상 in 기상법; 대기환경보전법 does not bar private PM outlooks), but weather comes only from KMA as issued (`wx_only`, no MET Norway fallback) and there is no own UV outlook (`uv: false`).

Schedule: GitHub runs scheduled workflows on a best-effort basis and dropped most hourly runs here (Nov 2026). The workflow asks six times an hour and its check job builds only when the last build is 45+ minutes old (`workflow_dispatch` with `force: true` overrides). A second clock, `tools/trigger-worker.js`, can run on Cloudflare Workers' free cron triggers and ask through `workflow_dispatch`.

Keys live in GitHub Actions secrets and are never written to this repository or to the published files.
