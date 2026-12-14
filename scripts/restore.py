"""Validate and restore into a NEW, isolated directory; never overwrite live data.

Usage: python scripts/restore.py backups/DATE.zip --destination /private/tmp/career-restored
Start with DATA_DIR=<destination> DATABASE_URL=sqlite:///<destination>/workspace.db.
Authentication configuration is deliberately not backed up. Reconfigure before access.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile
try:
    from scripts.backup import digest, inspect_database, safe_relative
except ModuleNotFoundError:
    from backup import digest, inspect_database, safe_relative

MAX_FILES = 100_000
MAX_TOTAL_BYTES = 100 * 1024**3


def restore_backup(backup: Path | str, destination: Path | str) -> dict:
    backup, destination = Path(backup).resolve(), Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError('Restore destination must not exist; never restore over live data')
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.career-restore-', dir=destination.parent))
    os.chmod(temporary, 0o700)
    try:
        with zipfile.ZipFile(backup) as package:
            infos = package.infolist()
            names = [entry.filename for entry in infos]
            if len(names) > MAX_FILES or len(names) != len(set(names)):
                raise ValueError('Too many or duplicate archive entries')
            if sum(entry.file_size for entry in infos) > MAX_TOTAL_BYTES:
                raise ValueError('Archive exceeds restore size limit')
            for entry in infos:
                safe_relative(entry.filename)
                unix_mode = entry.external_attr >> 16
                if (unix_mode & 0o170000) == 0o120000 or entry.is_dir():
                    raise ValueError('Symlinks and directory entries are not permitted')
            if 'manifest.json' not in names or package.getinfo('manifest.json').file_size > 32 * 1024**2:
                raise ValueError('Missing or oversized manifest')
            manifest = json.loads(package.read('manifest.json'))
            if manifest.get('format') != 'career-workspace-backup' or manifest.get('version') != 1:
                raise ValueError('Unsupported backup format')
            if manifest.get('database') != 'workspace.db':
                raise ValueError('Invalid database location')
            if set(names) != set(manifest['files']) | {'manifest.json'}:
                raise ValueError('Archive contents do not match manifest')
            for name, expected in manifest['files'].items():
                path = temporary / safe_relative(name)
                entry = package.getinfo(name)
                if entry.file_size != expected['size']:
                    raise ValueError(f'Size mismatch: {name}')
                path.parent.mkdir(parents=True, exist_ok=True)
                with package.open(name) as src, path.open('xb') as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
                os.chmod(path, 0o600)
                if digest(path) != expected['sha256']:
                    raise ValueError(f'Checksum mismatch: {name}')
        inventory = inspect_database(temporary / 'workspace.db')
        if inventory != manifest['inventory']:
            raise ValueError('Restored database inventory does not match backup')
        for attachment in inventory['attachments'] + inventory['raw_payloads']:
            name = safe_relative(attachment['path']).as_posix()
            if name not in manifest['files']:
                raise ValueError(f'Attachment missing from package: {name}')
            if attachment.get('sha256') and digest(temporary / name) != attachment['sha256']:
                raise ValueError(f'Attachment hash mismatch: {name}')
        # Refuse a destination created during validation too.
        if destination.exists() or destination.is_symlink():
            raise ValueError('Restore destination appeared during validation')
        temporary.rename(destination)
        return {'destination': str(destination), 'database': str(destination / 'workspace.db'), 'inventory': inventory}
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup')
    parser.add_argument('--destination', required=True)
    args = parser.parse_args()
    print(json.dumps(restore_backup(args.backup, args.destination), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
