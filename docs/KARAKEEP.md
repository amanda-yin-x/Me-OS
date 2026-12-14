# Karakeep integration

The adapter uses the documented REST API, not Karakeep’s database. It requires `KARAKEEP_BASE_URL` (server origin, e.g. `http://127.0.0.1:3000`) and `KARAKEEP_API_KEY` in private `.env`. Generate the key in Karakeep **Settings → API Keys**. Never commit keys. The adapter also accepts a base ending in `/api/v1`.

Import is queued from workspace settings using `POST /api/imports/karakeep`. It pages through `GET /api/v1/bookmarks?limit=100&includeContent=true`, passes `nextCursor` back unchanged, and maps each bookmark to stable `external_id=karakeep:<id>`. An unchanged upstream payload is skipped. Changed upstream content creates an immutable source and a `karakeep_version` record while retaining the first local original and local notes. It reads all pages rather than falsely claiming the API supports a modified-since filter. Main asset bookmarks download their original file with a 25 MiB bound. Network results are staged before the database write transaction, so slow Karakeep requests do not hold the capture write lock. Snapshot bounds are 5,000 bookmarks, 20 MiB bookmark JSON, 8 MiB per API page, 25 MiB per asset, and 100 MiB combined original assets. Exceeding a bound fails clearly without committing a partial import; a larger library requires a reviewed batch/limit change. A failed asset or service request fails/retries the job without pretending the import succeeded; independent local capture still works.

Title-only, summary-only, extracted content and inaccessible sources remain distinct. Karakeep’s AI summaries are stored as upstream-derived metadata, not promoted to evidence. There is no automatic workspace writeback in this MVP (the spec makes that optional), so no writeback/import loop can be created. No automatic paid AI is configured.

## Local service installation

The isolated `career-karakeep` stack is now running at **http://127.0.0.1:3000** with Karakeep **0.35.0**. Initial sandbox checks could not access the Docker socket; after full local access became available, the root session deployed and exercised the real service.

Live verification completed **2026-11-26 14:38:35 UTC** through `scripts/live_karakeep_check.py --verify`: two explicitly synthetic bookmarks (bilingual text plus original PNG) imported; a real API edit produced a new immutable source through a successful durable import job; original text/note remained unchanged; repeated import produced **0 created, 0 updated, 2 unchanged**; downloaded original bytes matched SHA-256. Synthetic upstream bookmarks were removed afterward. These checks used an isolated workspace database and actual HTTP calls, with no model inference or mocked service.

Private evidence is in `data/karakeep-local/live-evidence.json`. Local account credentials and the validation key are stored only in `data/karakeep-local/credentials.json` (mode 0600). The workspace's read-only integration configuration is in `data/karakeep-local/workspace.env` (mode 0600) and has been merged into the root private `.env` without displaying it. The workspace is configured to import this running service. Local signup is disabled after provisioning; password login remains enabled. SMTP and email verification are disabled, and no messages were sent. This verifies the local Karakeep integration, not iPhone sharing or private-network Safari access.

The web service binds only to loopback; Chrome and Meilisearch are internal to this Compose project. Its independent named volumes preserve its library across restarts. Root app startup does not destroy or recreate those volumes.

You do not need to install or create an account again. Open the local service and obtain its login from the private credentials file in your local editor. The following steps are for recreating the setup on another machine; if a suitable instance already exists there, use its URL/key without changing its volumes:

1. Start your container runtime (e.g. Colima). Run `docker info`; resolve runtime permissions in your own Terminal.
2. In a private directory outside Git, obtain the [official Compose file](https://raw.githubusercontent.com/karakeep-app/karakeep/main/docker/docker-compose.yml) linked from [official Docker installation](https://docs.karakeep.com/installation/docker/). A reviewed local equivalent is `deploy/karakeep/compose.yaml`; it binds the web port to loopback and retains upstream web/Chrome/Meilisearch services and volumes.
3. Create private `deploy/karakeep/.env` from `.env.example`. Generate distinct secrets with `openssl rand -base64 36` in your Terminal. Do not paste them into chat or Git. The template pins the reviewed release tag and Meilisearch version; inspect release compatibility before upgrades.
4. `docker compose --project-directory deploy/karakeep up -d`. This creates separate `career-karakeep` volumes. It does not overwrite another Karakeep project.
5. Open `http://127.0.0.1:3000`, create/sign into your own local account, generate an API key, then configure the workspace `.env` and restart it. No platform messages or public publishing occur.
6. With the actual service, save one synthetic text bookmark and one URL, import them, edit the text in Karakeep, import again, then import a third time. Expect stable workspace item IDs, a new source version for changed text, and no extra item on the third import. Inspect actual citations/coverage.
7. Stop this separate stack with `docker compose --project-directory deploy/karakeep stop`. Do not use `down --volumes` unless deliberately deleting its data.

Native workspace → Ollama is `http://127.0.0.1:11434`. A container’s localhost is that container; if you later enable Karakeep’s optional local AI, follow its [provider configuration](https://docs.karakeep.com/configuration/different-ai-providers/) and use a host address supported by your runtime. This setup leaves Karakeep model automation disabled rather than guessing a Docker host address or setting any paid API key.

## Reproduce the live integration checks

From the repository root:

```sh
.venv/bin/python scripts/live_karakeep_check.py --deploy
.venv/bin/python scripts/live_karakeep_check.py --verify
```

Deployment inspects existing containers and preserves them, reuses this stack's private configuration, and chooses a free loopback port on first setup. Verification signs into the existing local account, creates only uniquely labeled synthetic fixtures, exercises text/edit/assets/worker import/reimport, and removes its fixtures. Interrupted runs journal their fixture IDs for safe cleanup on retry. Results and disposable databases remain in ignored `data/karakeep-local/`. The script prints results and paths, never passwords or API keys. No email transport is configured. `--verify` refuses automated signup if SMTP or required email verification is enabled.

This local Karakeep service has its own data volumes; workspace backups include imported originals, but not an unimported Karakeep library. Preserve those volumes or additionally use Karakeep's native backup/export workflow before destructive service changes.

## Verified upstream contract references

Checked 2026-11-26; docs report Karakeep v0.35.0. The API’s own schema version is 1.0.0.

- [API introduction: Bearer authentication and cursor pagination](https://docs.karakeep.com/api/karakeep-api/)
- [List bookmarks](https://docs.karakeep.com/api/list-bookmarks/)
- [Official bookmark schemas](https://github.com/karakeep-app/karakeep/blob/main/packages/shared/types/bookmarks.ts)
- [Official Compose source](https://github.com/karakeep-app/karakeep/blob/main/docker/docker-compose.yml)
- [Asset API](https://docs.karakeep.com/api/upload-asset/)

Recheck upstream and the actual installed version when upgrading; a mocked API response is not proof of a live installation.
