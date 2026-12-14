"""Authentication, reference/type validation, privacy and optimistic writes."""
import concurrent.futures
from uuid import uuid4
import pytest


def test_auth_required_and_cross_origin_write_rejected(client,monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings,'app_auth_disabled',False)
    monkeypatch.setattr(settings,'app_password','SYNTHETIC TEST PASSWORD')
    response=client.get('/api/items')
    assert response.status_code==401 and response.headers.get('www-authenticate')
    assert client.get('/api/items',auth=(settings.app_username,'incorrect')).status_code==401
    assert client.get('/api/items',auth=(settings.app_username,'SYNTHETIC TEST PASSWORD')).status_code==200
    response=client.post('/api/items',json={'original_text':'SYNTHETIC cross-origin'},auth=(settings.app_username,'SYNTHETIC TEST PASSWORD'),headers={'Origin':'https://other.invalid'})
    assert response.status_code==403


def test_concurrent_profile_revision_allows_exactly_one_winner(client):
    current=client.get('/api/profile').json()
    expected_revision=current['revision']
    def patch(i):
        return client.patch('/api/profile',json={'revision':expected_revision,'goals':f'SYNTHETIC concurrent choice {i}'}).status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        statuses=list(executor.map(patch,range(5)))
    assert statuses.count(200)==1,statuses
    assert statuses.count(409)==4,statuses
    assert client.get('/api/profile').json()['revision']==expected_revision+1


@pytest.mark.parametrize('patch',[{'user_note':{'bad':'object'}},{'project_ids':'not a list'},{'corrected_text':[]},{'saved_only':'yes'}])
def test_item_patch_rejects_invalid_types(client,patch):
    item=client.post('/api/items',json={'original_text':'SYNTHETIC typed patch target'}).json()
    response=client.patch('/api/items/'+item['id'],json=patch)
    assert response.status_code in (400,422),response.text
    assert client.get('/api/items/'+item['id']).json()['original_text']=='SYNTHETIC typed patch target'


def test_no_profile_or_other_project_in_thread_context(client):
    one=client.post('/api/projects',json={'title':'SYNTHETIC chosen project'}).json()
    other=client.post('/api/projects',json={'title':'SECRET_OTHER_PROJECT','question':'SECRET_OTHER_QUESTION'}).json()
    item=client.post('/api/items',json={'original_text':'SYNTHETIC selected source'}).json()
    secret=client.post('/api/items',json={'original_text':'SECRET_OTHER_ITEM'}).json()
    thread=client.post('/api/threads',json={'project_id':one['id'],'item_ids':[item['id']]}).json()
    hidden=client.post('/api/threads',json={'project_id':other['id'],'item_ids':[secret['id']]}).json()
    client.post('/api/threads/'+hidden['id']+'/messages',json={'body':'SECRET_OTHER_CHAT'})
    pack=client.get('/api/threads/'+thread['id']+'/context')
    assert pack.status_code==200
    assert 'SYNTHETIC selected source' in pack.text
    assert 'SECRET_OTHER' not in pack.text


def test_noninteger_content_length_is_structured_error(client):
    response=client.post('/api/items',content='{}',headers={'Content-Type':'application/json','Content-Length':'not-an-integer'})
    assert response.status_code in (400,422)
    assert 'error' in response.json()


def test_simultaneous_same_key_item_requests_commit_one_record(client):
    from threading import Barrier
    key=str(uuid4())
    gate=Barrier(5)
    payload={'original_text':'SYNTHETIC concurrent identical item '+key}
    def submit(_):
        gate.wait()
        return client.post('/api/items',json=payload,headers={'Idempotency-Key':key})
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        responses=list(executor.map(submit,range(5)))
    assert all(r.status_code==200 for r in responses),[(r.status_code,r.text) for r in responses]
    assert len({r.json()['id'] for r in responses})==1
    results=client.get('/api/items',params={'q':key}).json()
    assert results['total']==1


def test_simultaneous_same_capture_requests_commit_one_receipt(client,capture_payload):
    from threading import Barrier
    gate=Barrier(5)
    def submit(_):
        gate.wait()
        return client.post('/api/captures',json=capture_payload)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        responses=list(executor.map(submit,range(5)))
    assert all(r.status_code==200 for r in responses),[(r.status_code,r.text) for r in responses]
    ids={r.json()['item_id'] for r in responses}
    assert len(ids)==1
    receipt=client.get('/api/captures/'+capture_payload['capture_id'])
    assert receipt.status_code==200 and receipt.json()['item_id'] in ids
