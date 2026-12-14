# Laboratory 4 report

## Goal and method

The lab joins the previous course data mart to encyclopedic and structured
geographic data while respecting Wikimedia access policies. Six cities present
in the Lab III mart were selected. Wikipedia article names were checked in
Russian; the corresponding Wikidata QIDs were obtained through the Wikipedia
page sitelinks (`pywikibot.ItemPage.fromPage`), not by fuzzy name search.

For the final organization join, normalized `city_name` **and** `region_name`
were used as keys. The Pandas LEFT JOIN used `validate="many_to_one"`. The
enriched city IDs are unique, all 10 input organization rows and their IDs remain
in the result, and no city/region pair was ambiguous or mismatched in this data.
A synthetic test with duplicate city names in two regions also confirmed that
the regional context selects the proper city ID/QID.

## Wikidata results

Country is Q159 (Russia) for all six entities. Coordinates are decimal latitude
and longitude. Population selection uses the latest dated `P1082` claim with a
rank other than deprecated; preferred rank resolves ties. This value is an
estimate for the recorded date, not necessarily today's population.

| Input city | Russian article | QID | Latitude | Longitude | Population | Assessment date |
|---|---|---:|---:|---:|---:|---|
| Moscow | Москва | Q649 | 55.750556 | 37.617500 | 13,274,285 | 2025-01-01 |
| Saint Petersburg | Санкт-Петербург | Q656 | 59.950000 | 30.316667 | 5,652,922 | 2025-01-01 |
| Kazan | Казань | Q900 | 55.790833 | 49.114444 | 1,329,825 | 2025-01-01 |
| Yekaterinburg | Екатеринбург | Q887 | 56.835556 | 60.612778 | 1,468,833 | 2018 |
| Novosibirsk | Новосибирск | Q883 | 55.033333 | 82.916667 | 1,637,266 | 2025-01-01 |
| Nizhny Novgorod | Нижний Новгород | Q891 | 56.326944 | 44.007500 | 1,198,245 | 2025-01-01 |

The corresponding records and full population-claim audit are in
`data/raw/wikidata_entities.json`; the joined output is in
`data/processed/cities_enriched.csv`.

## HTTP experiments and access handling

The Requests client sends an informative project User-Agent and
`Accept: application/json`. `maxlag=5` is used for the Wikidata Action API
control request. Duplicate successful API calls use a 24-hour local cache.
Live Wikimedia API requests are sequential and spaced at least one second
apart; request intervals are logged when there are multiple live calls.

All Stage E error demonstrations ran against the loopback teaching server:

| Route | Observed behavior | Client decision |
|---|---|---|
| `/limited` | 429 with `Retry-After: 2`, then 200 | Waited at least 2 seconds; second attempt succeeded |
| `/unavailable` | 503 on each attempt | Capped exponential waits (0.25 s, 0.5 s); stopped after 3 attempts |
| `/forbidden` | 403 | One request; no retry or IP/proxy rotation |
| `/missing` | 404 | One request; no retry |
| `/slow` | Read timeout | Capped retries; surfaced final timeout after 3 attempts |
| `/ok` direct vs local proxy | Both 200 with identical JSON; proxy adds `X-Lab-Proxy: passed` | Demonstrates local routing only |

The local proxy binds to `127.0.0.1:8877` and only forwards to the local training
server. A proxy changes routing; it does not grant authorization or permission
to bypass server restrictions. Wikimedia 403 responses must be investigated or
respected, never evaded.

The control request for Q649 returned HTTP 200. Its Russian label and description
matched the Pywikibot record. Request details are in `results/network_log.csv`
and `results/wikidata_q649_control.json`; retry and proxy outcomes are in
`results/stage_e_experiments.json`.

## Integration and quality

- Cities with a confirmed QID: **6 of 6**.
- Organizations before and after the LEFT JOIN: **10 → 10**; all IDs preserved.
- Organization rows with confirmed geographic metadata: **10 of 10 (100%)**.
- Missing values in QID, Wikipedia URL, coordinates, population, or assessment
  date: **0** in this supplied dataset.
- Unresolved ambiguous mappings and region mismatches: **0**.
- City-data retrieval window: **2026-12-01 15:46:16–15:46:44 UTC**.

See `results/quality_report.csv` and `results/data_quality_report.json` for
machine-readable checks. The plots `cities_chart.png` and
`metadata_coverage.png` describe counts and metadata
availability; they do not imply a causal relationship.

## License and reuse

Wikidata structured data is CC0. Wikipedia summaries are limited to 300
characters here, but any reuse must attribute the linked article and comply
with its CC BY-SA license. The local organization/financial mart is educational
input data; values should be treated according to its source documentation.

## Work completed

Implemented SQL extraction, article/entity resolution, Wikipedia and Wikidata
clients, a reusable Requests client with cache/throttle/retry logging, a
loopback-only training server/proxy, a region-aware validated join, quality
checks and visualizations. The reproducible workflow is in `lab_4.ipynb`.
