# Current release checkpoint · December 20, 2026

The v0.3 work is local on top of the original checkout. The preexisting coastal UI and native project are preserved. Start with [the release walkthrough and evidence](docs/RELEASE_V03.md), then [hosting](docs/HOSTING.md). The previous checkpoint below describes the November installation.

The local service has 11 successful public sources and 162 visible leads at the measured refresh. Personal saves remain explicit. Local recording transcription is opt-in using a verified multilingual Whisper Base checkpoint stored in ignored data/local-models. Colima and Karakeep were restarted and the failed import succeeded. Daily public refresh is individually opt-in. The live private address remains outside this repository.

Next external steps are release approval, Render and Neon authorization, deployment with a fresh owner password and device verification. Render CLI validation returned 401 and the sign-in attempt expired. The blueprint validated against Render’s public schema. No GitHub publication of these changes or cloud data transfer has occurred. The prior local installation and rollback backup remain available.

---

# Resume checkpoint — 2026-11-26, full access

## Current state

Native FastAPI/Jinja/SQLite/Alembic app and worker are running at **http://127.0.0.1:8765**, with local Qwen2.5:7b, the actual native iCloud Shortcuts/CareerInbox path, and a read-only Karakeep integration configured. Credentials are in ignored `.env` and private files; never print them into logs. Production library is empty, acceptance datasets are isolated. No original user work was replaced or published.

Karakeep0.35.0 is running at **http://127.0.0.1:3000** with isolated Docker volumes. Actual import/edit/image/hash/reimport/dedupe checks pass. Qwen2.5:7b is an additional free local4.7GB model (~5GBGPU onM4/24GB); existing models remain untouched. No paid fallback.

Seven actual Chrome desktop/mobile workflow groups pass, zero JS errors. Six real retrieval/failure cases pass.104 regression tests and bounded200capture+400retry/5submitter stress pass. Backup/isolated restore includes a fresh-process conversation continuation. Read TEST_REPORT for exact scopes and evidence; do not call a desktop mobile viewport an iPhone test.

## Final available acceptance completed

Promptv6 real-source/browser/worker/Ollama learning pipeline passed, including both persistent answers, accepted action/outcome and four selected-only draft formats. Independent assistant semantic review passed with explicit editorial caveats in `test-results/live-learning/semantic-review-v6.md`. All four generated drafts passed actual390px editor/uncertainty/export-download checks. Earlier v2/v4/v5 failures remain archived. Primary app is running with v6; authenticated read-only Chrome smoke passed (`test-results/production-startup.json`). The remaining work is real-device/account acceptance below, not another implementation scaffold or permission request.

## Commands

```sh
cd ~/Desktop/me-os
./scripts/stop.sh
./scripts/start.sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/stress_test.py
.venv/bin/python scripts/worker_catchup_check.py
.venv/bin/python scripts/ui_check.py
.venv/bin/python scripts/live_retrieval_trials.py
.venv/bin/python scripts/live_learning_check.py --model qwen2.5:7b
.venv/bin/python scripts/live_draft_ui_check.py
.venv/bin/python scripts/production_smoke.py
.venv/bin/python scripts/live_karakeep_check.py --verify
.venv/bin/python scripts/import_captures.py --once
.venv/bin/python scripts/backup.py --database data/workspace.db --data-dir data --output backups/workspace.zip
.venv/bin/python scripts/restore.py backups/workspace.zip --destination /private/tmp/career-restored
```

`start.sh` uses installed Python3.12/.venv and applies Alembic migrations. In foreground keep Terminal open; background start: `nohup ./scripts/start.sh > data/service.log 2>&1 &`. Stop helper targets only owned supervisor/web/worker. Karakeep commands and local credential location: docs/KARAKEEP.md. Do not overwrite `.env` with template.

## Human-only steps remaining

Tailscale1.104.7 official signed/checksummed app is installed/opened. User must approve macOS VPN/system-extension prompts and sign in, and sign in on iPhone. No private HTTPS URL yet. Async question sent; no answer assumed. Native iCloud Shortcuts container was inspected and CareerInbox prepared/configured, but synchronization and real phone tests remain unverified. Follow docs/PHONE_SETUP.md and shortcuts/README.md for exact actions and checklist. No downloadable shortcut or phone success is fabricated.

## Failures diagnosed and corrected

Earlier environment denied bind/browser/Ollama/Docker. Full access resolved those; they are historical, not current blockers. Live retrieval omitted arXiv abstract: fixed parser and reran6/6. Browser select accessible name: fixed aria-label, same test passed. Model falsely claimed full-text coverage: server-derived coverage. User-note evidence conflation: separate notes from retrieved source context. Citation source-ID hallucination: dynamic allowed-ID schemas plus exact real paragraph validation. Artificial joins of selected quote fragments rejected. Draft uncertainty now appears in UI/history/export. Format collapse: required format-specific fields, actual question arrays, ordered demo/shots. Provenance protected with deterministic selected-only exact excerpts separate from requested-length AI draft; no mock inference fallback. Broad system-accuracy claims explicitly forbidden in promptv6.

Preserve atomic BEGIN IMMEDIATE writes/leases, stale-worker output protection, user edits winning over AI, exact immutable sources, selected-only contexts and private-IP-safe retrieval. No optional OCR/RSS scope added.
