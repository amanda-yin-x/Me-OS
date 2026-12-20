# iPhone + Mac setup and acceptance

Implemented receiving side: JSON capture protocol, safe attachment archive, idempotent receipts, periodic worker inbox scan, and authenticated responsive app. **Not yet verified:** actual iPhone shortcuts, dictation, iCloud propagation, lid-close recovery, and Safari over a private HTTPS URL. No phone was accessed or Apple Account login performed by the build. The existing native Mac Shortcuts container was inspected, a CareerInbox directory was created there, and the receiver was configured. Real desktop Chrome checks passed separately; none of these steps prove iPhone capture or iCloud synchronization. Evidence is separated in TEST_REPORT.md.

## iCloud inbox

1. On iPhone and Mac confirm iCloud Drive is enabled for the same Apple Account. The Mac-side `CareerInbox` has already been created inside the real native Shortcuts container. In iPhone Files select the matching `iCloud Drive/Shortcuts/CareerInbox`; if it is absent, investigate account/sync status before creating a separate unrelated folder.
2. On Mac locate the same directory in Finder and wait for it to download. If available, right-click → **Keep Downloaded**. Do not assume an absent/cloud-only file has arrived.
3. `CAPTURE_INBOX_DIR` is already configured in the private `.env` to `~/Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/CareerInbox`. Here `~` denotes the macOS home folder. Use the expanded absolute path in `.env`. On a different machine inspect Finder for the correct path; do not create a second folder just because an example differs. The directory exists, but receipt of files from an iPhone remains unverified.
4. Keep `DATABASE_URL`, `DATA_DIR` and `CAPTURE_ARCHIVE_DIR` on the Mac’s local disk, outside iCloud. Example local archive: `data/captures`.
5. Restart the worker using the root README’s commands. Each worker startup scans, and subsequent periodic scans catch up when files arrive after wake. A scan can also be run with `.venv/bin/python scripts/import_captures.py --once`; this uses the configured real inbox.
6. Build the two [shortcuts](../shortcuts/README.md). Start with a typed synthetic packet. Inbox originals are retained; successful import copies raw JSON and attachments to local persistent storage.

Inspect `data/inbox-status.json` for imported/duplicate counts, missing attachments and rejected files. A missing/partial attachment does not block other captures. Correct synchronization and rescan; do not change the immutable JSON for an imported ID. Add a new capture with `parent_capture_id` to append a note.

## Private Safari access

Use the same private address for the website, Safari Home Screen app and native SwiftUI app. [Installation, Apple signing and cross-device checks](../ios/README.md) are documented separately. No physical device has been verified.

The app binds only to loopback by default. `localhost` on iPhone means the iPhone, not your Mac. The morning handoff only lists an actual private URL if one was produced and verified. None is fabricated here.

1. Signed Tailscale **1.104.7** has been installed and opened at `/Applications/Tailscale.app` on the Mac. Complete its sign-in and approve the macOS VPN/network-extension prompt yourself. Install/open Tailscale on iPhone and sign into the same private tailnet. No sign-in, VPN approval or device access was fabricated; these remain human-only steps.
2. Review the tailnet access policy: allow your own identity/devices to reach this Mac, and exclude other members or shared-node users. A shared tailnet’s default policy can be broader than “only me”. Keep the app’s Basic authentication enabled as another boundary; do not set `APP_AUTH_DISABLED=true` for phone use.
3. The workspace is available locally at **http://127.0.0.1:8765**. Verify it in the Mac browser; if it has stopped, use `./scripts/start.sh`. Local browser workflows have been exercised, but this loopback URL is not a phone address.
4. In Terminal run `tailscale serve --bg http://127.0.0.1:8765` (replace port with actual app port). If using the standalone macOS app without a PATH command, use `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg http://127.0.0.1:8765`. Review/accept the HTTPS setup URL if Tailscale requests it.
5. Run `tailscale serve status`, copy **its actual** `https://…ts.net` address. Do not use Funnel. Do not port-forward your router.
6. On iPhone connect Tailscale, open that address in Safari, and authenticate using the app username/password from local setup. Add to Home Screen if useful. This icon does not make the app offline-capable.
7. Open an existing thread, ask a question, wait for its real processing state, reload and confirm its history. Repeat on cellular to check private routing. The Mac and worker must remain awake for real-time answers.
8. Stop private serving with `tailscale serve --https=443 off` after checking `tailscale serve status`; if there are other unrelated Serve configurations, do not reset all of them.

Current commands were checked against [official Tailscale Serve documentation](https://tailscale.com/docs/features/tailscale-serve). HTTPS and access rules are tailnet configuration; only the signed-in user can confirm the intended devices. The Mac app is now installed; its status check is waiting on macOS onboarding/VPN approval or sign-in. No authenticated private connection, Serve URL or iPhone Safari session has been verified. After signing in, the actual URL must come from `serve status`, not an invented example.

## Failure recovery

- **Save File fails / iCloud full:** preserve text in Notes or recording/screenshot in Files/Photos. No “已入库” notification should appear. Free space or choose a new folder, then rerun with a fresh ID. iCloud shares its quota with other account data.
- **Mac asleep:** capture to iCloud while phone has network; no dependency on Mac reachability. After wake, wait for both iCloud download and worker scan. The source app need not remain open.
- **Attachment delayed:** packet remains pending and no receipt claims it is imported. Download that file in Finder; the scanner retries. If checksum or size disagrees, keep the original packet and create a corrected new capture rather than mutating an imported one.
- **Malformed JSON:** inspect the file action/Dictionary serialization. Preserve the rejected original. Create a corrected package with a new ID. Do not concatenate JSON strings containing dictated text.
- **Repeated capture ID:** identical payload gives the same item/receipt; changed payload with the same ID is a conflict. For a new thought about the same URL, use a new ID. Repeated URLs never erase notes.
- **Web or model offline:** Library records already committed remain available whenever the web process returns. Capturing via files does not require Ollama or Karakeep. AI and retrieval errors are separate from saving.
- **Phone fully offline:** default iCloud creation has not been verified offline and is not guaranteed. Use Notes/Voice Memos/Files locally, then manually submit later. A strict local On My iPhone outbox is outside this chosen MVP transport; it must not be inferred from a successful online test.
- **Original cleanup:** leave inbox originals until import receipts and a verified backup exist. iCloud synchronization is not a backup.

## Real-device acceptance checklist

Record device/iOS version, language settings, timestamps, capture IDs and results in a private note (not Git).

| Check | Expected evidence | Current status |
|---|---|---|
| LinkedIn share | Post menu Share via → 存入我的库; URL + bilingual note arrive and original preserved | Awaiting device |
| Shared text | Quotes/newlines/negation/numbers unchanged; optional note cancellation leaves first capture saved | Awaiting device |
| Screenshot | Original saved file visible/downloadable; “saved, not parsed” until OCR exists | Awaiting device |
| Multiple objects | URLs and files retain one capture relationship | Awaiting device |
| Voice | Home Screen/Back Tap starts shortcut; bilingual transcript retains filing instruction | Awaiting device |
| Voice fallback | Cancel/fail dictation then choose typing or audio; audio saved without false transcript | Awaiting device |
| Mac closed | While Mac sleeps, save on phone with network; wake, synchronize and import exactly once | Awaiting device |
| Attachment ordering | Delay attachment download; no premature receipt; later scan imports once | Awaiting device |
| Save failure | Test an unavailable/nonwritable destination; no success notification; preserve original | Awaiting device |
| Offline phone | Airplane-mode test recorded separately; no offline guarantee unless actually observed | Unverified, not promised |
| Private Safari | Actual HTTPS address, app auth, source conversation and persistent reload, Wi-Fi + cellular | Awaiting login/device |
| Mac offline web | Connection unavailable honestly; no claim of realtime/offline Q&A | Awaiting device |

Do not fill “passed” based on curl, JSON fixtures, mocked HTTP integrations, desktop screenshots or a responsive browser viewport.
