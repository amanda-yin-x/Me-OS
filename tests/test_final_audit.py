"""Final independent regression audit; all model responses are test-only fixtures."""
import concurrent.futures
import time
from uuid import uuid4

import pytest
from sqlalchemy import delete, select


@pytest.fixture
def audit_queue():
    from app.db import init_db, SessionLocal
    from app.models import Job
    init_db()
    with SessionLocal.begin() as session:
        session.execute(delete(Job))
    yield
    with SessionLocal.begin() as session:
        session.execute(delete(Job))


def test_classification_respects_negative_filing_instruction(audit_queue, monkeypatch):
    from app.db import SessionLocal
    from app.models import Record
    from app.services import jobs
    from app.services.core import create_record, create_item, enqueue
    with SessionLocal.begin() as session:
        project = create_record(session, 'project', {'title': 'SYNTHETIC Forbidden Filing'})
        item = create_item(session, {'original_text': 'SYNTHETIC saved thought',
            'capture_instruction': '不要放进 SYNTHETIC Forbidden Filing；先别设任务。'})
        assert project.id not in item.data['project_ids']
        job = enqueue(session, 'classify', {'item_id': item.id}, 'audit:' + str(uuid4()))
        item_id, project_id = item.id, project.id
    def classify(*args):
        return {'kind': 'note', 'summary': 'SYNTHETIC test classification', 'tags': [],
                'unknowns': [], 'project_suggestions': []}, {'model': 'TEST FIXTURE'}
    monkeypatch.setattr(jobs.ollama, 'generate', classify)
    assert jobs.run_once()
    with SessionLocal() as session:
        item = session.get(Record, item_id)
        assert project_id not in item.data['project_ids'], 'AI processing must not reverse an explicit negative filing instruction'


def test_final_output_lease_check_is_atomic_with_write(audit_queue, monkeypatch):
    """Race a real second claimant precisely after the first owner's lease check.

    Either first output wins while holding the write lock, or the new claimant
    wins and old output is discarded. A successful stale output is forbidden.
    """
    from app.db import SessionLocal
    from app.models import Record, Job
    from app.services import jobs
    from app.services.core import create_record, create_item, enqueue
    with SessionLocal.begin() as session:
        item = create_item(session, {'original_text': 'SYNTHETIC lease source'})
        thread = create_record(session, 'thread', {'item_ids': [item.id], 'project_id': None})
        question = create_record(session, 'message', {'thread_id': thread.id, 'role': 'user', 'body': 'SYNTHETIC question'})
        job = enqueue(session, 'answer', {'message_id': question.id}, 'audit:' + str(uuid4()))
        job_id, thread_id = job.id, thread.id
    first = jobs.claim_job()
    with SessionLocal.begin() as session:
        session.get(Job, job_id).lease_until = time.time() - 1
    monkeypatch.setattr(jobs.ollama, 'generate', lambda *a: ({'answer': 'SYNTHETIC background only',
        'citations': [], 'coverage': 'test', 'uncertainties': ['Fixture'], 'suggested_check': None}, {'model': 'TEST FIXTURE'}))
    original_create = jobs.create_record
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    raced = {}
    def intercept(session, record_type, data, **kwargs):
        if record_type == 'message' and data.get('role') == 'assistant' and not raced:
            future = executor.submit(jobs.claim_job)
            raced['future'] = future
            try:
                raced['before_write'] = future.result(timeout=0.2)
            except concurrent.futures.TimeoutError:
                raced['before_write'] = None
        return original_create(session, record_type, data, **kwargs)
    monkeypatch.setattr(jobs, 'create_record', intercept)
    try:
        jobs.execute_job(first)
        takeover = raced['future'].result(timeout=5)
        with SessionLocal() as session:
            messages = session.scalars(select(Record).where(Record.type == 'message', Record.data['thread_id'].as_string() == thread_id)).all()
            assistant_count = sum(m.data.get('role') == 'assistant' for m in messages)
            current = session.get(Job, job_id)
            if takeover is not None:
                assert assistant_count == 0, 'Expired owner wrote an answer after another worker reclaimed the lease'
                assert current.lease_token == takeover['lease_token'] and current.state == 'running'
            else:
                assert assistant_count == 1 and current.state == 'succeeded'
    finally:
        executor.shutdown(wait=True)


def test_today_retains_optional_exploration_position(client):
    profile = client.get('/api/profile').json()
    assert client.patch('/api/profile', json={'revision': profile['revision'], 'focus_limit': 1}).status_code == 200
    project = client.post('/api/projects', json={'title': 'SYNTHETIC focus ' + str(uuid4()), 'focus_rank': 1}).json()
    for n in range(3):
        item = client.post('/api/items', json={'original_text': 'SYNTHETIC focus source ' + str(n) + str(uuid4())}).json()
        assert client.patch('/api/items/' + item['id'], json={'project_ids': [project['id']]}).status_code == 200
    exploration = client.post('/api/items', json={'original_text': 'SYNTHETIC optional product ' + str(uuid4()), 'kind': 'product'}).json()
    today = client.get('/api/today').json()
    assert len(today['candidates']) <= 3
    assert exploration['id'] in {item['id'] for item in today['candidates']}, 'An available optional exploration should retain one of the three positions'


def test_slow_karakeep_fetch_does_not_hold_capture_write_lock(audit_queue, monkeypatch):
    """A real SQLite capture must commit while the HTTP fetch is still active."""
    import httpx
    from app.db import SessionLocal
    from app.adapters import karakeep
    from app.services import jobs
    from app.services.core import create_item, enqueue
    with SessionLocal.begin() as session:
        enqueue(session, 'karakeep_import', {}, 'audit:' + str(uuid4()))
    claimed = jobs.claim_job()
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    capture_ids = []
    def capture_while_fetching():
        with SessionLocal.begin() as session:
            return create_item(session, {'original_text': 'SYNTHETIC capture during Karakeep network wait'}).id
    def handle(request):
        future = executor.submit(capture_while_fetching)
        try:
            capture_ids.append(future.result(timeout=0.5))
        except concurrent.futures.TimeoutError as exc:
            raise AssertionError('Karakeep network fetch held SQLite write lock and blocked capture') from exc
        return httpx.Response(200, json={'bookmarks': [], 'nextCursor': None})
    client = httpx.Client(base_url='http://fixture.invalid/api/v1/', transport=httpx.MockTransport(handle))
    monkeypatch.setattr(karakeep, '_client', lambda: client)
    try:
        jobs.execute_job(claimed)
        assert len(capture_ids) == 1
    finally:
        client.close()
        executor.shutdown(wait=True)


def test_manual_draft_edit_before_worker_start_cancels_generation(audit_queue, client, monkeypatch):
    from app.config import settings
    from app.services import jobs
    project = client.post('/api/projects', json={'title': 'SYNTHETIC manual draft ownership'}).json()
    outcome = client.post('/api/outcomes', json={'project_id': project['id'], 'body': 'SYNTHETIC selected real observation'}).json()
    monkeypatch.setattr(settings, 'llm_mode', 'ollama')
    draft = client.post('/api/drafts', json={'project_id': project['id'], 'selected_record_ids': [outcome['id']], 'format': 'short'}).json()
    queued = [j for j in client.get('/api/jobs').json()['items'] if j['payload'].get('draft_id') == draft['id']]
    assert len(queued) == 1 and queued[0]['state'] == 'queued'
    body = 'SYNTHETIC hand-written draft; never replace me.'
    assert client.patch('/api/drafts/' + draft['id'], json={'body': body}).status_code == 200
    def forbidden_inference(*args):
        raise AssertionError('A cancelled draft must not trigger model inference')
    monkeypatch.setattr(jobs.ollama, 'generate', forbidden_inference)
    assert jobs.run_once() is False
    final = client.get('/api/drafts/' + draft['id']).json()
    assert final['body'] == body and final['processing_state'] == 'manual'
    assert client.post('/api/jobs/' + queued[0]['id'] + '/retry').status_code == 422
    assert client.get('/api/drafts/' + draft['id']).json()['body'] == body
