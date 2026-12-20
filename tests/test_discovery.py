"""Public discovery fixtures only: no live network, models, or personal database."""
from datetime import datetime, timezone, timedelta
import json
import time
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, event, select, text, delete
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def discovery_db(tmp_path, monkeypatch):
    from app.models import Base
    from app.services import discovery
    engine = create_engine('sqlite:///' + str(tmp_path / 'discovery.db'), connect_args={'check_same_thread': False})
    @event.listens_for(engine, 'connect')
    def foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text('CREATE VIRTUAL TABLE item_fts USING fts5(id UNINDEXED,title,body)'))
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(discovery, 'SessionLocal', sessions)
    yield sessions
    engine.dispose()


def entry(key='radar_news', ident='synthetic-1', url='https://example.org/synthetic', title='SYNTHETIC public source', **extra):
    from app.adapters.public_sources import _base, SOURCES, content_hash
    value = _base(SOURCES[key], ident, title, url, 'SYNTHETIC public excerpt', **extra)
    value['content_hash'] = content_hash(value)
    return value


def snapshot(entries, key=None):
    from app.adapters.public_sources import content_hash
    return {'source_key': key or entries[0]['source_key'], 'entries': entries, 'cursor': content_hash(entries),
            'fetched_at': datetime.now(timezone.utc).isoformat(), 'meta': {}, 'complete': False}


def running_job(sessions, key, attempts=1):
    from app.models import Job
    from app.services.discovery import _source, _queue
    with sessions.begin() as s:
        source = _source(s, key, create=True)
        job = _queue(s, source, 'test', 'test:' + str(uuid4()))
        job.state = 'running'; job.lease_token = 'fixture-owner'; job.lease_until = time.time() + 60; job.attempts = attempts
        s.flush()
        return {c.name: getattr(job, c.name) for c in Job.__table__.columns}


def test_start_idempotent_get_read_only_and_daily_opt_in(discovery_db):
    from app.models import Record, Job
    from app.services.discovery import start, browse, sources, schedule_due
    from app.adapters.public_sources import SOURCES
    with discovery_db.begin() as s:
        assert not browse(s)['items']
        assert len(sources(s)) == len(SOURCES)
        assert not s.scalar(select(Record.id)) and not s.scalar(select(Job.id))
        first = start(s)
        assert len(first['job_ids']) == len(SOURCES)
        assert not start(s)['job_ids']
        assert all(not r['daily_enabled'] for r in sources(s))
        assert schedule_due(s) == []
        assert not s.scalar(select(Record.id).where(Record.type == 'item'))


def test_versions_cross_source_dedupe_and_private_original_preserved(discovery_db):
    from app.models import Record, Link
    from app.services.discovery import apply_snapshot, browse, save_lead
    from app.services.core import update_record
    first = entry()
    with discovery_db.begin() as s:
        apply_snapshot(s, snapshot([first]))
        assert apply_snapshot(s, snapshot([first])) == {'created': 0, 'changed_versions': 0, 'unchanged': 1}
        apply_snapshot(s, snapshot([entry('radar_research', ident='another-provider-id')]))
        assert browse(s)['total'] == 1
        lead_id = browse(s)['items'][0]['id']
        saved = save_lead(s, lead_id)
        item_id = saved['item_id']
        update_record(s, s.get(Record, item_id), {'user_note': 'PRIVATE USER NOTE'})
        assert save_lead(s, lead_id)['already_saved']
        original = s.get(Record, item_id).data['original_text']
    with discovery_db.begin() as s:
        apply_snapshot(s, snapshot([entry(title='SYNTHETIC revised public title')]))
        assert s.get(Record, item_id).data['original_text'] == original
        assert s.get(Record, item_id).data['user_note'] == 'PRIVATE USER NOTE'
        versions = s.scalars(select(Record).where(Record.type == 'discovery_version')).all()
        assert len(versions) == 3
        assert s.scalar(select(Link).where(Link.owner_id == item_id, Link.target_id == lead_id))


def test_failure_retains_good_cursor_and_output_stale_owner_rejected(discovery_db, monkeypatch):
    from app.models import Record, Job
    from app.services import discovery
    from app.adapters.public_sources import SourceError
    good = snapshot([entry()])
    with discovery_db.begin() as s:
        discovery.apply_snapshot(s, good)
    job = running_job(discovery_db, 'radar_news', attempts=3)
    monkeypatch.setattr(discovery, 'fetch_source', lambda *a, **k: (_ for _ in ()).throw(SourceError('SYNTHETIC timeout')))
    discovery.execute(job)
    with discovery_db() as s:
        assert s.get(Job, job['id']).state == 'failed'
        source = discovery.sources(s)[0]
        assert source['cursor'] == good['cursor'] and source['last_success_at'] == good['fetched_at']
        assert source['last_error'] == 'SYNTHETIC timeout' and discovery.browse(s)['total'] == 1
    job = running_job(discovery_db, 'radar_news')
    def reclaimed(*a, **k):
        with discovery_db.begin() as s:
            s.get(Job, job['id']).lease_token = 'replacement-owner'
        return snapshot([entry(ident='new-id', url='https://example.org/new')])
    monkeypatch.setattr(discovery, 'fetch_source', reclaimed)
    discovery.execute(job)
    with discovery_db() as s:
        assert discovery.browse(s)['total'] == 1
        assert s.get(Job, job['id']).state == 'running'
        assert s.get(Job, job['id']).lease_token == 'replacement-owner'


def test_schedule_catches_up_once_by_local_day(discovery_db):
    from app.models import Job
    from app.services.discovery import _source, schedule_due
    from app.services.core import create_record
    with discovery_db.begin() as s:
        create_record(s, 'profile', {'timezone': 'Pacific/Honolulu'})
        source = _source(s, 'radar_news', create=True)
        source.data = {**source.data, 'daily_enabled': True}
        now = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
        jobs = schedule_due(s, now)
        assert len(jobs) == 1
        assert ':2026-12-20:' in s.get(Job, jobs[0]).idempotency_key
        assert schedule_due(s, now) == []
        s.get(Job, jobs[0]).state = 'failed'; s.flush()
        assert schedule_due(s, now) == []
        assert len(schedule_due(s, now + timedelta(days=10))) == 1
        assert len(s.scalars(select(Job)).all()) == 2, 'Do not backfill missed dates'


def test_expiry_absence_feedback_and_private_copy(discovery_db):
    from app.models import Record
    from app.services.discovery import apply_snapshot, browse, save_lead
    from app.services.core import create_record
    now = datetime.now(timezone.utc)
    old_date = (now - timedelta(days=5)).date().isoformat()
    records = [entry('aisafety_training', 'old', 'https://example.org/old', deadline_precision='date', original_deadline_text=old_date, deadline_date=old_date, application_status='Open'),
               entry('aisafety_training', 'closed', 'https://example.org/closed', application_status='Applications closed'),
               entry('aisafety_training', 'open', 'https://example.org/open', application_status='Open')]
    with discovery_db.begin() as s:
        apply_snapshot(s, snapshot(records))
        visible = browse(s)
        assert visible['total'] == 1 and visible['items'][0]['external_id'] == 'open'
        all_rows = browse(s, include_expired=True)['items']
        old = next(r for r in all_rows if r['external_id'] == 'old')
        item_id = save_lead(s, old['id'])['item_id']
        opened = visible['items'][0]
        create_record(s, 'feedback', {'target_id': opened['id'], 'value': 'not_now'})
        assert browse(s)['total'] == 0
        apply_snapshot(s, snapshot([entry('aisafety_training', 'replacement', 'https://example.org/replacement', application_status='Open')]))
        hidden = browse(s, include_hidden=True, include_expired=True)['items']
        prior = next(r for r in hidden if r['external_id'] == 'open')
        assert prior['availability'] == 'unconfirmed'
        assert 'verify' in prior['application_status']
        assert s.get(Record, item_id) is not None


def test_local_preferences_urgency_balance_and_explicit_useful(discovery_db):
    from app.services.discovery import apply_snapshot, browse
    from app.services.core import create_record
    soon = (datetime.now(timezone.utc) + timedelta(days=4)).date().isoformat()
    with discovery_db.begin() as s:
        create_record(s, 'profile', {'interests': 'AI control evals research engineering', 'timezone': 'UTC'})
        create_record(s, 'project', {'title': 'PRIVATE_CANARY control evaluation', 'question': 'Which harness?', 'status': 'active'})
        apply_snapshot(s, snapshot([
            entry(ident='celeb', url='https://example.org/celeb', title='SYNTHETIC entertainment gossip'),
            entry(ident='evals', url='https://example.org/evals', title='SYNTHETIC AI control evals update')]))
        apply_snapshot(s, snapshot([
            entry('radar_opportunities', 'recruiting', 'https://example.org/recruiting', title='SYNTHETIC recruiting coordinator'),
            entry('radar_opportunities', 'funding', 'https://example.org/funding', title='SYNTHETIC research fellowship', deadline_date=soon, deadline_precision='date', original_deadline_text=soon, application_status='open_deadline')]))
        apply_snapshot(s, snapshot([entry('yc_blog', 'founder', 'https://example.org/founder')]))
        apply_snapshot(s, snapshot([entry('radar_research', 'paper', 'https://example.org/paper')]))
        feed = browse(s, mix=True)['items']
        assert [r['category'] for r in feed[:4]] == ['news', 'opportunities', 'founders', 'research']
        assert feed[0]['external_id'] == 'evals' and feed[1]['external_id'] == 'funding'
        celebrity = next(r for r in feed if r['external_id'] == 'celeb')
        create_record(s, 'feedback', {'target_id': celebrity['id'], 'value': 'useful'})
        assert browse(s, mix=True)['items'][0]['id'] == celebrity['id']
        assert 'PRIVATE_CANARY' not in json.dumps(feed), 'Private matching terms must not be copied into public record output'


def test_aisafety_shapes_and_date_only_not_fake_instant():
    from app.adapters.public_sources import fetch_source, SourceError
    response = {'data': [{'id': 'recSynthetic', 'name': 'SYNTHETIC fellowship', 'url': 'https://example.org/apply',
                         'applicationsClose': '2027-01-10', 'startDate': '2027-02-01', 'type': ['Fellowship']}],
                'meta': {'license': 'CC-BY-4.0', 'count': 1}}
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))) as client:
        result = fetch_source('aisafety_training', client=client)
        row = result['entries'][0]
        assert row['deadline_precision'] == 'date' and row['deadline_date'] == '2027-01-10'
        assert row['deadline_at'] is None and row['deadline_timezone'] is None
        assert row['event_start_text'] == '2027-02-01' and row['organizer_verified'] is False
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'data': [], 'meta': {'license': 'CC-BY-4.0'}}))) as client:
        with pytest.raises(SourceError, match='no usable records'):
            fetch_source('aisafety_training', client=client)


def test_radar_public_scope_and_no_credentials():
    from app.adapters.public_sources import fetch_source
    calls = []
    def handle(request):
        assert 'authorization' not in request.headers and 'cookie' not in request.headers
        body = json.loads(request.content); calls.append(body)
        if body['method'] == 'notifications/initialized':
            return httpx.Response(202)
        result = {} if body['method'] == 'initialize' else {'structuredContent': {'status': 'ok', 'items': [
            {'id': 'aisafety-training:recSynthetic', 'title': 'SYNTHETIC opportunity', 'url': 'https://example.org/', 'deadline': '2027-01-10'}]}}
        return httpx.Response(200, json={'jsonrpc': '2.0', 'id': body['id'], 'result': result})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = fetch_source('radar_opportunities', client=client)
    assert len(calls) == 3
    assert calls[-1]['params']['name'] == 'search_opportunities'
    assert calls[-1]['params']['arguments'] == {'limit': 20, 'closing_within_days': 60}
    assert result['entries'][0]['coverage'] == 'aggregator_ai_summary'
    assert result['entries'][0]['deadline_at'] is None


def test_government_notices_are_genuinely_small_business_and_token_discarded():
    from app.adapters.public_sources import fetch_source
    payload = {'errorcode': 0, 'token': 'SYNTHETIC_UNNEEDED_PUBLIC_TOKEN', 'data': {'hitCount': 2, 'oppHits': [
        {'id': '1', 'title': 'SYNTHETIC general health center', 'oppStatus': 'posted'},
        {'id': '2', 'title': 'SYNTHETIC Small Business Innovation Research (SBIR)', 'number': 'test-2', 'agency': 'Synthetic agency', 'closeDate': '01/02/2027', 'oppStatus': 'posted'}]}}
    def handle(request):
        assert json.loads(request.content)['keyword'] == 'SBIR'
        return httpx.Response(200, json=payload)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = fetch_source('grants_small_business', client=client)
    assert len(result['entries']) == 1 and result['entries'][0]['external_id'] == '2'
    assert result['entries'][0]['original_deadline_text'] == '01/02/2027'
    assert result['entries'][0]['deadline_date'] == '2027-01-02'
    assert result['entries'][0]['attribution_notice']
    assert 'SYNTHETIC_UNNEEDED_PUBLIC_TOKEN' not in json.dumps(result)


def test_redirects_oversize_invalid_feeds_are_failures(monkeypatch):
    from app.adapters import public_sources as public
    requests = []
    def redirect(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={'location': 'https://private.invalid/steal'})
    with httpx.Client(transport=httpx.MockTransport(redirect)) as client:
        with pytest.raises(public.SourceError, match='outside'):
            public.fetch_source('yc_blog', client=client)
    assert len(requests) == 1
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b'<!DOCTYPE rss><rss/>'))) as client:
        with pytest.raises(public.SourceError, match='entity'):
            public.fetch_source('yc_blog', client=client)
    monkeypatch.setattr(public, 'MAX_BYTES', 16)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b'a' * 17))) as client:
        with pytest.raises(public.SourceError, match='2 MiB'):
            public.fetch_source('yc_blog', client=client)


def test_discovery_routes_keep_auth_and_revision_validation(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, 'app_auth_disabled', False)
    monkeypatch.setattr(settings, 'app_password', 'SYNTHETIC DISCOVERY AUTH')
    assert client.get('/api/discovery/sources').status_code == 401
    assert client.post('/api/discovery/start').status_code == 401
    auth = (settings.app_username, 'SYNTHETIC DISCOVERY AUTH')
    current = client.get('/api/discovery/sources', auth=auth).json()[0]
    url = '/api/discovery/sources/' + current['key']
    assert client.patch(url, json={'revision': current['revision'], 'url': 'https://unreviewed.invalid'}, auth=auth).status_code == 422
    changed = client.patch(url, json={'revision': current['revision'], 'daily_enabled': True}, auth=auth)
    assert changed.status_code == 200 and changed.json()['daily_enabled'] is True
    assert client.patch(url, json={'revision': current['revision'], 'limit': 10}, auth=auth).status_code == 409
    assert client.patch(url, json={'revision': changed.json()['revision'], 'enabled': None}, auth=auth).status_code == 422
    assert client.post('/api/discovery/start', auth=auth, headers={'Origin': 'https://other.invalid'}).status_code == 403


def test_rate_limit_honored_with_no_cursor_loss(discovery_db, monkeypatch):
    from app.adapters import public_sources
    from app.services import discovery
    from app.models import Job
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(429, headers={'retry-after': '120'}))) as client:
        with pytest.raises(public_sources.SourceError) as caught:
            public_sources.fetch_source('yc_blog', client=client)
        assert caught.value.retry_after == 120
    job = running_job(discovery_db, 'yc_blog')
    monkeypatch.setattr(discovery, 'fetch_source', lambda *a, **kw: (_ for _ in ()).throw(caught.value))
    before = time.time()
    discovery.execute(job)
    with discovery_db() as s:
        stored = s.get(Job, job['id'])
        assert stored.state == 'retry_wait' and stored.next_run_at >= before + 120
        assert stored.lease_token is None and stored.lease_until is None
