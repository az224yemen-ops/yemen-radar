# Provider contracts and limitations

Fixed JSON adapters use allowlisted URLs, bounded result counts, JSON shape checks, no automatic background polling, and a 45-second success cache. RSS is the exception: the operator may configure up to five public HTTPS feed URLs in `RSS_FEED_URLS` as a JSON array. RSS requests reject non-HTTPS URLs, credentials, private IP literals, redirects, and bodies larger than 1 MB; each request is bounded to four seconds. Feed errors remain visible as `timeout`, `unavailable`, `limited`, `error`, or `invalid_response`. Explicit request status, last check/success/failure time, count, and detail are stored in the preview database and mirrored in process memory; ephemeral SQLite is lost when the free service restarts. Adapter contracts are exercised with local mock transports. A separate read-only check through the deployed preview reached USGS, NASA EONET, Open-Meteo, CISA KEV, and ISS; ADSB.lol returned a provider rate-limit state and GDELT timed out. These are point-in-time checks, not a guarantee of continuous availability.

| Provider | Public contract | Output | Important limit |
|---|---|---|---|
| USGS | Earthquake GeoJSON daily feed | magnitude, title, source URL and source-provided coordinates | Seismic only; no conflict inference |
| NASA EONET | Open environmental events API | event metadata and provider geometry when present | Not a general incident feed |
| ADSB.lol | V2 radius/coordinate aircraft feed | callsign/hex and positions returned by provider | No military classification; marked unknown |
| Open-Meteo | Current forecast endpoint | current weather plus provider coordinates | Weather observations are not reports of events |
| CISA KEV | Known Exploited Vulnerabilities JSON | advisory metadata | Cyber advisory catalog, no geolocation |
| GDELT | Article list API | headline, URL, domain, language/date | Context only; not fact-checking and never geocoded from prose |
| RSS | Operator-configured HTTPS RSS/Atom feeds | headline, URL, source domain, date, summary | Not configured until an explicit URL list is provided; manual import only |
| ISS | Public position endpoint | current ISS coordinates and observation timestamp | One spacecraft; not satellite imagery or broad orbital catalog |
| CelesTrak TLE | Public `stations` two-line element set | NORAD catalog ID, source name, validated TLE lines | Orbital elements only; no geographic position is inferred without a separately validated propagator |

USGS feed generation/event timestamps more than five minutes in the future are rejected as `invalid_response`. GDELT future-dated articles are omitted, and a response containing only future articles is rejected. This is a freshness sanity check, not independent verification of source accuracy.

NASA GIBS, Esri, OSM, CARTO, and OpenTopoMap appear only as attributed map tile layers. Tiles are requested by the browser, not by the backend, and have not been checked for live availability in this environment.

AIS feeds, OpenSky authenticated/limited access, and Copernicus are not configured. No API credentials are bundled. RSS has a bounded parser but remains `not_configured` until the operator supplies `RSS_FEED_URLS`.

## Editorial handling

The manual GDELT import endpoint validates HTTPS source URLs, places headlines in `review`, deduplicates by source URL, skips entries without a usable title/URL, and records an audit entry. An administrator reviews/edits before publish. This is metadata import, not verification of claim truth. Public endpoints use explicit field allowlists and return only published records.
