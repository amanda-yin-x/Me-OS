# Me-OS · Amanda Career Workspace v0.2

A private Mac-hosted workspace for **save → understand → choose a small attempt → record what happened → optionally share**. FastAPI, Jinja, SQLite/SQLAlchemy/Alembic, a serial durable worker, optional local Ollama and Karakeep. No paid AI fallback, public deployment, automatic posting, infinite feed, or automatically accepted tasks.

## First run from a fresh clone

Use a local directory outside iCloud Drive for the working database. With Python 3.12 installed, run these commands from the repository root.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
cp -n .env.example .env
./scripts/start.sh
```

Open [the workspace](http://127.0.0.1:8765) and sign in as `amanda` using the password generated in `data/app-password.txt`. The example configuration starts in manual mode. The [technical walkthrough](TECHNICAL_WALKTHROUGH.md) explains the optional services and iPhone setup. Machine-specific paths and service status below describe the original installation. For your own setup, use the path where you cloned Me-OS.

## Original installation and verification

The local app was tested at **http://127.0.0.1:8765**. The initial sandbox restrictions were resolved: the real Chrome suite passed seven workflow groups at desktop/mobile widths with zero JavaScript errors; six actual source-retrieval trials passed; and the running Karakeep service passed live import, edit, attachment and duplicate-import checks. Local Ollama trials produced structured outputs with llama3.2, phi3 and qwen2.5:7b. Final prompt-v6 real-source learning, all four generated draft formats, actual draft editor/download checks and independent assistant semantic review passed with documented editorial caveats; see [TEST_REPORT.md](TEST_REPORT.md) and [MORNING_README.md](MORNING_README.md) for the final result. Real iPhone shortcuts, iCloud synchronization, Mac lid-close recovery and private Safari access remain device-dependent and unverified. A desktop mobile viewport is not an iPhone test.

## Start on your Mac

The app has been started locally. To start it again, open macOS Terminal:

```sh
cd ~/Desktop/me-os
./scripts/start.sh
```

The original installation uses a local `.venv` with Python 3.12, including Playwright for browser verification. The command applies Alembic migration, starts the web process at **http://127.0.0.1:8765**, then starts the worker. It fails clearly if the port cannot bind, without leaving a worker pretending the app started. Open the URL only after Uvicorn reports startup. Username: **amanda**. Read your generated password locally:

```sh
cat data/app-password.txt
```

The password file is mode 0600 and ignored by Git. Set `APP_PASSWORD` in `.env` if you prefer your own password. Do not disable authentication for private-network use. Basic authentication is acceptable on local loopback; phone access must use private HTTPS.

**Stop:** Ctrl-C in the supervisor Terminal, or `./scripts/stop.sh` from another Terminal. **Restart:** stop, then run `./scripts/start.sh`. The stop helper validates its own supervisor PID and does not kill unrelated services. The app does not prevent Mac sleep. In-flight jobs recover after their lease expires; file imports resume when files arrive.

Use `./scripts/start.sh --port 8766` if 8765 is already used; update private forwarding accordingly. Logs go to this Terminal and omit captured content and prompts. Leave the Terminal open while using the app. Background operation from Terminal is optional:

```sh
mkdir -p data
nohup ./scripts/start.sh > data/service.log 2>&1 &
```

Check the log before opening the URL. No launch agent was installed. The separately configured Karakeep stack and Tailscale app have their own lifecycles; stopping the workspace does not stop them.

## Recreate dependencies / configure

Python 3.12–3.14 is supported by project metadata; **3.12 is the tested interpreter**. The build reused a compatible existing Python 3.12 runtime. Install a supported Python runtime first when recreating this environment on another machine.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
# Only create a configuration if none exists; preserve your current private settings.
test -f .env || cp .env.example .env
.venv/bin/python -m alembic upgrade head
```

Do not overwrite an existing `.env`. `requirements.lock` pins every installed dependency, including test dependencies. `pyproject.toml` declares direct dependencies; pinned pip requirements are the tested installation path, and no uv lock is supplied. `.env.example` lists configuration. Defaults preserve a usable manual mode with `LLM_MODE=disabled`.

Data lives in `data/`, not iCloud: database, original capture packages, immutable attachments, local auth password, and importer status. Database configuration must be a local SQLite URL. Model files remain in Ollama's existing storage. `.gitignore` excludes runtime data, real exports, backups, credentials, logs, caches and test artifacts.

## Use the product

- **Today:** continue the latest question, one accepted action, up to three distinct saved candidates with reasons. One optional idea/product slot; adjustable focus limit. 5/15/45-minute intent selection has no timer penalties. Weekly reflection is optional.
- **Library:** save text/URL/files; inspect unchanged original, personal notes, filing instruction, source coverage, saved paragraphs, AI derivatives, attachments, and linked conversations. Search includes FTS5 with Chinese substring fallback. “Just keep it” removes a source from Today suggestions, without deleting it.
- **Projects:** edit question/why/success/priorities; associate sources across projects; inspect questions/actions/outcomes. Drafts live inside projects and read only checked records.
- **Learning:** user questions commit before inference; in disabled mode they are saved without fake answers. Paste an external answer with explicit `external_assistant` provenance. Export a context pack manually. Mark understanding checked only with your own basis.
- **Action/outcome:** proposed actions stay off Today until accepted. Shrink, pause, drop, or finish; save a short outcome and stop without another step.
- **Drafts:** manually write in disabled mode, or request local AI when configured. Edit/history/export Markdown, optionally record a public URL. Exported never means published.
- **Profile & settings:** explicit revisioned preferences, job diagnostics/retries, importer state, Karakeep import, portable exports.

Optional synthetic examples (never run automatically): `.venv/bin/python scripts/demo.py`. All six labels start `SYNTHETIC`; they are not personal experience or verified sources.

## iPhone capture and private access

Follow [shortcuts/README.md](shortcuts/README.md) for precise construction of “存入我的库” and “语音记一笔”, with native Dictionary serialization and matching payloads. Follow [docs/PHONE_SETUP.md](docs/PHONE_SETUP.md) for iCloud path selection, private Tailscale HTTPS, failure recovery and real-device checklist. No installable `.shortcut` file or fake download URL is claimed.

The native Mac inbox has been created and configured at:

```text
~/Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/CareerInbox
```

Select that matching **Shortcuts/CareerInbox** folder in iPhone Files when building the shortcuts. Directory creation proves the Mac receiving folder is ready; it does not prove phone-to-Mac iCloud synchronization. Tailscale **1.104.7** is installed at `/Applications/Tailscale.app` and has been opened; its sign-in and macOS VPN approval still require you. No private HTTPS address has been issued or tested.

Default transport: iCloud Drive inbox → Mac scanner → local immutable archive + committed receipt → retrieval/classification jobs. iCloud is optional proprietary transport, not the database or backup. Phone online/Mac asleep capture and phone completely offline are separate tests. No phone or Apple Account permissions were fabricated.

One-shot scan of the configured inbox: `.venv/bin/python scripts/import_captures.py --once`. Worker already scans at startup and every 15 seconds. `GET /api/captures/{capture_id}` returns 404 until committed import. Files remain in the inbox. Missing attachments stay pending, partial JSON remains rejected/retryable, and a new follow-up note gets a new capture ID with `parent_capture_id`.

## Real local AI

This Mac is an M4 with 24 GB RAM. Existing `llama3.2:latest` and `phi3:latest` models were tried first; their small structured trials ran successfully, with semantic review kept separate from schema checks. The tiny existing `gemma3:270m` was not treated as an adequate default. The official free **qwen2.5:7b** model (Apache 2.0; approximately 4.7 GB of downloaded weights and approximately 5 GB GPU residency observed here) is now installed as the selected stronger candidate.

Prompt version **v6** specifies the required draft structures, including blog sections, timed YouTube outline and recording shots, and podcast discussion/interview questions. The complete real-source learning pipeline and independent assistant semantic sample review passed. Generated drafts also passed actual browser/editor/download checks. This Mac now runs `LLM_MODE=ollama` and `OLLAMA_MODEL=qwen2.5:7b`; Settings shows the current configuration. Short outputs can be sparse and phrasing may need editing; TEST_REPORT records observed quality limits. Models are not treated as factual authorities.

Reproduce the small model trial without downloading or using a paid API:

```sh
ollama list
# If not already running, open the Ollama app or run ollama serve in its own Terminal.
.venv/bin/python scripts/live_model_trials.py --model qwen2.5:7b --output test-results/live-model-qwen.json
```

Inspect the output for exact citations, bilingual negation, unknowns and unsupported claims. Trials use an isolated database and do not insert their synthetic materials into your library. The intended configuration after final review is:

```dotenv
LLM_MODE=ollama
OLLAMA_MODEL=qwen2.5:7b
```

`LLM_MODE=disabled` remains a working manual option. The end-to-end real-paper acceptance command is:

```sh
.venv/bin/python scripts/live_learning_check.py --model qwen2.5:7b
.venv/bin/python scripts/live_draft_ui_check.py
.venv/bin/python scripts/production_smoke.py
```

It starts isolated web/worker processes, uses real source retrieval and local inference, checks citations in Chrome, restarts the conversation, records a test outcome, and exports all four draft formats. Its records are explicitly acceptance data, not Amanda's research achievements. Read `test-results/live-learning/report.json` and review the actual generated wording before treating the run as accepted.

After changing `.env`, restart the workspace. Model timeout/context/output limits are configurable. Only one lease runs across workers; there is no cloud fallback. Source documents cannot execute commands or modify profile. Schema and source paragraph/quote validation failures retry finitely and remain visible. Context is bounded; stored history is not deleted. External URL extraction blocks private addresses and pins resolved public IPs while preserving HTTPS certificate identity.

## Karakeep

Karakeep **0.35.0** is running at **http://127.0.0.1:3000** in the isolated `career-karakeep` Compose project. The workspace's read-only API credentials are configured; choose **Import from Karakeep** in Settings. A local account has been provisioned with email delivery disabled; obtain its login from `data/karakeep-local/credentials.json` in your local editor. Do not share that file or commit it.

The real adapter uses official REST Bearer auth and pagination, stable external IDs, immutable upstream versions and local attachment copies. Live verification imported two synthetic records, preserved a real upstream edit as a new source, verified original image bytes, and reimported with zero duplicates. Its synthetic upstream bookmarks were then removed. See [docs/KARAKEEP.md](docs/KARAKEEP.md) and private evidence at `data/karakeep-local/live-evidence.json`.

Setup assets live in `deploy/karakeep/`; the web port is loopback-only, with independent named volumes. Slow network fetching is staged before the short database write transaction so captures remain usable. Reproduce the real integration check with `.venv/bin/python scripts/live_karakeep_check.py --verify`; the existing stack/account do not need to be created again.

## Backup, export, restore

Settings exports portable JSON (records/revisions/receipts/jobs) or Markdown. For a complete file bundle, use the SQLite online-backup script; it includes referenced originals/attachments and SHA256 manifest, not secrets:

```sh
mkdir -p backups
.venv/bin/python scripts/backup.py --database data/workspace.db --data-dir data --output backups/workspace.zip
.venv/bin/python scripts/restore.py backups/workspace.zip --destination /private/tmp/career-restored
```

Destination must not exist. Restore validates archive paths, file hashes, DB integrity, links and counts before making the destination visible. It never overwrites your working data. To inspect the restored copy while preserving the original:

```sh
DATABASE_URL=sqlite:////private/tmp/career-restored/workspace.db DATA_DIR=/private/tmp/career-restored CAPTURE_ARCHIVE_DIR=/private/tmp/career-restored/captures .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

A restored copy generates a new local app password because secrets are deliberately excluded. For replacing your primary data, stop services, keep an independent verified backup, and point configuration to the verified restored directory; do not delete the existing data. Karakeep's independent volumes and Ollama model blobs are outside this app backup; Karakeep has its own export/backup instructions.

## Verification commands

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/stress_test.py
.venv/bin/python scripts/worker_catchup_check.py
node --check app/static/app.js
.venv/bin/python -m compileall -q app scripts
.venv/bin/python -m pip check
```

Tests always use temporary storage and mock fixtures only in tests; stress uses 200 captures, 400 duplicate retries, five submitters and inexpensive test-only source retrieval. Real-model trials are separate above.

Playwright is installed and the actual browser suite has run successfully with the installed Google Chrome. Reproduce its isolated desktop/mobile checks:

```sh
.venv/bin/python scripts/ui_check.py
.venv/bin/python scripts/live_retrieval_trials.py --output test-results/live-retrieval.json
```

On another machine, install the pinned dependencies and provide Chrome with `scripts/ui_check.py --browser /absolute/path/to/chrome`. The suite defaults to `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`; no separate Chromium download is needed on this Mac.

The browser script starts its own temporary DB/server, checks real controls at 1440px and 390px, restarts, and writes screenshots/report under ignored `test-results/ui/`. Seven workflow groups passed with no JavaScript errors. The separate six-source live retrieval set passed, including an abstract-only paper and an intentionally inaccessible URL whose failure preserved the submitted note. It never uses your normal library. Read its result rather than inferring success from a build. See the requirement-to-evidence matrix in [TEST_REPORT.md](TEST_REPORT.md).
