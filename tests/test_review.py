import pytest


def sources(client):
    project=client.post('/api/projects',json={'title':'SYNTHETIC evidence review'}).json()['id']
    ids=[]
    for text in ['The trial reported eight sales.', 'The final ledger recorded seven sales.']:
        item=client.post('/api/items',json={'original_text':text}).json()['id']
        client.patch('/api/items/'+item,json={'project_ids':[project]}).raise_for_status()
        ids.append(item)
    return '/api/projects/'+project+'/reviews',ids


def test_two_excerpts_disagreement_rejects_invented_quote(client):
    path,ids=sources(client)
    body={'claim':'There were eight sales','item_ids':ids}
    assert client.post(path,json={**body,'item_ids':[ids[0],ids[0]]}).status_code==422
    r=client.post(path,json=body).raise_for_status().json()
    findings=[]
    for source, verdict in zip(r['sources'],['supports','contradicts']):
        p=source['paragraphs'][0]
        findings.append({'verdict':verdict,'observation':'SYNTHETIC observation','citations':[{
            'source_version_id':source['source_version_id'],'paragraph_id':p['id'],'quote':p['text']}]})
    update=path+'/'+r['id']
    request={'findings':findings,'decision':'Reconcile ledger first'}
    assert client.put(update,json=request).json()['comparison']=='Conflicting evidence'
    findings[0]['citations'][0]['quote']='A quote not present.'
    assert client.put(update,json=request).status_code==422
    assert client.get(path).json()['items'][0]['revision']==2
    assert client.post(path,json={**body,'local_model':True}).status_code==422
    client.patch('/api/items/'+ids[1],json={'project_ids':[]}).raise_for_status()
    assert client.post(path,json=body).status_code==403


def test_two_separate_calls_only_receive_one_record_each(client,monkeypatch):
    from app.config import settings
    from app.services import jobs,review
    path,ids=sources(client)
    seen=[]
    def fake(kind,context,schema):
        assert kind=='review' and len(context['sources'])==1
        source=context['sources'][0]
        seen.append(source['item_id'])
        return {'observation':'Synthetic reviewer', 'verdict':'insufficient','citations':[]}, {'model':'fixture'}
    monkeypatch.setattr(settings,'llm_mode','ollama')
    monkeypatch.setattr(review.ollama,'generate',fake)
    r=client.post(path,json={'claim':'What can we establish?', 'item_ids':ids, 'local_model':True}).raise_for_status().json()
    from app.db import SessionLocal
    from app.models import Job
    from uuid import uuid4
    with SessionLocal.begin() as s:
        job=s.get(Job,r['job_id'])
        job.state='running';job.lease_token=str(uuid4())
        claimed=jobs.job_dict(job)|{'lease_token':job.lease_token}
    jobs.execute_job(claimed)
    assert seen==ids
    result=client.get(path).json()['items'][0]
    assert result['comparison']=='Evidence incomplete' and result['state']=='succeeded'


def test_source_reassigned_after_selection_is_not_read_by_old_project(client):
    from fastapi import HTTPException
    from app.db import SessionLocal
    from app.services.core import get_record
    from app.services.jobs import answer_context,selected_context
    path,ids=sources(client)
    project=path.split('/')[3]
    other=client.post('/api/projects',json={'title':'SYNTHETIC destination'}).json()['id']
    thread=client.post('/api/threads',json={'project_id':project,'item_ids':ids}).raise_for_status().json()
    q=client.post('/api/threads/'+thread['id']+'/messages',json={'body':'What did we see?'}).json()
    draft=client.post('/api/drafts',json={'project_id':project,'selected_record_ids':ids,'body':'Before transfer'}).raise_for_status().json()
    client.patch('/api/items/'+ids[0],json={'project_ids':[other],'user_note':'PRIVATE MOVED NOTE'}).raise_for_status()
    export=client.get('/api/threads/'+thread['id']+'/context')
    assert export.status_code==403 and 'PRIVATE MOVED NOTE' not in export.text
    with SessionLocal() as s:
        with pytest.raises(HTTPException) as error:
            selected_context(s,get_record(s,draft['id']))
        assert error.value.status_code==403
        with pytest.raises(HTTPException) as error:
            answer_context(s,get_record(s,thread['id']),get_record(s,q['id']))
        assert error.value.status_code==403
