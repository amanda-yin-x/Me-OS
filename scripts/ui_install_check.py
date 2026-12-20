"""Verify install metadata, shared authenticated data and zoom using disposable storage.

Uses real Chrome and Playwright WebKit with an emulated phone viewport. No iPhone
installation, public endpoint, live data, worker or AI. Install test WebKit with
`.venv/bin/python -m playwright install webkit` if needed.
"""
import argparse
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
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check_layout(page, url):
    assert page.goto(url).ok
    expect(page.locator('main h1')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), url
    expect(page.locator('[data-nav][aria-current="page"]')).to_have_count(1)


def check_icons(page):
    link = page.locator('link[rel=manifest]').get_attribute('href')
    manifest = page.request.get(page.url.rstrip("/") + link)
    assert manifest.ok and 'json' in manifest.headers['content-type']
    spec = manifest.json()
    assert spec['display'] == 'standalone' and spec['name'] == 'Me-OS'
    assert spec['start_url'] == spec['id'] == spec['scope'] == '/'
    icons = {i['sizes']: i['src'] for i in spec['icons']}
    icons['180x180'] = page.locator('link[rel=apple-touch-icon]').get_attribute('href')
    for size in ('180x180', '192x192', '512x512'):
        assert icons[size].startswith('/static/')
        actual = page.evaluate("""async src => {
            const image = new Image();
            image.src = src;
            await image.decode();
            return image.naturalWidth + 'x' + image.naturalHeight;
        }""", icons[size])
        assert actual == size


def run(args, data, base, credentials):
    errors = []
    checks = []
    with sync_playwright() as pw:
        # The Chrome setting is confined to a throwaway profile.
        browser = pw.chromium.launch_persistent_context(
            data / 'chrome', executable_path=args.browser, headless=True, no_viewport=True,
            args=['--window-size=1440,1000', '--force-device-scale-factor=1'],
            http_credentials=credentials, color_scheme='dark')
        webkit = pw.webkit.launch(headless=True)
        mobile = webkit.new_context(**pw.devices['iPhone 13'], http_credentials=credentials,
                                    color_scheme='light', reduced_motion='reduce')
        phone = mobile.new_page()
        desktop = browser.pages[0]
        for page in (phone, desktop):
            page.on('pageerror', lambda error: errors.append(str(error)))
        check_layout(desktop, base)
        check_layout(phone, base)
        check_icons(phone)
        check_icons(desktop)
        manifest = browser.new_cdp_session(desktop).send('Page.getAppManifest')
        assert manifest['data'] and not [e for e in manifest['errors'] if e['critical']]
        checks.append('Chrome parsed the standalone manifest. Both engines decoded the Home Screen and web icons.')
        phone.get_by_role('button', name='Capture', exact=True).tap()
        expect(phone.get_by_role('dialog', name='Capture')).to_be_visible()
        note = 'SYNTHETIC · 先核实来源，不要申请。\nReview 20% of the sample. e\u0301'
        phone.locator('#modal-form [name=original_text]').fill(note)
        phone.locator('#modal-form [name=title]').fill('SYNTHETIC · Reading notes')
        phone.locator('#modal-form button[type=submit]').tap()
        phone.wait_for_url('**/items/*')
        expect(phone.locator('.original')).to_have_text(note)
        check_layout(desktop, base + '/library')
        desktop.locator('.library-row h3 a').click()
        assert desktop.url == phone.url
        assert desktop.locator('.original').inner_text() == note
        desktop.get_by_role('button', name='Edit details').click()
        desktop.locator('#modal-form [name=user_note]').fill('SYNTHETIC desktop follow-up')
        desktop.locator('#modal-form button[type=submit]').click()
        expect(desktop.locator('#dialog')).not_to_be_visible()
        phone.reload()
        expect(phone.locator('main')).to_contain_text('SYNTHETIC desktop follow-up')
        assert phone.locator('.original').inner_text() == note
        checks.append('A WebKit touch capture appeared in separately authenticated Chrome. The Chrome edit returned to WebKit after reload with the original unchanged.')
        def create(resource, **values):
            result = desktop.request.post(base+'/api/'+resource, data=values)
            assert result.ok
            return result.json()['id']
        project = create('projects', title='SYNTHETIC reading project', focus_rank=1)
        thread = create('threads', title='SYNTHETIC source question', project_id=project)
        create('actions', project_id=project, description='Compare two model answers', minutes=20,
               done_condition='Highlight one difference and explain why it changes the score.', state='accepted')
        paths = ['/', '/library', '/projects', '/projects/'+project, phone.url[len(base):],
                 '/threads/'+thread, '/settings']
        desktop.goto('chrome://settings/appearance')
        desktop.evaluate('chrome.settingsPrivate.setDefaultZoom(2)')
        for path in paths:
            check_layout(desktop, base + path)
            assert desktop.evaluate('devicePixelRatio === 2 && innerWidth === outerWidth / 2')
            assert desktop.evaluate("matchMedia('(prefers-color-scheme: dark)').matches")
            check_layout(phone, base + path)
            if path == '/':
                for page, name in ((desktop, 'zoom-200'), (phone, 'webkit-mobile')):
                    page.screenshot(path=str(args.output / (name+'.png')), full_page=True)
        checks.append('Seven routes fit at verified 200% Chrome zoom with dark OS preference and in WebKit with a light iPhone viewport.')
        assert not errors, errors
        result = {'checks': checks, 'javascript_errors': errors, 'webkit': webkit.version,
                  'scope': __doc__, 'result': 'passed', 'unauthenticated_status': 401}
        webkit.close()
        browser.close()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    parser.add_argument('--output', type=Path, default=ROOT/'test-results'/'shore-install')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='me-os-install-') as temp:
        data = Path(temp)
        credentials = {'username': 'test-user', 'password': secrets.token_urlsafe(20)}
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{data}/workspace.db', 'DATA_DIR': temp,
               'CAPTURE_ARCHIVE_DIR': str(data/'captures'), 'CAPTURE_INBOX_DIR': '', 'LLM_MODE': 'disabled',
               'KARAKEEP_BASE_URL': '', 'KARAKEEP_API_KEY': '', 'APP_AUTH_DISABLED': 'false',
               'APP_USERNAME': credentials['username'], 'APP_PASSWORD': credentials['password']}
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        with (args.output/'server.log').open('w') as log:
            server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                       '--host', '127.0.0.1', '--port', str(port)],
                                      cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                with httpx.Client(base_url=base, trust_env=False) as client:
                    for _ in range(100):
                        if server.poll() is not None:
                            raise RuntimeError('Isolated server exited unexpectedly')
                        try:
                            assert client.get('/api/status').status_code == 401
                            break
                        except httpx.ConnectError:
                            time.sleep(.1)
                    else:
                        raise RuntimeError('Isolated server did not start')
                    assert client.get('/api/items', auth=('test-user', 'incorrect')).status_code == 401
                result = run(args, data, base, credentials)
                (args.output/'report.json').write_text(json.dumps(result, indent=2))
                print(json.dumps(result, indent=2))
            finally:
                server.terminate()
                server.wait(timeout=15)


if __name__ == '__main__':
    main()
