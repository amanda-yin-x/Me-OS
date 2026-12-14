"""Deterministic failure fixtures only. These tests never represent real model quality.

Expect atomic serial leases, bounded timeout retries, recovery without duplicate
answers, citation rejection outside allowed sources, and draft allowlist isolation.
"""
import json
import time
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import delete, select

@pytest.fixture
def queue():
    from app.db import init_db, SessionLocal
    from app.models import Job
    init_db()
    with SessionLocal.begin() as s:
        s.execute(delete(Job))
    yield
    with SessionLocal.begin() as s:
        s.execute(delete(Job))


def context_records():
    from app.db import SessionLocal
    from app.services.core import create_item, create_record, enqueue, add_source
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_text':'SYNTHETIC source: the harness runs inputs and gathers scores.'})
        thread=create_record(s,'thread',{'title':'Synthetic thread','item_ids':[item.id],'project_id':None})
        question=create_record(s,'message',{'thread_id':thread.id,'body':'What does the harness do?','role':'user','question_state':'open'})
        job=enqueue(s,'answer',{'message_id':question.id},f'answer:{question.id}:v1')
        return item.id,thread.id,question.id,job.id


def good_model(kind,context,schema):
    assert kind=='answer'
    source=context['sources'][0]
    p=source['paragraphs'][0]
    return {'answer':'SYNTHETIC MODEL FIXTURE: It runs inputs and gathers scores.',
            'citations':[{'source_version_id':source['source_version_id'],'paragraph_id':p['id'],'quote':p['text'],'url':source['url']}],
            'coverage':source['coverage'],'uncertainties':['Fixture, not real inference'],'suggested_check':None}, {'model':'TEST FIXTURE','prompt_version':'v1','input_hash':'fixture','generated_at':'2026-11-26T00:00:00Z'}


def test_interrupted_lease_reclaims_once_and_old_owner_cannot_write(queue,monkeypatch):
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.services import jobs
    item_id,thread_id,question_id,job_id=context_records()
    monkeypatch.setattr(jobs.ollama,'generate',good_model)
    first=jobs.claim_job()
    assert first['id']==job_id and first['state']=='running'
    assert jobs.claim_job() is None, 'Single inference must not overlap'
    with SessionLocal.begin() as s:
        s.get(Job,job_id).lease_until=time.time()-1
    reclaimed=jobs.claim_job()
    assert reclaimed['id']==job_id and reclaimed['lease_token']!=first['lease_token']
    jobs.execute_job(first)
    with SessionLocal() as s:
        assert not [r for r in s.scalars(select(Record).where(Record.type=='message')).all() if r.data.get('thread_id')==thread_id and r.data.get('role')=='assistant']
    jobs.execute_job(reclaimed)
    jobs.execute_job(reclaimed)
    with SessionLocal() as s:
        messages=[r for r in s.scalars(select(Record).where(Record.type=='message')).all() if r.data.get('thread_id')==thread_id and r.data.get('role')=='assistant']
        assert len(messages)==1
        assert s.get(Job,job_id).state=='succeeded'
    assert jobs.claim_job() is None


def test_timeout_retries_bounded_and_original_survives(queue,monkeypatch):
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.services import jobs
    from app.config import settings
    item_id,thread_id,question_id,job_id=context_records()
    def timeout(*a,**kw):
        raise httpx.ReadTimeout('SYNTHETIC model timeout')
    monkeypatch.setattr(jobs.ollama,'generate',timeout)
    for attempt in range(settings.job_max_attempts):
        assert jobs.run_once()
        with SessionLocal.begin() as s:
            job=s.get(Job,job_id)
            assert job.attempts==attempt+1
            assert job.state==('failed' if attempt==settings.job_max_attempts-1 else 'retry_wait')
            assert job.lease_until is None
            job.next_run_at=0
            assert s.get(Record,item_id).data['original_text']=='SYNTHETIC source: the harness runs inputs and gathers scores.'
    assert jobs.run_once() is False
    with SessionLocal() as s:
        messages=[r for r in s.scalars(select(Record).where(Record.type=='message')).all() if r.data.get('thread_id')==thread_id]
        assert len(messages)==1 and messages[0].data['role']=='user'


def test_invalid_citations_retry_without_fabricated_answer(queue,monkeypatch):
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.services import jobs
    item_id,thread_id,question_id,job_id=context_records()
    def bad_model(kind,context,schema):
        answer,metadata=good_model(kind,context,schema)
        answer['citations'][0]['source_version_id']=str(uuid4())
        return answer,metadata
    monkeypatch.setattr(jobs.ollama,'generate',bad_model)
    assert jobs.run_once()
    with SessionLocal() as s:
        assert s.get(Job,job_id).state=='retry_wait'
        assert 'citation' in s.get(Job,job_id).error
        assert not [r for r in s.scalars(select(Record).where(Record.type=='message')).all() if r.data.get('thread_id')==thread_id and r.data.get('role')=='assistant']


def test_source_versions_and_citation_quotes_are_immutable(queue):
    from app.db import SessionLocal
    from app.services.core import create_item,add_source
    from app.services.jobs import validate_citations
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_text':'SYNTHETIC version one'})
        first=add_source(s,item.id,'First version paragraph.','abstract','https://example.org/paper')
        second=add_source(s,item.id,'Changed second version.','retrieved_excerpt','https://example.org/paper')
        assert first.id!=second.id
        allowed=[{'source_version_id':first.id,'paragraphs':first.data['paragraphs'],'url':first.data['url']}]
        citation={'source_version_id':first.id,'paragraph_id':'p1','quote':'First version','url':first.data['url']}
        validate_citations(s,[citation],allowed)
        for wrong in ({**citation,'paragraph_id':'p99'},{**citation,'quote':'Fabricated conclusion'},{**citation,'source_version_id':second.id},{**citation,'url':'https://evil.invalid'}):
            with pytest.raises(ValueError):
                validate_citations(s,[wrong],allowed)
        assert first.data['text']=='First version paragraph.'


def test_draft_context_reads_selected_allowlist_only(queue):
    from app.db import SessionLocal
    from app.services.core import create_item,create_record
    from app.services.jobs import selected_context
    with SessionLocal.begin() as s:
        project=create_record(s,'project',{'title':'SECRET_UNSELECTED_PROJECT'})
        secret=create_item(s,{'original_text':'SECRET_UNSELECTED_ITEM'})
        outcome=create_record(s,'outcome',{'body':'SYNTHETIC selected observation','project_id':project.id})
        hidden=create_record(s,'outcome',{'body':'SECRET_UNSELECTED_OUTCOME','project_id':project.id})
        draft=create_record(s,'draft',{'project_id':project.id,'format':'short','selected_record_ids':[outcome.id]})
        context=selected_context(s,draft)
        serialized=json.dumps(context)
        assert 'SYNTHETIC selected observation' in serialized
        assert 'SECRET_UNSELECTED' not in serialized
        assert len(context['selected_records'])==1


def test_retrieval_failure_does_not_erase_excerpt(queue,monkeypatch):
    from app.db import SessionLocal
    from app.models import Record,Job
    from app.services.core import create_item
    from app.services import jobs
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_url':'https://example.org/inaccessible','original_text':'SYNTHETIC pasted excerpt remains discussable'})
        item_id=item.id
    def unavailable(url):
        raise httpx.ConnectError('SYNTHETIC unavailable source')
    monkeypatch.setattr(jobs,'retrieve',unavailable)
    assert jobs.run_once()
    with SessionLocal() as s:
        item=s.get(Record,item_id)
        assert item.data['original_text']=='SYNTHETIC pasted excerpt remains discussable'
        assert item.data['retrieval_state']=='failed'
        assert item.data['content_coverage']=='user_provided_excerpt'
        assert 'could not be retrieved' in item.data['retrieval_error']


def test_karakeep_failure_is_durable_and_capture_independent(queue,monkeypatch):
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.services.core import enqueue,create_item
    from app.services import jobs
    from app.adapters import karakeep
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_text':'SYNTHETIC safe despite Karakeep outage'})
        item_id=item.id
        job=enqueue(s,'karakeep_import',{},'SYNTHETIC:karakeep:'+str(uuid4()))
        job_id=job.id
    def unavailable(s):
        raise httpx.ConnectError('SYNTHETIC Karakeep unavailable')
    monkeypatch.setattr(karakeep,'import_bookmarks',unavailable)
    assert jobs.run_once()
    with SessionLocal() as s:
        assert s.get(Job,job_id).state=='retry_wait'
        assert s.get(Record,item_id).data['original_text']=='SYNTHETIC safe despite Karakeep outage'


def test_capture_stays_responsive_while_model_call_waits(queue,client,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.services import jobs
    context_records()
    entered,release=Event(),Event()
    def delayed_model(kind,context,schema):
        entered.set()
        assert release.wait(10),'Test did not release synthetic model wait'
        return good_model(kind,context,schema)
    monkeypatch.setattr(jobs.ollama,'generate',delayed_model)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future=executor.submit(jobs.run_once)
        assert entered.wait(3),'Worker never reached model call'
        try:
            start=time.perf_counter()
            response=client.post('/api/items',json={'original_text':'SYNTHETIC capture while model is busy'})
            elapsed=time.perf_counter()-start
            assert response.status_code==200,response.text
            assert elapsed<2,f'Capture blocked behind inference: {elapsed:.2f}s'
            assert client.get('/api/items/'+response.json()['id']).json()['original_text']=='SYNTHETIC capture while model is busy'
        finally:release.set()
        assert future.result(timeout=10)


def test_edit_during_generation_preserves_manual_draft(queue,client,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.services.core import create_record,enqueue
    from app.services import jobs
    project=client.post('/api/projects',json={'title':'SYNTHETIC draft race project'}).json()
    outcome=client.post('/api/outcomes',json={'project_id':project['id'],'body':'SYNTHETIC selected observation'}).json()
    with SessionLocal.begin() as s:
        draft=create_record(s,'draft',{'project_id':project['id'],'format':'short','selected_record_ids':[outcome['id']],'body':'','state':'draft','revision':1,'processing_state':'queued'})
        draft_id=draft.id
        job_id=enqueue(s,'draft',{'draft_id':draft_id},'SYNTHETIC:draft-race:'+draft_id).id
    entered,release=Event(),Event()
    def delayed_model(kind,context,schema):
        entered.set();assert release.wait(10)
        return {'body':'SYNTHETIC late generated result','citations':[],'uncertainties':[]},{'model':'TEST FIXTURE'}
    monkeypatch.setattr(jobs.ollama,'generate',delayed_model)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future=executor.submit(jobs.run_once)
        assert entered.wait(3)
        try:
            response=client.patch('/api/drafts/'+draft_id,json={'body':'SYNTHETIC user edit while model pending'})
            assert response.status_code==200,response.text
        finally:release.set()
        assert future.result(timeout=10)
    with SessionLocal() as s:
        assert s.get(Record,draft_id).data['body']=='SYNTHETIC user edit while model pending'
        assert s.get(Job,job_id).state=='failed'
        assert 'edit' in s.get(Job,job_id).error.lower()
