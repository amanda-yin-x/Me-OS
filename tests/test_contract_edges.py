import json
from pathlib import Path
from uuid import uuid4
from sqlalchemy import select,delete

def test_representative_fixture_originals(client):
    for row in json.loads(Path('tests/fixtures/items.json').read_text()):
        response=client.post('/api/items',json=row)
        assert response.status_code==200,response.text
        detail=client.get('/api/items/'+response.json()['id']).json()
        assert detail['original_text'].encode()==row['original_text'].encode()
        assert detail['kind']==row['kind']
        assert detail['content_coverage']=='user_provided_excerpt'

def test_inflight_draft_preserves_user_edit(monkeypatch):
    from app.db import init_db,SessionLocal
    from app.models import Job,Record
    from app.services import jobs
    from app.services.core import create_record,enqueue,update_record
    init_db()
    with SessionLocal.begin() as s:
        s.execute(delete(Job))
        p=create_record(s,'project',{'title':'SYNTHETIC'})
        outcome=create_record(s,'outcome',{'project_id':p.id,'body':'Selected observed fact'})
        draft=create_record(s,'draft',{'project_id':p.id,'selected_record_ids':[outcome.id],'format':'short','revision':1,'body':'','processing_state':'queued'})
        did=draft.id
        j=enqueue(s,'draft',{'draft_id':did},str(uuid4()));jid=j.id
    def racing_model(*args):
        with SessionLocal.begin() as s:update_record(s,s.get(Record,did),{'body':'MY MANUAL EDIT','processing_state':'manual'})
        return {'body':'MODEL OUTPUT MUST NOT OVERWRITE','citations':[],'uncertainties':[]},{'model':'TEST FIXTURE'}
    monkeypatch.setattr(jobs.ollama,'generate',racing_model)
    assert jobs.run_once()
    with SessionLocal() as s:
        assert s.get(Record,did).data['body']=='MY MANUAL EDIT'
        assert s.get(Job,jid).state=='failed'
        assert 'preserved' in s.get(Job,jid).error

def test_user_correction_is_versioned_source_without_overwrite(client):
    from app.db import SessionLocal
    from app.services.jobs import source_context
    r=client.post('/api/items',json={'original_text':'SYNTHETIC misheard: train the model'}).json()
    changed=client.patch('/api/items/'+r['id'],json={'corrected_text':'SYNTHETIC corrected: do NOT train the model'})
    assert changed.status_code==200
    assert changed.json()['original_text']=='SYNTHETIC misheard: train the model'
    with SessionLocal() as s:
        versions=source_context(s,[r['id']])
        assert any(v['coverage']=='user_correction' for v in versions)
        assert any(v['coverage']=='user_provided_excerpt' for v in versions)

def test_selected_answer_draft_can_reuse_only_its_citation_excerpt():
    from app.db import SessionLocal
    from app.services.core import create_record,create_item,add_source
    from app.services.jobs import selected_context,validate_citations
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_text':'SYNTHETIC public excerpt. SECRET_OTHER_PARAGRAPH'})
        source=add_source(s,item.id,'SYNTHETIC public excerpt.\n\nSECRET_OTHER_PARAGRAPH','user_provided_excerpt')
        thread=create_record(s,'thread',{'item_ids':[item.id]})
        cite={'source_version_id':source.id,'paragraph_id':'p1','quote':'SYNTHETIC public excerpt.','url':None}
        message=create_record(s,'message',{'thread_id':thread.id,'role':'assistant','body':'SYNTHETIC answer','citations':[cite]})
        project=create_record(s,'project',{'title':'SYNTHETIC'})
        draft=create_record(s,'draft',{'project_id':project.id,'format':'short','selected_record_ids':[message.id]})
        context=selected_context(s,draft)
        assert 'SECRET_OTHER_PARAGRAPH' not in json.dumps(context)
        assert context['sources'][0]['paragraphs'][0]['text']==cite['quote']
        validate_citations(s,[cite],context['sources'])

def test_exhausted_expired_lease_updates_visible_question_state():
    import time
    from app.db import SessionLocal
    from app.models import Job,Record
    from app.config import settings
    from app.services.jobs import claim_job
    from app.services.core import create_record,enqueue
    with SessionLocal.begin() as s:
        s.execute(delete(Job))
        thread=create_record(s,'thread',{'title':'SYNTHETIC abandoned request','item_ids':[]})
        message=create_record(s,'message',{'thread_id':thread.id,'body':'Question','role':'user','generation_state':'running'})
        mid=message.id
        job=enqueue(s,'answer',{'message_id':mid},str(uuid4()));jid=job.id
        job.state='running';job.attempts=settings.job_max_attempts;job.lease_until=time.time()-1;job.lease_token=str(uuid4())
    assert claim_job() is None
    with SessionLocal() as s:
        assert s.get(Job,jid).state=='failed'
        assert s.get(Record,mid).data['generation_state']=='failed'

def test_documented_importer_command_works_without_pythonpath(tmp_path):
    import subprocess,sys,os
    env={**os.environ,'DATABASE_URL':'sqlite:///'+str(tmp_path/'workspace.db'),'DATA_DIR':str(tmp_path),'CAPTURE_ARCHIVE_DIR':str(tmp_path/'captures'),'CAPTURE_INBOX_DIR':''}
    env.pop('PYTHONPATH',None)
    result=subprocess.run([sys.executable,'scripts/import_captures.py','--once'],env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['configured'] is False

def test_same_attachment_retry_does_not_duplicate_file_record(client):
    item=client.post('/api/items',json={'original_text':'SYNTHETIC upload recovery'}).json()
    payload={'file':('synthetic.png',b'SYNTHETIC BYTES','image/png')}
    first=client.post('/api/items/'+item['id']+'/attachments',files=payload)
    second=client.post('/api/items/'+item['id']+'/attachments',files=payload)
    assert first.status_code==second.status_code==200
    assert first.json()['id']==second.json()['id']
    assert len(client.get('/api/items/'+item['id']).json()['attachments'])==1
    assert client.get('/api/attachments/'+first.json()['id']).content==b'SYNTHETIC BYTES'

def test_retrieved_source_evidence_separated_from_user_note():
    from app.db import SessionLocal
    from app.services.core import create_record,create_item,add_source
    from app.services.jobs import answer_context
    with SessionLocal.begin() as s:
        item=create_item(s,{'original_text':'My note: I did not run an experiment'})
        source=add_source(s,item.id,'Actual abstract about supervised and reinforcement learning.','abstract_only','https://example.org/abstract')
        thread=create_record(s,'thread',{'item_ids':[item.id]})
        question=create_record(s,'message',{'thread_id':thread.id,'role':'user','body':'What does the abstract say?'})
        context=answer_context(s,thread,question)
        assert [x['source_version_id'] for x in context['sources']]==[source.id]
        assert context['user_notes'][0]['text']=='My note: I did not run an experiment'
