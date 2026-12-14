"""Karakeep REST API v1 adapter; no direct database access or cloud fallback.

API contract verified against docs.karakeep.com/api and upstream shared types.
Only this adapter knows Karakeep field names. Importing never rewrites a local
original; changed upstream content creates a new immutable source version.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select

from app.config import settings
from app.models import Record
from app.services.core import add_source, create_item, create_record


MAX_SNAPSHOT_BOOKMARKS = 5000
MAX_SNAPSHOT_JSON = 20 * 1024 * 1024
MAX_SNAPSHOT_ASSETS = 100 * 1024 * 1024
MAX_ASSET = 25 * 1024 * 1024
MAX_PAGE = 8 * 1024 * 1024


class KarakeepUnavailable(RuntimeError):
    pass


def _api_base():
    base = str(settings.karakeep_base_url).rstrip('/')
    if not base or not settings.karakeep_api_key:
        raise KarakeepUnavailable('Karakeep is not configured; local captures remain saved')
    parsed = urlsplit(base)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise KarakeepUnavailable('KARAKEEP_BASE_URL must be HTTP(S) without credentials')
    return base if base.endswith('/api/v1') else base + '/api/v1'


def _client():
    return httpx.Client(base_url=_api_base() + '/', headers={'Authorization': 'Bearer ' + settings.karakeep_api_key},
                        timeout=30, follow_redirects=False, trust_env=False)


def _get_page(client, params):
    try:
        with client.stream('GET', 'bookmarks', params=params) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > MAX_PAGE:
                    raise KarakeepUnavailable('Karakeep page exceeds 8 MiB limit')
            return json.loads(raw)
    except httpx.HTTPError as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        raise KarakeepUnavailable(f'Karakeep request failed ({status}); retry after checking service and API key') from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise KarakeepUnavailable('Karakeep returned invalid JSON') from exc


def list_bookmarks(client=None):
    """Yield every page. An opaque nextCursor is passed back without decoding."""
    owned = client is None
    client = client or _client()
    cursor, seen = None, set()
    try:
        for _ in range(10000):
            params = {'limit': 100, 'includeContent': 'true'}
            if cursor is not None:
                params['cursor'] = cursor if isinstance(cursor, str) else json.dumps(cursor, separators=(',', ':'))
            body = _get_page(client, params)
            if not isinstance(body, dict) or not isinstance(body.get('bookmarks'), list):
                raise KarakeepUnavailable('Karakeep returned an incompatible bookmarks response')
            yield from body['bookmarks']
            cursor = body.get('nextCursor')
            if cursor is None:
                return
            marker = json.dumps(cursor, sort_keys=True)
            if marker in seen:
                raise KarakeepUnavailable('Karakeep repeated a pagination cursor; stopped to prevent an import loop')
            seen.add(marker)
        raise KarakeepUnavailable('Karakeep pagination exceeded safety bound')
    finally:
        if owned:
            client.close()


def _content(bookmark):
    content = bookmark.get('content') or {}
    kind = content.get('type')
    if kind == 'text':
        return content.get('text') or '', 'user_provided', content.get('sourceUrl') or ''
    if kind == 'link':
        html = content.get('htmlContent')
        if html:
            soup = BeautifulSoup(html, 'html.parser')
            for tag in soup(['script', 'style', 'noscript']):
                tag.decompose()
            text = soup.get_text('\n', strip=True)
            if text:
                return text, 'extracted_webpage', content.get('url') or ''
        if content.get('description'):
            return content['description'], 'summary_only', content.get('url') or ''
        title = bookmark.get('title') or content.get('title') or ''
        return title, 'title_only' if title else 'unavailable', content.get('url') or ''
    if kind == 'asset':
        return content.get('content') or '', 'asset_extracted' if content.get('content') else 'attachment_unparsed', content.get('sourceUrl') or ''
    return '', 'unavailable', ''


def _fetch_asset(client, asset_id):
    # Only the configured API origin is contacted. No embedded external URLs.
    try:
        with client.stream('GET', 'assets/' + quote(str(asset_id), safe='')) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > MAX_ASSET:
                    raise KarakeepUnavailable('Karakeep asset exceeds 25 MiB limit')
            return {'bytes': bytes(data), 'mime': response.headers.get('content-type', 'application/octet-stream')}
    except httpx.HTTPError as exc:
        raise KarakeepUnavailable('Karakeep asset download failed; import can be retried') from exc


def fetch_snapshot(client=None):
    """Stage bounded network results without touching the business database.

    The worker calls this before obtaining its output write lock. Peak staged
    content is bounded to 20 MiB JSON + 100 MiB assets, 5000 bookmarks; individual
    downloads are 25 MiB max and response pages 8 MiB max. Caps fail honestly.
    """
    owned = client is None
    client = client or _client()
    snapshot = {'bookmarks': [], 'assets': {}}
    json_bytes = asset_bytes = 0
    try:
        for bookmark in list_bookmarks(client):
            if not isinstance(bookmark, dict) or not isinstance(bookmark.get('id'), str):
                raise KarakeepUnavailable('Karakeep bookmark is missing its stable ID')
            json_bytes += len(json.dumps(bookmark, ensure_ascii=False).encode('utf-8'))
            if len(snapshot['bookmarks']) >= MAX_SNAPSHOT_BOOKMARKS or json_bytes > MAX_SNAPSHOT_JSON:
                raise KarakeepUnavailable('Karakeep snapshot exceeds 5000 bookmarks or 20 MiB JSON; no partial import was committed')
            snapshot['bookmarks'].append(bookmark)
            content = bookmark.get('content') or {}
            asset_id = content.get('assetId') if content.get('type') == 'asset' else None
            if asset_id and asset_id not in snapshot['assets']:
                asset = _fetch_asset(client, asset_id)
                asset_bytes += len(asset['bytes'])
                if asset_bytes > MAX_SNAPSHOT_ASSETS:
                    raise KarakeepUnavailable('Karakeep snapshot exceeds 100 MiB original assets; no partial import was committed')
                snapshot['assets'][asset_id] = asset
        return snapshot
    finally:
        if owned:
            client.close()


def _save_asset(session, item, content, asset):
    asset_id = content.get('assetId')
    if not asset_id:
        return
    old = session.scalar(select(Record).where(Record.type == 'attachment',
        Record.data['karakeep_asset_id'].as_string() == asset_id, Record.data['item_id'].as_string() == item.id))
    if old:
        return
    if asset is None:
        raise KarakeepUnavailable('Snapshot is missing an original asset; retry fetching before applying')
    data = asset['bytes']
    digest = hashlib.sha256(data).hexdigest()
    relative = Path('karakeep-assets') / digest
    path = Path(settings.data_dir) / relative
    from app.services.captures import _immutable_write
    _immutable_write(path, data)
    filename = Path(content.get('fileName') or 'karakeep-asset').name
    create_record(session, 'attachment', {'item_id': item.id, 'path': str(relative), 'filename': filename,
        'size': len(data), 'sha256': digest, 'mime': asset['mime'],
        'karakeep_asset_id': asset_id, 'processing_state': 'saved_unparsed'})


def import_bookmarks(session, client=None, snapshot=None):
    """Upsert stable IDs. Caller owns commit, including the successful job state.

    Reads all pages to detect edits even when an upstream server cannot filter on
    modifiedAt. Only content whose stable payload hash changed gets a new version.
    """
    # Backwards-compatible direct helper for adapter tests. Production workers
    # always pass a snapshot, so this application phase has no network I/O.
    if snapshot is None:
        snapshot = fetch_snapshot(client)
    counts = {'created': 0, 'updated': 0, 'unchanged': 0}
    for bookmark in snapshot['bookmarks']:
        external_id = 'karakeep:' + bookmark['id']
        fingerprint = hashlib.sha256(json.dumps(bookmark, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        item = session.scalar(select(Record).where(Record.type == 'item', Record.data['external_id'].as_string() == external_id))
        text, coverage, url = _content(bookmark)
        content = bookmark.get('content') or {}
        if item and item.data.get('karakeep_hash') == fingerprint:
            counts['unchanged'] += 1
            continue
        if item is None:
            item = create_item(session, {'original_text': text, 'original_url': url,
                'user_note': bookmark.get('note') or '', 'title': bookmark.get('title') or content.get('title') or '',
                'kind': 'note', 'external_id': external_id, 'content_coverage': coverage,
                'allow_empty': content.get('type') == 'asset' and bool(content.get('assetId'))},
                idempotency_key=external_id)
            counts['created'] += 1
        else:
            counts['updated'] += 1
        # Preserve local original and local user_note/title. Imported upstream
        # modifications have their own version and metadata instead.
        add_source(session, item.id, text, coverage, url=url or None)
        create_record(session, 'karakeep_version', {'item_id': item.id, 'external_id': external_id,
            'hash': fingerprint, 'bookmark': bookmark})
        item.data = {**item.data, 'external_id': external_id, 'karakeep_hash': fingerprint,
            'karakeep_modified_at': bookmark.get('modifiedAt'), 'karakeep_note': bookmark.get('note'),
            'karakeep_title': bookmark.get('title'), 'karakeep_tags': [t.get('name') for t in bookmark.get('tags', []) if isinstance(t, dict)],
            'karakeep_summary': bookmark.get('summary'), 'karakeep_summary_notice': 'Upstream AI-derived summary, not source evidence',
            'karakeep_synced_at': datetime.now(timezone.utc).isoformat(), 'content_coverage': coverage}
        if content.get('type') == 'asset':
            _save_asset(session, item, content, snapshot['assets'].get(content.get('assetId')))
        session.flush()
    return counts
