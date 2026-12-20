"""Actual Chrome and isolated SQLite; synthetic captures,503 and extraction fixtures.

Expect exact bilingual prefill, fragment removal, successful existing APIs,
preserved input on503, one item/two URL jobs after retry, file bytes retained,
revocable token setup, credential-free bookmarklet, desktop/mobile fit. Short-lived
test workers use deterministic extraction. No model, public-site retrieval,
production data, phone or iCloud is involved.
"""
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]


def main():
    from playwright.sync_api import sync_playwright,expect
    output=ROOT/'test-results/quick-capture';output.mkdir(parents=True,exist_ok=True)
    report={'expectations':__doc__,'checks':[],'result':'running'}
    with tempfile.TemporaryDirectory(prefix='meos-quick-browser-') as temporary:
        root=Path(temporary)
        env={**os.environ,'DATABASE_URL':f'sqlite:///{root}/workspace.db','DATA_DIR':str(root),
             'CAPTURE_ARCHIVE_DIR':str(root/'captures'),'CAPTURE_INBOX_DIR':'','LLM_MODE':'disabled',
             'APP_AUTH_DISABLED':'true','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':''}
        with socket.socket() as probe: probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        with (output/'server.log').open('w') as log:
            process=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    try:
                        with urlopen(base+'/api/status',timeout=1) as response:
                            if response.status==200:break
                    except OSError:time.sleep(.1)
                else:raise RuntimeError('Isolated server did not start')
                with sync_playwright() as p:
                    browser=p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
                    page=browser.new_page(viewport={'width':390,'height':844});errors=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    original='SYNTHETIC 小红书分享 https://example.org/A，周四再看，先别申请\nLinkedIn https://example.org/B and https://example.org/A — e\u0301 <em>literal</em>'
                    fragment=quote(json.dumps({'title':'SYNTHETIC quick capture','original_text':original},ensure_ascii=False),safe='')
                    page.goto(base+'/capture#data='+fragment)
                    form=page.locator('#quick-form')
                    expect(form.locator('[name=original_text]')).to_have_value(original)
                    assert page.evaluate('location.hash')==''
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    page.screenshot(path=str(output/'capture-390.png'),full_page=True)
                    page.route('**/api/items',lambda route:route.fulfill(status=503,json={'error':{'message':'SYNTHETIC unavailable'}}),times=1)
                    form.locator('[type=submit]').click()
                    expect(page.locator('#capture-error')).to_contain_text('SYNTHETIC unavailable')
                    expect(form.locator('[name=original_text]')).to_have_value(original)
                    assert page.request.get(base+'/api/items').json()['total']==0
                    form.locator('[type=submit]').click();page.wait_for_url('**/items/*')
                    expect(page.locator('.original')).to_have_text(original)
                    iid=page.url.rsplit('/',1)[1]
                    item=page.request.get(base+'/api/items/'+iid).json()
                    assert len(item['url_sources'])==len(item['jobs'])==2
                    assert page.request.get(base+'/api/items').json()['total']==1
                    expect(page.locator('summary').filter(has_text='Captured links')).to_have_text('Captured links · 2 distinct')
                    report['checks'].append('390px exact bilingual fragment prefill, clean history URL, simulated503 input retained, retry saves exactly one item and two distinct URL retrieval jobs')

                    def run_fixture_retrieval(fail_a):
                        code='''
import sys
from app.services import jobs
def fixture(url):
    if sys.argv[1]=='fail' and url.endswith('/A'): raise TimeoutError('SYNTHETIC unavailable link')
    return {'text':'SYNTHETIC browser evidence '+url,'coverage':'full_text','url':url}
jobs.retrieve=fixture
while jobs.run_once(): pass
'''
                        subprocess.run([sys.executable,'-c',code,'fail' if fail_a else 'success'],cwd=ROOT,env=env,check=True,capture_output=True,timeout=30)
                    run_fixture_retrieval(True)
                    page.reload();expect(page.locator('[data-action="retry-url"]')).to_have_count(1)
                    before_retry=page.request.get(base+'/api/items/'+iid).json()
                    good_before=before_retry['url_sources'][1]['source_version_id']
                    page.locator('[data-action="retry-url"]').click()
                    expect(page.locator('#toast')).to_contain_text('This link is queued')
                    queued=page.request.get(base+'/api/items/'+iid).json()
                    assert len(queued['jobs'])==3 and queued['url_sources'][1]['source_version_id']==good_before
                    run_fixture_retrieval(False)
                    page.reload();expect(page.locator('summary').filter(has_text='Captured links')).to_be_visible()
                    page.locator('summary').filter(has_text='Captured links').click()
                    expect(page.locator('[data-action="retry-url"]')).to_have_count(0)
                    page.get_by_role('button',name='Inspect saved evidence',exact=True).first.click()
                    expect(page.locator('#dialog')).to_contain_text('SYNTHETIC browser evidence https://example.org/A')
                    page.keyboard.press('Escape')
                    report['checks'].append('Actual link-specific retry control, one new job, successful sibling retained and inspectable source; extraction responses are explicitly test-only fixtures in separate worker processes')

                    page.goto(base+'/capture');form=page.locator('#quick-form')
                    form.locator('summary').click()
                    png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=')
                    form.locator('[name=attachments]').set_input_files({'name':'synthetic.png','mimeType':'image/png','buffer':png})
                    form.locator('[type=submit]').click();page.wait_for_url('**/items/*')
                    file_item=page.request.get(base+'/api/items/'+page.url.rsplit('/',1)[1]).json()
                    assert len(file_item['attachments'])==1
                    assert page.request.get(base+'/api/attachments/'+file_item['attachments'][0]['id']).body()==png
                    report['checks'].append('Quick page image-only save retains exact PNG through the existing atomic upload endpoint')

                    page.goto(base+'/capture/setup')
                    expect(page.locator('#https-warning')).to_be_visible()
                    page.locator('#token-form [name=label]').fill('SYNTHETIC browser token')
                    page.locator('#token-form button').click()
                    expect(page.locator('#token-secret')).to_be_visible()
                    secret=page.locator('#token-value').input_value()
                    assert secret.startswith('mec_')
                    bookmark=page.locator('#capture-bookmarklet').get_attribute('href')
                    assert bookmark.startswith('javascript:') and base in bookmark and secret not in bookmark
                    assert secret not in page.request.get(base+'/api/capture-tokens').text()
                    page.locator('#token-list [data-revoke]').click()
                    expect(page.locator('#token-list')).to_contain_text('Revoked')
                    assert page.request.get(base+'/api/capture-tokens').json()['items'][0]['revoked']
                    assert page.request.get(base+'/capture/instructions').ok
                    report['checks'].append('Real token setup/revocation UI, HTTP limitation notice, working recipe, and bookmarklet contains only workspace address; no token readback from listing')
                    page.goto(base+'/capture')
                    page.set_viewport_size({'width':1440,'height':1000})
                    expect(page.locator('#quick-form')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    page.screenshot(path=str(output/'capture-1440.png'),full_page=True)
                    assert not errors,errors
                    report.update(result='passed',javascript_errors=errors)
                    browser.close()
            except Exception as error:
                report.update(result='failed',error=str(error));raise
            finally:
                process.terminate();process.wait(timeout=15)
                (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
                print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
