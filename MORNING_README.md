# Morning handoff

The local product is built and its desktop services work. The earlier sandbox restrictions are resolved. **Real iPhone/iCloud/private Safari acceptance is still pending, so this is not a claim that all MVP acceptance is complete.** The app is running with local Qwen2.5:7b, inbox import and Karakeep connected.

## 1. Open the product

**Workspace: http://127.0.0.1:8765**. Username **amanda**. Read the generated password on your Mac:

```sh
cd ~/Desktop/me-os
cat data/app-password.txt
```

Karakeep is running at **http://127.0.0.1:3000**. Its separate local login is in `data/karakeep-local/credentials.json`; the workspace already has a read-only integration key. These credentials are private and excluded from Git. The actual library starts empty; acceptance data is isolated.

Workspace stop/restart:

```sh
cd ~/Desktop/me-os
./scripts/stop.sh
./scripts/start.sh
```

`start.sh` applies migrations and supervises web+worker. Ctrl-C stops both; leave its Terminal open, or use the documented `nohup` command in [README](README.md). Current background log: `data/service.log`. Mac sleep pauses live web/AI; wake resumes processing. Karakeep start/stop commands: [integration setup](docs/KARAKEEP.md).

## 2. Five-minute walkthrough

1. **Profile & settings:** enter your goal, available time and constraints. In **Projects**, create a real question, completion condition and focus rank1.
2. **Save something:** paste a link plus a Chinese/English note, or select an image. Find it in **Library** and inspect original wording, immutable source versions, coverage and attachments. Inaccessible pages keep their URL/note and show a truthful failure.
3. Associate a source with the project and **Ask a question**. Inspect the saved source behind a citation. Reload and continue the same conversation. The local model only sees selected saved context; an abstract is not full paper access.
4. Accept one small action, then record what happened and what remains uncertain. Pause/shrink/drop is allowed; no follow-up task is forced.
5. Create a sharing draft from **only checked records**. Choose short/blog/video/podcast; short length is adjustable. Review original-wording references, AI organization, uncertainties and versions. Edit and export Markdown. Export does not publish.

Manual questions, external-answer import, actions, outcomes and drafts work even when Ollama is unavailable. Optional synthetic examples remain opt-in, clearly labeled, and were not seeded into your library.

## 3. Implemented and verified

- Responsive Today/Library/Projects, real capture/project/profile/conversation/action/outcome/draft controls and states. Actual Chrome1440px/390px workflow checks passed with zero JavaScript errors and real restart persistence.
- Immutable originals/attachments/source versions, deduplication, parent notes, FTS search, explicit profile revisions, user-controlled actions/feedback and selected-only drafts.
- Durable serial jobs, finite retries, interruption recovery, delayed attachment catch-up, importer fairness and truthful error states. Four real worker subprocesses verified stop/add/restart catch-up without duplicates using isolated simulated phone packets.
- Six real source retrieval checks, including a real paper abstract and inaccessible URL.
- Actual local Karakeep import, upstream edit, reimport/deduplication and original image SHA verification. Local read-only adapter configured.
- Actual local Ollama paper classification and source-grounded browser conversation, citation modal and process restart. All four generated formats passed actual editor/download checks and independent assistant semantic review; minor editorial caveats remain in TEST_REPORT.
- **104 automated tests passed**, plus isolated stress:200 captures,400 duplicate retries,5 submitters, exactly200 records, zero errors, queue recovery without duplicate outputs.
- Backup/isolated restore checks compare files/hashes/relationships; a fresh Python process continues restored history.

Exact counts, commands, limitations and requirement evidence: [TEST_REPORT](TEST_REPORT.md). Installed dependencies are pinned in `requirements.lock`; configuration template is `.env.example`. No paid model/API, publication, purchase or external message was used.

## 4. Implemented, awaiting real-device verification

Two exact action-by-action Shortcut recipes and matching JSON packets: [shortcuts/README](shortcuts/README.md). Receiving side and Mac inbox path are configured. The existing native iCloud Shortcuts container was found and `CareerInbox` prepared. This proves directory/configuration readiness, **not iCloud synchronization**.

Tailscale1.104.7 is installed and opened on the Mac after verifying the official checksum/signature. Its VPN/system-extension permission and account sign-in still require you. No private phone URL or successful phone test has been fabricated.

## 5. Genuinely unfinished acceptance

Real LinkedIn/text/screenshot/multiple-object sharing; bilingual dictation/Back Tap/fallback; optional-note cancellation; Mac asleep→wake→iCloud catch-up; actual save/sync failures; and private Safari on Wi-Fi/cellular remain unverified. Fully offline phone capture is not guaranteed by the selected iCloud transport. Local model verification passed the documented sample; read TEST_REPORT for editorial caveats and preserved failed iterations.

## 6. Exact steps requiring you

1. In the opened **Tailscale** Mac app, approve the macOS VPN/system-extension prompts and sign into your account. Install/sign in to Tailscale on your iPhone with the same account. Restrict tailnet access to your own devices.
2. Enable iCloud Drive on both devices with your Apple Account. In Files/Finder confirm **iCloud Drive → Shortcuts → CareerInbox** is the same synchronized directory. The Mac receiver is already configured; do not create an unrelated second folder.
3. Build **存入我的库** and **语音记一笔** following [the exact recipes](shortcuts/README.md); select CareerInbox, grant Files/dictation access and optionally assign Back Tap. No importable shortcut or download link is falsely claimed.
4. After Tailscale login, follow [private Safari setup](docs/PHONE_SETUP.md), including `Tailscale serve --bg http://127.0.0.1:8765`. Use the actual returned private HTTPS URL and workspace login. Never substitute localhost on your phone.
5. Run the real-device checklist in that document: LinkedIn link+bilingual note, text, screenshot, voice/fallback, Mac asleep/wake, save failures, private conversation/reload. Record actual IDs/results. Desktop simulations do not complete these checks.

## 7. Optional improvements

No OCR/RSS or other roadmap expansion. Work prioritized the mandatory product and reliability. Private data, credentials, models, databases, generated exports/backups and test artifacts stay out of Git.
