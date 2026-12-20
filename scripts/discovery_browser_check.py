"""Live public feeds + isolated app/worker + real Chrome. No account or private data.

Expect a populated Today with empty library, link into Discover, attribution, saved source,
explicit project and deadline decisions, same-UID rescheduling, and working mobile layouts.
No third-party form submission, calendar write or model call.
"""
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import httpx
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'test-results/v03-discovery'


def check(base, api):
    result={'scope':__doc__, 'checks':[]}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(7000)
        def ready():
            expect(page.locator('#main h1')).to_be_visible()
        def shot(name):
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),name
            page.screenshot(path=str(OUT/(name+'.png')),full_page=True,animations='disabled')
        def submit():
            page.locator('#modal-form [type=submit]').click()
        page.goto(base);ready()
        expect(page.locator('#today-leads .lead').first).to_be_visible(timeout=120000)
        for _ in range(180):
            feed=api.get('/api/discovery?mix=true&page_size=7').raise_for_status().json()
            if not feed['initializing']:break
            time.sleep(1)
        assert not feed['initializing']
        result['sources']=[(s['key'],s['job_state'],s['lead_count']) for s in feed['sources']]
        result['public_count']=feed['total']
        assert api.get('/api/items').json()['total']==0
        assert api.get('/api/projects').json()['total']==0
        assert {'news','research','opportunities','founders','organizations'}<=set(x['category'] for x in feed['items'])
        page.reload();ready()
        expect(page.locator('#today-leads .lead')).to_have_count(3)
        expect(page.locator('#main .primary:visible')).to_have_count(1)
        shot('today-desktop')
        page.set_viewport_size({'width':390,'height':844})
        shot('today-mobile')
        page.locator('#today-leads .section-heading a').click()
        expect(page.locator('#public-leads .lead').first).to_be_visible()
        page.locator('select[name=category]').select_option('opportunities')
        page.get_by_role('button',name='Search',exact=True).click()
        page.wait_for_url('**/library?**category=opportunities')
        expect(page.locator('.lead-byline').first).to_contain_text('Opportunities')
        shot('opportunities-mobile')
        page.locator('[data-discover=track]').first.click()
        expect(page.locator('#modal-form')).to_be_visible()
        page.locator('#modal-form [name=title]').fill('SYNTHETIC deadline check')
        page.locator('#modal-form [name=source_url]').fill('https://example.org/synthetic')
        page.locator('#modal-form [name=decision]').select_option('accepted')
        page.locator('#modal-form [name=schedule]').select_option('fixed')
        page.locator('#modal-form [name=original_deadline_text]').fill('SYNTHETIC 2099-01-01 at 14:30 UTC')
        page.locator('#modal-form [name=closes]').fill('2099-01-01T14:30')
        page.locator('#modal-form [name=verified]').check()
        submit()
        expect(page.locator('#modal-form .form-error')).to_contain_text('Verification')
        page.locator('#modal-form [name=evidence]').fill('SYNTHETIC organizer statement')
        page.locator('#modal-form [name=timezone]').fill('UTC')
        submit()
        page.get_by_role('link',name='View deadlines').click()
        expect(page.locator('.deadline-row')).to_contain_text('SYNTHETIC deadline check')
        def getfile():
            with page.expect_download() as downloaded:
                page.get_by_text('Export calendar file',exact=True).click()
            return downloaded.value.path().read_text()
        original=getfile()
        page.locator('[data-discover=deadline-edit]').click()
        page.locator('#modal-form [name=closes]').fill('2099-02-01T15:30')
        submit()
        expect(page.locator('#dialog')).not_to_be_visible()
        expect(page.locator('.deadline-row')).to_contain_text('Feb')
        updated=getfile()
        assert 'SEQUENCE:1' in updated and '20990201T153000Z' in updated
        assert next(v for v in original.splitlines() if v.startswith('UID:')) in updated
        page.goto(base)
        expect(page.locator('#deadline-line')).to_contain_text('SYNTHETIC deadline check')
        result['checks'].append('Real discovery without private seed data. Synthetic deadline requires verification, exports and reschedules with same UID.')
        page.goto(base+'/library?view=discover&category=founders')
        expect(page.locator('.lead-byline').first).to_contain_text('Founders')
        shot('founders-mobile')
        page.locator('[data-discover=idea]').first.click()
        page.locator('#modal-form [name=title]').fill('SYNTHETIC founder project')
        submit()
        page.wait_for_url('**/projects/*');ready()
        expect(page.locator('h1')).to_contain_text('SYNTHETIC founder project')
        assert api.get('/api/items').json()['total']==1
        assert len(api.get('/api/projects/'+page.url.rsplit('/',1)[-1]).json()['items'])==1
        page.goto(base+'/library?view=discover')
        expect(page.locator('.lead').first).to_be_visible()
        save=page.locator('[data-discover=save]').first
        link=save.get_attribute('data-key')
        with page.expect_response(lambda r:r.url.endswith('/'+link+'/save')) as saved:
            save.click()
        assert saved.value.ok
        expect(page.locator('a[href="/items/'+saved.value.json()['item_id']+'"]')).to_be_visible()
        assert api.get('/api/items').json()['total']==2
        page.set_viewport_size({'width':1440,'height':1000})
        shot('discover-desktop')
        page.goto(base+'/settings')
        expect(page.locator('.source-choice').first).to_be_visible()
        control=page.locator('.source-choice input[name=daily_enabled]').first
        with page.expect_response(lambda r:'/api/discovery/sources/' in r.url and r.request.method=='PATCH') as response:
            control.check()
        assert response.value.ok
        page.reload()
        expect(control).to_be_checked()
        control.uncheck()
        expect(page.locator('#toast')).to_contain_text('Source preference saved')
        result['checks'].append('Founder project created only from explicit selection, public lead saved, daily refresh toggle survives reload.')
        # Exercise human comparison without model calls or writes to the real library.
        project=api.post('/api/projects',json={'title':'SYNTHETIC comparison'}).raise_for_status().json()
        source_texts=['The first report counts eight visitors.', 'The ledger counts seven visitors.']
        for text in source_texts:
            item=api.post('/api/items',json={'original_text':text}).raise_for_status().json()
            api.patch('/api/items/'+item['id'],json={'project_ids':[project['id']]}).raise_for_status()
        page.set_viewport_size({'width':390,'height':844})
        page.goto(base+'/projects/'+project['id']);ready()
        page.locator('#compare-sources > summary').click()
        page.locator('#compare-new').click()
        page.locator('#modal-form [name=claim]').fill('Eight people visited.')
        submit()
        expect(page.locator('#dialog-title')).to_have_text('Review passages')
        review=api.get('/api/projects/'+project['id']+'/reviews').json()['items'][0]
        for index,source in enumerate(review['sources']):
            quote=source['paragraphs'][0]['text']
            page.locator(f'#modal-form [name=verdict{index}]').select_option('supports' if 'eight' in quote else 'contradicts')
            page.locator(f'#modal-form [name=quote{index}]').fill(quote)
            page.locator(f'#modal-form [name=note{index}]').fill('Compared the stated number.')
        page.locator('#modal-form [name=decision]').fill('Check the attendance log.')
        submit()
        expect(page.locator('#compare-sources')).to_contain_text('Conflicting evidence')
        page.locator('#compare-sources .citation').first.click()
        expect(page.locator('#cited-paragraph')).to_be_visible()
        result['checks'].append('Two explicit manual reviews preserve both real saved paragraphs and surface conflicting evidence. Synthetic source texts.')
        result['result']='passed'
        result['js_errors']=errors
        assert not errors,errors
        browser.close()
    return result


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='meos-public-') as d,(OUT/'services.log').open('w') as log:
        env={**os.environ,'DATABASE_URL':'sqlite:///'+d+'/workspace.db','DATA_DIR':d,'CAPTURE_INBOX_DIR':'',
             'CAPTURE_ARCHIVE_DIR':d+'/captures','APP_AUTH_DISABLED':'true','HOSTED':'false','LLM_MODE':'disabled',
             'KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':'','WORKER_POLL_SECONDS':'1'}
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        services=[]
        def start(*args):
            services.append(subprocess.Popen([sys.executable,'-m',*args],env=env,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT))
        try:
            start('uvicorn','app.main:app','--host','127.0.0.1','--port',str(port))
            with httpx.Client(base_url=base,trust_env=False,timeout=20) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/status').status_code==200:break
                    except httpx.ConnectError:time.sleep(.1)
                else:raise RuntimeError('Test service unavailable')
                start('app.worker')
                report=check(base,api)
                (OUT/'report.json').write_text(json.dumps(report,indent=2))
                print(json.dumps(report,indent=2))
        finally:
            for proc in services:proc.terminate()
            for proc in services:
                try:proc.wait(timeout=12)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()


if __name__=='__main__':main()
