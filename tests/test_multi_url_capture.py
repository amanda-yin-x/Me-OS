"""Synthetic capture/retrieval fixtures, not phone, iCloud or live-site evidence.

Expected: one complete-package receipt, two distinct retrievals for A/B/A,
unchanged original and URL order, isolated retry, retained last good evidence,
exact citation coverage for each URL, and bounded inference/context.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select, delete
import pytest


@pytest.fixture(autouse=True)
def clean_queue():
    from app.db import init_db, SessionLocal
    from app.models import Job
    init_db()
    with SessionLocal.begin() as s: s.execute(delete(Job))
    yield
    with SessionLocal.begin() as s: s.execute(delete(Job))


def test_delayed_mixed_package_distinct_urls_and_citations(tmp_path, capture_payload, monkeypatch, client):
    from app.services.captures import scan_inbox
    from app.services import jobs
    from app.db import SessionLocal
    from app.models import Receipt, Job
    payload={**capture_payload,'original_text':'周四再看，先别申请\nSYNTHETIC e\u0301 "keep 20%"',
             'urls':['https://example.org/A','https://example.org/B','https://example.org/A'],
             'attachments':[{'path':'assets/shot.png','size':4}]}
    (tmp_path/'capture.json').write_text(json.dumps(payload,ensure_ascii=False))
    assert scan_inbox(tmp_path)['pending']
    with SessionLocal() as s:
        assert s.get(Receipt,payload['capture_id']) is None
        assert not list(s.scalars(select(Job)))
    (tmp_path/'assets').mkdir();(tmp_path/'assets/shot.png').write_bytes(b'PNG!')
    assert scan_inbox(tmp_path)['imported']==1
    assert scan_inbox(tmp_path)['duplicates']==1
    receipt=client.get('/api/captures/'+payload['capture_id']).json()
    item=client.get('/api/items/'+receipt['item_id']).json()
    assert item['urls']==payload['urls'] and item['original_text']==payload['original_text']
    assert len(item['url_sources'])==2 and len(item['jobs'])==2
    assert client.get('/api/attachments/'+item['attachments'][0]['id']).content==b'PNG!'
    seen=[]
    def retrieve(url):
        seen.append(url);return {'text':'SYNTHETIC exact evidence for '+url,'url':url,'coverage':'full_text'}
    monkeypatch.setattr(jobs,'retrieve',retrieve)
    while jobs.run_once(): pass
    assert seen==payload['urls'][:2]
    item=client.get('/api/items/'+item['id']).json()
    assert [v['state'] for v in item['url_sources']]==['succeeded','succeeded']
    with SessionLocal() as s:
        sources=jobs.source_context(s,[item['id']])
        assert {v['url'] for v in sources}==set(seen)
        for source in sources:
            paragraph=source['paragraphs'][0]
            jobs.validate_citations(s,[{'source_version_id':source['source_version_id'],'paragraph_id':paragraph['id'],'quote':paragraph['text']}],sources)


def test_link_failure_retry_does_not_retrieve_sibling_or_erase_good_version(client, monkeypatch):
    from app.services import jobs
    item=client.post('/api/items',json={'original_text':'SYNTHETIC https://example.org/A https://example.org/B'}).json()
    seen=[]
    def retrieve(url):
        seen.append(url)
        if url.endswith('/B'): raise TimeoutError('SYNTHETIC unavailable')
        return {'text':'SYNTHETIC good A','url':url,'coverage':'full_text'}
    monkeypatch.setattr(jobs,'retrieve',retrieve)
    while jobs.run_once(): pass
    first=client.get('/api/items/'+item['id']).json()
    assert first['retrieval_state']=='partial'
    a,b=first['url_sources'];old=a['source_version_id']
    endpoint=f'/api/items/{item["id"]}/urls/{b["id"]}/retry'
    one=client.post(endpoint,json={}).json();two=client.post(endpoint,json={}).json()
    assert one['id']==two['id']
    monkeypatch.setattr(jobs,'retrieve',lambda url: seen.append(url) or {'text':'SYNTHETIC recovered B','url':url,'coverage':'abstract_only'})
    assert jobs.run_once();assert not jobs.run_once()
    assert seen==['https://example.org/A','https://example.org/B','https://example.org/B']
    assert client.post(f'/api/items/{item["id"]}/urls/{a["id"]}/retry',json={}).status_code==200
    monkeypatch.setattr(jobs,'retrieve',lambda url: (_ for _ in ()).throw(TimeoutError('fixture')))
    assert jobs.run_once()
    last=client.get('/api/items/'+item['id']).json()
    assert last['url_sources'][0]['source_version_id']==old
    assert last['url_sources'][0]['state']=='failed'
    assert client.get('/api/sources/'+old).json()['text']=='SYNTHETIC good A'


def test_concurrent_duplicate_capture_queues_each_url_once(client,capture_payload):
    payload={**capture_payload,'urls':['https://example.org/A','https://example.org/B','https://example.org/A#fragment']}
    with ThreadPoolExecutor(max_workers=5) as pool:
        responses=list(pool.map(lambda _:client.post('/api/captures',json=payload),range(10)))
    assert all(r.status_code==200 for r in responses)
    assert len({r.json()['item_id'] for r in responses})==1
    item=client.get('/api/items/'+responses[0].json()['item_id']).json()
    assert len(item['url_sources'])==len(item['jobs'])==2
    assert item['urls']==payload['urls']


def test_old_primary_job_catches_up_secondary_without_duplicate(monkeypatch,client):
    from app.db import SessionLocal
    from app.services.core import create_record,enqueue
    from app.services import jobs
    with SessionLocal.begin() as s:
        item=create_record(s,'item',{'original_text':'SYNTHETIC legacy','original_url':'https://example.org/A','urls':['https://example.org/A','https://example.org/B'],'content_coverage':'user_provided_excerpt'})
        iid=item.id
        enqueue(s,'retrieve',{'item_id':iid},'legacy:'+iid)
    seen=[]
    monkeypatch.setattr(jobs,'retrieve',lambda url: seen.append(url) or {'text':'SYNTHETIC '+url,'url':url,'coverage':'full_text'})
    while jobs.run_once(): pass
    assert seen==['https://example.org/A','https://example.org/B']
    assert len(client.get('/api/items/'+iid).json()['url_sources'])==2


def test_one_classification_after_batch_and_bounded_context(client,monkeypatch):
    from app.config import settings
    from app.services import jobs
    from app.db import SessionLocal
    from app.models import Job
    monkeypatch.setattr(settings,'llm_mode','ollama')
    item=client.post('/api/items',json={'original_text':'SYNTHETIC '+ ' '.join(f'https://example.org/{i}' for i in range(12))}).json()
    monkeypatch.setattr(jobs,'retrieve',lambda url:{'text':'SYNTHETIC '+url+' '+('evidence '*1000),'url':url,'coverage':'full_text'})
    for _ in range(12): assert jobs.run_once()
    with SessionLocal() as s:
        queued=list(s.scalars(select(Job).where(Job.kind=='classify')))
        assert len(queued)==1
        context=jobs.source_context(s,[item['id']]);assert len(context)==10
        assert sum(len(p['text']) for v in context for p in v['paragraphs'])<=5000


def test_legacy_retry_adopts_last_good_redirect_and_initializes_all_links(client,monkeypatch):
    from app.db import SessionLocal
    from app.services.core import create_record,add_source
    from app.services import jobs
    with SessionLocal.begin() as s:
        item=create_record(s,'item',{'original_text':'SYNTHETIC legacy','original_url':'https://example.org/short','urls':['https://example.org/short','https://example.org/B'],'content_coverage':'full_text'})
        iid=item.id
        previous=add_source(s,iid,'SYNTHETIC last good','full_text','https://example.org/resolved')
        sid=previous.id
    response=client.post('/api/items/'+iid+'/retry',json={})
    assert response.status_code==200
    initialized=client.get('/api/items/'+iid).json()
    assert len(initialized['jobs'])==2
    assert initialized['url_sources'][0]['source_version_id']==sid
    monkeypatch.setattr(jobs,'retrieve',lambda url: (_ for _ in ()).throw(TimeoutError('fixture')))
    while jobs.run_once(): pass
    failed=client.get('/api/items/'+iid).json()
    assert all(r['state']=='failed' for r in failed['url_sources'])
    assert failed['url_sources'][0]['source_version_id']==sid
    with SessionLocal() as s:
        assert jobs.source_context(s,[iid])[0]['source_version_id']==sid


def test_rednote_linkedin_shared_text_extraction_preserves_signatures():
    from app.services.url_capture import extract_urls
    original='SYNTHETIC 小红书分享 http://xhslink.com/a/Example，复制这条！\nhttps://www.linkedin.com/posts/example?xsec_token=a%2Bb&sort=1\n(https://example.org/Foo_(bar))'
    assert extract_urls(original)==['http://xhslink.com/a/Example','https://www.linkedin.com/posts/example?xsec_token=a%2Bb&sort=1','https://example.org/Foo_(bar)']
    assert extract_urls(('https://example.org/A '*150)+'https://example.org/B')==['https://example.org/A','https://example.org/B']


def test_same_evidence_retry_reuses_classification_without_stuck_queue(client,monkeypatch):
    from app.config import settings
    from app.services import jobs
    monkeypatch.setattr(settings,'llm_mode','ollama')
    calls=[]
    def model(kind,context,schema):
        calls.append(kind)
        return {'kind':'note','tags':[],'summary':'SYNTHETIC model fixture','unknowns':[],'project_suggestions':[]},{'model':'TEST ONLY'}
    monkeypatch.setattr(jobs.ollama,'generate',model)
    monkeypatch.setattr(jobs,'retrieve',lambda url:{'text':'SYNTHETIC unchanged evidence','coverage':'full_text','url':url})
    item=client.post('/api/items',json={'original_text':'SYNTHETIC note','original_url':'https://example.org/stable'}).json()
    while jobs.run_once(): pass
    assert client.get('/api/items/'+item['id']).json()['processing_state']=='processed'
    assert client.post('/api/items/'+item['id']+'/retry',json={}).status_code==200
    while jobs.run_once(): pass
    assert client.get('/api/items/'+item['id']).json()['processing_state']=='processed'
    assert calls==['classify']
