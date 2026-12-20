"""Compile the shared native app code on macOS and run a real isolated API contract.

Uses an empty temporary SQLite DB and generated test credentials. No iPhone,
Keychain, live worker, third-party connections or production library are used.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='meos-swift-') as tmp:
        folder = Path(tmp)
        swift = ['swiftc', '-swift-version', '5', '-parse-as-library', '-DDEBUG', '-DMEOS_CHECK']
        # Some macOS command-line tool upgrades leave two identical SwiftBridging
        # definitions. Mask the duplicate for this process only.
        dev = Path(subprocess.check_output(['xcode-select', '-p'], text=True).strip())
        module = dev/'usr/include/swift/module.modulemap'
        other = module.with_name('bridging.modulemap')
        def definitions(path):
            return [line.strip() for line in path.read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith('//')]

        if module.is_file() and other.is_file() and definitions(module) == definitions(other):
            empty = folder/'empty.map'
            empty.write_text('// Duplicate SwiftBridging module map.\n')
            overlay = folder/'overlay.json'
            overlay.write_text(json.dumps({'version': 0, 'roots': [
                {'type': 'file', 'name': str(module), 'external-contents': str(empty)}]}))
            swift += ['-vfsoverlay', str(overlay), '-Xcc', '-ivfsoverlay', '-Xcc', str(overlay)]
        binary = folder/'check'
        sources = sorted((ROOT/'ios/MeOS').glob('*.swift'))
        subprocess.run(swift + sources + [ROOT/'ios/Checks/ClientCheck.swift', '-o', binary], check=True)
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{folder}/workspace.db', 'DATA_DIR': tmp,
               'CAPTURE_ARCHIVE_DIR': str(folder/'captures'), 'CAPTURE_INBOX_DIR': '',
               'APP_AUTH_DISABLED': 'false', 'APP_USERNAME': 'test-user', 'APP_PASSWORD': secrets.token_urlsafe(24),
               'LLM_MODE': 'disabled', 'KARAKEEP_BASE_URL': '', 'KARAKEEP_API_KEY': ''}
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--port', str(port),
                                   '--host', '127.0.0.1', '--log-level', 'warning'], cwd=ROOT, env=env)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError('Isolated test server exited')
                try:
                    assert httpx.get(base+'/api/status', trust_env=False).status_code == 401
                    break
                except httpx.ConnectError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Isolated server unavailable')
            subprocess.run([binary, base], cwd=folder, env=env, check=True, timeout=90)
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == '__main__':
    main()
