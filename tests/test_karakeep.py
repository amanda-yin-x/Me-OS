"""Official API-shape transport fixtures; NOT evidence of a live Karakeep service.

Expect paginated stable-ID upsert, changed source versions without original edits,
asset bytes preserved, repeated cursors rejected, and network errors surfaced.
"""
import hashlib
import httpx
import pytest
from sqlalchemy import select
from uuid import uuid4


def test_paginated_import_update_reimport_keeps_original_and_notes():
    from app.db import init_db,SessionLocal
    from app.models import Record
    from app.adapters.karakeep import import_bookmarks
    init_db()
    a,b='fixture-'+str(uuid4()),'fixture-'+str(uuid4())
    version={'value':1}
    observed=[]
    def handle(request):
        observed.append(str(request.url))
        if request.url.params.get('cursor')=='page-2':
            return httpx.Response(200,json={'bookmarks':[{'id':b,'title':'SYNTHETIC repo','content':{'type':'text','text':'SYNTHETIC repo note'},'tags':[]}],'nextCursor':None})
        return httpx.Response(200,json={'bookmarks':[{'id':a,'title':'SYNTHETIC paper','note':'Original upstream note' if version['value']==1 else 'Updated upstream note',
            'content':{'type':'link','url':'https://example.org/paper','description':'SYNTHETIC abstract version '+str(version['value'])},'tags':[]}],'nextCursor':'page-2'})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/',transport=httpx.MockTransport(handle)) as client:
        with SessionLocal.begin() as s:
            first=import_bookmarks(s,client)
            assert first=={'created':2,'updated':0,'unchanged':0}
        with SessionLocal.begin() as s:
            repeat=import_bookmarks(s,client)
            assert repeat=={'created':0,'updated':0,'unchanged':2}
        version['value']=2
        with SessionLocal.begin() as s:
            update=import_bookmarks(s,client)
            assert update=={'created':0,'updated':1,'unchanged':1}
        with SessionLocal() as s:
            items=[r for r in s.scalars(select(Record).where(Record.type=='item')).all() if r.data.get('external_id') in ('karakeep:'+a,'karakeep:'+b)]
            assert len(items)==2
            item=next(r for r in items if r.data['external_id']=='karakeep:'+a)
            assert item.data['original_text']=='SYNTHETIC abstract version 1'
            assert item.data['user_note']=='Original upstream note'
            sources=[r for r in s.scalars(select(Record).where(Record.type=='source')).all() if r.data.get('item_id')==item.id]
            assert any(r.data['text']=='SYNTHETIC abstract version 2' for r in sources)
    assert any('cursor=page-2' in url for url in observed)


def test_asset_only_preserved_without_invented_text():
    from app.db import init_db,SessionLocal
    from app.models import Record
    from app.adapters.karakeep import import_bookmarks
    from app.config import settings
    init_db()
    external_id='fixture-'+str(uuid4())
    asset_id='asset-'+str(uuid4())
    content=b'SYNTHETIC PNG BYTES'
    def handle(request):
        if '/assets/' in request.url.path:
            return httpx.Response(200,content=content,headers={'content-type':'image/png'})
        return httpx.Response(200,json={'bookmarks':[{'id':external_id,'content':{'type':'asset','assetId':asset_id,'fileName':'fixture.png'},'tags':[]}],'nextCursor':None})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/',transport=httpx.MockTransport(handle)) as client:
        with SessionLocal.begin() as s:
            assert import_bookmarks(s,client)['created']==1
        with SessionLocal.begin() as s:
            assert import_bookmarks(s,client)['unchanged']==1
        with SessionLocal() as s:
            assets=[r for r in s.scalars(select(Record).where(Record.type=='attachment')).all() if r.data.get('karakeep_asset_id')==asset_id]
            assert len(assets)==1
            assert (settings.data_dir/assets[0].data['path']).read_bytes()==content
            item=s.get(Record,assets[0].data['item_id'])
            assert item.data['original_text']=='' and item.data['content_coverage']=='attachment_unparsed'


def test_repeated_cursor_and_unavailable_service():
    from app.adapters.karakeep import list_bookmarks,KarakeepUnavailable
    def repeating(request):
        return httpx.Response(200,json={'bookmarks':[],'nextCursor':'always-same'})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/',transport=httpx.MockTransport(repeating)) as client:
        with pytest.raises(KarakeepUnavailable,match='cursor'):
            list(list_bookmarks(client))
    def down(request):
        return httpx.Response(503,json={'error':'SYNTHETIC service offline'})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/',transport=httpx.MockTransport(down)) as client:
        with pytest.raises(KarakeepUnavailable,match='503'):
            list(list_bookmarks(client))


def test_staged_snapshot_applies_with_no_network(monkeypatch):
    """After staging, DB application must succeed with all HTTP disabled."""
    from app.adapters import karakeep
    from app.db import init_db, SessionLocal
    init_db()
    bookmark_id = 'staged-' + str(uuid4())
    asset_id = 'staged-asset-' + str(uuid4())
    data = b'SYNTHETIC staged original'
    def handle(request):
        if '/assets/' in request.url.path:
            return httpx.Response(200, content=data, headers={'content-type': 'image/png'})
        return httpx.Response(200, json={'bookmarks': [{'id': bookmark_id,
            'content': {'type': 'asset', 'assetId': asset_id, 'fileName': 'staged.png'}, 'tags': []}], 'nextCursor': None})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/', transport=httpx.MockTransport(handle)) as client:
        snapshot = karakeep.fetch_snapshot(client)
    assert snapshot['assets'][asset_id]['bytes'] == data
    def forbidden_network(*args, **kwargs):
        raise AssertionError('Network called inside snapshot apply transaction')
    monkeypatch.setattr(karakeep, '_client', forbidden_network)
    monkeypatch.setattr(httpx.Client, 'request', forbidden_network)
    with SessionLocal.begin() as session:
        assert karakeep.import_bookmarks(session, snapshot=snapshot)['created'] == 1
    with SessionLocal.begin() as session:
        assert karakeep.import_bookmarks(session, snapshot=snapshot)['unchanged'] == 1


def test_snapshot_and_page_limits_reject_without_partial_import(monkeypatch):
    from app.adapters import karakeep
    def handle(request):
        return httpx.Response(200, json={'bookmarks': [
            {'id': 'limit-a', 'content': {'type': 'text', 'text': 'synthetic'}},
            {'id': 'limit-b', 'content': {'type': 'text', 'text': 'synthetic'}}], 'nextCursor': None})
    with httpx.Client(base_url='http://fixture.invalid/api/v1/', transport=httpx.MockTransport(handle)) as client:
        monkeypatch.setattr(karakeep, 'MAX_SNAPSHOT_BOOKMARKS', 1)
        with pytest.raises(karakeep.KarakeepUnavailable, match='snapshot exceeds'):
            karakeep.fetch_snapshot(client)
        monkeypatch.setattr(karakeep, 'MAX_PAGE', 16)
        with pytest.raises(karakeep.KarakeepUnavailable, match='page exceeds'):
            karakeep.fetch_snapshot(client)
