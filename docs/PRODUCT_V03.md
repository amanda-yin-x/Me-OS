# Me-OS · Product and delivery plan

20 December 2026 · Working specification for the next release

## Product promise

Open one private workspace from a browser or installed web app. Immediately see one useful thing to do, something worth reading and any confirmed deadline needing attention. Save a link or bilingual thought in seconds. Return later and see what you learned, decided or tested. An empty personal library should still provide a useful starting point.

The first user is one owner with a full-time job. The product must support research, technical practice, founder opportunities, customer discovery and creative work. Interests should be editable. No invented personal history, automatic applications or publishing. Preserve existing records, approved actions, local deployment, optional Ollama, Karakeep and export. The website and phone use the same account and API. The installed web app is the priority. Native signing remains a separate follow-up.

## Starting point and gaps

The existing version on main plus the uncommitted coastal redesign handles private capture, search, manual projects, a local assistant, action tracking and drafts. It only recommends previously saved items. The local library and project list were empty at inspection. Production Karakeep was unreachable. Discovery must work independently. The current Mac service stops during sleep. GitHub stores code and can serve public static material. A persistent database and authenticated dynamic service are required for private records and live cross-device writes.

## Navigation and decisions

- **Today** keeps the current accepted action first, then the latest thread, saved item or a question. Show a short deadline line when appropriate, a small number of real public leads and one optional learning session. Never silently replace accepted work. A session can end without a new task.
- **Library** separates Discover from personal saves. Browse news, research, opportunities, founder resources and organizations with attribution, source link, last refresh and scoped feedback. Save explicitly. Distinguish failure, no matches and genuinely empty data. Accept direct paste, shared text, files and selected excerpts. Preserve URL-only status behind login walls.
- **Projects** holds priority questions, deadlines, experiments and evidence. Give new users templates they can edit before creation. Distinguish an organizer-confirmed deadline from an aggregator's date. A real payment, a prospective lead and a hypothesis are different outcomes.
- **Settings** holds profile, data sources, last successful refresh, failures and manual retry. No configuration text on Today. Show login and device instructions outside the primary workflow.

## Delivery slices and acceptance

| Order | Slice | Acceptance evidence required |
| --- | --- | --- |
| 1 | Preserve the current baseline | Uncommitted web and native files survive. Record counts and backups stay local. Existing Python and browser suites continue to pass. |
| 2 | Quick capture | Share or paste from LinkedIn and RedNote without credentials for either site. A mixed-language envelope with two different URLs, a repeated URL and delayed image ends with one receipt, original wording, independent retrieval and link-level retry. Exercise restart, retries and bounded stress. Physical iOS permissions and sync have separate checks. |
| 3 | Discover and track deadlines | Fetch real curated sources, including AI Safety Radar, AISafety.com and founder leads. Separate public recommendations from private saves. Repeated refresh is idempotent, stale data remains usable on failure, and the item retains attribution. Track decisions, evidence, source text, UTC conversion, unknown zones, history, estimated preparation and calendar export only by user choice. |
| 4 | Plan and learn | Persist a time budget and cursor. Keep accepted work stable. Defer, resize, swap, finish and undo using explicit feedback. Retain prior exclusions. Bound the daily learning prompt and support opt-out. Test a day change, empty library, misses and replay. |
| 5 | Evidence and decisions | Link source passages, claims, corrections, outcomes, decisions and next tests. Capture research results and comparable business variants with buyer, offer, costs, refund and time. Preserve draft selection across pages and enforce project boundaries on the server. |
| 6 | Controlled automation | Manual refresh works first. Approved feeds can refresh once per local day and catch up after downtime. Use bounded jobs, failure reporting, independent evidence checks, and no automatic paid calls. Preserve human review and an explicit decision trail. |
| Host | Shared access from outside the Mac | Test a single-user hosted configuration against disposable PostgreSQL, including attachment persistence after local disk loss, authentication, initialization and migrations. Prepare a free deployment and optional static GitHub entry. Verify real deployment separately after account access and publication approval. |

## Success and limits

A first visit should find at least one attributable real lead per reachable core source category without seeding private projects. A second visit should recover the user's selection, original text, progress and evidence. On service outage, show the last good state and an actionable explanation. Track process failures separately from capture success. No engagement quotas, automatic messaging, paid fallback, unsolicited invitations, external calendar writes, background scraping of private saves or invented dates.

The web app can be installed from Safari. Basic use requires a reachable server. A free hosted instance can cold-start, and a sleeping server cannot guarantee punctual reminders. Use explicit exported reminders on a device for time-sensitive decisions. Model enrichment is optional. Keep hosted inference disabled until a private model route has been deliberately configured.
