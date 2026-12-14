"""Consistent, portable workspace backup. Credentials/configuration are never included.

Usage: python scripts/backup.py --database data/workspace.db --data-dir data --output backups/DATE.zip
The SQLite backup API takes a consistent snapshot while the app is running. Attachments
are immutable; only files referenced by that snapshot plus raw capture archives are copied.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_relative(name: str) -> Path:
    normalized = PurePosixPath(name)
    if not name or '\\' in name or normalized.is_absolute() or '..' in normalized.parts or ':' in name:
        raise ValueError(f'Unsafe backup path: {name!r}')
    return Path(*normalized.parts)


def inspect_database(path: Path) -> dict:
    """Check both SQLite FK constraints and logical record references."""
    con = sqlite3.connect(f'file:{path.resolve()}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        integrity = con.execute('PRAGMA integrity_check').fetchall()
        if [r[0] for r in integrity] != ['ok']:
            raise ValueError('Database integrity check failed')
        if con.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Database foreign key check failed')
        tables = [row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        counts = {name: con.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0] for name in tables}
        records = []
        if 'records' in tables:
            records = [dict(row) for row in con.execute('SELECT id,type,data FROM records')]
        ids = {row['id'] for row in records}
        originals = {}
        attachments = []
        raw_payloads = []
        for row in records:
            data = json.loads(row['data']) if isinstance(row['data'], str) else row['data']
            for key in ('project_id', 'item_id', 'thread_id', 'action_id', 'source_version_id', 'parent_item_id', 'reply_to', 'target_id'):
                if data.get(key) and data[key] not in ids:
                    raise ValueError(f"Broken reference {row['id']}:{key}")
            for key in ('project_ids', 'item_ids', 'selected_record_ids'):
                for record_id in data.get(key, []) or []:
                    if record_id not in ids:
                        raise ValueError(f"Broken reference {row['id']}:{key}")
            for citation in data.get('citations', []) or []:
                if citation.get('source_version_id') and citation['source_version_id'] not in ids:
                    raise ValueError(f"Broken citation {row['id']}")
            if row['type'] == 'item':
                originals[row['id']] = hashlib.sha256(data.get('original_text', '').encode('utf-8')).hexdigest()
            if data.get('raw_payload_path'):
                raw_payloads.append({'path': data['raw_payload_path'], 'sha256': data.get('raw_payload_hash')})
            if row['type'] == 'attachment':
                attachments.append({'path': data['path'], 'sha256': data.get('sha256'), 'size': data.get('size')})
        return {'counts': counts, 'original_hashes': originals, 'attachments': attachments, 'raw_payloads': raw_payloads, 'integrity': 'ok'}
    finally:
        con.close()


def create_backup(database: Path | str, data_dir: Path | str, output: Path | str) -> dict:
    database, data_dir, output = Path(database).resolve(), Path(data_dir).resolve(), Path(output).resolve()
    if not database.is_file():
        raise ValueError('Source database does not exist')
    if output.exists():
        raise ValueError('Refusing to overwrite an existing backup')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='career-backup-') as temporary:
        snapshot = Path(temporary) / 'workspace.db'
        with sqlite3.connect(f'file:{database}?mode=ro', uri=True) as source, sqlite3.connect(snapshot) as destination:
            source.backup(destination)
        inventory = inspect_database(snapshot)
        files = {'workspace.db': snapshot}
        for attachment in inventory['attachments'] + inventory['raw_payloads']:
            rel = safe_relative(attachment['path'])
            path = data_dir / rel
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(data_dir):
                raise ValueError(f'Missing or unsafe attachment: {rel}')
            if attachment.get('sha256') and digest(path) != attachment['sha256']:
                raise ValueError(f'Attachment checksum mismatch: {rel}')
            if attachment.get('size') is not None and path.stat().st_size != attachment['size']:
                raise ValueError(f'Attachment size mismatch: {rel}')
            files[rel.as_posix()] = path
        # Captures are append-only originals. Include only their archive, never .env/password/logs.
        archive = data_dir / 'captures'
        if archive.exists():
            for path in sorted(archive.rglob('*')):
                if path.is_symlink():
                    raise ValueError('Symlinks are not permitted in capture archives')
                if path.is_file():
                    files[path.relative_to(data_dir).as_posix()] = path
        manifest = {'format': 'career-workspace-backup', 'version': 1,
                    'created_at': datetime.now(timezone.utc).isoformat(), 'database': 'workspace.db',
                    'inventory': inventory, 'files': {name: {'sha256': digest(path), 'size': path.stat().st_size} for name, path in files.items()}}
        temp_output = output.with_name(output.name + '.partial')
        try:
            with temp_output.open('xb') as raw:
                os.chmod(temp_output, 0o600)
                with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED) as package:
                    for name, path in files.items():
                        package.write(path, name)
                    package.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
            # Detect a concurrently modified attachment instead of delivering an inconsistent backup.
            for name, path in files.items():
                if digest(path) != manifest['files'][name]['sha256']:
                    raise ValueError(f'File changed during backup: {name}; retry')
            temp_output.replace(output)
        finally:
            temp_output.unlink(missing_ok=True)
    return {'output': str(output), 'sha256': digest(output), **manifest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='data/workspace.db')
    parser.add_argument('--data-dir', default='data')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = create_backup(args.database, args.data_dir, args.output)
    print(json.dumps({'output': result['output'], 'sha256': result['sha256'], 'counts': result['inventory']['counts']}, indent=2))


if __name__ == '__main__':
    main()
