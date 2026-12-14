"""Expect lossless original/relationship/file recovery and reject unsafe/corrupt backups."""
import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path
import pytest
from scripts.backup import create_backup, inspect_database
from scripts.restore import restore_backup


def make_database(tmp_path):
    data = tmp_path / 'source'
    data.mkdir()
    database = data / 'workspace.db'
    attachment = data / 'attachments' / 'fixture.txt'
    attachment.parent.mkdir()
    attachment.write_bytes('合成样本，不是用户数据\nNever normalize e\u0301'.encode())
    (data / 'captures').mkdir()
    (data / 'captures' / 'original.json').write_text('{"synthetic":true}', encoding='utf-8')
    (data / 'password').write_text('SECRET MUST NOT EXPORT')
    records = [
        ('p', 'project', {'title': 'SYNTHETIC project'}),
        ('i', 'item', {'original_text': '不要删除 20%\nEnglish e\u0301', 'project_ids': ['p']}),
        ('a', 'attachment', {'item_id': 'i', 'path': 'attachments/fixture.txt', 'size': attachment.stat().st_size, 'sha256': hashlib.sha256(attachment.read_bytes()).hexdigest()}),
        ('t', 'thread', {'project_id': 'p', 'item_ids': ['i']}),
        ('m', 'message', {'thread_id': 't', 'body': 'A preserved question'}),
        ('ac', 'action', {'project_id': 'p', 'item_id': 'i', 'thread_id': 't'}),
        ('o', 'outcome', {'project_id': 'p', 'action_id': 'ac'}),
        ('d', 'draft', {'project_id': 'p', 'selected_record_ids': ['o', 'm']}),
    ]
    with sqlite3.connect(database) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('CREATE TABLE records (id TEXT PRIMARY KEY, type TEXT, data TEXT)')
        con.executemany('INSERT INTO records VALUES (?,?,?)', [(i,t,json.dumps(d,ensure_ascii=False)) for i,t,d in records])
    return database, data


def test_backup_restore_relationships_original_hashes_files_and_secrets(tmp_path):
    database, data = make_database(tmp_path)
    archive = tmp_path / 'backup.zip'
    original = inspect_database(database)
    report = create_backup(database, data, archive)
    assert report['inventory'] == original
    with zipfile.ZipFile(archive) as package:
        assert 'password' not in package.namelist()
        assert 'captures/original.json' in package.namelist()
    restored = tmp_path / 'isolated-restored'
    result = restore_backup(archive, restored)
    assert result['inventory'] == original
    assert (restored/'attachments/fixture.txt').read_bytes() == (data/'attachments/fixture.txt').read_bytes()
    with pytest.raises(ValueError, match='must not exist'):
        restore_backup(archive, restored)
    with pytest.raises(ValueError, match='overwrite'):
        create_backup(database, data, archive)


def test_backup_rejects_missing_attachment(tmp_path):
    database, data = make_database(tmp_path)
    (data/'attachments/fixture.txt').unlink()
    with pytest.raises(ValueError, match='Missing'):
        create_backup(database, data, tmp_path/'backup.zip')


def test_backup_rejects_broken_relationship(tmp_path):
    database, data = make_database(tmp_path)
    with sqlite3.connect(database) as con:
        con.execute("DELETE FROM records WHERE id='p'")
    with pytest.raises(ValueError, match='Broken reference'):
        create_backup(database, data, tmp_path/'backup.zip')


def test_restore_rejects_corruption_before_creating_destination(tmp_path):
    database, data = make_database(tmp_path)
    archive = tmp_path/'backup.zip'
    create_backup(database, data, archive)
    corrupt = tmp_path/'corrupt.zip'
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(corrupt, 'w') as target:
        for name in source.namelist():
            content = source.read(name)
            if name == 'attachments/fixture.txt':
                content = b'X' * len(content)
            target.writestr(name, content)
    destination = tmp_path/'restore'
    with pytest.raises(ValueError, match='Checksum'):
        restore_backup(corrupt, destination)
    assert not destination.exists()


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'nested/../../escape', 'C:\\escape'])
def test_restore_rejects_path_traversal(tmp_path, name):
    archive = tmp_path/'bad.zip'
    with zipfile.ZipFile(archive, 'w') as package:
        package.writestr(name, 'bad')
    with pytest.raises(ValueError, match='Unsafe'):
        restore_backup(archive, tmp_path/'restored')
