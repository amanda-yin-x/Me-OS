# Execution plan — v0.2 contract

Source: Amanda_Career_Workspace_MVP_Spec.md, read in full. No previous code or AGENTS.md found. No earlier research document required.

## M0 — runnable foundation
- [x] P01 Native FastAPI/Jinja responsive Today, Library, Projects; accessible controls, empty/loading/error/success states.
- [x] P02 SQLAlchemy + Alembic SQLite, UUID/UTC/timezone, FTS5, pinned dependencies, ignored private storage, one startup command.
- [x] P03 Disabled AI supports manual capture, questions, actions, outcomes, drafts; synthetic demos explicitly labeled and opt-in.
- [x] P04 Editable profile (goals, values, constraints, interests, time budget) with revision history; project question/why/success/status/focus priorities, adjustable focus limits.
## M1 — durable capture
- [x] P05 Versioned capture protocol, original UTF-8 wording/linebreaks retained, immutable raw payload, receipts after commit, URL/text/multiple-object/attachment support.
- [x] P06 Idempotency conflict checking, conservative URL grouping without losing new notes, external-ID mapping, parent captures, user corrections versioned.
- [x] P07 Mac inbox scanner startup/periodic/recovery, delayed attachments retry, safe paths/types/sizes/hashes, local archive copy, never delete inbox originals.
- [x] P08 Two exact iPhone shortcut recipes, serialization, capture-before-note, voice transcription + filing intent, text/audio fallback, permissions, failure recovery, real-device checklist.
- [ ] P09 Private HTTPS instructions and app authentication; live phone/sleep/iCloud checks distinguished from desktop simulation.
## M2 — learning and integrations
- [x] P10 Local Ollama adapter, installed-model selection, configurable timeout/context/output, serial inference, versioned prompts + model/input hash/timestamps; no paid fallback.
- [x] P11 Classification kinds/tags/summary/unknowns, explicit instruction priority, screenshot unparsed status, sourced opportunity fields/manual editing and no invented verified eligibility.
- [x] P12 Public URL retrieval with coverage/failure states, immutable source versions/paragraphs; source unavailable still preserves capture.
- [x] P13 Project-scoped persistent threads/messages, bounded selected context, structured answer/citations/coverage/uncertainties/check, server citation validation; prompt injection treated as data.
- [x] P14 Questions open/discussed/checked/parked, user-only checked with basis; understanding and unresolved questions; context pack and external_assistant import.
- [x] P15 Proposed/accepted/done/paused/dropped actions, minutes/condition/refs, max one suggestion, user acceptance, shrink/pause/drop; outcomes/free reflection/artifact URLs/remaining questions, no forced next step.
- [x] P16 Today continue entry, one accepted action, <=3 deduplicated candidates with transparent reasons; focus/project/exploration sorting, time/low energy, feedback does not rewrite profile.
- [x] P17 Karakeep official API adapter with pagination, stable-ID incremental versions/dedupe; official compose setup; attempt live import/update/reimport; capture unaffected by outage.
- [x] P18 Durable atomic job claims/leases/recovery, bounded exponential retries, versioned idempotency, atomic output+success, truthful states and error JSON.
## M3 — sharing, reliability, handoff
- [x] P19 Selected-record-only short/blog/YouTube/podcast drafts, editable version history/citations, manual disabled-mode drafts, draft/exported state and optional public URL; no publishing.
- [x] P20 Feedback useful/not_relevant/not_now/less_like_this with reason; optional weekly results/pause/next-step review and dismissible sharing prompt without pressure.
- [x] P21 Portable JSON/Markdown export including originals, SQLite consistent backup with attachments/manifest hashes, safe isolated restore and integrity/relationship checks.
- [x] P22 Automated A–F journeys, representative fixtures, all requested malformed/delayed/duplicate/model/Karakeep/crash/retrieval failures.
- [x] P23 Isolated 200-capture/5-submitter stress with duplicate retries, latency/count/integrity/recovery/responsiveness; separate small real-model trials.
- [x] P24 Real desktop/mobile browser workflows, citations/history restart, controls and responsive checks.
- [x] P25 Reconcile TEST_REPORT requirement evidence, README/setup/env/migrations/test commands, NEXT_STEPS decision log, MORNING_README, verify startup and leave running if permitted.

Device-dependent acceptance (never substitute simulations): real LinkedIn/text/screenshot shares; Back Tap and bilingual dictation; Mac lid/sync; iCloud failure and completely offline behavior; private Safari conversation. Mark pending until user executes.

## Decisions / environment
- 2026-11-26: Empty source directory except spec. macOS 15.7.3 ARM64, M4/24GB RAM, ~297GiB available. Python 3.13/3.14, uv, Docker/Colima, Ollama and Chrome installed. Existing model manifests gemma3, llama3.2, phi3. Initial sandbox denied Docker socket and localhost Ollama. Do not replace/modify existing models or service data.
- Use tested Python 3.12, SQLite WAL, server-rendered shell plus modest JS, native local services. No cloud publishing or paid dependencies.
- Delegate independent frontend, ingestion/phone/integration documentation, and later review; root owns database/API/job integration and acceptance.


## Current milestone checkpoint — full access resumed

- M0: app/database/migrations/FTS/manual mode and real responsive UI delivered. Documented startup binds successfully; actual Chrome7groups pass at desktop/mobile widths.
- M1: capture archives/importer and exact shortcut recipes delivered. Actual iCloud Shortcuts inbox discovered/prepared and receiving path configured. Real device/sync/lid-close tests remain pending.
- M2: local Ollama and Karakeep running;6 actual retrieval checks pass. Real paper classification, grounded citation modal and process-restart conversation pass. Karakeep live import/edit/assets/reimport/dedupe verified.
- M3: draft selection/edit/export, backup/isolated restore/fresh-process continuation,200capture stress and104regression tests pass. After correcting live draft format/provenance issues, promptv6 real-model workflow, independent semantic sample review and all four actual browser draft/download checks pass. Failed evidence preserved, no optional extras.

Still open:
- [ ] P09: user completes Tailscale VPN permission/sign-in; actual HTTPS Safari conversation.
- [ ] Real iPhone acceptance: LinkedIn/text/screenshot/multi-object share, bilingual dictation/Back Tap/fallback, optional-note cancellation, Mac asleep save/wake/catch-up, true synchronization/save failures.
- [x] P19 real-model four-format generation and independent semantic sample review; actual editor/download checks, caveats recorded in TEST_REPORT.

Evidence: TEST_REPORT.md. Exact current configuration/start/stop and human steps: MORNING_README.md and NEXT_STEPS.md. No publishing/purchases/messages. Device acceptance is never inferred from desktop fixtures.
