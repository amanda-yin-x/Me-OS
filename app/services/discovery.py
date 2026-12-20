"""Public leads are separate from personal saves. Refresh has no model side effects."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import time
import re
from uuid import uuid4, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Record, Job, Link, utcnow
from app.services.core import create_record, update_record, get_record, record_dict, enqueue, create_item
from app.adapters.public_sources import SOURCES, SourceError, fetch_source, content_hash

CATEGORY_ORDER = ('news', 'opportunities', 'founders', 'research', 'engineering', 'creative', 'organizations')
ACTIVE = {'queued', 'running', 'retry_wait'}


def _source_id(key):
    return str(uuid5(NAMESPACE_URL, 'me-os/discovery-source/' + key))


def _begin(s):
    # Imported lazily so startup can install the engine-aware transaction helper.
    from app.db import begin_write
    begin_write(s)


def _defaults(key):
    spec = SOURCES[key]
    return {'key': key, 'label': spec.label, 'category': spec.category, 'description': spec.description,
            'enabled': True, 'daily_enabled': False, 'limit': 20, 'revision': 1,
            'last_success_at': None, 'last_attempt_at': None, 'last_error': None, 'last_job_id': None,
            'cursor': None, 'initial_requested': False, 'attribution_url': spec.attribution_url,
            'license': spec.license, 'lead_count': 0,
            'attribution_notice': spec.description if key == 'grants_small_business' else None}


def _source(s, key, create=False):
    if key not in SOURCES:
        raise ValueError('Unknown public source')
    row = s.get(Record, _source_id(key))
    if row is None and create:
        row = create_record(s, 'discovery_source', _defaults(key), id=_source_id(key))
    return row


def sources(s):
    output = []
    for key in SOURCES:
        row = _source(s, key)
        view = record_dict(row) if row else {'id': _source_id(key), **_defaults(key)}
        current = _defaults(key)
        for field in ('label', 'description', 'category', 'attribution_url', 'license', 'attribution_notice'):
            view[field] = current[field]
        job = s.get(Job, view['last_job_id']) if view.get('last_job_id') else None
        view['job_state'] = 'disabled' if not view['enabled'] else job.state if job else 'not_started'
        view['last_error'] = job.error if job and job.state in ('failed', 'retry_wait') else view.get('last_error')
        view['attempts'] = job.attempts if job else 0
        view['next_run_at'] = job.next_run_at if job else None
        output.append(view)
    return output


def _active_job(s, key):
    return next((j for j in s.scalars(select(Job).where(Job.kind == 'discovery', Job.state.in_(ACTIVE))).all()
                 if j.payload.get('source_key') == key), None)


def _queue(s, source, reason, key):
    active = _active_job(s, source.data['key'])
    if active:
        return active
    job = enqueue(s, 'discovery', {'source_key': source.data['key'], 'reason': reason}, key)
    source.data = {**source.data, 'last_job_id': job.id}
    source.updated_at = utcnow()
    return job


def start(s):
    jobs = []
    for key in SOURCES:
        source = _source(s, key, create=True)
        if source.data['enabled'] and not source.data['initial_requested']:
            job = _queue(s, source, 'initial', f'discovery:initial:{key}:v1')
            source.data = {**source.data, 'initial_requested': True}
            jobs.append(job.id)
    return {'job_ids': jobs, 'sources': sources(s), 'message': 'Initial public-source refresh queued; personal Library unchanged'}


def refresh(s, source_key=None):
    if source_key is not None and source_key not in SOURCES:
        raise ValueError('Unknown public source')
    job_ids = []
    for key in ([source_key] if source_key else SOURCES):
        source = _source(s, key, create=True)
        if source.data['enabled']:
            job_ids.append(_queue(s, source, 'manual', f'discovery:manual:{key}:{uuid4()}').id)
            source.data = {**source.data, 'initial_requested': True}
    return {'job_ids': job_ids, 'sources': sources(s)}


def schedule_due(s, now=None):
    """One opt-in refresh per local day; missed days never create a backlog."""
    now = now or datetime.now(timezone.utc)
    p = s.scalar(select(Record).where(Record.type == 'profile'))
    zone = ZoneInfo(p.data.get('timezone', settings.user_timezone) if p else settings.user_timezone)
    day = now.astimezone(zone).date().isoformat()
    queued = []
    for source in s.scalars(select(Record).where(Record.type == 'discovery_source')).all():
        data = source.data
        if not data.get('enabled') or not data.get('daily_enabled'):
            continue
        success = data.get('last_success_at')
        if success and datetime.fromisoformat(success).astimezone(zone).date().isoformat() == day:
            continue
        key = f'discovery:daily:{data["key"]}:{day}:v1'
        if s.scalar(select(Job.id).where(Job.idempotency_key == key)):
            continue
        if _active_job(s, data['key']):
            continue
        queued.append(_queue(s, source, 'daily', key).id)
    return queued


def _lead_maps(s):
    rows = s.scalars(select(Record).where(Record.type == 'discovery_lead')).all()
    by_url, by_external = {}, {}
    for row in rows:
        if row.data.get('duplicate_of'):
            continue
        by_url[row.data['url']] = row
        for provenance in row.data.get('provenance', []):
            by_external[(provenance['source_key'], provenance['external_id'])] = row
    return by_url, by_external


def apply_snapshot(s, snapshot):
    """Called only after the lease check inside the engine-wide write lock."""
    key = snapshot['source_key']
    source = _source(s, key, create=True)
    by_url, by_external = _lead_maps(s)
    created = changed = unchanged = 0
    observed = set()
    for entry in snapshot['entries']:
        pair = (key, entry['external_id'])
        observed.add(pair)
        row = by_external.get(pair) or by_url.get(entry['url'])
        if row is None:
            row = create_record(s, 'discovery_lead', {**entry, 'provenance': [],
                'first_seen': snapshot['fetched_at'], 'last_seen': snapshot['fetched_at']},
                id=str(uuid5(NAMESPACE_URL, 'me-os/public-lead/' + key + '/' + entry['external_id'])))
            created += 1
        else:
            # If a stable upstream ID moves onto another known URL, keep the old
            # record as a redirecting history entry instead of deleting references.
            collision = by_url.get(entry['url'])
            if collision and collision.id != row.id:
                collision.data = {**collision.data, 'provenance': collision.data.get('provenance', []) + row.data.get('provenance', [])}
                row.data = {**row.data, 'duplicate_of': collision.id}
                row = collision
        provenance = list(row.data.get('provenance', []))
        previous = next((v for v in provenance if (v['source_key'], v['external_id']) == pair), None)
        if previous and previous['content_hash'] == entry['content_hash']:
            unchanged += 1
        else:
            changed += 1
            version = create_record(s, 'discovery_version', {'lead_id': row.id, 'source_key': key,
                'external_id': entry['external_id'], 'entry': dict(entry), 'content_hash': entry['content_hash'],
                'observed_at': snapshot['fetched_at']})
        provenance = [v for v in provenance if (v['source_key'], v['external_id']) != pair]
        provenance.append({**entry, 'observed_at': snapshot['fetched_at'], 'last_snapshot_present': True})
        priority = {'organizer_page_excerpt': 4, 'organizer_directory_excerpt': 4, 'public_listing_excerpt': 3, 'publisher_feed_excerpt': 2, 'aggregator_ai_summary': 1}
        replace = row.data.get('source_key') == key or priority.get(entry['coverage'], 0) > priority.get(row.data.get('coverage'), 0)
        row.data = {**row.data, **(entry if replace else {}), 'provenance': provenance, 'last_seen': snapshot['fetched_at']}
        row.updated_at = utcnow()
        by_url[entry['url']] = row
        by_external[pair] = row
    # A bounded window is not a deletion feed. Missing listings become
    # unconfirmed, never silently 'still open' and never deleted from saves.
    for row in {r.id: r for r in by_external.values()}.values():
        provenance = row.data.get('provenance', [])
        revised = [{**v, 'last_snapshot_present': False} if v['source_key'] == key and
                   (key, v['external_id']) not in observed else v for v in provenance]
        if revised != provenance:
            row.data = {**row.data, 'provenance': revised}
    source.data = {**source.data, 'last_success_at': snapshot['fetched_at'], 'last_error': None,
                   'cursor': snapshot['cursor'], 'lead_count': len(snapshot['entries']), 'snapshot_meta': snapshot['meta']}
    source.updated_at = utcnow()
    return {'created': created, 'changed_versions': changed, 'unchanged': unchanged}


def execute(job):
    """One serial public network job, with atomic output/lease completion."""
    key = job['payload'].get('source_key')
    with SessionLocal.begin() as s:
        _begin(s)
        current = s.get(Job, job['id'])
        if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
            return
        source = _source(s, key, create=True)
        if not source.data['enabled']:
            current.state = 'failed'; current.error = 'Source disabled by you; no public request made'
            current.lease_token = None; current.lease_until = None
            return
        limit = source.data['limit']
        source.data = {**source.data, 'last_attempt_at': utcnow()}
    try:
        snapshot = fetch_source(key, limit=limit)
    except Exception as exc:
        error = str(exc) if isinstance(exc, SourceError) else 'Public source processing failed; previous results retained'
        with SessionLocal.begin() as s:
            _begin(s)
            current = s.get(Job, job['id'])
            if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
                return
            source = _source(s, key, create=True)
            source.data = {**source.data, 'last_error': error}
            current.state = 'failed' if current.attempts >= settings.job_max_attempts else 'retry_wait'
            current.error = error
            current.next_run_at = time.time() + max(min(300, 5 * 2 ** current.attempts), getattr(exc, 'retry_after', None) or 0)
            current.lease_until = None; current.lease_token = None; current.updated_at = utcnow()
        return
    with SessionLocal.begin() as s:
        _begin(s)
        current = s.get(Job, job['id'])
        if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
            return
        source = _source(s, key, create=True)
        if not source.data['enabled']:
            current.state = 'failed'; current.error = 'Source disabled during refresh; previous results retained'
        else:
            apply_snapshot(s, snapshot)
            current.state = 'succeeded'; current.error = None
        current.lease_until = None; current.lease_token = None; current.updated_at = utcnow()


def _feedback(s):
    feedback = s.scalars(select(Record).where(Record.type == 'feedback').order_by(Record.created_at.desc())).all()
    latest = {}
    for record in feedback:
        latest.setdefault(record.data.get('target_id'), {**record.data, 'created_at': record.created_at})
    return latest


def _preference_tokens(s):
    profile = s.scalar(select(Record).where(Record.type == 'profile'))
    texts = []
    if profile:
        texts.extend(str(profile.data.get(key, '')) for key in ('interests', 'preferred_skills', 'skills', 'goals'))
    for project in s.scalars(select(Record).where(Record.type == 'project')).all():
        if project.data.get('status') == 'active':
            texts.extend(str(project.data.get(key, '')) for key in ('title', 'question'))
    stop = {'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'want', 'learn', 'learning', 'work', 'about', 'artificial', 'intelligence'}
    words = re.findall(r"[a-z][a-z0-9_+-]{2,}|[\u4e00-\u9fff]{2,}", ' '.join(texts).casefold())
    return set(words) - stop


def _availability(row, now, zone):
    if not any(v.get('last_snapshot_present', True) for v in row.get('provenance', [])):
        return 'unconfirmed'
    status = str(row.get('application_status', '')).casefold()
    if row.get('kind') == 'opportunity':
        if re.search(r'\b(closed|cancelled|canceled|expired|withdrawn)\b|not accepting', status):
            return 'closed'
        instant = row.get('deadline_at')
        if instant:
            try:
                value = datetime.fromisoformat(instant)
                if value.tzinfo is not None and value <= now:
                    return 'elapsed'
            except ValueError:
                pass
        day = row.get('deadline_date')
        if not day and row.get('deadline_precision') == 'date':
            day = row.get('original_deadline_text')
        if day:
            try:
                if datetime.fromisoformat(day).date() < now.astimezone(zone).date():
                    return 'elapsed_date'
            except ValueError:
                pass
        if row.get('not_yet_open') or status in ('opens_soon', 'not yet open'):
            return 'opens_soon'
        if row.get('recurring') or 'recurring' in status:
            return 'recurring'
    return 'listed'


def _rank(row, preferences, now, zone):
    text = ' '.join(str(row.get(k, '')) for k in ('title', 'summary', 'organizer', 'tags')).casefold()
    # Short words like 'art' must not match unrelated words like 'department'.
    words=set(re.findall(r"[a-z][a-z0-9_+-]{2,}", text))
    matches = sum(word in words or (not word.isascii() and word in text) for word in preferences)
    score = min(12, matches) * 10
    reasons = []
    if row.get('category') == 'founders':
        # General application calendars beat a niche grant without a topic match.
        if row.get('source_key')=='grants_small_business' and not matches:
            score -= 85
            reasons.append('Specialist funding notice. Check geography and eligibility')
        if re.search(r'\b(application|apply|accelerator|demo day|startup school)\b', row.get('title',''), re.I):
            score += 15
            reasons.append('Founder program or application information')
    if matches:
        reasons.append('Matches your interests or active project')
    if row.get('feedback') == 'useful':
        score += 1000
        reasons.append('You marked it useful')
    if row.get('stale'):
        score -= 20
    if row.get('availability') == 'unconfirmed':
        score -= 50
    if row.get('kind') == 'opportunity' and row.get('availability') == 'listed':
        raw = row.get('deadline_date') or (row.get('original_deadline_text') if row.get('deadline_precision') == 'date' else None)
        try:
            days = (datetime.fromisoformat(raw).date() - now.astimezone(zone).date()).days if raw else None
            if days is not None and 0 <= days <= 60:
                score += 80 - min(days, 60)
                reasons.append('Upcoming source-listed date; verify exact closing time')
        except (TypeError, ValueError):
            pass
    row['reason'] = '; '.join(reasons) or 'Recent public source in this category'
    return score


def browse(s, category='', q='', source='', page=1, page_size=24, mix=False, include_hidden=False, include_expired=False):
    if category and category not in CATEGORY_ORDER:
        raise ValueError('Unknown discovery category')
    if source and source not in SOURCES:
        raise ValueError('Unknown public source')
    if page < 1 or not 1 <= page_size <= 100 or len(q) > 300:
        raise ValueError('Invalid discovery search or pagination')
    source_rows = sources(s)
    enabled = {row['key'] for row in source_rows if row['enabled']}
    feedback = _feedback(s)
    now = datetime.now(timezone.utc)
    p = s.scalar(select(Record).where(Record.type == 'profile'))
    zone = ZoneInfo(p.data.get('timezone', settings.user_timezone) if p else settings.user_timezone)
    preferences = _preference_tokens(s)
    rows = []
    for record in s.scalars(select(Record).where(Record.type == 'discovery_lead')).all():
        row = record_dict(record)
        if row.get('duplicate_of'):
            continue
        provenance = row.get('provenance', [])
        visible_sources = {v['source_key'] for v in provenance} & enabled
        if not visible_sources or (source and source not in visible_sources):
            continue
        if category and not any(v['category'] == category for v in provenance):
            continue
        if q and q.casefold() not in ' '.join(str(row.get(k, '')) for k in ('title', 'summary', 'organizer', 'tags', 'url')).casefold():
            continue
        f = feedback.get(row['id'])
        hidden = bool(f and f.get('value') in ('not_relevant', 'less_like_this'))
        if f and f.get('value') == 'not_now':
            hidden = datetime.fromisoformat(f['created_at']) > now - timedelta(days=7)
        if hidden and not include_hidden:
            continue
        row['availability'] = _availability(row, now, zone)
        if row['availability'] in ('closed', 'elapsed', 'elapsed_date') and not include_expired:
            continue
        if row['availability'] == 'unconfirmed':
            row['application_status'] = 'Not seen in the latest source window; verify current availability'
        row['feedback'] = f.get('value') if f else None
        row['saved_item_id'] = row.get('saved_item_id')
        row['stale'] = datetime.fromisoformat(row['last_seen']) < now - timedelta(days=2)
        row['source_status'] = next((v['job_state'] for v in source_rows if v['key'] == row['source_key']), 'unknown')
        row['_rank'] = _rank(row, preferences, now, zone)
        rows.append(row)
    rows.sort(key=lambda r: (r['_rank'], str(r.get('source_published_at') or r.get('source_modified_at') or r['first_seen'])), reverse=True)
    if mix:
        buckets = {key: [r for r in rows if r['category'] == key] for key in CATEGORY_ORDER}
        rows = []
        while any(buckets.values()):
            for key in CATEGORY_ORDER:
                if buckets[key]:
                    rows.append(buckets[key].pop(0))
    for row in rows:
        row.pop('_rank', None)
    total = len(rows)
    return {'items': rows[(page - 1) * page_size:page * page_size], 'total': total, 'page': page,
            'page_size': page_size, 'sources': source_rows,
            'initializing': any(row['job_state'] in ACTIVE for row in source_rows),
            'started': any(row.get('initial_requested') for row in source_rows)}


def save_lead(s, lead_id, project_id=None):
    lead = get_record(s, lead_id, 'discovery_lead')
    if lead.data.get('duplicate_of'):
        lead = get_record(s, lead.data['duplicate_of'], 'discovery_lead')
    if project_id:
        get_record(s, project_id, 'project')
    existing = s.get(Record, lead.data.get('saved_item_id')) if lead.data.get('saved_item_id') else None
    if existing:
        if project_id and project_id not in existing.data.get('project_ids', []):
            update_record(s, existing, {'project_ids': existing.data.get('project_ids', []) + [project_id]})
        return {'item': record_dict(existing), 'item_id': existing.id, 'lead_id': lead.id, 'already_saved': True}
    d = lead.data
    item = create_item(s, {'title': d['title'], 'original_url': d['url'], 'original_text': d.get('summary') or '',
        'kind': d.get('kind', 'note'), 'user_note': '', 'project_ids': [project_id] if project_id else [],
        'content_coverage': d['coverage'], 'discovery_lead_id': lead.id,
        'discovery_attribution': d['attribution'], 'discovery_license': d['license'],
        'discovery_provenance': d.get('provenance', []),
        'opportunity': {'organizer': d.get('organizer', ''), 'official_url': d['url'],
                        'deadline': d.get('original_deadline_text', ''), 'timezone': d.get('deadline_timezone') or '',
                        'last_verified_at': '', 'evidence': ''}}, idempotency_key='discovery-save:' + lead.id)
    lead.data = {**lead.data, 'saved_item_id': item.id}
    return {'item': record_dict(item), 'item_id': item.id, 'lead_id': lead.id, 'already_saved': False}


class SourcePatch(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    revision: int = Field(ge=1)
    enabled: bool | None = None
    daily_enabled: bool | None = None
    limit: int | None = Field(default=None, ge=1, le=50)


class RefreshInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_key: str | None = None


class SaveInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    project_id: str | None = None


def router(db):
    api = APIRouter(prefix='/api/discovery', tags=['discovery'])

    @api.get('')
    def listing(category: str = '', q: str = '', source: str = '', page: int = 1, page_size: int = 24,
                mix: bool = False, include_hidden: bool = False, include_expired: bool = False, s=Depends(db, scope='function')):
        return browse(s, category, q, source, page, page_size, mix, include_hidden, include_expired)

    @api.get('/sources')
    def source_list(s=Depends(db, scope='function')):
        return sources(s)

    @api.post('/start')
    def initial(s=Depends(db, scope='function')):
        return start(s)

    @api.post('/refresh')
    def manual(data: RefreshInput, s=Depends(db, scope='function')):
        return refresh(s, data.source_key)

    @api.patch('/sources/{key}')
    def settings_patch(key: str, data: SourcePatch, s=Depends(db, scope='function')):
        source = _source(s, key, create=True)
        if source.data['revision'] != data.revision:
            raise ValueError('Source revision conflict; reload source settings')
        changes = data.model_dump(exclude_unset=True, exclude={'revision'})
        if any(value is None for value in changes.values()):
            raise ValueError('Source settings cannot be null')
        update_record(s, source, changes)
        return next(row for row in sources(s) if row['key'] == key)

    @api.get('/{lead_id}')
    def detail(lead_id: str, s=Depends(db, scope='function')):
        lead = get_record(s, lead_id, 'discovery_lead')
        versions = [record_dict(v) for v in s.scalars(select(Record).where(Record.type == 'discovery_version')).all() if v.data.get('lead_id') == lead_id]
        return {**record_dict(lead), 'versions': versions}

    @api.post('/{lead_id}/save')
    def save(lead_id: str, data: SaveInput, s=Depends(db, scope='function')):
        return save_lead(s, lead_id, data.project_id)

    return api
