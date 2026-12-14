"""Desktop file-payload simulations, explicitly not iCloud or iPhone tests.

Expect delayed attachment capture has no receipt, ready siblings import, a later
sweep imports exactly once, raw bytes and attachment hashes survive unchanged.
Malicious paths, partial JSON and symlinks are rejected without loss of originals.
"""
import hashlib
import json
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import select


def write_capture(inbox, payload, filename='capture.json'):
    raw = json.dumps(payload,ensure_ascii=False,indent=2).encode('utf-8')
    path = inbox/filename
    path.write_bytes(raw)
    return path, raw


def test_delayed_attachment_catchup_no_duplicates_and_raw_preservation(client,capture_payload,tmp_path):
    from app.services.captures import scan_inbox
    from app.models import Receipt, Record
    from app.db import SessionLocal
    from app.config import settings
    attachment = b'SYNTHETIC image byte fixture; not an actual screenshot'
    capture_payload['attachments']=[{'path':'shot.png','type':'image/png','size':len(attachment),'sha256':hashlib.sha256(attachment).hexdigest()}]
    path, raw = write_capture(tmp_path,capture_payload)
    sibling = {**capture_payload,'capture_id':str(uuid4()),'attachments':[],'original_text':'SYNTHETIC ready sibling'}
    write_capture(tmp_path,sibling,'sibling.json')
    first = scan_inbox(tmp_path)
    assert first['imported']==1 and len(first['pending'])==1
    with SessionLocal() as session:
        assert session.get(Receipt,capture_payload['capture_id']) is None
    (tmp_path/'shot.png').write_bytes(attachment[:4])
    assert len(scan_inbox(tmp_path)['pending'])==1
    (tmp_path/'shot.png').write_bytes(attachment)
    ready = scan_inbox(tmp_path)
    assert ready['imported']==1 and ready['duplicates']==1 and not ready['pending']
    repeated = scan_inbox(tmp_path)
    assert repeated['imported']==0 and repeated['duplicates']==2
    assert path.read_bytes()==raw, 'Importer must not rewrite or delete inbox original'
    with SessionLocal() as session:
        receipt = session.get(Receipt,capture_payload['capture_id'])
        item = session.get(Record,receipt.imported_item_id)
        assert item.data['original_text']==capture_payload['original_text']
        assert (settings.data_dir/item.data['raw_payload_path']).read_bytes()==raw
        matches=[r for r in session.scalars(select(Record).where(Record.type=='attachment')).all() if r.data.get('item_id')==item.id]
        assert len(matches)==1
        assert (settings.data_dir/matches[0].data['path']).read_bytes()==attachment


def test_attachment_only_capture(client,capture_payload,tmp_path):
    from app.services.captures import scan_inbox
    capture_payload['original_text']=''
    capture_payload['user_note']=''
    capture_payload['capture_instruction']=''
    capture_payload['attachments']=[{'path':'image.png','type':'image/png','size':8}]
    (tmp_path/'image.png').write_bytes(b'SYNTHETI')
    write_capture(tmp_path,capture_payload)
    report=scan_inbox(tmp_path)
    assert report['imported']==1, report


@pytest.mark.parametrize('path',['../outside.txt','/tmp/outside.txt','sub/../../outside.txt','bad.exe','folder\\outside.txt'])
def test_reject_unsafe_attachment_paths(client,capture_payload,tmp_path,path):
    from app.services.captures import scan_inbox
    capture_payload['attachments']=[{'path':path,'type':'text/plain'}]
    write_capture(tmp_path,capture_payload)
    report=scan_inbox(tmp_path)
    assert report['imported']==0 and len(report['errors'])==1
    assert (tmp_path/'capture.json').exists()


def test_symlink_and_partial_json_do_not_block_ready_files(client,capture_payload,tmp_path):
    from app.services.captures import scan_inbox
    (tmp_path/'broken.json').write_text('{"capture_id":')
    (tmp_path/'source.txt').write_text('SYNTHETIC')
    (tmp_path/'link.txt').symlink_to(tmp_path/'source.txt')
    malicious={**capture_payload,'attachments':[{'path':'link.txt','type':'text/plain'}]}
    write_capture(tmp_path,malicious,'symlink.json')
    ready={**capture_payload,'capture_id':str(uuid4())}
    write_capture(tmp_path,ready,'ready.json')
    report=scan_inbox(tmp_path)
    assert report['imported']==1 and len(report['errors'])==2, report
    assert (tmp_path/'broken.json').read_text()=='{"capture_id":'


def test_parent_capture_addition_does_not_overwrite_original(client,capture_payload):
    first=client.post('/api/captures',json=capture_payload)
    assert first.status_code in (200,201),first.text
    addition={**capture_payload,'capture_id':str(uuid4()),'parent_capture_id':capture_payload['capture_id'],'original_text':'SYNTHETIC new later note'}
    second=client.post('/api/captures',json=addition)
    assert second.status_code in (200,201),second.text
    first_id=first.json().get('item_id',first.json().get('imported_item_id'))
    second_id=second.json().get('item_id',second.json().get('imported_item_id'))
    assert first_id!=second_id
    assert client.get('/api/items/'+first_id).json()['original_text']==capture_payload['original_text']
    assert client.get('/api/items/'+second_id).json()['parent_capture_id']==capture_payload['capture_id']
