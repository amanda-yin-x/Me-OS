"""Append-only capture import. The caller commits before acknowledging receipt.

Filesystem copies precede the database commit. A crash can leave an orphan archive,
which a retry verifies and reuses; it cannot leave a receipt pointing at missing files.
No inbox file is ever deleted or rewritten.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select, text

from app.config import settings
from app.models import Receipt, Record, Link
from app.services.core import create_item, create_record, record_dict

MAX_PAYLOAD = 2 * 1024 * 1024
MAX_ATTACHMENT = 25 * 1024 * 1024
MAX_PACKAGE = 100 * 1024 * 1024
ALLOWED_SUFFIXES = {'.png', '.jpg', '.jpeg', '.heic', '.heif', '.webp', '.gif', '.pdf', '.txt', '.md', '.csv', '.m4a', '.wav', '.mp3', '.aac', '.ogg', '.mp4', '.mov'}


class PendingAttachments(ValueError):
    """Valid package is waiting for Files/iCloud; rescan rather than discard."""


class CaptureConflict(ValueError):
    """An existing capture ID was reused for different immutable content."""


def _capture_id(value: str) -> str:
    # UUID is preferred; timestamp plus two independently generated 9-digit
    # random integers permits a native Shortcuts fallback without third-party apps.
    try:
        UUID(value)
    except (ValueError, TypeError, AttributeError):
        if not isinstance(value, str) or not re.fullmatch(r'\d{8}T\d{6}-\d{9}-\d{9}', value):
            raise ValueError('capture_id must be a UUID or YYYYMMDDTHHMMSS-9digits-9digits')
    return value


def _relative_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value or '\\' in value or '\x00' in value or path.is_absolute() or any(p in {'..', '.'} for p in value.split('/')):
        raise ValueError('Attachment paths must be safe relative paths')
    if len(value) > 512 or len(path.parts) > 8 or path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError('Unsupported attachment path or file type')
    return value


class AttachmentInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    path: str
    type: str = 'application/octet-stream'
    size: int | None = Field(default=None, ge=0, le=MAX_ATTACHMENT)
    sha256: str | None = None

    @field_validator('path')
    @classmethod
    def safe_path(cls, value):
        return _relative_path(value)

    @field_validator('sha256')
    @classmethod
    def checksum(cls, value):
        if value is not None and not re.fullmatch(r'[a-fA-F0-9]{64}', value):
            raise ValueError('sha256 must contain 64 hexadecimal characters')
        return value.lower() if value else value


class CaptureInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    schema_version: Literal[1]
    capture_id: str
    created_at: str
    kind_hint: Literal['paper', 'repo', 'opportunity', 'product', 'idea', 'note'] = 'note'
    original_text: str = Field(default='', max_length=500000)
    urls: list[str] = Field(default_factory=list, max_length=100)
    user_note: str = Field(default='', max_length=100000)
    capture_instruction: str = Field(default='', max_length=100000)
    attachments: list[AttachmentInput] = Field(default_factory=list, max_length=20)
    parent_capture_id: str | None = None
    input_method: Literal['share', 'dictation', 'typed', 'recording', 'api'] = 'share'

    @field_validator('capture_id', 'parent_capture_id')
    @classmethod
    def valid_id(cls, value):
        return _capture_id(value) if value is not None else value

    @field_validator('created_at')
    @classmethod
    def timestamp(cls, value):
        moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if moment.tzinfo is None:
            raise ValueError('created_at requires UTC Z or an explicit timezone offset')
        return value

    @field_validator('urls')
    @classmethod
    def safe_urls(cls, values):
        for value in values:
            url = urlsplit(value)
            if len(value) > 8192 or url.scheme not in {'https', 'http'} or not url.hostname or url.username or url.password:
                raise ValueError('Only HTTP(S) URLs without embedded credentials are accepted')
        return values

    @model_validator(mode='after')
    def nonempty(self):
        if not (self.original_text or self.urls or self.attachments or self.user_note or self.capture_instruction):
            raise ValueError('A capture must contain text, a URL, a note or an attachment')
        if len({a.path for a in self.attachments}) != len(self.attachments):
            raise ValueError('Attachment paths must be unique')
        if self.parent_capture_id == self.capture_id:
            raise ValueError('A capture cannot be its own parent')
        return self


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _immutable_write(path: Path, contents: bytes) -> None:
    """Exclusive create, fsync, then verify on retries; never overwrite originals."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('xb') as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        if path.read_bytes() != contents:
            # A process could have died during an earlier write. Preserve that
            # partial artifact for investigation, then atomically repair this path.
            partial = path.with_name(path.name + '.partial-' + _sha(path.read_bytes())[:12])
            if not partial.exists():
                path.rename(partial)
            else:
                path.unlink()
            temp = path.with_name(path.name + '.tmp-' + _sha(contents)[:12])
            with temp.open('wb') as stream:
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)


def _read_attachments(capture: CaptureInput, base_dir: Path | None):
    if capture.attachments and base_dir is None:
        raise PendingAttachments('Attachment packages must arrive in the configured inbox; use the item upload endpoint for web files')
    result, total = [], 0
    root = Path(base_dir).resolve() if base_dir else None
    for attachment in capture.attachments:
        candidate = root / attachment.path
        # Reject symlink components as well as traversal; no following shortcuts
        # outside the actual capture folder, even when the target is readable.
        if any(part.is_symlink() for part in [candidate, *candidate.parents] if part != root.parent):
            raise ValueError('Symlink attachments are not accepted')
        resolved = candidate.resolve()
        if root not in resolved.parents:
            raise ValueError('Attachment escaped its capture folder')
        if not resolved.is_file():
            raise PendingAttachments(f'Attachment not downloaded yet: {attachment.path}')
        size_before = resolved.stat().st_size
        if size_before > MAX_ATTACHMENT:
            raise ValueError('Attachment exceeds 25 MiB limit')
        if attachment.size is not None and size_before != attachment.size:
            raise PendingAttachments(f'Attachment size not ready: {attachment.path}')
        with resolved.open('rb') as stream:
            content = stream.read(MAX_ATTACHMENT + 1)
        if len(content) > MAX_ATTACHMENT:
            raise ValueError('Attachment exceeds 25 MiB limit')
        if len(content) != size_before or resolved.stat().st_size != size_before:
            raise PendingAttachments(f'Attachment changed during read: {attachment.path}')
        digest = _sha(content)
        if attachment.sha256 and digest != attachment.sha256:
            raise PendingAttachments(f'Attachment checksum not ready: {attachment.path}')
        total += len(content)
        if total > MAX_PACKAGE:
            raise ValueError('Package attachments exceed 100 MiB limit')
        result.append((attachment, content, digest))
    return result


def receipt_dict(receipt, item=None):
    output = {key: value for key, value in vars(receipt).items() if not key.startswith('_')}
    for key, value in list(output.items()):
        if isinstance(value, datetime):
            output[key] = value.isoformat()
    output['item_id'] = receipt.imported_item_id
    output['status'] = 'imported'
    if item:
        output['processing_state'] = item.data.get('processing_state', 'saved')
    return output


def ingest_capture(session, payload, source_transport='api', base_dir=None, raw_bytes=None):
    """Stage a fully archived capture and receipt in caller's transaction.

    Never return this result to a client before committing the transaction.
    Payload semantic hash is stable across JSON whitespace/key ordering; raw bytes
    and their separate hash preserve exactly the originally received envelope.
    """
    if hasattr(payload, 'model_dump'):
        payload = payload.model_dump(mode='json')
    if raw_bytes is None:
        raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(raw_bytes) > MAX_PAYLOAD:
        raise ValueError('Capture JSON exceeds 2 MiB limit')
    parsed_raw = json.loads(raw_bytes.decode('utf-8'))
    if parsed_raw != payload:
        raise ValueError('Raw capture bytes do not match parsed payload')
    capture = CaptureInput.model_validate(payload)
    canonical = json.dumps(capture.model_dump(mode='json'), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    payload_hash = _sha(canonical)
    existing = session.scalar(select(Receipt).where(Receipt.capture_id == capture.capture_id))
    if existing:
        if existing.payload_hash != payload_hash:
            raise CaptureConflict('capture_id already imported with different content; use a new ID and parent_capture_id for additions')
        return receipt_dict(existing, session.get(Record, existing.imported_item_id))
    attachments = _read_attachments(capture, Path(base_dir) if base_dir is not None else None)
    archive_root = Path(settings.capture_archive_dir).resolve()
    data_root = Path(settings.data_dir).resolve()
    if archive_root != data_root and data_root not in archive_root.parents:
        raise ValueError('CAPTURE_ARCHIVE_DIR must be inside DATA_DIR so backups include originals')
    archive = archive_root / capture.capture_id
    # Content-addressed envelopes allow equivalent JSON reserialization on retries
    # while preserving the first exact bytes rather than overwriting them.
    raw_path = archive / ('payload-' + _sha(raw_bytes) + '.json')
    from app.db import store_original
    store_original(session, raw_path, raw_bytes)
    for attachment, content, digest in attachments:
        store_original(session, archive / 'attachments' / attachment.path, content)
    captured_at = datetime.fromisoformat(capture.created_at.replace('Z', '+00:00')).astimezone(timezone.utc).isoformat()
    item = create_item(session, {
        'original_text': capture.original_text, 'original_url': capture.urls[0] if capture.urls else '',
        'urls': capture.urls, 'user_note': capture.user_note, 'capture_instruction': capture.capture_instruction,
        'kind': capture.kind_hint, 'capture_id': capture.capture_id, 'captured_at': captured_at,
        'allow_empty': bool(attachments or capture.user_note or capture.capture_instruction),
        'parent_capture_id': capture.parent_capture_id, 'input_method': capture.input_method,
        'transcription_notice': 'System dictation transcript; wording may contain recognition errors' if capture.input_method == 'dictation' else '',
        'raw_payload_path': str(raw_path.relative_to(data_root)), 'raw_payload_hash': _sha(raw_bytes),
        'attachment_status': 'saved_unparsed' if attachments else 'none',
    }, idempotency_key='capture:' + capture.capture_id)
    # create_item may intentionally restrict public request fields; capture data is
    # validated above and merged only here, never via arbitrary public PATCH.
    item.data = {**item.data, 'urls': capture.urls, 'capture_id': capture.capture_id,
                 'captured_at': captured_at, 'parent_capture_id': capture.parent_capture_id,
                 'input_method': capture.input_method, 'raw_payload_path': str(raw_path.relative_to(data_root)),
                 'raw_payload_hash': _sha(raw_bytes), 'attachment_status': 'saved_unparsed' if attachments else 'none'}
    for attachment, content, digest in attachments:
        path = archive / 'attachments' / attachment.path
        create_record(session, 'attachment', {
            'item_id': item.id, 'path': str(path.relative_to(data_root)), 'filename': Path(attachment.path).name,
            'mime': attachment.type or mimetypes.guess_type(attachment.path)[0] or 'application/octet-stream',
            'size': len(content), 'sha256': digest, 'processing_state': 'saved_unparsed',
        })
    receipt = Receipt(capture_id=capture.capture_id, imported_item_id=item.id,
                      source_transport=source_transport, payload_hash=payload_hash,
                      attachment_status='saved_unparsed' if attachments else 'none')
    if hasattr(Receipt, 'raw_payload_hash'):
        receipt.raw_payload_hash = _sha(raw_bytes)
    session.add(receipt)
    session.flush()
    # Parent and note may sync in either order. Link both directions once both
    # receipts exist, without rewriting either original or inventing a parent.
    pairs = []
    if capture.parent_capture_id:
        parent = session.get(Receipt, capture.parent_capture_id)
        if parent:
            pairs.append((session.get(Record, parent.imported_item_id), item))
    for child in session.scalars(select(Record).where(Record.type == 'item', Record.data['parent_capture_id'].as_string() == capture.capture_id)).all():
        pairs.append((item, child))
    for parent_item, child_item in pairs:
        child_item.data = {**child_item.data, 'parent_item_id': parent_item.id}
        child_ids = list(parent_item.data.get('child_item_ids', []))
        if child_item.id not in child_ids:
            child_ids.append(child_item.id)
        parent_item.data = {**parent_item.data, 'child_item_ids': child_ids}
        if not session.get(Link, (child_item.id, parent_item.id, 'parent_item_id')):
            session.add(Link(owner_id=child_item.id, target_id=parent_item.id, relation='parent_item_id'))
    session.flush()
    return receipt_dict(receipt, item)


def scan_inbox(inbox_dir=None, limit=1000):
    """One bounded sweep; pending/bad packages do not block ready siblings."""
    from app.db import SessionLocal
    configured = inbox_dir if inbox_dir is not None else settings.capture_inbox_dir
    report = {'imported': 0, 'duplicates': 0, 'pending': [], 'errors': [], 'scanned': 0,
              'scanned_at': datetime.now(timezone.utc).isoformat()}
    if not configured:
        report['configured'] = False
        return report
    inbox = Path(configured).expanduser()
    report['configured'] = True
    if not inbox.is_dir():
        report['errors'].append({'file': str(inbox), 'error': 'Inbox directory is unavailable'})
    else:
        # Rotate bounded sweeps, so 1000 old receipts cannot starve newly synced
        # files or a delayed attachment forever. Status is private local state.
        status_path = Path(settings.data_dir) / 'inbox-status.json'
        paths = sorted(inbox.rglob('*.json'))
        report['inbox_root'] = str(inbox.resolve())
        previous = {}
        try:
            previous = json.loads(status_path.read_text())
        except (OSError, ValueError):
            pass
        if previous.get('inbox_root') == report['inbox_root'] and previous.get('next_scan_after'):
            pivot = previous['next_scan_after']
            paths = [p for p in paths if str(p) > pivot] + [p for p in paths if str(p) <= pivot]
        for file in paths[:limit]:
            report['next_scan_after'] = str(file)
            report['scanned'] += 1
            try:
                if file.is_symlink() or inbox.resolve() not in file.resolve().parents:
                    raise ValueError('Capture JSON must be a regular file inside inbox')
                if file.stat().st_size > MAX_PAYLOAD:
                    raise ValueError('Capture JSON exceeds 2 MiB limit')
                raw = file.read_bytes()
                payload = json.loads(raw.decode('utf-8'))
                with SessionLocal.begin() as session:
                    from app.db import begin_write
                    begin_write(session)
                    prior = session.scalar(select(Receipt).where(Receipt.capture_id == payload.get('capture_id'))) if isinstance(payload, dict) else None
                    ingest_capture(session, payload, source_transport='inbox', base_dir=file.parent, raw_bytes=raw)
                report['duplicates' if prior else 'imported'] += 1
            except PendingAttachments as exc:
                report['pending'].append({'file': str(file.relative_to(inbox)), 'error': str(exc)})
            except Exception as exc:
                # Preserve original and retry on later sweeps, including partial
                # JSON arriving during sync. No payload or credentials in logs.
                report['errors'].append({'file': str(file.relative_to(inbox)), 'error': f'{type(exc).__name__}: {str(exc)[:240]}'})
    status_path = Path(settings.data_dir) / 'inbox-status.json'
    status_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = status_path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(status_path)
    return report
