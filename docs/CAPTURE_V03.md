# Capture v0.3 implementation contract

Capture envelopes remain schema version 1. `original_text`, raw JSON, original `urls` order (including repeated URLs), attachments and receipt semantics are unchanged. Derived web URLs are extracted from pasted shared text as well as the explicit URL list. Only HTTP(S) URLs without embedded credentials enter retrieval. URL query strings are retained, including signed sharing parameters. The original text is never cleaned, summarized or rewritten.

## URL records and processing

Each distinct normalized URL has a `capture_url` record linked to the parent item by `item_id`. Its ID is stable for that item and normalized URL. Fields include `url`, `normalized_url`, `position`, `state`, `coverage`, `source_version_id` (last successful immutable version), `resolved_url`, `last_attempt_at` and `last_error`. Existing link constraints and backup checks cover the item/source references. No additional item or capture receipt is created for a sibling URL.

New retrieval jobs carry `{item_id, url_id}` and a stable initial key. Old jobs containing only `item_id` remain supported: their primary attempt initializes independent URL state and queues additional URLs without creating a second primary job. Legacy retries adopt previous successful evidence, including redirects, before attempting new retrieval.

`GET /api/items/{id}` adds `url_sources`, ordered by first distinct occurrence. Job state overlays pending/running/retry states without a GET mutation. Original `urls` remain available. `POST /api/items/{id}/urls/{url_id}/retry` validates ownership and queues that link only; repeated clicks reuse an active job. The legacy item retry endpoint continues to retry the primary URL (or initialize a legacy capture's URL batch). Retrieval failures preserve original content and last-good source versions. Ordinary retrieval failures are recorded per link and can be retried explicitly; interrupted durable jobs retain the existing worker lease/recovery policy.

Classification is scheduled once after all URL outcomes are available, using an idempotency key for effective evidence and user notes. An unchanged retry reuses an existing classification and its honest status. Source context selects per-URL last-good versions instead of only the item's last-completed URL, with a ten-source maximum and the existing character budget. Corrections retain priority. Every citation still must match an actual immutable source paragraph and the allowed context excerpt. This does not claim all captured URLs fit into one answer.

At most 100 distinct URLs are queued per capture. Beyond that, the full original remains saved and the item displays a truncation notice. The existing 100-URL capture-envelope validation is retained.

## Quick capture routes

- `GET /capture`: authenticated small capture form; explicit Save uses existing item/upload APIs and idempotency keys.
- `GET /capture/setup`: authenticated token management and credential-free Mac bookmarklet.
- `GET /capture/instructions`: authenticated action-by-action shortcut recipe, also in `docs/QUICK_CAPTURE.md`.
- `GET /api/capture-tokens`: authenticated metadata only; no secret/hash returned.
- `POST /api/capture-tokens`: authenticated creation, `{label}`; one-time random secret returned. Maximum ten active credentials.
- `POST /api/capture-tokens/{id}/revoke`: authenticated immediate revocation, idempotent.
- `POST /api/inbox`: the only Basic-auth exemption, with its own HTTPS + Bearer authentication. Accepts a complete version-1 text/link envelope, maximum 2 MB. It cannot read, export, upload attachments, link a parent capture, or edit prior records. Token hashes are stored; raw tokens are neither archived in captures nor returned by subsequent listing. Same-token exact-envelope retries retain one receipt; changed content conflicts. IDs already owned by another token/transport are rejected without returning their record data. Rate bound is 60 successful submissions per token/minute. Revoked/missing/wrong credentials fail closed.

Forwarded HTTPS headers must be trusted only from the deployment's actual reverse proxy. The receiver itself checks `request.url.scheme == https`; it does not trust a caller-supplied arbitrary header. Ordinary app origin protection remains active. Do not embed credentials in bookmark URLs, app bundles, source control, screenshots or public hosting.

## Reproducible isolated checks

```
.venv/bin/python -m pytest -q tests/test_multi_url_capture.py tests/test_quick_capture.py
.venv/bin/python scripts/quick_capture_check.py
.venv/bin/python scripts/stress_test.py --output test-results/m2-stress.json
.venv/bin/python scripts/worker_catchup_check.py
```

Observed on 20 December 2026: 13 M2-specific automated tests passed. Related source/citation, capture, backup and job regressions also passed. Chrome quick capture passed at 390/1440 px with zero page errors; screenshots were inspected. Its link-retrieval responses and one HTTP503 are explicitly simulated, while controls, database writes, source inspection, attachment bytes and token revocation use the isolated real app. No production records are touched.

The bounded stress run passed 200 captures + 400 duplicate retries from five submitters: p95 0.0845 seconds; Today 0.0117 seconds; 200 completed fixture retrieval jobs, 201 attempts after lease recovery, 400 original/extracted sources, SQLite integrity and foreign keys valid. This is deterministic extraction, not model/network throughput. Worker catch-up passed four fresh processes, delayed-file handling and final three items/three receipts. Reports remain local under ignored `test-results/`.

Real iPhone shortcuts, local file permission, clipboard permission, RedNote/LinkedIn app sharing, iCloud delivery, private HTTPS reachability and sleep/wake behavior remain separate device checks. No signed shortcut, live token, endpoint address, deployment or successful phone test is fabricated.
