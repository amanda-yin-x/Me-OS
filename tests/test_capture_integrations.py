"""Synthetic inbox simulations, not iPhone/iCloud end-to-end evidence.

Expect complete-package commits, exact UTF-8 preservation, no duplicate receipts,
no traversal, delayed-file catch-up, and out-of-order follow-up relationships.
"""
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select


def setup_db():
    from app.db import init_db, SessionLocal
    init_db()
    return SessionLocal


def test_original_raw_payload_and_reformatted_duplicate(capture_payload):
    from app.services.captures import ingest_capture, CaptureConflict
    from app.models import Record, Receipt
    from app.config import settings
    sessions = setup_db()
    capture_payload['original_text'] = '不要变成 "yes"。20%\r\nCafe\u0301 vs Café; English 中文'
    raw = json.dumps(capture_payload, ensure_ascii=False, indent=3).encode('utf-8')
    with sessions.begin() as session:
        first = ingest_capture(session, capture_payload, raw_bytes=raw)
    with sessions.begin() as session:
        repeated = ingest_capture(session, capture_payload)
        assert repeated['item_id'] == first['item_id']
        item = session.get(Record, first['item_id'])
        assert item.data['original_text'].encode() == capture_payload['original_text'].encode()
        assert (settings.data_dir / item.data['raw_payload_path']).read_bytes() == raw
        assert session.get(Receipt, capture_payload['capture_id']).raw_payload_hash == hashlib.sha256(raw).hexdigest()
    with sessions.begin() as session:
        with pytest.raises(CaptureConflict):
            ingest_capture(session, {**capture_payload, 'original_text': 'changed'})


def test_attachment_only_waits_then_succeeds_and_never_deletes(tmp_path, capture_payload):
    from app.services.captures import scan_inbox
    from app.models import Record, Receipt
    from app.config import settings
    sessions = setup_db()
    payload = {**capture_payload, 'original_text': '', 'user_note': '', 'capture_instruction': '',
               'attachments': [{'path': 'assets/shot.png', 'type': 'image/png', 'size': 14}]}
    packet = tmp_path / 'capture.json'
    packet.write_text(json.dumps(payload, ensure_ascii=False))
    result = scan_inbox(tmp_path)
    assert result['imported'] == 0 and len(result['pending']) == 1
    with sessions() as session:
        assert session.get(Receipt, payload['capture_id']) is None
    (tmp_path / 'assets').mkdir()
    (tmp_path / 'assets/shot.png').write_bytes(b'SYNTHETIC PNG')
    # Wrong size is kept pending, not imported or discarded.
    assert scan_inbox(tmp_path)['pending']
    (tmp_path / 'assets/shot.png').write_bytes(b'SYNTHETIC PNG!')
    result = scan_inbox(tmp_path)
    assert result['imported'] == 1 and not result['errors']
    assert scan_inbox(tmp_path)['duplicates'] == 1
    assert packet.exists() and (tmp_path / 'assets/shot.png').exists()
    with sessions() as session:
        receipt = session.get(Receipt, payload['capture_id'])
        item = session.get(Record, receipt.imported_item_id)
        assert item.data['original_text'] == ''
        assert item.data['attachment_status'] == 'saved_unparsed'
        assets = session.scalars(select(Record).where(Record.type == 'attachment', Record.data['item_id'].as_string() == item.id)).all()
        assert len(assets) == 1
        assert (settings.data_dir / assets[0].data['path']).read_bytes() == b'SYNTHETIC PNG!'
        assert assets[0].data['size'] == 14


def test_bad_package_does_not_block_ready_sibling(tmp_path, capture_payload):
    from app.services.captures import scan_inbox
    setup_db()
    (tmp_path / 'a-bad.json').write_text('{')
    (tmp_path / 'b-good.json').write_text(json.dumps(capture_payload))
    result = scan_inbox(tmp_path)
    assert len(result['errors']) == 1 and result['imported'] == 1
    assert (tmp_path / 'a-bad.json').exists()


@pytest.mark.parametrize('relative', ['../outside.txt', '/etc/passwd', 'assets/../../bad.txt', 'assets\\bad.txt', 'bad.sh'])
def test_paths_are_rejected(relative, tmp_path, capture_payload):
    from app.services.captures import ingest_capture
    sessions = setup_db()
    payload = {**capture_payload, 'attachments': [{'path': relative}]}
    with sessions.begin() as session, pytest.raises(ValueError):
        ingest_capture(session, payload, base_dir=tmp_path)


def test_symlink_and_checksum_are_not_trusted(tmp_path, capture_payload):
    from app.services.captures import ingest_capture, PendingAttachments
    sessions = setup_db()
    (tmp_path / 'real.txt').write_text('SYNTHETIC original')
    (tmp_path / 'linked.txt').symlink_to(tmp_path / 'real.txt')
    with sessions.begin() as session, pytest.raises(ValueError, match='Symlink'):
        ingest_capture(session, {**capture_payload, 'attachments': [{'path': 'linked.txt'}]}, base_dir=tmp_path)
    with sessions.begin() as session, pytest.raises(PendingAttachments, match='checksum'):
        ingest_capture(session, {**capture_payload, 'attachments': [{'path': 'real.txt', 'sha256': '0' * 64}]}, base_dir=tmp_path)


def test_note_before_parent_links_without_overwriting(capture_payload):
    from app.services.captures import ingest_capture
    from app.models import Record, Link
    sessions = setup_db()
    parent_id = str(uuid4())
    child_payload = {**capture_payload, 'capture_id': str(uuid4()), 'parent_capture_id': parent_id,
                     'original_text': 'SYNTHETIC second thought; keep first intact'}
    parent_payload = {**capture_payload, 'capture_id': parent_id, 'original_text': 'SYNTHETIC first thought'}
    with sessions.begin() as session:
        child = ingest_capture(session, child_payload)
    with sessions.begin() as session:
        parent = ingest_capture(session, parent_payload)
    with sessions() as session:
        parent_item = session.get(Record, parent['item_id'])
        child_item = session.get(Record, child['item_id'])
        assert parent_item.data['original_text'] == 'SYNTHETIC first thought'
        assert child_item.data['original_text'] == child_payload['original_text']
        assert child_item.data['parent_item_id'] == parent_item.id
        assert child_item.id in parent_item.data['child_item_ids']
        assert session.get(Link, (child_item.id, parent_item.id, 'parent_item_id')) is not None
    with sessions.begin() as session:
        from app.services.core import update_record
        child_item = session.get(Record, child['item_id'])
        update_record(session, child_item, {'title': 'SYNTHETIC renamed follow-up'})
        session.flush()
        assert session.get(Link, (child_item.id, parent['item_id'], 'parent_item_id')) is not None


def test_changed_url_note_is_independent(capture_payload):
    from app.services.captures import ingest_capture
    sessions = setup_db()
    original = {**capture_payload, 'urls': ['https://example.org/?funding=1&track=ai']}
    with sessions.begin() as session:
        one = ingest_capture(session, original)
    with sessions.begin() as session:
        two = ingest_capture(session, {**original, 'capture_id': str(uuid4()), 'user_note': 'New thought, same URL'})
    assert one['item_id'] != two['item_id']


def test_timestamp_random_id_and_dictation(capture_payload):
    from app.services.captures import ingest_capture
    from app.models import Record
    sessions = setup_db()
    payload = {**capture_payload, 'capture_id': '20261126T113011-987654321-123456789', 'input_method': 'dictation'}
    with sessions.begin() as session:
        receipt = ingest_capture(session, payload)
        item = session.get(Record, receipt['item_id'])
        assert item.data['input_method'] == 'dictation'
        assert item.data['capture_instruction'] == payload['capture_instruction']
        assert 'transcript' in item.data['transcription_notice']


def test_bounded_scanner_rotates_past_old_receipts(tmp_path, capture_payload):
    from app.services.captures import scan_inbox
    setup_db()
    for index in range(4):
        (tmp_path / f'{index}.json').write_text(json.dumps({**capture_payload, 'capture_id': str(uuid4())}))
    first = scan_inbox(tmp_path, limit=2)
    second = scan_inbox(tmp_path, limit=2)
    third = scan_inbox(tmp_path, limit=2)
    assert first['imported'] == second['imported'] == 2
    assert third['duplicates'] == 2
