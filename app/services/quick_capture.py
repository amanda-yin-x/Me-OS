"""HTTPS, revocable write-only capture credentials; admin routes retain Basic auth."""
import hashlib
import hmac
import html
import asyncio
import json
import re
import secrets
import time
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.models import Record, Receipt, uid, utcnow
from app.db import SessionLocal, begin_write
from app.services.core import create_record, get_record, record_dict
from app.services.captures import ingest_capture

MAX_BODY = 2_000_000
MAX_PER_MINUTE = 60
BODY_READ_TIMEOUT_SECONDS = 30


class TokenInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    label: str = Field(default='iPhone quick capture', min_length=1, max_length=100)


def _public_token(row):
    return {'id': row.id, 'label': row.data['label'], 'created_at': row.created_at,
            'revoked': row.data.get('revoked', False), 'last_used_at': row.data.get('last_used_at'),
            'scope': 'capture:create'}


def _authorized_token(s, token_id, secret, lock=False):
    statement = select(Record).where(Record.id == token_id, Record.type == 'capture_token')
    if lock: statement = statement.with_for_update()
    row = s.scalar(statement)
    if not row or row.data.get('revoked') or row.data.get('scope') != 'capture:create' or not hmac.compare_digest(row.data.get('token_hash', ''), hashlib.sha256(secret.encode()).hexdigest()):
        raise HTTPException(401, 'A valid capture token is required.')
    return row


def _preflight_token(token_id, secret):
    # Close the read transaction/connection before waiting on network input.
    with SessionLocal() as s:
        _authorized_token(s, token_id, secret)


def _commit_inbox(token_id, secret, payload, raw):
    # Offloaded from the event loop. Only the short validation/write phase holds
    # the workspace lock; revocation and rate limits are rechecked atomically.
    with SessionLocal.begin() as s:
        begin_write(s)
        row = _authorized_token(s, token_id, secret, lock=True)
        window = int(time.time() // 60)
        count = row.data.get('window_count', 0) if row.data.get('window') == window else 0
        if count >= MAX_PER_MINUTE: raise HTTPException(429, 'Capture limit reached. Wait one minute and retry the same capture ID.')
        previous = s.get(Receipt, payload.get('capture_id')) if isinstance(payload.get('capture_id'), str) else None
        if previous and previous.data.get('quick_token_id') != row.id:
            raise HTTPException(409, 'Capture ID is already in use. Check the signed-in library before creating a new capture.')
        result = ingest_capture(s, payload, source_transport='quick_https', raw_bytes=raw)
        receipt = s.get(Receipt, result['capture_id'])
        receipt.data = {**receipt.data, 'quick_token_id': row.id}
        row.data = {**row.data, 'last_used_at': utcnow(), 'window': window, 'window_count': count + 1}
        row.updated_at = utcnow()
        return {key: result.get(key) for key in ('capture_id', 'item_id', 'status', 'processing_state')}


def router(db):
    routes = APIRouter()

    @routes.get('/capture', response_class=HTMLResponse)
    def capture_page():
        return (Path(__file__).parents[1] / 'templates' / 'quick_capture.html').read_text()

    @routes.get('/capture/setup', response_class=HTMLResponse)
    def capture_setup():
        return (Path(__file__).parents[1] / 'templates' / 'capture_setup.html').read_text()

    @routes.get('/capture/instructions', response_class=HTMLResponse)
    def capture_instructions():
        instructions = (Path(__file__).parents[2] / 'docs' / 'QUICK_CAPTURE.md').read_text()
        return '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Capture recipe · Me-OS</title><body style="max-width:48rem;margin:2rem auto;padding:1rem;font:16px/1.6 system-ui"><a href="/capture/setup">Back to capture setup</a><pre style="white-space:pre-wrap;font:inherit">' + html.escape(instructions) + '</pre></body></html>'

    @routes.get('/api/capture-tokens')
    def list_tokens(s=Depends(db, scope='function')):
        return {'items': [_public_token(row) for row in s.scalars(select(Record).where(Record.type == 'capture_token')).all()]}

    @routes.post('/api/capture-tokens')
    def create_token(data: TokenInput, s=Depends(db, scope='function')):
        active = [r for r in s.scalars(select(Record).where(Record.type == 'capture_token')).all() if not r.data.get('revoked')]
        if len(active) >= 10: raise HTTPException(409, 'Revoke an old capture token before adding another (maximum 10 active).')
        token_id = uid()
        secret = 'mec_' + token_id + '.' + secrets.token_urlsafe(32)
        row = create_record(s, 'capture_token', {'label': data.label, 'scope': 'capture:create',
                            'token_hash': hashlib.sha256(secret.encode()).hexdigest(), 'revoked': False}, id=token_id)
        return {**_public_token(row), 'token': secret, 'notice': 'Shown once. Store privately in your shortcut. It can create captures only.'}

    @routes.post('/api/capture-tokens/{id}/revoke')
    def revoke_token(id: str, s=Depends(db, scope='function')):
        row = get_record(s, id, 'capture_token')
        row.data = {**row.data, 'revoked': True, 'revoked_at': utcnow()}
        row.updated_at = utcnow()
        return _public_token(row)

    @routes.post('/api/inbox')
    async def inbox(request: Request):
        # Only this POST is exempted by the app's Basic-auth dependency. This
        # credential never authorizes reads, edits, attachments, or exports.
        if request.url.scheme != 'https': raise HTTPException(400, 'Quick capture requires HTTPS.')
        authorization = request.headers.get('authorization', '')
        match = re.fullmatch(r'Bearer (mec_([0-9a-f-]{36})\.[A-Za-z0-9_-]{43})', authorization)
        if not match: raise HTTPException(401, 'A valid capture token is required.')
        secret, token_id = match.groups()
        await run_in_threadpool(_preflight_token, token_id, secret)
        raw = bytearray()
        try:
            async with asyncio.timeout(BODY_READ_TIMEOUT_SECONDS):
                async for chunk in request.stream():
                    raw.extend(chunk)
                    if len(raw) > MAX_BODY: raise HTTPException(413, 'Capture JSON exceeds 2 MB.')
        except TimeoutError:
            raise HTTPException(408, 'Capture upload timed out. Keep the original and retry the same file.')
        try: payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError): raise HTTPException(422, 'Capture must be a JSON object.')
        if not isinstance(payload, dict): raise HTTPException(422, 'Capture must be a JSON object.')
        if payload.get('attachments'): raise HTTPException(422, 'This quick endpoint accepts text and links. Use the iCloud shortcut or signed-in Capture for files.')
        if payload.get('parent_capture_id'): raise HTTPException(422, 'Quick capture cannot link or modify an existing capture. Use signed-in capture for follow-up notes.')
        return await run_in_threadpool(_commit_inbox, token_id, secret, payload, bytes(raw))

    return routes
