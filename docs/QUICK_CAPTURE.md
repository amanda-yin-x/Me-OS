# Quick capture: LinkedIn, RedNote and ordinary links

This adds a foreground HTTPS shortcut and fast web page to the existing iCloud recipes. It does not log into, scrape private lists from, or need credentials for either social site. The server must be reachable for an immediate receipt. No physical phone test is claimed.

## Web / installed web app

Open `/capture` on your signed-in workspace. Paste the **entire** share text, then tap **Save to library**. Chinese/English wording, numbers, negations and punctuation are preserved. Web links are derived separately. A login wall produces a visible link-level failure; the capture still exists. Add an excerpt or screenshot when needed.

`/capture/setup` includes a **Save to Me-OS** bookmarklet. Drag it to the Mac browser bookmarks bar. On an article or social post, select any passage you want to keep and click the bookmark. Capture opens with the page URL, title and selection; Save is the only write. No credential is embedded. Sites/browsers may block bookmarklets; ordinary copy/paste remains available.

The bookmark uses a URL fragment, which is not sent in the initial HTTP request. Capture removes it from the current history entry after prefill. Browser history/sync remains device-managed. Never put passwords or tokens in capture links. Large selections should be pasted directly. Installing the web app does not promise an iOS system share target or offline use.

## Foreground shortcut: 存入 Me-OS

One-time setup:

1. Open the workspace's **HTTPS** `/capture/setup`, sign in, enter a device label and choose **Create capture token**. Copy the one-time token privately. It can submit text/link captures only, not read/export your library. Revoke it on the same page if lost. Never share a shortcut containing your live token.
2. In Files create `On My iPhone/MeOSOutbox`. In Shortcuts create **存入 Me-OS**, enable **Show in Share Sheet**, and accept **URLs, Text, Safari Web Pages**. Configure the Save File destination below once to that local folder.

Actions, in order:

1. **If Shortcut Input has any value**: set `SharedInput` to Shortcut Input. **Otherwise**: **Get Clipboard**, then set `SharedInput`. Running this shortcut is the explicit clipboard-read action; it never watches the clipboard. If permission is denied, use ordinary Capture/paste.
2. **Get Text from Input** (`SharedInput`); set `OriginalText`. For multiple objects, **Repeat with Each** → Get Text from Input → Add to Variable `TextParts`, then **Combine Text** with New Lines. Keep the whole share message around each URL. If empty, stop.
3. Generate `CaptureID`: **Current Date** → **Format Date** custom `yyyyMMdd'T'HHmmss`; two **Random Number** actions, each `100000000`–`999999999`; **Text** `[formatted date]-[random A]-[random B]`. A native Generate UUID action, if available, also works.
4. **Current Date** → **Format Date**, ISO 8601; set `CreatedAt`, including `Z` or an explicit timezone offset.
5. **Dictionary**, with these exact values/types:
   - `schema_version`: Number `1`
   - `capture_id`: Text `CaptureID`
   - `created_at`: Text `CreatedAt`
   - `original_text`: Text `OriginalText`
   - `urls`: Array, empty `[]` (the server derives web links without changing OriginalText)
   - `user_note`: Text, empty
   - `capture_instruction`: Text, empty or an explicitly supplied instruction
   - `attachments`: Array, empty `[]`
   - `input_method`: Text `share`
6. **Get Text from Input** (Dictionary) to serialize JSON; do not interpolate handwritten JSON. **Set Name** to `[CaptureID].json`; **Save File** into the chosen local MeOSOutbox, Ask Where to Save off, overwrite off. Keep the resulting file. Save BEFORE networking so a hard network failure leaves the exact envelope recoverable.
7. **Get Contents of URL**: the exact HTTPS endpoint shown on setup, ending `/api/inbox`. Method **POST**. Header `Authorization` = `Bearer YOUR_PRIVATE_CAPTURE_TOKEN`; header `Content-Type` = `application/json`. Request Body **File**, selecting the saved JSON. Send file bytes directly, not multipart form upload. Never put the token in a URL. No Basic credentials or social-site cookies are needed.
8. **Get Dictionary from Input** on the response → **Get Dictionary Value** `status`. If it equals `imported`, **Show Notification** `已保存到 Me-OS，内容处理稍后完成`. Otherwise **Show Alert** `未确认保存；原始 JSON 仍在本机 MeOSOutbox。请检查连接并重试同一个文件。` A nonempty HTTP response alone is not success.
9. Optionally add the shortcut to Home Screen or a hardware shortcut. In RedNote choose **Copy link**, then run it; no cleaning or categorization is needed. In LinkedIn use **Send → Share via** when available, then select it. Exact menus require verification on the installed app version.

Retry companion **重试 Me-OS 文件**:

1. **Select File** in local MeOSOutbox; choose the existing JSON.
2. Repeat actions 7–8 with that file. Do not regenerate CaptureID, CreatedAt or text. Same ID + same payload returns the original receipt without duplicate records or URL jobs.
3. Keep the file until Library and a verified backup confirm the capture. Changed content requires a new ID. An ID imported through another token/transport is rejected by the write-only endpoint; check the signed-in Library instead of blindly creating duplicates.

If networking throws before the response branch, Shortcuts stops with its normal error; the local recovery file remains. Update revoked credentials in the shortcut and inspect Library before deciding whether a new ID is needed. The receiver permits 60 successful requests per token per minute, with at most ten active tokens. Rate-limited retries should reuse the same file later.

## Screenshots, audio and a sleeping Mac

Use **存入我的库** in `shortcuts/README.md` for files and delayed iCloud/Mac delivery. Its success notification means saved to inbox; only the importer receipt confirms database ingestion. The quick token cannot upload files, edit records or attach to another capture. Signed-in Capture supports its existing idempotent file upload.

An unavailable RedNote/LinkedIn URL stays linked to the original share text. No full-post, OCR or transcription claim is made. Each distinct HTTP(S) URL has a status, source version and **Retry this link**. Repeated links queue once. A retry leaves successful siblings and last-good source versions intact. Up to 100 distinct URLs are processed; full original text remains saved beyond that limit. Conversations retain a bounded ten-source context; inspect citations instead of assuming every captured URL was used.

## Verification boundaries

Automated fixtures cover A/B/A URLs, raw wording, delayed attachments, concurrent retries, legacy jobs, link-level failure/retry, last-good evidence, exact citations and scoped credentials. Browser checks use synthetic records and simulated failures. These are not iPhone, iCloud, clipboard-permission, social-app or sleep/wake tests.

On the phone verify LinkedIn sharing, RedNote copied text, multiple links, denied clipboard permission, server failure after local Save File, retrying the same file, token revocation, iCloud screenshots and unchanged `先别申请`. Record app/iOS versions and distinguish local save, server receipt and processing result. No signed shortcut or download link is fabricated.

Official references: [Apple share-sheet Shortcuts](https://support.apple.com/en-gb/guide/shortcuts/apd163eb9f95/9.0/ios/26), [Apple input types](https://support.apple.com/en-lamr/guide/shortcuts/apd7644168e1/ios), [LinkedIn sharing](https://www.linkedin.com/help/linkedin/answer/a7443434), [RedNote copied URLs](https://school.xiaohongshu.com/helper/detail/993?jumpFrom=customer), [Web Share Target limitations](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target). These references do not replace physical-device verification.
