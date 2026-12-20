"""Synthetic HTTPS request scopes; no phone, actual TLS endpoint or private data."""
import hashlib
from uuid import uuid4
from sqlalchemy import select
import pytest


@pytest.fixture
def token(client):
    result=client.post('/api/capture-tokens',json={'label':'SYNTHETIC test phone'})
    assert result.status_code==200,result.text
    yield result.json()
    assert client.post('/api/capture-tokens/'+result.json()['id']+'/revoke',json={}).status_code==200


def test_token_is_hashed_and_scoped_and_revocable(client,token,capture_payload,monkeypatch):
    from app.config import settings
    from app.db import SessionLocal
    from app.models import Record
    from app.main import authenticate
    secret=token['token'];headers={'Authorization':'Bearer '+secret}
    assert secret not in client.get('/api/capture-tokens').text
    with SessionLocal() as s:
        data=s.get(Record,token['id']).data
        assert data['token_hash']==hashlib.sha256(secret.encode()).hexdigest()
        assert secret not in str(data)
    monkeypatch.setattr(settings,'app_auth_disabled',False)
    monkeypatch.setattr(settings,'app_password','SYNTHETIC PASSWORD')
    for endpoint in ('/api/items','/api/export','/api/capture-tokens','/api/captures/'+capture_payload['capture_id'],'/capture/setup'):
        assert client.get(endpoint,headers=headers).status_code==401
    assert client.post('/api/items',headers=headers,json={'original_text':'not authorized'}).status_code==401
    assert client.post('https://testserver/api/inbox',headers=headers,json=capture_payload).status_code==200
    duplicate=client.post('https://testserver/api/inbox',headers=headers,json=capture_payload)
    assert duplicate.status_code==200 and duplicate.json()['status']=='imported'
    conflict=client.post('https://testserver/api/inbox',headers=headers,json={**capture_payload,'original_text':'changed'})
    assert conflict.status_code==409
    auth=(settings.app_username,'SYNTHETIC PASSWORD')
    assert client.post('/api/capture-tokens/'+token['id']+'/revoke',auth=auth,json={}).status_code==200
    assert client.post('https://testserver/api/inbox',headers=headers,json=capture_payload).status_code==401
    # Restore just for the token fixture's authenticated-admin-independent cleanup.
    monkeypatch.setattr(settings,'app_auth_disabled',True)


def test_https_header_validation_file_and_parent_scope(client,token,capture_payload):
    h={'Authorization':'Bearer '+token['token']}
    assert client.post('/api/inbox',headers=h,json=capture_payload).status_code==400
    assert client.post('https://testserver/api/inbox',json=capture_payload).status_code==401
    assert client.post('https://testserver/api/inbox',headers={'Authorization':'Bearer invalid'},json=capture_payload).status_code==401
    for body in ({**capture_payload,'attachments':[{'path':'x.png'}]}, {**capture_payload,'parent_capture_id':str(uuid4())}, [], {'unexpected':'field'}):
        assert client.post('https://testserver/api/inbox',headers=h,json=body).status_code==422
    assert client.post('https://testserver/api/inbox',headers=h,content='{broken').status_code==422
    assert client.post('https://testserver/api/inbox',headers={**h,'Origin':'https://evil.invalid'},json=capture_payload).status_code==403


def test_receipt_commit_and_explicit_per_token_limit(client,token,capture_payload,monkeypatch):
    from app.services import quick_capture
    monkeypatch.setattr(quick_capture,'MAX_PER_MINUTE',2)
    h={'Authorization':'Bearer '+token['token']}
    first=client.post('https://testserver/api/inbox',headers=h,json=capture_payload)
    assert first.status_code==200
    item=client.get('/api/items/'+first.json()['item_id']).json()
    assert item['original_text']==capture_payload['original_text']
    assert client.post('https://testserver/api/inbox',headers=h,json=capture_payload).status_code==200
    third={**capture_payload,'capture_id':str(uuid4())}
    assert client.post('https://testserver/api/inbox',headers=h,json=third).status_code==429
    assert client.get('/api/captures/'+third['capture_id']).status_code==404


def test_quick_token_cannot_probe_other_transport_receipts(client,token,capture_payload):
    existing=client.post('/api/captures',json=capture_payload)
    assert existing.status_code==200
    result=client.post('https://testserver/api/inbox',headers={'Authorization':'Bearer '+token['token']},json=capture_payload)
    assert result.status_code==409 and existing.json()['item_id'] not in result.text


def test_real_pages_and_recipe_exist(client):
    for path in ('/capture','/capture/setup','/capture/instructions','/static/quick-capture.js'):
        assert client.get(path).status_code==200
    assert 'Request Body **File**' in client.get('/capture/instructions').text


def test_slow_inbox_body_does_not_hold_workspace_write_lock(client,token,capture_payload):
    """An unrelated save must commit before the sender releases the upload body."""
    import asyncio,json,httpx
    from app.main import app
    async def exercise():
        ready=asyncio.Event();release=asyncio.Event()
        raw=json.dumps(capture_payload).encode()
        async def body():
            yield raw[:10]
            ready.set();await release.wait()
            yield raw[10:]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://testserver') as c:
            upload=asyncio.create_task(c.post('/api/inbox',headers={'Authorization':'Bearer '+token['token'],'Content-Type':'application/json'},content=body()))
            await asyncio.wait_for(ready.wait(),5)
            unrelated=asyncio.create_task(c.post('/api/items',json={'original_text':'SYNTHETIC unrelated capture while upload waits'}))
            try:
                done,_=await asyncio.wait({unrelated},timeout=2)
                assert unrelated in done,'Incomplete inbox body held the workspace write lock'
                assert unrelated.result().status_code==200
            finally:
                release.set()
                result=await asyncio.wait_for(upload,5)
                await asyncio.wait_for(unrelated,5)
            assert result.status_code==200
            assert (await c.get('/api/captures/'+capture_payload['capture_id'])).status_code==200
    asyncio.run(exercise())


def test_token_revoked_during_upload_cannot_commit(client,token,capture_payload):
    """The preflight is not authorization to commit after a token is revoked."""
    import asyncio,json,httpx
    from app.main import app
    async def exercise():
        ready=asyncio.Event();release=asyncio.Event()
        raw=json.dumps(capture_payload).encode()
        async def body():
            yield raw[:10]
            ready.set();await release.wait()
            yield raw[10:]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://testserver') as c:
            upload=asyncio.create_task(c.post('/api/inbox',headers={'Authorization':'Bearer '+token['token']},content=body()))
            await asyncio.wait_for(ready.wait(),5)
            try:
                revoked=await asyncio.wait_for(c.post('/api/capture-tokens/'+token['id']+'/revoke',json={}),2)
                assert revoked.status_code==200
            finally:release.set()
            assert (await asyncio.wait_for(upload,5)).status_code==401
            assert (await c.get('/api/captures/'+capture_payload['capture_id'])).status_code==404
    asyncio.run(exercise())


def test_inbox_body_deadline_and_size_leave_no_receipt(client,token,capture_payload,monkeypatch):
    import asyncio,httpx,json
    from app.main import app
    from app.services import quick_capture
    monkeypatch.setattr(quick_capture,'BODY_READ_TIMEOUT_SECONDS',.05)
    async def exercise():
        async def body():
            yield b'{'
            await asyncio.sleep(.2)
            yield b'}'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://testserver') as c:
            timed=await c.post('/api/inbox',headers={'Authorization':'Bearer '+token['token']},content=body())
            assert timed.status_code==408
    asyncio.run(exercise())
    monkeypatch.setattr(quick_capture,'MAX_BODY',10)
    response=client.post('https://testserver/api/inbox',headers={'Authorization':'Bearer '+token['token']},json=capture_payload)
    assert response.status_code==413
    assert client.get('/api/captures/'+capture_payload['capture_id']).status_code==404
