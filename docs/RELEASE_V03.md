# Me-OS v0.3 · Local acceptance and release checklist

20 December 2026 · Built on the existing main checkout at 8605bf7, preserving its uncommitted web and native changes.

## Open and use it

On the Mac open [Today](http://127.0.0.1:8765/). On the iPhone use the existing private HTTPS workspace address with Tailscale connected. A newly hosted address has not been issued yet.

1. On **Today**, start with one real research source. Your accepted action, recent thread and saved items take priority when available. Use **Browse all** to open Discover.
2. In **Library → Discover**, choose News, Research, Opportunities, Founders, Field map, Engineering or Creative. Check attribution and timing. Open the original before relying on a claim or deadline. Save deliberately or select **Explore idea** and edit the proposed question before creating a project.
3. Choose **Track** on an opportunity. Keep the organizer's wording and confirm its closing time and zone. Accept it if it should stay visible. Projects shows deadlines independently of reading feedback. Calendar file export requires a verified upcoming close. The app cannot edit previously imported events on your device.
4. For quick saves open **Settings → Set up one-tap sharing**. Install the foreground Shortcut from the [recipe](QUICK_CAPTURE.md) once. Use the Share Sheet when available or copy the entire RedNote post link and run the shortcut. The Mac bookmarklet opens a prefilled form for explicit saving. Use the signed-in form for attachments.
5. In **Projects**, start from a research question, a product test or a small prototype. Add sources, decisions, next tests and outcomes. Try **Compare evidence** with two linked items containing readable passages. Manual judgments and optional local AI checks retain their distinct attribution.
6. Plan a session on Today. A shorter time selection never silently completes or resizes an accepted action. Completion, defer, undo and ending a session are explicit. Learning prompts are opt-in by concept. Record a weekly model trial only after an actual task.
7. In **Settings → Public sources**, opt into daily updates by source. Each source can also be refreshed manually. A server unavailable during the scheduled window catches up on a subsequent run. No inbox, external calendar or paid AI account is required to browse public material.

## Verification matrix

The final regression run used `.venv/bin/python -m pytest -q`. It passed 161 tests with one existing Starlette/httpx deprecation warning. The install check and real browser suites below use disposable storage. [Hosting instructions](HOSTING.md) include the separate provider checks that still depend on account access.

All screenshots and raw reports stay in ignored test-results. Existing personal data is excluded from fixtures. The local production database was backed up and the backup restored into an isolated directory before migration. Its initial private library and project counts were zero. A public-only refresh populated 162 visible leads from 11 connectors in the measured run. Counts change as sources and deadlines change.

| Capability | Implementation | Evidence and scope |
| --- | --- | --- |
| Public discovery | app/adapters/public_sources.py, app/services/discovery.py, app/static/discover.js | scripts/live_discovery_check.py reached 11/11 connectors and applied identical snapshots twice with no extra versions or private saves. scripts/discovery_browser_check.py reached all seven categories, saved a lead and created a founder project from a reviewed prompt. |
| Multi-link and quick capture | app/services/url_capture.py, quick_capture.py, templates, quick-capture.js | Exact wording, order, delayed attachments, duplicate retries, link-level failure and recovery, scoped tokens, mid-upload revocation, timeout, rate and size checks. Four Chrome groups passed at desktop and mobile widths. Phone permissions and installed-app behavior require a device. |
| Voice recordings | app/services/transcription.py and app/static/audio.js | A real multilingual Whisper Base run on synthetic speech preserved both negative phrases. scripts/check_audio_ui.py checked explicit opt-in, retained recording, review, edited confirmation and no new task. The local model stays in ignored data/local-models. Hosted transcription stays disabled. |
| Deadlines | app/services/deadlines.py, app/static/discover.js | Missing zone, DST overlap/gap, elapsed alarms, conflict and rescheduling tests. Mobile browser exported the same UID with a new sequence after rescheduling a synthetic date. No real calendar write. |
| Planning and learning | app/services/planning.py, app/static/planning.js | Durable sessions, over-budget guard, explicit completion, undo, three deferrals, end and restart. Scoped preferences, ranking feedback and exact-passage learning histories tested. |
| Project evidence | app/services/evidence.py, app/static/planning.js, app/static/app.js | Browser exercised fifth-page source and draft selection with 200+ records. Separate project material excluded. Compared business variants and recorded reported digital payment without asserting physical validation. Reassignment blocks fresh context reads by the previous project. |
| Controlled review | app/services/review.py, app/prompts/review.v6.txt, app/static/review.js | Two-source manual browser comparison opened exact paragraphs. scripts/live_review_check.py used real local Qwen with two synthetic conflicting passages. Each call saw one passage, returned the correct opposing verdict and an exact quote. One sample does not establish general factual accuracy. |
| Recovery and throughput | scripts/stress_test.py, scripts/worker_catchup_check.py | 200 captures, 400 duplicate retries, five submitters, 0 errors, p95 about 85 ms. Exactly 200 items and receipts. 200 jobs recovered in 201 attempts. Separate four-process catch-up retained originals and withheld receipts for delayed files. Bulk extraction uses fixtures. |
| Web/PWA and shared account | scripts/ui_check.py, scripts/ui_install_check.py | 15 original/expanded Chrome groups. Three authenticated Chrome and WebKit groups, seven routes at 200% zoom, same login across independent browser contexts, rejected bad credentials. Physical iPhone, VoiceOver and iCloud checks remain separate. |
| Hosting | render.yaml, scripts/start_hosted.sh, app/db.py, app/services/runtime.py, migrations | Render's published JSON schema validated locally. scripts/check_hosted.py used a private temporary PostgreSQL cluster. Verified migrations twice, login, search, wake-on-write worker, disk loss, files, original envelope, idempotency, and independent pg_dump/pg_restore. GitHub entry builds only an icon and link. No live provider deployment verified. |
| Native companion | ios/ and scripts/check_swift_client.py | Shared Swift code compiled on macOS and exercised the existing API against disposable data. Native iOS signing and installation are deferred. The v0.3 features prioritize the web/PWA. |

## Release boundary

No personal inbox or cloud library was uploaded. The hosted instance needs a fresh owner secret. Local and hosted databases are independent until an intentional migration. The local Mac's Ollama, recordings, inbox and Karakeep do not automatically follow a hosted login. Hosted mode disables local model processing. No automatic external applications, delivery of messages, paid inference or public access to private records was enabled.

[Hosting runbook](HOSTING.md) · [Public sources and attribution](PUBLIC_SOURCES.md) · [Product plan](PRODUCT_V03.md) · [Technical specification](ARCHITECTURE_V03.md)
