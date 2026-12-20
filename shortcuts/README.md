# iPhone capture shortcuts — exact construction recipe

For foreground one-action link/text submission with a revocable HTTPS credential, use [Quick capture](../docs/QUICK_CAPTURE.md) and the signed-in `/capture/setup` page. The iCloud recipes below remain the file-sharing and delayed Mac-import path.

Status: receiving protocol and importer are implemented. These recipes require installation and verification on your iPhone. There is no fabricated download link or unsigned file presented as installable. Native action names below are English; iOS may localize them. Daily entry points are **存入我的库** and **语音记一笔**. You may duplicate the common save block between them.

The transport is iCloud Drive, not a live API call. On both devices use the same Apple Account with iCloud Drive enabled. In Files create `iCloud Drive/Shortcuts/CareerInbox`. On Mac select that actual folder for `CAPTURE_INBOX_DIR`; keep the database and capture archive in local `data/`. See [phone setup](../docs/PHONE_SETUP.md).

## Common ID and save blocks

**New ID block** (all built-in actions, no third-party UUID app):

1. **Current Date**.
2. **Format Date** → Custom `yyyyMMdd'T'HHmmss`; set its output variable `Stamp`.
3. **Random Number** minimum `100000000`, maximum `999999999`; set variable `RandomA`.
4. **Random Number** same range; set variable `RandomB`.
5. **Text** containing the three magic variables separated by hyphens: `[Stamp]-[RandomA]-[RandomB]`. Set variable `CaptureID`. This is an ID, not JSON interpolation. If your system exposes a native **Generate UUID** action, its UUID output may replace steps 1–5.
6. **Current Date** → **Format Date**, Date Format **ISO 8601**. Set variable `CreatedAt`. The result must contain an offset or `Z`; the importer rejects ambiguous local times.
7. **Create Folder** in `iCloud Drive/Shortcuts/CareerInbox`, named `[CaptureID]`. Set variable `CaptureFolder`.

**Save dictionary block**:

1. Add **Dictionary** with the exact keys/types in the table below, inserting variables as values. For `urls` and `attachments`, set type **Array**, or insert an actual **List** variable; do not insert their printed text. Empty arrays must be `[]`, not an empty string. `schema_version` is **Number** `1`.
2. **Get Text from Input**, input = the Dictionary. Shortcuts serializes the dictionary as JSON; do not build JSON in a Text action. Quotes, Chinese text and newlines must be serialized by the system.
3. **Set Name**, input = the serialized text, name `capture.json`.
4. **Save File**, input = named JSON, destination = `CaptureFolder`; disable **Ask Where to Save** and **Overwrite If File Exists**.
5. Only after Save File returns its saved file, **Show Notification**: `已保存到收件箱，待同步/处理`.

If an action fails, Shortcuts stops before that notification. Do not add a success notification to a failure branch. Save the original text in Notes or keep the recording/screenshot in Files, then retry with a fresh ID. A saved file is not a server receipt. Check the Library later or `GET /api/captures/{capture_id}` with application authentication.

| Dictionary key | Shortcuts type | Value |
|---|---|---|
| schema_version | Number | 1 |
| capture_id | Text | CaptureID variable |
| created_at | Text | CreatedAt ISO 8601 variable |
| kind_hint | Text | note (classification later) |
| original_text | Text | OriginalText variable, can be empty |
| urls | Array | URLTexts list, can be empty |
| user_note | Text | empty for initial share |
| capture_instruction | Text | empty unless explicitly spoken/typed |
| attachments | Array | AttachmentEntries list, can be empty |
| input_method | Text | share / dictation / typed / recording |
| parent_capture_id | Text | only for a follow-up; omit otherwise |

## 1. 存入我的库

1. Create a new shortcut, rename **存入我的库**. In Details enable **Show in Share Sheet**. Configure accepted input types **URLs, Text, Images, Files**. Do not request automatic clipboard access.
2. Add **If** `Shortcut Input` **does not have any value**. Inside: **Choose from Menu** `要保存什么？` with `读取当前剪贴板` and `输入文字`.
   - Clipboard branch: **Get Clipboard**, set `SharedObjects` to its result. This is an explicit user choice for this invocation.
   - Text branch: **Ask for Input**, type Text; set `SharedObjects` to provided input.
   - Otherwise branch of the outer If: set `SharedObjects` to `Shortcut Input`.
3. Add the common **New ID block**. Add three empty **List** actions and set variables `TextParts`, `URLTexts`, `AttachmentEntries` respectively. Delete the default empty rows so these are genuinely empty lists.
4. **Repeat with Each** item in `SharedObjects`:
   - **Get Type** of `Repeat Item`.
   - **If** type is `Image` or `File` (use nested If for the two values): save the original object, using the attachment sequence below. Do not run OCR or pretend its filename is text content.
   - **Otherwise**: **Get Text from Input** = `Repeat Item`; **Add to Variable** `TextParts`. Also **Get URLs from Input** = `Repeat Item`; **Repeat with Each** returned URL → **Get Text from Input** → **Add to Variable** `URLTexts`. A shared URL remains in OriginalText and in the URL array; a text note containing links preserves the entire text.
5. **Combine Text** `TextParts` with **New Lines**, set `OriginalText`. Multiple objects belong to this single CaptureID; all extracted URLs and attachments stay with it. No classification prompt is required.
6. Run the **Save dictionary block**, with `input_method=share`.
7. **Set Variable** `ParentCaptureID` to the just-saved CaptureID **before** generating another ID.
8. **Choose from Menu** `原始内容已保存。要补充一句吗？` with `完成` and `补充备注`.
   - `完成`: **Stop This Shortcut**.
   - `补充备注`: **Ask for Input**, type Text, prompt `想法或归档要求（键盘可听写）`. If canceled, the initial capture already exists. If empty, stop. Set `NoteText`.
9. In the note branch run **New ID block** again. Make a new Dictionary with fresh CaptureID/CreatedAt, empty arrays, `original_text=NoteText`, `user_note=NoteText`, `capture_instruction=NoteText`, `input_method=typed`, `parent_capture_id=ParentCaptureID`, then save through the save block. This is append-only; never edit the first JSON file.

**Attachment sequence inside Repeat**:

1. **Get Details of Files** → **Name**, input = Repeat Item. Store `OriginalFilename`. Ensure it includes its extension; if an image has no extension, use **Get Details of Images**/file extension inspection, or use **Convert Image** to PNG and explicitly treat the saved PNG as a converted copy. Keep the original in Photos/Files. Prefer direct Save File when it retains the original filename/type.
2. **Text** `[Repeat Index]-[OriginalFilename]`; set `SavedName`. Supported originals: PNG/JPEG/HEIC/HEIF/WebP/GIF/PDF/TXT/MD/CSV/M4A/WAV/MP3/AAC/OGG/MP4/MOV. Unsupported files remain in your inbox and are reported for manual handling; do not change an extension to bypass validation.
3. **Create Folder** named `assets` inside `CaptureFolder` (perform once before Repeat if preferred).
4. **Set Name** on Repeat Item to `SavedName`; **Save File** to the assets folder, overwrite off.
5. Build an attachment **Dictionary** with `path` (Text) = `assets/[SavedName]`, `type` (Text) = `application/octet-stream`. If the action provides a reliable MIME type, use it instead. Optional `size` must be a Number in **bytes**; omit if your iOS action returns a formatted size rather than an exact number. Optional `sha256` must be 64 hex characters; omit unless computed reliably. The Mac always computes actual byte size and SHA-256 and records them.
6. **Add to Variable** `AttachmentEntries` the Dictionary itself, not its text rendering.

Save `capture.json` after the attachment Save File actions. iCloud can still deliver these files out of order; the importer validates every attachment before confirming the complete package. It does not trust ordering or a ready flag.

## 2. 语音记一笔

1. New shortcut named **语音记一笔**. Add **Choose from Menu** `怎么记？` with `听写`, `打字`, `保存录音`.
2. `听写`: **Dictate Text**, choose your preferred language, stop listening **After Pause** (or on tap). Set `OriginalText` to the **Dictated Text** result without replacing punctuation, negatives or numbers. Set `InputMethod=dictation`. If no text, **Ask for Input** Text; set `InputMethod=typed`. A hard Dictate Text error may stop the shortcut: rerun and choose 打字 or 保存录音.
3. `打字`: **Ask for Input** Text; set `OriginalText`; set `InputMethod=typed`.
4. `保存录音`: **Record Audio**; set `AudioFile`, empty OriginalText, `InputMethod=recording`. This is an original attachment and is **not transcribed by the MVP**.
5. If text is empty and no AudioFile, stop without showing success. Otherwise run **New ID block**.
6. Initialize empty URLTexts and AttachmentEntries lists. If AudioFile exists, use the attachment sequence with a stable filename such as `voice.m4a` matching the actual recording format; add its metadata to AttachmentEntries.
7. Use **Save dictionary block** with `original_text=OriginalText`, `capture_instruction=OriginalText`, empty user_note, and `input_method=InputMethod`. The filing instruction is retained verbatim with the transcript; the assistant does not silently rewrite it. You can say “一个 agent eval idea；放进创业；先别设任务”. When there is no source, “把这个放进去” does not give the app access to the current screen.
8. From shortcut Details choose **Add to Home Screen**. For Back Tap, open iPhone **Settings → Accessibility → Touch → Back Tap → Double Tap** and select **语音记一笔**. This is tapping the phone’s back, not double-tapping app content.

Bilingual dictation, technical names and offline dictation are Apple/device/language dependent. The database labels dictation as a transcript, not an exact recording. Keep important recordings if wording accuracy matters.

## Verify the recipe before regular use

Run one typed capture with `不要申请 yet — 20 分钟\n"funding unknown"` (enter a real newline), inspect JSON in Files, and compare the Library original byte-for-byte. Test one URL, one screenshot, and a canceled optional note. Then use the full [real-device checklist](../docs/PHONE_SETUP.md#real-device-acceptance-checklist). Files may report local save before iCloud upload; only the app can confirm Mac import. Default iCloud capture is **not a verified fully-offline outbox**.

[Protocol schema](capture-schema.json), [example packets](examples/) and [Mac setup](../docs/PHONE_SETUP.md) are included. JSON fixtures are synthetic desktop simulations, not evidence that these shortcuts ran on an iPhone.

Official references: [Apple shortcuts from other apps](https://support.apple.com/en-gb/guide/shortcuts/apd163eb9f95/9.0/ios/26), [Apple action examples](https://support.apple.com/en-nz/guide/shortcuts/apdaf74d75a5/ios), [Apple Back Tap](https://support.apple.com/en-gb/111772), [Apple Dictation](https://support.apple.com/en-gb/guide/iphone/iph2c0651d2/ios). Apple pages were rate-limited in this build environment; action behavior still requires the device checklist, not a claimed live verification.
