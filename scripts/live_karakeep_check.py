"""Deploy and verify the isolated local Karakeep stack without printing secrets.

Explicit invocations only. Creates a local account with no SMTP, phone access or
external messages. Private credentials/evidence stay under ignored data/ and .env.
Use --deploy to prepare/start; then --verify for live API and adapter checks.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PRIVATE = ROOT / 'data' / 'karakeep-local'
ENV = ROOT / 'deploy' / 'karakeep' / '.env'
CREDENTIALS = PRIVATE / 'credentials.json'
CONFIG = PRIVATE / 'workspace.env'
EVIDENCE = PRIVATE / 'live-evidence.json'
PENDING = PRIVATE / 'pending-synthetic-fixtures.json'


def private_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(text)
    os.chmod(path, 0o600)


def env_values():
    return dict(line.split('=', 1) for line in ENV.read_text().splitlines() if line and not line.startswith('#'))


def docker(*args, capture=False):
    result = subprocess.run(['docker', *args], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    if result.returncode:
        # No docker inspect/config dumps: they can expose environment secrets.
        raise RuntimeError('Docker operation failed: ' + ' '.join(args[:3]))
    return result.stdout if capture else ''


def compose(*args):
    return docker('compose', '--project-directory', str(ENV.parent), *args)


def deploy():
    running = docker('ps', '--format', '{{.Names}}\t{{.Image}}\t{{.Ports}}', capture=True)
    print('Existing containers (preserved):\n' + (running or '(none)'), flush=True)
    if not ENV.exists():
        chosen_port = None
        for port in (3000, 3001, 3002, 3003):
            try:
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', port))
                chosen_port = port
                break
            except OSError:
                continue
        if chosen_port is None:
            raise RuntimeError('No free local port in 3000–3003; existing services preserved')
        settings = {'KARAKEEP_VERSION': '0.35.0', 'KARAKEEP_PORT': str(chosen_port),
                    'NEXTAUTH_URL': f'http://127.0.0.1:{chosen_port}',
                    'NEXTAUTH_SECRET': secrets.token_urlsafe(48), 'MEILI_MASTER_KEY': secrets.token_urlsafe(48),
                    'EMAIL_VERIFICATION_REQUIRED': 'false', 'INFERENCE_ENABLE_AUTO_TAGGING': 'false',
                    'INFERENCE_ENABLE_AUTO_SUMMARIZATION': 'false', 'DISABLE_SIGNUPS': 'false'}
        private_write(ENV, ''.join(f'{k}={v}\n' for k, v in settings.items()))
    compose('up', '-d')
    print('Stack requested. Private service URL: ' + env_values()['NEXTAUTH_URL'], flush=True)


def checked(response, operation):
    if response.status_code >= 400:
        # Persist no response bodies from authentication or API-key exchanges.
        raise RuntimeError(f'{operation} failed with HTTP {response.status_code}')
    return response.json()


def trpc_result(body):
    if 'error' in body:
        raise RuntimeError('Karakeep API-key exchange returned an error')
    value = body['result']['data']
    return value.get('json', value)


def account(client, base):
    credentials = json.loads(CREDENTIALS.read_text()) if CREDENTIALS.exists() else {
        'email': 'amanda@workspace.local', 'password': secrets.token_urlsafe(32), 'base_url': base}
    private_write(CREDENTIALS, json.dumps(credentials, indent=2))
    auth_body = {'email': credentials['email'], 'password': credentials['password']}
    response = client.post(base + '/api/auth/sign-in/email', json=auth_body, headers={'Origin': base})
    if response.status_code >= 400 and not credentials.get('account_created'):
        response = client.post(base + '/api/auth/sign-up/email', json={**auth_body, 'name': 'Amanda Local Workspace'}, headers={'Origin': base})
    checked(response, 'Local account signup/sign-in')
    credentials['account_created'] = True
    private_write(CREDENTIALS, json.dumps(credentials, indent=2))
    for key_field, scopes in [('validation_key', ['bookmarks:readwrite', 'assets:readwrite']),
                              ('workspace_key', ['bookmarks:read', 'assets:read'])]:
        if credentials.get(key_field):
            continue
        response = client.post(base + '/api/trpc/apiKeys.exchange', json={'json': {
            **auth_body, 'keyName': 'Career Workspace ' + key_field + '-' + str(uuid4())[:8], 'scopes': scopes}}, headers={'Origin': base})
        credentials[key_field] = trpc_result(checked(response, 'Local API-key exchange'))['key']
        private_write(CREDENTIALS, json.dumps(credentials, indent=2))
    private_write(CONFIG, f'KARAKEEP_BASE_URL={base}\nKARAKEEP_API_KEY={credentials["workspace_key"]}\n')
    return credentials


def verify():
    import httpx
    values = env_values()
    base = values['NEXTAUTH_URL']
    if values.get('SMTP_HOST') or values.get('EMAIL_VERIFICATION_REQUIRED', 'false').lower() == 'true':
        raise RuntimeError('Automated local signup requires SMTP and email verification disabled; existing configuration preserved')
    with httpx.Client(timeout=30, trust_env=False) as client:
        for attempt in range(60):
            try:
                ready = client.get(base + '/api/health')
                if ready.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if attempt % 10 == 0:
                print('Waiting for local Karakeep health…', flush=True)
            time.sleep(2)
        else:
            raise RuntimeError('Karakeep did not become ready within two minutes')
        credentials = account(client, base)
        api = base + '/api/v1'
        headers = {'Authorization': 'Bearer ' + credentials['validation_key']}
        # On retry, clean only IDs journaled by this check and still labeled
        # synthetic; never delete preexisting user bookmarks.
        if PENDING.exists():
            for bookmark_id in json.loads(PENDING.read_text()):
                prior = client.get(api + '/bookmarks/' + bookmark_id, headers=headers)
                if prior.status_code == 404:
                    continue
                value = checked(prior, 'Inspect previous synthetic fixture')
                if not (value.get('title') or '').startswith('SYNTHETIC '):
                    raise RuntimeError('Previous fixture was renamed; preserving it for manual review')
                response = client.delete(api + '/bookmarks/' + bookmark_id, headers=headers)
                if response.status_code >= 400:
                    raise RuntimeError('Previous synthetic fixture cleanup failed')
        private_write(PENDING, '[]')
        run_id = str(uuid4())
        created = []
        text = 'SYNTHETIC LIVE CHECK — harness runs examples and records scores.\n不要补造结果；20 minutes.'
        note = 'SYNTHETIC original bilingual note'
        bookmark = checked(client.post(api + '/bookmarks', headers=headers, json={'type': 'text', 'text': text,
            'title': 'SYNTHETIC local integration ' + run_id, 'note': note, 'source': 'import'}), 'Create synthetic bookmark')
        created.append(bookmark['id'])
        private_write(PENDING, json.dumps(created))
        fixture = ROOT / 'shortcuts' / 'examples' / 'screenshot' / 'assets' / 'synthetic-pixel.png'
        original_asset = fixture.read_bytes()
        upload = checked(client.post(api + '/assets', headers=headers, files={'file': ('synthetic-pixel.png', original_asset, 'image/png')}), 'Upload synthetic original asset')
        image_bookmark = checked(client.post(api + '/bookmarks', headers=headers, json={'type': 'asset', 'assetType': 'image',
            'assetId': upload['assetId'], 'fileName': 'synthetic-pixel.png', 'title': 'SYNTHETIC image ' + run_id, 'source': 'import'}), 'Create synthetic asset bookmark')
        created.append(image_bookmark['id'])
        private_write(PENDING, json.dumps(created))
        # Test against disposable workspace storage, leaving the user's workspace clean.
        run_dir = PRIVATE / ('check-' + run_id)
        run_dir.mkdir(parents=True)
        os.environ.update(DATABASE_URL='sqlite:///' + str(run_dir / 'workspace.db'), DATA_DIR=str(run_dir),
                          CAPTURE_ARCHIVE_DIR=str(run_dir / 'captures'), LLM_MODE='disabled',
                          KARAKEEP_BASE_URL=base, KARAKEEP_API_KEY=credentials['workspace_key'])
        from app.db import init_db, SessionLocal
        from app.models import Record, Job
        from app.adapters.karakeep import fetch_snapshot, import_bookmarks
        from app.services.core import enqueue
        from app.services.jobs import run_once
        from sqlalchemy import select
        init_db()
        first_snapshot = fetch_snapshot()
        with SessionLocal.begin() as session:
            first = import_bookmarks(session, snapshot=first_snapshot)
        updated_text = text + '\nSYNTHETIC live upstream revision: score collection is not proof of safety.'
        checked(client.patch(api + '/bookmarks/' + bookmark['id'], headers=headers, json={'text': updated_text,
            'note': 'SYNTHETIC updated upstream note'}), 'Edit synthetic bookmark')
        with SessionLocal.begin() as session:
            job = enqueue(session, 'karakeep_import', {}, 'live-import:' + run_id)
            job_id = job.id
        assert run_once(), 'Import job was not claimed'
        with SessionLocal() as session:
            assert session.get(Job, job_id).state == 'succeeded', 'Live import job failed'
        repeated_snapshot = fetch_snapshot()
        with SessionLocal.begin() as session:
            repeated = import_bookmarks(session, snapshot=repeated_snapshot)
            items = session.scalars(select(Record).where(Record.type == 'item')).all()
            targets = [r for r in items if r.data.get('external_id') in {'karakeep:' + b for b in created}]
            assert len(targets) == 2, 'Live import produced duplicate or missing target items'
            text_item = next(r for r in targets if r.data['external_id'] == 'karakeep:' + bookmark['id'])
            assert text_item.data['original_text'] == text and text_item.data['user_note'] == note
            sources = session.scalars(select(Record).where(Record.type == 'source', Record.data['item_id'].as_string() == text_item.id)).all()
            assert any(r.data['text'] == updated_text for r in sources), 'Upstream change lacks immutable source version'
            assert any(r.data['text'] == text for r in sources), 'Original source was lost'
            asset_item = next(r for r in targets if r.data['external_id'] == 'karakeep:' + image_bookmark['id'])
            assets = session.scalars(select(Record).where(Record.type == 'attachment', Record.data['item_id'].as_string() == asset_item.id)).all()
            assert len(assets) == 1 and (run_dir / assets[0].data['path']).read_bytes() == original_asset
            count_before = len(items)
        with SessionLocal.begin() as session:
            stable = import_bookmarks(session, snapshot=repeated_snapshot)
            assert stable['created'] == stable['updated'] == 0
            assert len(session.scalars(select(Record).where(Record.type == 'item')).all()) == count_before
        # Remove only these uniquely created, explicitly synthetic upstream fixtures.
        for bookmark_id in created:
            response = client.delete(api + '/bookmarks/' + bookmark_id, headers=headers)
            assert response.status_code < 400, 'Synthetic fixture cleanup failed'
        private_write(PENDING, '[]')
        evidence = {'checked_at': datetime.now(timezone.utc).isoformat(), 'service_url': base,
                    'karakeep_version': values['KARAKEEP_VERSION'], 'run_id': run_id,
                    'first_import': first, 'repeated_import': repeated, 'stable_snapshot_reimport': stable,
                    'target_items': len(targets), 'original_text_preserved': True, 'original_note_preserved': True,
                    'source_revision_preserved': True, 'asset_sha256': hashlib.sha256(original_asset).hexdigest(),
                    'durable_job_state': 'succeeded', 'upstream_synthetic_fixtures_removed': True,
                    'isolated_workspace': str(run_dir), 'credentials_file': str(CREDENTIALS), 'config_file': str(CONFIG)}
        private_write(EVIDENCE, json.dumps(evidence, indent=2))
        print(json.dumps({k: v for k, v in evidence.items() if k not in {'credentials_file', 'config_file'}}, indent=2), flush=True)
    # Close signup now the local owner exists, retaining password login.
    values['DISABLE_SIGNUPS'] = 'true'
    private_write(ENV, ''.join(f'{k}={v}\n' for k, v in values.items()))
    compose('up', '-d', 'web')
    print('Live Karakeep checks passed. Private configuration prepared at data/karakeep-local/workspace.env; no secrets printed.', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--deploy', action='store_true')
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (args.deploy or args.verify):
        parser.error('Choose --deploy and/or --verify')
    if args.deploy:
        deploy()
    if args.verify:
        verify()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Assertion messages are synthetic. Other errors print their type only:
        # HTTP exceptions may contain auth response details if left unfiltered.
        if isinstance(exc, (AssertionError, RuntimeError)):
            print(f'Live check stopped: {exc}', file=sys.stderr)
        else:
            print(f'Live check stopped: {type(exc).__name__}; inspect local service health.', file=sys.stderr)
        raise SystemExit(1)
