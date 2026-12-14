# Amanda Career Workspace: a 20-minute technical walkthrough

Prepared for Amanda, 26 November 2026. Based on the implementation in this repository, its test evidence, and a fresh read-only service check. No passwords or API keys are included.

**You have a working Mac-hosted product.** The workspace, Ollama, and Karakeep responded during this walkthrough's preparation. The remaining acceptance work involves your iPhone, Apple/iCloud permissions, Tailscale login, and real-device testing. Those steps have not been silently completed for you.

Allow about **20 minutes to read the main walkthrough**. Actually constructing both Shortcuts and testing phone synchronization will take additional time. The operational reference at the end is for later use.

## Minutes 0–2: what you have, and where it lives

The product supports this sequence:

**Save something → ask a real question → choose a small action → record the result → optionally make a sharing draft.**

Every stage is useful independently. Saving a paper does not obligate you to read it. Asking a question does not accept an action. Exporting a draft does not publish anything.

The three main pages are views into the same persistent workspace:

| Page | Your experience | What produces it |
|---|---|---|
| Today | Resume a conversation, see one accepted action, inspect up to three saved candidates | Python selects existing database records using explicit priorities and feedback |
| Library | Save, search, inspect originals, attachments, sources and processing states | Local SQLite records, file archives and a text search index |
| Projects | Organize questions, sources, priorities, actions, outcomes and drafts | Relationships between records; one item can belong to multiple projects |

**Today is not an autonomous web discovery agent.** It chooses from what you have saved. Its candidate ordering uses focus/project relationships, feedback and a limited exploration slot. It does not continuously search LinkedIn or infer that you agreed to a task.

Open **http://127.0.0.1:8765** on this Mac. `127.0.0.1` means “this computer.” Port `8765` identifies the workspace's web server. Username is `amanda`; your password remains in `data/app-password.txt` unless you override it through configuration.

The repository is `~/Desktop/me-os`. The primary database is `data/workspace.db`, relative to that folder. Your browser displays and edits server-held records; closing a tab does not erase them. A stopped server makes them temporarily inaccessible through the UI, rather than deleting them.

## Minutes 2–5: the stack, explained by responsibility

A **stack** is the set of components that cooperate to deliver the product. Here there are two application groups: the custom workspace runs directly on macOS; Karakeep runs separately in containers.

| Layer | Actual technology | Its job |
|---|---|---|
| Browser interface | HTML, CSS, ordinary JavaScript; Jinja2 templates | Draw pages, forms, dialogs, states and responsive layouts |
| Web server | Python 3.12, FastAPI, Uvicorn | Accept browser requests, authenticate, validate inputs and return pages/JSON |
| Input/output contracts | Pydantic and Pydantic Settings | Check data shapes/types; load `.env` configuration |
| Database access | SQLAlchemy | Read and write SQLite through Python models and transactions |
| Database | SQLite with WAL and foreign keys | Persist records, relationships, history, receipts and jobs |
| Schema changes | Alembic | Apply versioned database migrations on startup |
| Search | SQLite FTS5 plus a Chinese substring fallback | Find saved text; this is lexical search, without a vector database |
| Background work | A separate Python worker and SQLite jobs table | Import captures, retrieve pages, classify, answer and draft |
| Web retrieval | HTTPX and Beautiful Soup | Download allowed public pages and extract readable text |
| Local AI | Ollama with `qwen2.5:7b` | Run classification, grounded answers and drafts on the Mac |
| Bookmark integration | Karakeep 0.35.0 REST API | Import bookmarks, original assets and upstream changes |
| Karakeep runtime | Docker Compose using Colima; Karakeep, Chrome, Meilisearch 1.55.0 | Run the separate bookmark service, its browser and search |
| Phone capture | Apple Shortcuts, Files, dictation/recording, iCloud Drive | Create capture packages and carry them to the Mac |
| Private phone browsing | Tailscale app and Serve HTTPS | Forward a private phone connection to the local web server |
| Verification | pytest, Playwright with real Chrome, dedicated scripts | Test persistence, workflows, failures, live integrations and recovery |

For reproducibility, [requirements.lock](requirements.lock) pins Python packages, including FastAPI 0.141.1, Uvicorn 0.54.0, SQLAlchemy 2.0.51, Alembic 1.18.5, Jinja2 3.1.6 and Playwright 1.65.2. Those are this installation's versions, not a claim that they will always be the newest.

The UI uses JavaScript `fetch` requests to `/api/...`. For example, submitting a question sends a request to FastAPI. FastAPI saves the question and a job; the browser can then show “queued.” Later, polling refreshes processing results. Generation is not a live token stream: the Ollama request uses `stream=false`, and the completed validated answer is saved before display.

There is no separate Node production server, React build service, Redis, Celery or Kubernetes deployment to operate here. Node was used for JavaScript syntax checks during development. The SQLite jobs table supplies the queue that a larger system might put in a separate service.

### How the components connect

```mermaid
flowchart TD
    MacBrowser[Mac browser] --> Web[FastAPI and Uvicorn :8765]
    PhoneBrowser[iPhone Safari] --> Private[Tailscale private HTTPS]
    Private --> Web
    PhoneCapture[iPhone Shortcuts] --> Cloud[iCloud Drive capture packages]
    Cloud --> Inbox[Mac CareerInbox folder]
    Inbox --> Worker[Python worker]
    Web --> DB[(SQLite records and jobs)]
    Worker <--> DB
    Worker --> Files[Local original-content archive]
    Worker --> Ollama[Ollama :11434 and Qwen]
    Worker --> Public[Public source websites]
    Worker --> Karakeep[Karakeep API :3000]
    Karakeep --> KKData[Separate Docker data volumes]
```

If your Markdown viewer does not render Mermaid, read the arrows this way: the web server and worker share the workspace database. The worker calls Ollama, websites and Karakeep as needed. Phone capture arrives through files; phone live browsing arrives through Tailscale. These are independent paths.

## Minutes 5–7: what is actually stored

An **item** is a saved thing: a paper, repository, opportunity, product, idea or note. Its **source versions** hold preserved text used as evidence. A **thread** holds a conversation about selected items. An **action** records something proposed or chosen; an **outcome** records what happened. A **draft** organizes only records you explicitly selected.

The implementation uses a flexible `records` table: each row has an ID, a type, JSON data and timestamps. It does not have a separate SQL table for every product concept. Supporting tables provide structure:

| Table | Meaning |
|---|---|
| `records` | Profile, projects, items, sources, attachments, messages, actions, outcomes, drafts and other domain records |
| `links` | Explicit relationships between record IDs, checked with foreign keys |
| `revisions` | Previous record content preserved when edits occur |
| `receipts` | Proof that a particular capture package committed successfully |
| `jobs` | Durable work, attempts, states, retry times and worker leases |
| `idempotency` | Recognizes repeated submissions with the same request identity |
| `item_fts` | Search index over saved item/source text |

A **transaction** groups related database changes so they commit together. A **foreign key** prevents a relationship pointing at a nonexistent record. **WAL**, SQLite's write-ahead log, supports useful read/write concurrency; it does not turn SQLite into an unlimited multiuser database.

Original material and derived material have different roles. Your original Chinese/English note, capture envelope and attachment bytes are preserved. Retrieved text becomes a source version. AI summaries, classifications and answers are derivatives. A correction or new upstream version does not silently rewrite the source an older answer cited.

Repeated delivery is handled by **idempotency**: the same capture ID and same content return the existing result. Reusing that ID with different content is a conflict. Saving the same URL with a new thought is allowed; URL grouping must not erase the new note.

Useful locations:

- `data/workspace.db`: the primary records and queue.
- `data/captures/`: archived capture packages and original content handled by the capture subsystem.
- `data/inbox-status.json`: scanner results, including pending attachments and rejected packages.
- `.env`: service settings and private keys; do not share its contents.
- `data/app-password.txt`: generated workspace login secret.
- `data/karakeep-local/`: private Karakeep setup credentials and live-test evidence.
- `test-results/`: verification artifacts, screenshots and generated test outputs, excluded from Git.

**A storage check for you:** the repository is on Desktop. Check whether macOS “Desktop & Documents Folders” synchronization covers this folder. The intended active database/archive storage is outside iCloud; a path on Desktop alone does not prove that. If Desktop is synchronized, relocate the workspace or its configured data/archive to a confirmed nonsynchronized directory before adding sensitive material. `.gitignore` prevents Git inclusion, not cloud synchronization. The walkthrough has not changed your Apple settings.

## Minutes 7–9: follow one capture through the system

Imagine sharing an opportunity and saying: “先不要申请；帮我确认有没有资助。” The capture should preserve that wording, rather than turn it into an application task.

1. **Shortcut receives your input.** It handles a URL, text, image or file. It does not scrape everything on your screen or watch your clipboard history.
2. **It creates an ID and timestamp.** All objects from this share belong to that capture.
3. **It saves attachments and `capture.json`.** The JSON describes the original text, URLs, input method, filing instruction and attachment paths.
4. **iCloud carries the folder to the Mac.** Phone-side save and Mac-side arrival are separate events. Upload/download can be delayed.
5. **The worker scans the configured inbox.** It validates JSON, paths, allowed files and complete attachments. If an attachment has not arrived, that package waits; unrelated valid packages can still import.
6. **The importer archives and commits.** It preserves originals, creates linked records, and writes a receipt only after successful import.
7. **Processing happens afterward.** A public URL can queue retrieval, followed by local classification. Saving does not require successful AI inference.

The scanner checks on worker startup and periodically at roughly 15-second intervals when the worker returns to its loop. A long model call can delay that next scan: there is not a second independent always-running scanner inside the supervisor. Browser capture remains a separate web request path.

A representative package is shown below. It is an **illustration**, not proof of a phone run; create a fresh ID/time for each actual capture.

```json
{
  "schema_version": 1,
  "capture_id": "7417daca-2bde-4b92-a13a-44794dcefb75",
  "created_at": "2026-11-26T10:00:00-08:00",
  "kind_hint": "note",
  "original_text": "不要申请 yet — 20 分钟\nFunding unknown.",
  "urls": [],
  "user_note": "",
  "capture_instruction": "先核实，不要自动设任务。",
  "attachments": [],
  "input_method": "typed"
}
```

Shortcuts must use a **Dictionary** with real Array values, then serialize it. Hand-building JSON with pasted dictation can break quotes and newlines. An attachment entry uses a relative path such as `assets/screenshot.png`; the file must actually exist. The Mac computes its real size and SHA-256 fingerprint.

Optional remarks are a second capture with `parent_capture_id` pointing to the first. That is why canceling the optional note must not undo the original save. The full protocol is [shortcuts/capture-schema.json](shortcuts/capture-schema.json).

Filing is deliberately conservative. An explicit supported instruction such as “放进创业” can match an existing project named 创业. Ambiguous instructions remain saved for review. AI project suggestions do not automatically change your projects, and an instruction containing “不要” must not become a positive command by losing the negation.

## Minutes 9–12: how local AI answers, and what it cannot guarantee

**Ollama is the local model server; Qwen is the model it runs.** The workspace sends HTTP requests to Ollama at `127.0.0.1:11434`. This Mac has an M4 and 24 GB RAM. Existing llama3.2 and phi3 models were tried first; Qwen2.5:7b was then added for stronger bilingual structured output. Its download was approximately 4.7 GB, with about 5 GB GPU residency observed in the trial. Existing models were preserved.

No paid API fallback is configured. Local inference still depends on the Mac being awake and Ollama responding. Source retrieval needs network access; it is distinct from model inference.

When you ask about a saved paper:

1. The web process commits your question before inference starts.
2. The worker gathers bounded context from the thread's selected items, relevant project fields, recent messages and open questions.
3. It includes source version IDs, paragraph IDs, text excerpts and coverage labels. User notes are separate from retrieved paper evidence.
4. It loads versioned instructions from `app/prompts/`; the current prompt version is `v6`.
5. It calls Ollama with a required JSON schema. Pydantic validates the returned structure.
6. The server checks each citation against the allowed context **and the actual saved source paragraph**, then saves the answer and metadata.

The adapter supplies the schema both in the API's `format` field and in the prompt, following [Ollama's structured-output guidance](https://docs.ollama.com/capabilities/structured-outputs). Structured output helps enforce fields; it does not establish factual truth.

A citation must name an allowed source version and paragraph, quote text that really occurs there, and use the saved URL. That blocks fabricated IDs, unrelated sources and artificial quotes spanning joined excerpts. It does **not** prove that a genuine quote logically supports every sentence the model wrote. You still need to inspect the meaning.

Coverage is decided by stored source information rather than the model's self-assessment. An arXiv abstract is `abstract_only`. A login wall, title-only response or failed retrieval does not become “full paper read.” The public-page retriever handles HTML/plain text; a saved PDF or screenshot is not automatically parsed or OCR'd in this MVP.

### Stored history is larger than model memory

The full saved conversation survives restart. Each new inference receives only a bounded subset. Current code caps source context at about 5,000 characters under the configured settings, with individual paragraph excerpts bounded; recent-message snippets and question text are also limited. The model is not automatically searching every old chat or every paragraph in a large library.

Consequently, if an old point matters, restate it or attach the relevant source. “It is in my history” does not imply “it was included in this request.” There is no embeddings/vector retrieval pipeline or automatic fine-tuning on your data.

Current configuration: 8,192 context tokens, up to 1,600 generated tokens, HTTP timeout 120 seconds, temperature 0. These are limits/settings, not latency guarantees. Large selections can be rejected with an instruction to select less material. Prompt/model/input hashes and generation timestamps are recorded for traceability.

### Why failed AI does not lose your capture

The job has a persistent state: `queued`, `running`, `retry_wait`, `succeeded` or `failed`. A **lease** temporarily assigns ownership to one worker. Current default lease is 300 seconds, and code ensures it exceeds the configured inference timeout by a margin. An expired lease can be reclaimed; a stale worker cannot later append duplicate successful output.

The queue serializes work across workers using the same database. Default maximum attempts is three, with increasing retry delay. A failure stays visible, and you can retry after fixing the service. Long work is outside the main write transaction where appropriate. Database commits remain atomic. Retrieval failures may be recorded directly on the item as unavailable content instead of repeatedly pretending the URL is readable.

## Minutes 12–14: actions, outcomes, drafts and Karakeep

There are two kinds of “to-do” here: **product actions you choose** and **setup work needed to finish phone acceptance**. The latter is listed next; it is not secretly inserted into your Today task list.

A product action moves through proposed/accepted/done/paused/dropped states. A proposal is not a commitment. Today shows one accepted action, even if other accepted actions exist. You can reduce its scope, pause it or drop it. An outcome records observations, learning, remaining uncertainty or an artifact URL; it does not require a new action afterward.

For a practical first project, create “Understand one evaluation method,” enter why it matters and a completion condition, then set focus rank 1. Save a source, ask one bounded question, and accept something like “Check one citation in five minutes.” Record whether the cited text actually supported the answer. This is a real outcome even if you did not run an experiment.

Sharing drafts read an explicit list of selected item/message/action/outcome IDs. They do not automatically read your entire profile, all project chats or unselected outcomes. A selected answer contributes its own citation excerpts, without opening unrelated full documents. Draft output supports:

| Format | Implemented structure |
|---|---|
| Short | Concise note; adjustable target of 100–1,000 Chinese characters/English words; sparse material may produce less |
| Blog | Question, argument/hypothesis, recorded evidence, limitations and open questions |
| YouTube | Approximately three-minute outline, ordered proposed demo and shots to record |
| Podcast | Theme/context, actual discussion questions, interview follow-ups and limits |

The body separates verbatim excerpts of selected wording from AI-organized writing. Uncertainties are visible and exported. Edits have history; your edit cancels or wins over pending AI replacement. Export marks a draft **exported**, not **published**. Nothing contacts guests, posts to social platforms or produces a video automatically.

The real model trial passed the documented sample, but its short note was below the nominal length target, one video phrase presupposed an unspecified issue, and some podcast questions were repetitive or loosely phrased. Review before sharing. See [the evidence report](TEST_REPORT.md), including the independent assistant review; this was not a human editorial certification.

### Karakeep's separate role

Karakeep is a bookmark collection service at **http://127.0.0.1:3000**. The workspace is the learning/action layer. You can capture directly in the workspace without going through Karakeep.

In Settings, **Import Karakeep bookmarks** creates a durable import job. The adapter reads the local service with a read-only API key, follows cursor pagination, and maps stable bookmark IDs to workspace items. It reads pages rather than claiming a nonexistent modified-since filter. Unchanged bookmarks are skipped; changed content produces new saved versions while retaining local originals and notes. There is no automatic writeback or assumed continuous synchronization.

Karakeep's Docker Chrome supports its own browsing tasks; Meilisearch supports its search. The custom workspace instead uses HTTPX/Beautiful Soup and SQLite FTS5. Karakeep's optional AI automation is disabled here; workspace AI talks directly to host Ollama.

## Minutes 14–18: your setup steps, in order

The following order gets useful phone capture working before adding live phone browsing. You do not need to reinstall Python, download another model or create the local Karakeep account again.

### Step 1 — verify your Mac workspace and set your direction

**Technology:** browser → FastAPI → SQLite. **Requires you:** local login and personal preferences.

1. Open http://127.0.0.1:8765 on the Mac.
2. If necessary, open Terminal and run:

   ```sh
   cd ~/Desktop/me-os
   cat data/app-password.txt
   ```

3. Log in as `amanda` using that local password. Do not paste it into chat.
4. In **Profile & settings**, set your goals, constraints, interests, weekly time budget and visible focus count.
5. In **Projects**, create one question with a useful completion condition and focus rank 1.
6. Confirm Settings shows Qwen, a configured inbox and configured Karakeep. “Configured” means settings exist; it does not prove a phone connection.
7. Check the Desktop/iCloud storage issue described earlier before entering private material.

**Done when:** a profile edit and project survive a page reload, and you know where your database will be stored.

### Step 2 — confirm that both devices see the same inbox

**Technology:** Apple Account + iCloud Drive + Files/Finder. **Requires you:** account authentication and sync permissions.

1. On iPhone, open Settings → your name → iCloud → Drive/iCloud Drive and enable device synchronization.
2. On Mac, open System Settings → your name → iCloud → Drive and enable Mac synchronization if needed. Use the same Apple Account. Menu wording varies; [Apple's iCloud Drive setup](https://support.apple.com/en-us/118443) shows the current controls.
3. In iPhone Files, locate **iCloud Drive → Shortcuts → CareerInbox**. This folder was prepared in the Mac's existing native Shortcuts container. Investigate account/sync differences if it is missing instead of immediately making a second unrelated folder.
4. In Finder, use Go → Go to Folder and enter:

   ```text
   ~/Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/CareerInbox
   ```

5. Compare what both devices show. This exact Mac path is already in `.env` as `CAPTURE_INBOX_DIR`.

**Done when:** a harmless test file created through the phone's Files workflow is visible in this Mac folder. That checks file transport; successful capture JSON import is a separate next check. Keep temporary test material clearly labeled.

### Step 3 — build “存入我的库”

**Technology:** native Shortcuts actions, Dictionary/JSON, file attachments and iCloud. **Requires you:** constructing the shortcut, choosing the destination, approving access.

Use [the exact action-by-action recipe](shortcuts/README.md#1-存入我的库) alongside these milestones. There is no downloadable `.shortcut` file to install.

1. Create the named shortcut and enable **Show in Share Sheet** for URLs, Text, Images and Files.
2. Add the no-input branch: explicitly choose current clipboard or typed input. Clipboard access happens only when you choose it.
3. Add the documented ID/timestamp/folder block. Each run gets its own folder; timestamps include a timezone.
4. Initialize empty lists for text parts, URLs and attachment entries. Loop through input objects, preserving text and saving original files in the capture's `assets` folder.
5. Build the Dictionary with the exact fields/types shown in the recipe. Arrays must be real arrays, and `schema_version` must be the number 1.
6. Serialize the Dictionary, name it `capture.json`, and save it into that capture folder. Turn off overwrite. Display the “saved to inbox, waiting for sync/processing” notice only after Save File succeeds.
7. Add the optional note **after** this initial save. Its new capture points back through `parent_capture_id`; cancellation leaves the original intact.
8. Grant the requested folder access on your device. Test plain typed text before complex screenshots/multiple objects.

**Done when:** the phone JSON and Mac Library show matching text, a link and an original image; canceling the optional note leaves the initial item saved. Shortcut success alone is not a Mac import receipt.

### Step 4 — build “语音记一笔,” then optionally attach Back Tap

**Technology:** Apple dictation, keyboard/recording fallback, the same capture protocol. **Requires you:** language choice and device permissions.

1. Follow [the voice recipe](shortcuts/README.md#2-语音记一笔). Start with a menu offering **听写 / 打字 / 保存录音**.
2. Dictation stores the returned text without application rewriting. If dictation fails, rerun using typing or recording. Test your normal Chinese/English mix.
3. Save the transcript into `original_text` and the filing wording into `capture_instruction`; the recipe keeps the full spoken instruction. Choose an input-method label matching what actually happened.
4. Audio fallback saves the original recording as an attachment. **No Whisper/transcription service is installed for saved recordings in this MVP.** Dictation text is Apple's returned transcript, not proof of word-perfect speech recognition.
5. Add the shortcut to Home Screen. Optionally choose Settings → Accessibility → Touch → Back Tap → Double Tap → the shortcut. This is tapping the phone's back, not an app's content. See [Apple's Back Tap instructions](https://support.apple.com/en-us/111772).
6. Try: “一个 eval idea；先花二十分钟理解；放进创业；先别设任务。” Inspect the result rather than assuming speech recognition preserved every negative and number.

**Done when:** transcript and filing instruction reach Library intact, an audio-only fallback remains honestly untranscribed, and the chosen entry point works on your actual iPhone.

### Step 5 — enable private live browsing with Tailscale

**Technology:** Tailscale private networking and Serve HTTPS → local FastAPI. **Requires you:** sign-in, VPN permission and your device-access policy.

1. Open the installed `/Applications/Tailscale.app`; complete sign-in and macOS VPN/network-extension prompts.
2. Install/open Tailscale on iPhone, approve its VPN prompt and sign into the same account/network.
3. Review access so only your intended identity/devices can reach this Mac. Keep workspace authentication enabled.
4. With the workspace running, run:

   ```sh
   /Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg http://127.0.0.1:8765
   /Applications/Tailscale.app/Contents/MacOS/Tailscale serve status
   ```

5. Complete any HTTPS-enablement prompt. Copy the actual HTTPS address returned by `serve status`; no address is predetermined in this document.
6. On iPhone with Tailscale connected, open it in Safari and enter the workspace login. Test a saved conversation on Wi-Fi and cellular.

Serve exposes the service within the private network; this setup does not use public Funnel or router port forwarding. An added Home Screen icon still requires the Mac to be available. See [Serve's overview](https://tailscale.com/docs/features/tailscale-serve) and [CLI reference](https://tailscale.com/docs/reference/tailscale-cli/serve).

**Done when:** the actual private HTTPS URL loads your library and preserves a conversation through reload on both network types. This step is independent of iCloud capture.

## Minutes 18–20: prove the phone path and establish a routine

Run these with clearly labeled test material. Record IDs, device/iOS version, network state and results in a private note. Do not mark a row passed merely because the desktop simulation passed.

| Test | Your steps | Expected result |
|---|---|---|
| Link and note | Share a LinkedIn opportunity and add a Chinese/English note | URL and unchanged note appear together; inaccessible content is labeled honestly |
| Text | Share text containing quotes, a newline, a number and a negative | These survive capture and import |
| Image | Share a screenshot | Original file is viewable/downloadable; no false OCR claim |
| Optional note cancellation | Save a link, then cancel adding a remark | Initial link still imports |
| Voice and fallback | Dictate; then separately try typed and audio paths | Correct input-method labels; no invented audio transcript |
| Sleep/wake | Stop the workspace or let Mac sleep; capture on an online phone; wake/start | Files eventually arrive and import once; processing follows |
| Repeat delivery | Rescan the same completed package | Same record/receipt, no extra duplicate |
| Private Safari | Ask, inspect a citation, reload and continue | Actual Mac-backed history and truthful queue states |
| Save failure | Use a clearly isolated test destination that cannot save | No false success notice; preserve the original elsewhere |

Phone completely offline is a separate experiment. The chosen iCloud transport has no verified fully offline guarantee. Use Notes/Voice Memos/Files to retain important input if saving fails. Do not confuse “Mac asleep while phone is online” with “both devices offline.”

For daily use, save first and organize only when useful. Check one source-grounded answer, choose a small action only if you want it, and record what actually happened. The morning acceptance data is isolated; your production library was left empty rather than filled with invented personal examples.

The implementation has **104 passing automated tests**, real desktop/390px browser workflows, real Ollama and Karakeep checks, four generated-format browser/download checks, an isolated 200-capture/400-retry stress test, real worker-process catch-up and isolated backup/restore verification. These establish the documented tests, not universal correctness or phone success. The full requirement mapping is [TEST_REPORT.md](TEST_REPORT.md).

## Operational reference: commands and failure diagnosis

This reference is additional to the timed reading. Run commands from the repository root unless stated otherwise.

### Start, stop and restart

```sh
cd ~/Desktop/me-os
./scripts/start.sh
```

Startup applies Alembic migrations, starts the web server, then the worker. It refuses a second owned supervisor. If already running, just open the browser. To restart:

```sh
./scripts/stop.sh
./scripts/start.sh
```

In foreground, keep Terminal open; Ctrl-C stops the owned processes. For background operation after stopping the existing supervisor:

```sh
nohup ./scripts/start.sh > data/service.log 2>&1 &
```

The supervisor is not an installed macOS login/boot service. After reboot, verify the workspace, Ollama and container runtime separately. Mac sleep interrupts live service availability; the app does not prevent sleep. Closing the browser tab is different from stopping the supervisor.

Karakeep has its own lifecycle:

```sh
colima status
docker compose --project-directory deploy/karakeep ps
# If the runtime is stopped:
colima start
# Start this existing Karakeep stack:
docker compose --project-directory deploy/karakeep up -d
# Stop it without deleting volumes:
docker compose --project-directory deploy/karakeep stop
```

The workspace start script does not start Colima or Ollama for you. Open the installed Ollama app if needed; `ollama list` shows installed models. Do not start a second model server on an already-used port.

### Check a delayed capture

Look in Settings → Mac inbox and Background jobs. Then distinguish the failing stage:

| Symptom | Likely stage | Next check |
|---|---|---|
| Nothing in Mac CareerInbox | Files/iCloud transport | Phone Save File result, correct folder/account, upload/download status |
| Package present but pending | Attachment completion | All relative files present and fully downloaded; sizes/hashes if declared |
| JSON rejected | Capture format | Dictionary types, valid timestamp, fresh ID and safe relative paths |
| Item saved, no summary | Retrieval/model job | Queue state, Ollama reachability, source access/coverage |
| Phone Safari fails but Mac works | Private networking | Tailscale connections, actual Serve URL, permissions and Mac wake state |
| Everything disappears only when server stops | Availability | Restart the supervisor; do not create a replacement blank database |

One manual scan uses the existing configuration:

```sh
.venv/bin/python scripts/import_captures.py --once
```

An identical rescan is safe. Do not mutate an already imported capture ID to add new content; create a new capture or follow-up. Do not delete inbox originals until import and backup have been verified.

### Back up and practice restoring

A Settings JSON/Markdown export is portable content. A full backup also contains the database and original files. The backup script uses SQLite's snapshot API, so it can create a consistent database copy while the app runs; files are checked against hashes.

```sh
.venv/bin/python scripts/backup.py \
  --database data/workspace.db \
  --data-dir data \
  --output backups/first-user-backup.zip

.venv/bin/python scripts/restore.py \
  backups/first-user-backup.zip \
  --destination /private/tmp/amanda-restore-check
```

Use a new backup filename and a nonexistent restore destination on later runs. The commands refuse overwriting existing outputs. Restore validates paths, file hashes, database integrity and relationships; it does not replace your working data. `/private/tmp` is suitable for an isolated check, not your only durable backup location.

The bundle excludes application passwords/configuration and separate Karakeep volumes/model blobs. Imported Karakeep content can be in the workspace backup; unimported bookmarks remain in Karakeep. Keep a protected independent backup copy, and preserve private configuration separately. iCloud synchronization and `.gitignore` are not backup systems. A restored installation needs its own configuration and authentication; see [README's restore procedure](README.md#backup-export-restore).

### What leaves the Mac, and what remains local

| Operation | Data boundary |
|---|---|
| Qwen generation | Selected context goes to local Ollama; no configured paid/cloud-model fallback |
| URL retrieval | Requests go to the source website; the app does not supply your browser's private login session |
| Phone capture | Packages travel through Apple's iCloud service |
| Phone live browsing | Private-network connection to the Mac through Tailscale |
| Karakeep import | Local workspace reads local Karakeep API; Karakeep may separately retrieve bookmark websites |
| Manual export or external-assistant context pack | Creates a file for you; sending it to another service is your separate action |

Local AI does not mean every surrounding service is offline. Likewise, local files are not automatically encrypted by this app. File permissions, your Mac account/disk protection, chosen sync settings and backup destination remain relevant. Credentials should stay in their private files rather than this guide or a Git commit.

### What remains on the to-do list

| Owner | Task | Status / completion evidence |
|---|---|---|
| You | Set profile and first project | Your real preferences survive reload |
| You | Check Desktop synchronization and intended data location | Database/archive confirmed outside synchronization |
| You | Confirm Apple Account and CareerInbox transport | Phone-created file arrives in correct Mac folder |
| You | Construct and authorize both Shortcuts | Real link/text/image/voice/fallback tests pass |
| You | Tailscale login, VPN permissions and own-device policy | Actual private HTTPS Safari conversation works |
| You + follow-up debugging if needed | Run sleep/wake/save-failure/device checklist | Record real results; fix any revealed device-specific issue |
| You | Choose backup destination and try restore | Verified independent backup and isolated restore |
| Later, optional | Auto-start at login, OCR, RSS, richer retrieval/search | Not installed or implied by the current MVP |

No extra model purchase, public hosting, domain purchase, paid AI subscription or new local Karakeep signup is required for this setup. Optional features should wait until the phone acceptance path is actually checked.

### Where to look if you want to read the code

Start with [app/main.py](app/main.py) for API routes, authentication and product controls; [app/static/app.js](app/static/app.js) for browser behavior; [app/models.py](app/models.py) for storage; [app/services/core.py](app/services/core.py) for record creation, versions and filing; [app/services/captures.py](app/services/captures.py) for import validation; [app/services/jobs.py](app/services/jobs.py) for queue/context/citations; [app/adapters/ollama.py](app/adapters/ollama.py) for model requests; and [app/adapters/karakeep.py](app/adapters/karakeep.py) for bookmark integration.

For ongoing operation, use [MORNING_README.md](MORNING_README.md), [NEXT_STEPS.md](NEXT_STEPS.md), [phone setup](docs/PHONE_SETUP.md), [Shortcut construction](shortcuts/README.md), [Karakeep details](docs/KARAKEEP.md), and [the product contract](Amanda_Career_Workspace_MVP_Spec.md). The explanation above describes the current implementation; the spec also contains future ideas that are not installed features.
