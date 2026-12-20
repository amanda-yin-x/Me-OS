"""One parent capture, independently retryable URLs, immutable evidence versions."""
import re
from uuid import UUID, uuid5
from sqlalchemy import select
from app.models import Job, Record, utcnow
from app.config import settings
from app.prompts import PROMPT_VERSION
from app.services.core import (normalized_url, create_record, get_record, update_record,
                               record_dict, related, enqueue, add_source, digest)

MAX_URLS = 100
_NAMESPACE = UUID('b106befa-11fc-4bdb-9ee8-a4ea0d002c8e')


def extract_urls(original):
    """Derive candidates without changing the user's full shared text."""
    found = []; seen = set()
    for match in re.finditer(r'https?://[^\s<>"\u201c\u201d\u300a\u300b\u3002\uff0c\uff1b\u3001]+', original, re.I):
        url = match.group(0).rstrip('.,;')
        for opening, closing in [('(', ')'), ('[', ']'), ('{', '}')]:
            while url.endswith(closing) and url.count(closing) > url.count(opening):
                url = url[:-1]
        try:
            if len(url) > 8192: continue
            key = normalized_url(url)
        except (ValueError, TypeError):
            continue
        if key in seen: continue
        seen.add(key); found.append(url)
        if len(found) > MAX_URLS: break
    return found


def urls_for_item(data):
    candidates = ([data['original_url']] if data.get('original_url') else []) + list(data.get('urls') or []) + extract_urls(data.get('original_text') or '')
    unique = []
    seen = set()
    for url in candidates:
        key = normalized_url(url)
        if key in seen: continue
        seen.add(key)
        unique.append(url)
    return unique[:MAX_URLS], len(unique) > MAX_URLS


def targets(s, item_id):
    return sorted(related(s, 'capture_url', 'item_id', item_id), key=lambda r: r['position'])


def ensure_targets(s, item, queue=False):
    """Also adapts legacy items lazily; an old primary job is never duplicated."""
    existing = targets(s, item.id)
    if existing: return existing
    urls, _ = urls_for_item(item.data)
    prior = [v for v in related(s, 'source', 'item_id', item.id)
             if v.get('coverage') not in ('user_provided_excerpt', 'user_correction', 'user_note')]
    for position, url in enumerate(urls):
        key = normalized_url(url)
        previous = next((v for v in prior if v.get('url') and normalized_url(v['url']) == key), None)
        if previous is None and position == 0 and prior:
            # Older captures fetched only the primary URL; a redirect may have
            # stored the resolved URL instead of the originally shared URL.
            previous = prior[0]
        rid = str(uuid5(_NAMESPACE, item.id + '\n' + key))
        row = create_record(s, 'capture_url', {
            'item_id': item.id, 'url': url, 'normalized_url': key, 'position': position,
            'state': 'queued' if queue or previous is None else 'succeeded',
            'coverage': previous['coverage'] if previous else 'unavailable',
            'source_version_id': previous['id'] if previous else None,
            'last_error': None, 'last_attempt_at': None, 'revision': 1,
        }, id=rid)
        if queue:
            enqueue(s, 'retrieve', {'item_id': item.id, 'url_id': row.id}, f'retrieve-url:{row.id}:initial')
    return targets(s, item.id)


def job_target(s, item, payload):
    """Read old jobs too. New job URLs are taken from validated saved records."""
    if payload.get('url_id'):
        row = get_record(s, payload['url_id'], 'capture_url')
        if row.data['item_id'] != item.id: raise ValueError('URL does not belong to item')
        return row
    rows = ensure_targets(s, item)
    if not rows: raise ValueError('No URL is available to retrieve')
    # Old primary jobs may predate the fan-out implementation. Queue secondary
    # jobs on their first processing attempt, retaining exactly one primary job.
    for row in rows[1:]:
        enqueue(s, 'retrieve', {'item_id': item.id, 'url_id': row['id']}, f'retrieve-url:{row["id"]}:initial')
    return get_record(s, rows[0]['id'], 'capture_url')


def retry_target(s, item, url_id=None):
    rows = ensure_targets(s, item, queue=not bool(targets(s, item.id)))
    if not rows: raise ValueError('No saved URL to retry')
    target_id = url_id or rows[0]['id']
    row = get_record(s, target_id, 'capture_url')
    if row.data['item_id'] != item.id: raise ValueError('URL does not belong to item')
    for job in s.scalars(select(Job).where(Job.kind == 'retrieve', Job.state.in_(['queued', 'running', 'retry_wait']))).all():
        if job.payload.get('url_id') == row.id or (not job.payload.get('url_id') and job.payload.get('item_id') == item.id and row.data['position'] == 0):
            return job
    row = update_record(s, row, {'state': 'queued', 'last_error': None})
    update_record(s, item, {'processing_state': 'queued'})
    return enqueue(s, 'retrieve', {'item_id': item.id, 'url_id': row.id}, f'retrieve-url:{row.id}:retry:{row.data["revision"]}')


def commit_retrieval(s, item, row, result):
    changes = {'state': 'failed' if result.get('retrieval_error') else 'succeeded',
               'last_error': result.get('retrieval_error'), 'last_attempt_at': utcnow()}
    from app.services.evidence import checkpoint_success, checkpoint_failure
    if result.get('text'):
        source = add_source(s, item.id, result['text'], result['coverage'], result.get('url') or row.data['url'])
        changes.update(source_version_id=source.id, coverage=result['coverage'], resolved_url=result.get('url'))
        checkpoint_success(s,item.id,source.id,source.data['hash'])
    elif result.get('retrieval_error'):
        checkpoint_failure(s,item.id,result['retrieval_error'])
    update_record(s, row, changes)
    rows = targets(s, item.id)
    pending = any(r['state'] == 'queued' for r in rows)
    failed = [r for r in rows if r['state'] == 'failed']
    successful = [r for r in rows if r.get('source_version_id')]
    primary = rows[0]
    aggregate = 'pending' if pending else 'partial' if failed and successful else 'failed' if failed else 'succeeded'
    update_record(s, item, {
        'content_coverage': primary['coverage'] if primary.get('source_version_id') else item.data['content_coverage'],
        'retrieval_state': aggregate,
        'retrieval_error': (f'{len(failed)} of {len(rows)} links could not be retrieved. Originals and previous successful versions are preserved.' if failed else None),
        'processing_state': 'queued' if pending or settings.llm_mode == 'ollama' else 'ai_disabled',
    })
    if not pending and settings.llm_mode == 'ollama':
        fingerprint = digest({'sources': [(r['id'], r.get('source_version_id'), r['state']) for r in rows],
                              'notes': {key: item.data.get(key) for key in ('original_text', 'user_note', 'corrected_text', 'capture_instruction')}})
        classification = enqueue(s, 'classify', {'item_id': item.id}, f'classify-urls:{item.id}:{fingerprint}:{PROMPT_VERSION}')
        if classification.state not in ('queued', 'running'):
            update_record(s, item, {'processing_state': 'processed' if classification.state == 'succeeded' else classification.state})


def public_targets(s, item_id):
    """GET stays read-only, including for legacy records not yet adapted."""
    rows = targets(s, item_id)
    jobs = s.scalars(select(Job).where(Job.kind == 'retrieve')).all()
    for row in rows:
        relevant = [j for j in jobs if j.payload.get('url_id') == row['id'] or (not j.payload.get('url_id') and j.payload.get('item_id') == item_id and row['position'] == 0)]
        active = next((j for j in relevant if j.state in ('queued', 'running', 'retry_wait')), None)
        if active: row['state'] = active.state
        elif row['state'] == 'queued' and relevant:
            last = max(relevant, key=lambda j: j.updated_at)
            if last.state == 'failed': row.update(state='failed', last_error=last.error)
    return rows
