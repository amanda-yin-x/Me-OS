# Public discovery sources and refresh contract

Reviewed and probed 20 December 2026. Public leads are a separate cache, not private bookmarks or accepted work. The first authenticated `POST /api/discovery/start` queues one real snapshot per enabled source; GET requests never fetch or write. Saving a lead is an explicit action. No personal notes, profile text, project contents, credentials or model prompts are sent to these services.

## Reviewed sources

| Source key | Fixed endpoint | Content and reuse boundary |
|---|---|---|
| `radar_news` | `https://aisafetyradar.org/mcp` → `get_news` | Curated news with importance >=3. Upstream AI summaries are labeled; original links remain available. |
| `radar_research` | Same MCP → `search_research` | Papers/posts; short summaries, not a claim to have read full papers. |
| `radar_opportunities` | Same MCP → `search_opportunities` | Listings with source-reported deadlines within 60 days; date-only values remain date-only. |
| `aisafety_training` | `https://aisafety.com/api/v1/training` | Courses, fellowships and training; CC BY 4.0 with AISafety.com attribution/link. |
| `aisafety_funding` | `https://aisafety.com/api/v1/funding` | Funding programs, including rolling/unknown dates; same license. |
| `aisafety_organizations` | `https://aisafety.com/api/v1/organizations` | AI safety field map; same license; no logos downloaded. |
| `founder_applications` | `https://eic.ec.europa.eu/eic-funding-opportunities/eic-accelerator_en` | Official EIC startup/SME funding. EU-owned text is reusable under CC BY 4.0 unless otherwise marked. Eligibility and stage-specific dates require review. |
| `grants_small_business` | `https://api.grants.gov/v1/api/search2` | Documented unauthenticated public search. Fixed SBIR query, small-business eligibility filter, and title check for SBIR/STTR/small business/startup/entrepreneur. Generic health-center/nonprofit grants are excluded. |
| `yc_blog` | `https://www.ycombinator.com/blog/feed` | RSS explicitly linked by YC's site. Titles, links and short feed excerpts only; no YC application-page scraping. |
| `huggingface_blog` | `https://huggingface.co/blog/feed.xml` | Official engineering/model/agent feed; short publisher-provided excerpts. |
| `krita_news` | `https://krita.org/en/index.xml` | Official creative/digital-painting project feed; short publisher-provided excerpts. |

Each source is editable in Settings: enable/disable, result limit (1–50), and opt-in daily refresh. Radar returns at most 25 records per query. Daily refresh starts **off**. Static endpoint identities cannot be replaced through the settings API.

Techstars and YC application HTML were evaluated during source research but excluded from automatic connectors after their usage terms were reviewed. Radar's internal `/api/` is not used; its documented public MCP interface is used instead. Blender's current crawler/content restrictions led to choosing Krita's published feed for creative discovery. A successful HTTP response is not treated as permission to crawl arbitrary endpoints.

## Verified upstream shapes

**AISafety.com** uses `GET`, no API key, and `{data: [...], meta: {...}}`. Metadata supplies count, license, license URL, attribution, source and generation time. Stable IDs are Airtable `rec…` identifiers. Organization records use `title`/`link`; training/funding use `name`/`url`. Training dates use `applicationsClose` and `startDate`; funding uses `deadline`. Empty strings, nulls, arrays and date-only values occur in real responses. No documented pagination or modified-since cursor is assumed. An unexpected license change stops new ingestion for review.

**Radar** supports public Streamable HTTP MCP initialization and JSON-RPC tool calls without an account. The connector uses only the three fixed public read tools above. `tools/call` returns `result.structuredContent` and text content; the structured result contains `items`, totals/offset/has_more and sometimes attribution. IDs include namespaces such as `story:…`, `url:…`, and `aisafety-training:rec…`. Opportunity rows include `deadline`, `status`, `status_line`, `organisation`, publisher `url` and sometimes `radar_url`. The connector does not call signed-in tools or alter Radar saves/follows. The API's UTC calendar convention does not supply a missing closing time: a plain date never becomes midnight or 23:59.

**Grants.gov** documents `POST /v1/api/search2` without authentication. The response has `errorcode`, `msg`, and `data.oppHits`, with notice IDs, names, agency, publication/closing dates and status. The connector reads a maximum 50 search hits and keeps only explicitly small-business-specific titles. US eligibility remains notice-specific and is not inferred from the user's location. Original `MM/DD/YYYY` deadline wording is retained alongside a parsed calendar date; its instant and zone remain unknown. Anonymous response tokens and unrelated facets are discarded. Its required non-endorsement attribution is carried as `attribution_notice` on the source and lead and displayed by the app.

**RSS/Atom** records use stable GUID/ID or the article URL. Only title, URL, feed date and a short description/summary are retained; full article bodies are not imported automatically. XML document/entity declarations are rejected. No external entities or scripts are executed.

**EIC** is an official organizer page. It lists multiple stages/rounds; the extractor keeps the original cutoff sentence and associated dates together. It does not choose a round, assume eligibility, infer an IANA timezone from a city abbreviation, or automatically mark the deadline verified.

## Bounds, state and scheduling

- Each request has a 10-second connect / 20-second operation timeout, a 2 MiB response bound, and at most four reviewed-host HTTPS redirect attempts. No outbound account credentials or private queries are used.
- Radar uses three protocol requests per source snapshot: initialize, initialized notification, and one read call. Other sources make one public request. Default result limit is 20. Failed sources are independent jobs; they do not prevent other categories from loading.
- Job output and successful status commit under the existing engine-aware write lock after the lease token is rechecked. Network I/O happens outside the write transaction. Late/stale workers cannot overwrite another owner's results.
- A failed, malformed or unexpectedly empty response keeps the previous good leads, source cursor and successful-refresh timestamp. Errors and retries are visible. Retry attempts follow the existing bounded worker policy; numeric source Retry-After guidance is respected within the documented adapter bound.
- The snapshot hash is a local successful-content cursor, not an invented upstream incremental API. Repeat snapshots produce no duplicate leads or source versions.
- Stable source IDs and identical normalized URLs merge into one public lead with multiple provenance entries. Query parameters are retained conservatively. Changed source evidence gets an immutable version; user-saved copies and notes are not rewritten.
- A listing missing from a later bounded window becomes **unconfirmed**, not automatically deleted or asserted closed. It is no longer presented as confidently open. Explicit closed/canceled listings and elapsed dates leave the default discovery view; historical/private copies remain.
- Date-only expiry is calendar-based in the configured local zone and does not invent a time-of-day cutoff. Exact instants require an explicit offset. Same-day ambiguous dates remain available for verification.
- Refresh is daily only when the source's checkbox is selected, keyed by source and configured local date. Waking after an outage queues today's run once, not every missed day. A current success already satisfies that day's refresh.
- Ranking uses editable local interests/skills and active project wording, explicit feedback, tentative upcoming dates, staleness and recency. Private matching terms are not copied into public lead payloads or sent upstream. Useful feedback wins; existing not-now and negative-feedback semantics remain intact. Mixed output starts news, opportunities, founders, research and then engineering, creative and organizations.

## HTTP contract

| Method | Endpoint | Result |
|---|---|---|
| GET | `/api/discovery?category=&q=&source=&page=1&page_size=24&mix=true` | `{items,total,page,page_size,sources,initializing,started}`; query matching is local. |
| GET | `/api/discovery/sources` | Array of settings/status objects with `key`, `label`, revision, last success/error, cursor and job state. |
| POST | `/api/discovery/start` | Idempotent initial jobs; `{job_ids,sources,message}`. |
| POST | `/api/discovery/refresh` | Body `{source_key: "…"}` or `{}` for enabled sources. Reuses active jobs. |
| PATCH | `/api/discovery/sources/{key}` | `{revision,enabled?,daily_enabled?,limit?}`; rejects unknown fields, nulls and stale revisions. |
| GET | `/api/discovery/{lead_id}` | Lead plus immutable public evidence versions. |
| POST | `/api/discovery/{lead_id}/save` | `{project_id?: "…"}` → `{item,item_id,lead_id,already_saved}`; repeat saves preserve private edits. |
| POST | `/api/feedback` | Existing endpoint with public lead ID as `target_id`. |

`include_hidden=true` allows inspection of hidden/snoozed public leads; `include_expired=true` includes closed/elapsed historical listings. Neither flag changes personal saves or accepted deadlines.

## Reproduce evidence safely

```sh
.venv/bin/python -m pytest tests/test_discovery.py -q
.venv/bin/python scripts/live_discovery_check.py
# A bounded narrower probe:
.venv/bin/python scripts/live_discovery_check.py --source grants_small_business --output test-results/live-discovery-grants.json
```

The live script uses a disposable SQLite database and no model. Its ignored report records real source URLs/IDs, coverage, attribution, hashes and deduplication results. It asserts there are no personal Items or model jobs. Tests use explicit synthetic HTTP fixtures; those results are not claimed as live network verification. Real publisher availability and listings can change after the recorded probe.

## Official references

- [AISafety.com API and reuse policy](https://aisafety.com/developers), [OpenAPI](https://aisafety.com/api/v1/openapi.json), [API index](https://aisafety.com/api/v1).
- [Radar public MCP instructions](https://aisafetyradar.org/connect), [coverage and source attribution](https://aisafetyradar.org/about), [lookup privacy](https://aisafetyradar.org/privacy).
- [EIC Accelerator](https://eic.ec.europa.eu/eic-funding-opportunities/eic-accelerator_en), [European Commission reuse notice](https://commission.europa.eu/legal-notice_en).
- [Grants.gov API guide](https://www.grants.gov/api/api-guide), [Applicant API](https://www.grants.gov/api/applicant/), [API use and attribution terms](https://www.grants.gov/api/terms-conditions).
- [YC published feed](https://www.ycombinator.com/blog/feed), [YC terms](https://www.ycombinator.com/legal), [Techstars terms](https://www.techstars.com/terms-of-use).
- [Hugging Face published feed](https://huggingface.co/blog/feed.xml), [Krita published feed](https://krita.org/en/index.xml).
