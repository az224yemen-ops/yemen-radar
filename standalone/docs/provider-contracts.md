# Provider contracts and limitations

All remote requests use a fixed allowlisted URL, 4-second connect timeout, 10-second total timeout, bounded result counts, JSON shape checks, no automatic background polling, and a 45-second success cache. Failures return distinct `timeout`, `unavailable`, `limited`, `error`, or `invalid_response` states. A snapshot route can only call an ID in `ADAPTERS`; user text is not used to form a URL. Provider status records the latest explicit request result in process memory, including last success/failure and count; it resets on service restart and is not durable monitoring. Adapter contracts are exercised with local mock transports. A separate read-only check through the deployed preview reached USGS, NASA EONET, Open-Meteo, CISA KEV, and ISS; ADSB.lol returned a provider rate-limit state and GDELT timed out. These are point-in-time checks, not a guarantee of continuous availability.

| Provider | Public contract | Output | Important limit |
|---|---|---|---|
| USGS | Earthquake GeoJSON daily feed | magnitude, title, source URL and source-provided coordinates | Seismic only; no conflict inference |
| NASA EONET | Open environmental events API | event metadata and provider geometry when present | Not a general incident feed |
| ADSB.lol | V2 radius/coordinate aircraft feed | callsign/hex and positions returned by provider | No military classification; marked unknown |
| Open-Meteo | Current forecast endpoint | current weather plus provider coordinates | Weather observations are not reports of events |
| CISA KEV | Known Exploited Vulnerabilities JSON | advisory metadata | Cyber advisory catalog, no geolocation |
| GDELT | Article list API | headline, URL, domain, language/date | Context only; not fact-checking and never geocoded from prose |
| ISS | Public position endpoint | current ISS coordinates and observation timestamp | One spacecraft; not satellite imagery or broad orbital catalog |

USGS feed generation/event timestamps more than five minutes in the future are rejected as `invalid_response`. GDELT future-dated articles are omitted, and a response containing only future articles is rejected. This is a freshness sanity check, not independent verification of source accuracy.

NASA GIBS, Esri, OSM, CARTO, and OpenTopoMap appear only as attributed map tile layers. Tiles are requested by the browser, not by the backend, and have not been checked for live availability in this environment.

AIS feeds and OpenSky authenticated/limited access are intentionally not configured. No API credentials are bundled. RSS and Copernicus are catalog entries only until an access contract, parser, attribution, quota behavior, validation, and tests are agreed.

## Editorial handling

The manual GDELT import endpoint validates HTTPS source URLs, places headlines in `review`, deduplicates by source URL, skips entries without a usable title/URL, and records an audit entry. An administrator reviews/edits before publish. This is metadata import, not verification of claim truth. Public endpoints use explicit field allowlists and return only published records.
