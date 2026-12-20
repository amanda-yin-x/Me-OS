# Optional local audio transcription

A saved recording remains an original attachment until the user explicitly requests transcription. The job runs a local Whisper executable against a complete local checkpoint. It never calls an audio API or downloads a model during processing. `HOSTED=true` rejects execution, even if binaries happen to exist.

## Configuration

Defaults keep transcription disabled. For a configured local Mac:

```dotenv
TRANSCRIPTION_ENGINE=whisper
WHISPER_MODEL_PATH=./data/local-models/base.pt
# Empty binary settings use PATH; otherwise use full executable paths.
WHISPER_BINARY=
FFMPEG_BINARY=
TRANSCRIPTION_TIMEOUT=180
TRANSCRIPTION_MAX_SECONDS=180
```

`whisper_cpp` is also supported with an existing `whisper-cli` executable and local `.bin` model. Set `WHISPER_BINARY` to that executable's full path. Its CLI interface was checked against the official [whisper.cpp implementation](https://github.com/ggml-org/whisper.cpp/blob/master/examples/cli/cli.cpp); automated tests exercise its JSON contract. A real whisper.cpp model was not installed or exercised.

The local setup initially found an incomplete `large-v3-turbo.pt`: PyTorch could not find its ZIP central directory. That file was preserved. After the user authorized a free additional model, the official multilingual Whisper base checkpoint was downloaded to ignored `data/local-models/base.pt` (145,262,807 bytes). Its SHA-256 matched the URL/checksum in the installed OpenAI Whisper release's model registry. The runtime passes the complete path to `--model`; it never passes a downloadable model alias. Setup evidence is in ignored `test-results/whisper-model-setup.json`.

## Use

1. Upload a supported audio/video attachment in Library. WAV, M4A, MP3, AAC, OGG, MP4 and MOV are the ordinary capture formats; the service also understands local AIFF/FLAC attachments if imported by an appropriate path.
2. Choose **Transcribe** explicitly. Optionally choose a lowercase language code such as `en` or `zh`; omission requests automatic detection. This does not translate the recording.
3. Wait for the durable job. A result is labeled **unverified** and stored separately. Check names, numbers, dates and negation against the original audio.
4. Edit the proposed wording and explicitly confirm. Confirmation writes `corrected_text` and a separate `user_correction` source version. It does not replace the original attachment, original note, or original generated transcript.

This feature creates no task, application or sharing draft automatically. It is independent of `LLM_MODE`; manual note-taking remains possible when either model service is disabled.

## Safety and recovery

- Local files must be regular files inside `DATA_DIR`, with no symlink components or traversal. Saved size and SHA-256 must match the original bytes. Maximum input size is 25 MiB.
- FFmpeg is given an explicit media demuxer, local-file/pipe protocol allowlist, mono 16 kHz PCM output and a short conversion timeout. Playlists cannot silently become network inputs. Recordings over the configured duration are rejected, not silently shortened.
- Conversion and inference use argument arrays, never a shell. On macOS both processes additionally run with network access denied by `sandbox-exec`. CPU inference uses the existing checkpoint; no private speech or CLI output is written to ordinary logs.
- The model is recorded by filename, byte size and SHA-256. A changed checkpoint after queueing requires a new explicit request. An incomplete PyTorch archive is rejected during readiness checks, before inference.
- The worker extends its lease for bounded conversion/inference and checks its token again before committing. A crash may require recomputation, but it cannot create duplicate successful transcripts. An uncertain request can be repeated with the same recording/model/language identity.
- If processing fails, the original remains downloadable. Typing a note or using the system dictation shortcut remains available. No empty or failed recognition is presented as a transcript.

## API

| Method | Endpoint | Contract |
|---|---|---|
| POST | `/api/attachments/{id}/transcribe` | `{language?: "en"}` → `{job_id,state,attachment_id}`. Explicit opt-in; reuses the same durable job. |
| GET | `/api/attachments/{id}/transcription` | `{transcripts,jobs,configured,available,reason,engine,model,notice}`. |
| PATCH | `/api/transcripts/{id}/confirm` | `{text,confirmed:true,revision?}` → `{transcript,item,source_version_id}`. Blank text, non-boolean confirmation and stale supplied revisions are rejected. |

## Evidence

```sh
.venv/bin/python -m pytest tests/test_transcription.py -q
```

The automated suite uses explicitly synthetic executable/model fixtures. A separate real local trial used macOS's installed Fred voice to generate an 8.28-second synthetic recording, then ran the existing Whisper executable with the verified base checkpoint and network denied. The durable job succeeded in about 7.7 seconds. The result retained both negations and the number fifteen, stayed unverified before confirmation, preserved the original byte hash, created no action, and produced a separate correction source only after explicit test confirmation.

Read `test-results/live-transcription.json` for the actual generated wording and model hash. The initial failure is retained separately in the ignored test results. This English synthetic trial does not establish bilingual accuracy, proper-name accuracy, or a successful iPhone microphone/share test. Real recordings still require review.
