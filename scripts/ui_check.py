"""Real browser workflow checks against an isolated local application.

Requires Playwright and an installed Chromium/Chrome. No production data is used.
Expected: all seven routes fit 320, 390, 768 and 1440px, no JavaScript errors; real controls
save bilingual originals, project links, questions, accepted action, outcome,
selected-only manual draft and download; server restart retains conversation.
This is browser verification on a desktop Mac, not iPhone/iCloud verification.
"""
from __future__ import annotations
import argparse
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]


def check_refresh_preservation(page, base, thread_url, project_url, report):
    """Expect polls to retain editing/reading state and reject stale draft responses.

    Uses only this runner's temporary database. The draft-generation response and
    one offline response are explicitly simulated; no worker or model is used.
    """
    from playwright.sync_api import expect

    thread_id=thread_url.rsplit('/',1)[1]
    thread_api=base+'/api/threads/'+thread_id
    page.set_viewport_size({'width':390,'height':844})
    response=page.request.post(thread_api+'/messages',data={
        'role':'external_assistant',
        'body':'SYNTHETIC scroll fixture\n'+('\nBilingual reading passage 保留选区 and original punctuation. '*35),
    })
    assert response.ok
    page.goto(thread_url)
    composer=page.locator('#message-form textarea')
    expect(composer).to_be_visible()

    def wait_poll():
        with page.expect_response(lambda r:r.url==thread_api and r.request.method=='GET',timeout=12000) as pending:
            page.wait_for_timeout(5500)
        assert pending.value.status==200
        page.wait_for_timeout(100)

    unsaved='SYNTHETIC unsaved question 不要删除 e\u0301'
    composer.fill(unsaved)
    composer.evaluate('(el)=>{el.focus();el.setSelectionRange(10,18)}')
    before=page.evaluate('scrollY')
    wait_poll()
    expect(composer).to_have_value(unsaved)
    expect(composer).to_be_focused()
    assert composer.evaluate('(el)=>[el.selectionStart,el.selectionEnd]')==[10,18]
    assert abs(page.evaluate('scrollY')-before)<=2,'Unchanged poll moved the reading position'
    anchor=composer.evaluate('(el)=>el.getBoundingClientRect().top')
    added=page.request.post(thread_api+'/messages',data={
        'role':'external_assistant','body':'SYNTHETIC newly arrived answer\n'+('New evidence 已到达. '*35),
    })
    assert added.ok
    wait_poll()
    expect(page.locator('#messages')).to_contain_text('SYNTHETIC newly arrived answer')
    expect(composer).to_have_value(unsaved)
    expect(composer).to_be_focused()
    assert composer.evaluate('(el)=>[el.selectionStart,el.selectionEnd]')==[10,18]
    assert abs(composer.evaluate('(el)=>el.getBoundingClientRect().top')-anchor)<=2,'New message moved the active composer in the viewport'

    message=page.locator('#messages .message').first
    message.scroll_into_view_if_needed()
    page.evaluate("""() => {
        const range=document.createRange();
        range.selectNodeContents(document.querySelector('#messages .message .text-content'));
        const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
    }""")
    selected=page.evaluate('getSelection().toString()')
    assert selected
    wait_poll()
    assert page.evaluate('getSelection().toString()')==selected,'Poll destroyed selected source/question text'
    page.evaluate('getSelection().removeAllRanges()')
    opener=page.locator('#messages [data-action="question-state"]').first
    opener.focus()
    wait_poll()
    expect(opener).to_be_focused()
    opener.click()
    expect(page.locator('#modal-form')).to_be_visible()
    page.locator('#modal-form [name=understanding]').fill('SYNTHETIC unsaved understanding 保留')
    wait_poll()
    expect(page.locator('#modal-form [name=understanding]')).to_have_value('SYNTHETIC unsaved understanding 保留')
    page.keyboard.press('Escape')
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(opener).to_be_focused()
    expect(composer).to_have_value(unsaved)

    page.route(thread_api,lambda route:route.fulfill(status=503,json={'detail':'SYNTHETIC temporary poll outage'}),times=1)
    expect(page.locator('#thread-refresh-error')).to_contain_text('Could not refresh',timeout=12000)
    expect(composer).to_have_value(unsaved)
    page.locator('#thread-refresh-error').get_by_role('button',name='Retry',exact=False).click()
    expect(page.locator('#thread-refresh-error')).not_to_contain_text('Could not refresh')
    expect(composer).to_have_value(unsaved)
    report['checks'].append('Actual thread polls retain unsaved bilingual composer/caret, message selection, scroll and keyboard focus; modal Escape returns to opener after poll; simulated503 displays retry and recovers without losing text')

    project_id=project_url.rsplit('/',1)[1]
    project=page.request.get(base+'/api/projects/'+project_id).json()
    selected_id=project['outcomes'][0]['id']
    drafts=[]
    for suffix in ('A','B'):
        result=page.request.post(base+'/api/drafts',data={
            'project_id':project_id,'format':'short','selected_record_ids':[selected_id],
            'body':'SYNTHETIC manual draft '+suffix,
        })
        assert result.ok
        drafts.append(result.json())
    draft_a,draft_b=drafts
    delayed=[]
    a_reads=0
    def intercept_a(route):
        nonlocal a_reads
        a_reads+=1
        if a_reads==1:
            route.fulfill(json={**draft_a,'body':'','processing_state':'queued'})
        else:
            delayed.append(route)
    a_url=base+'/api/drafts/'+draft_a['id']
    page.route(a_url,intercept_a)
    page.goto(project_url)
    page.locator('.project-section summary').filter(has_text='Drafts').click()
    page.locator('[data-action="edit-draft"][data-id="'+draft_a['id']+'"]').click()
    expect(page.locator('#draft-progress')).to_have_attribute('data-id',draft_a['id'])
    with page.expect_request(lambda request:request.url==a_url and request.method=='GET',timeout=12000):
        page.wait_for_timeout(5500)
    assert delayed,'Expected one held synthetic generation poll response'
    page.keyboard.press('Escape')
    page.locator('[data-action="edit-draft"][data-id="'+draft_b['id']+'"]').click()
    expect(page.locator('#draft-progress')).to_have_attribute('data-id',draft_b['id'])
    body=page.locator('#modal-form [name=body]')
    body.fill('')
    public_url=page.locator('#modal-form [name=public_url]')
    public_url.fill('https://example.invalid/synthetic-unsaved-b')
    for route in delayed:
        route.fulfill(json={**draft_a,'body':'SYNTHETIC STALE A MUST NOT ENTER B',
                            'processing_state':'succeeded','uncertainties':['SYNTHETIC A ONLY UNCERTAINTY']})
    page.wait_for_timeout(250)
    expect(page.locator('#draft-progress')).to_have_attribute('data-id',draft_b['id'])
    expect(page.locator('#draft-progress')).to_contain_text('manual')
    expect(body).to_have_value('')
    expect(public_url).to_have_value('https://example.invalid/synthetic-unsaved-b')
    expect(page.locator('#draft-uncertainties')).not_to_contain_text('SYNTHETIC A ONLY')
    assert page.request.get(base+'/api/drafts/'+draft_b['id']).json()['body']=='SYNTHETIC manual draft B'
    page.keyboard.press('Escape')
    page.unroute(a_url,intercept_a)
    report['checks'].append('Simulated delayed generation response from draft A cannot alter draft B editor, unsaved public URL, status or uncertainties after modal switch; persisted B unchanged')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python',default=str(ROOT/'.venv/bin/python'),help='Python with installed application dependencies')
    parser.add_argument('--browser',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    parser.add_argument('--output',default=str(ROOT/'test-results/ui'))
    args=parser.parse_args()
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True)
    report={'mode':'real desktop browser with isolated local app; AI disabled','started_at':datetime.now(timezone.utc).isoformat(),'expectations':__doc__,'checks':[],'result':'running'}
    process=None
    try:
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory(prefix='career-browser-') as temporary:
            data=Path(temporary)
            env={**os.environ,'DATABASE_URL':f'sqlite:///{data}/workspace.db','DATA_DIR':str(data),'CAPTURE_ARCHIVE_DIR':str(data/'captures'),
                 'APP_AUTH_DISABLED':'true','LLM_MODE':'disabled','CAPTURE_INBOX_DIR':'','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':''}
            with socket.socket() as probe:
                probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
            base=f'http://127.0.0.1:{port}'
            log=(output/'server.log').open('w')
            def start_server():
                process=subprocess.Popen([args.python,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError('Isolated web server exited; inspect test-results/ui/server.log')
                    try:
                        with urllib.request.urlopen(base+'/api/status',timeout=1) as response:
                            if response.status==200:return process
                    except OSError:time.sleep(.1)
                process.terminate();process.wait(timeout=10)
                raise RuntimeError('Isolated web server did not become ready')
            def stop_server(process):
                process.terminate();process.wait(timeout=15)
            process=start_server()
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=args.browser,headless=True)
                context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
                page=context.new_page();js_errors=[]
                page.on('pageerror',lambda error:js_errors.append(str(error)))
                def act(name):page.locator(f'[data-action="{name}"]').first.click()
                def modal():return page.locator('#modal-form')
                def submit():modal().locator('button[type=submit]').click()
                def ready():expect(page.locator('#main h1')).to_be_visible()
                def fits():assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'Horizontal viewport overflow'
                page.goto(base);ready();fits()
                page.screenshot(path=str(output/'today-desktop.png'),full_page=True,animations='disabled')
                report['checks'].append('Desktop Today renders without horizontal overflow')
                expect(page.locator('#main .primary:visible')).to_have_count(1)
                expect(page.locator('.reading,.week[open]')).to_have_count(0)
                expect(page.locator('nav a')).to_have_count(3)
                expect(page.locator('nav [aria-current=page]')).to_have_text('Today')
                page.keyboard.press('Tab')
                expect(page.locator('.skip')).to_be_focused()
                page.keyboard.press('Enter')
                expect(page.locator('#main')).to_be_focused()
                page.keyboard.press('Tab')
                expect(page.locator('#duration')).to_be_focused()
                assert page.locator('#duration').evaluate("el=>el.matches(':focus-visible') && parseFloat(getComputedStyle(el).outlineWidth)>=2")
                page.keyboard.press('Tab')
                opener=page.get_by_role('button',name='Start a question',exact=True)
                expect(opener).to_be_focused()
                page.keyboard.press('Enter')
                expect(page.get_by_role('dialog',name='Start with a question')).to_be_visible()
                page.keyboard.press('Escape')
                expect(opener).to_be_focused()
                act('capture')
                expect(page.get_by_role('dialog',name='Capture')).to_be_visible()
                submit()
                expect(modal().locator('.form-error')).to_contain_text('Add text')
                assert page.request.get(base+'/api/items').json()['total']==0
                page.keyboard.press('Escape')
                expect(page.locator('[data-action=capture]')).to_be_focused()
                report['checks'].append('Empty Today, working keyboard navigation, visible focus, named dialogs, Escape restoration and invalid capture without writes')
                page.goto(base+'/projects');ready();act('new-project')
                modal().get_by_label('Project name').fill('SYNTHETIC browser project')
                modal().get_by_label('What do you want to find out?').fill('What does an eval harness do?')
                modal().get_by_label('What would enough look like?').fill('One small annotated diagram')
                modal().get_by_label('Focus priority',exact=False).fill('1');submit()
                page.wait_for_url('**/projects/*');ready();project_url=page.url;project_id=page.url.rsplit('/',1)[1]
                act('capture')
                original='SYNTHETIC browser: 不要改写 20%\nThe harness coordinates inputs, execution and scoring. e\u0301'
                modal().get_by_label('Title · optional').fill('SYNTHETIC bilingual harness note')
                modal().get_by_label('Your original text').fill(original)
                modal().get_by_label('Additional note · optional').fill('Keep the original wording')
                modal().get_by_label('Filing instruction · optional').fill('先别设任务')
                submit();page.wait_for_url('**/items/*');ready();item_url=page.url;item_id=page.url.rsplit('/',1)[1]
                assert page.locator('.original').inner_text()==original
                act('link-project');modal().locator(f'input[value="{project_id}"]').check();submit();expect(page.locator('#dialog')).not_to_be_visible()
                page.get_by_text('Source versions & paragraphs',exact=True).click()
                page.locator('[data-action="source"]').first.click()
                expect(page.locator('#dialog-title')).to_have_text('Saved source version')
                assert 'coordinates inputs' in page.locator('#dialog-body').inner_text()
                page.locator('#dialog-close').click()
                page.goto(base);ready()
                expect(page.locator('.focus .primary')).to_have_attribute('href','/items/'+item_id)
                expect(page.locator('.reading-row')).to_have_count(0)
                page.locator('.focus .primary').click();ready()
                act('item-question')
                modal().get_by_label('Conversation title').fill('SYNTHETIC harness question')
                modal().get_by_label('Project · optional').select_option(project_id)
                modal().get_by_label('Your question · optional').fill('How is scoring separated from execution?')
                submit();page.wait_for_url('**/threads/*');ready();thread_url=page.url
                expect(page.locator('#messages')).to_contain_text('How is scoring separated from execution?')
                act('external-answer');modal().get_by_label('Paste the answer or summary').fill('SYNTHETIC manually imported answer: check the saved source.');submit()
                expect(page.locator('#messages')).to_contain_text('external assistant')
                act('question-state');modal().get_by_label('Question status').select_option('checked')
                modal().get_by_label('What did you check against?',exact=False).fill('SYNTHETIC diagram matches original excerpt')
                modal().get_by_label('How do you understand it now?').fill('Harness coordinates components')
                submit();expect(page.locator('#messages')).to_contain_text('Harness coordinates components')
                with page.expect_download() as capture:
                    page.get_by_role('link',name='Export context pack').click()
                capture.value.save_as(output/'context-pack.md')
                act('new-action');modal().get_by_label('What will you do?').fill('SYNTHETIC draw two boxes')
                modal().get_by_label('Estimated minutes').fill('5')
                modal().get_by_label('Done when…').fill('Two labeled boxes')
                modal().get_by_label('Commitment').select_option('accepted');submit()
                expect(page.locator('#thread-actions')).to_contain_text('SYNTHETIC draw two boxes')
                page.locator('#thread-actions [data-action="outcome"]').click()
                modal().get_by_label('What did you try or notice?').fill('SYNTHETIC observation: drew two boxes, aggregation remains unclear')
                submit();expect(page.locator('#dialog')).not_to_be_visible()
                page.goto(project_url);ready()
                page.locator('.project-section summary').filter(has_text='Outcomes').click()
                outcome_id=page.locator('[data-action="new-draft"][data-selected]').first.get_attribute('data-selected')
                other_project=page.request.post(base+'/api/projects',data={'title':'SYNTHETIC separate private project'}).json()
                private_item=page.request.post(base+'/api/items',data={'original_text':'SYNTHETIC PRIVATE OTHER PROJECT: must not appear in draft selector'}).json()
                assert page.request.patch(base+'/api/items/'+private_item['id'],data={'project_ids':[other_project['id']]}).ok
                page.locator('[data-action="new-draft"][data-selected]').first.click()
                expect(modal().locator('input[name=selected_record_ids]:checked')).to_have_count(1)
                expect(modal().locator('input[name=selected_record_ids]:checked')).to_have_value(outcome_id)
                expect(modal().locator(f'input[value="{private_item["id"]}"]')).to_have_count(0)
                assert modal().locator('select[name=format] option').evaluate_all('(options) => options.map(o => o.value)')==['short','blog','youtube','podcast']
                modal().get_by_label('Short-note length · Chinese characters / English words (optional)').fill('180')
                modal().get_by_label('Your draft · for manual mode').fill('SYNTHETIC reflection from the selected observation only.')
                with page.expect_response(lambda r:r.url==base+'/api/drafts' and r.request.method=='POST') as draft_response:
                    submit()
                draft_record=draft_response.value.json()
                assert draft_record['selected_record_ids']==[outcome_id]
                assert draft_record['short_length']==180
                expect(page.locator('#dialog-title')).to_have_text('Your sharing draft')
                modal().get_by_label('Editable draft').fill('SYNTHETIC revised reflection from selected observation only.')
                submit();expect(page.locator('#dialog')).not_to_be_visible()
                page.locator('.project-section summary').filter(has_text='Drafts').click()
                act('edit-draft')
                with page.expect_download() as download:
                    page.get_by_role('link',name='Export Markdown',exact=True).click()
                download.value.save_as(output/'sharing-draft.md')
                exported=(output/'sharing-draft.md').read_text()
                assert 'revised reflection' in exported
                assert private_item['id'] not in exported and item_id not in exported
                assert 'PRIVATE OTHER PROJECT' not in exported and original not in exported
                page.locator('#dialog-close').click()
                report['checks'].append('Draft privacy: only chosen outcome selected, unrelated project excluded from picker, exact selected IDs persist, export excludes unselected source and private item')
                report['checks'].append('UI controls: project, bilingual capture, source inspection, project association, question, external answer, checked basis, accepted action, outcome, selected-only manual draft, edit and export')
                stop_server(process);process=None;process=start_server()
                page.goto(thread_url);ready()
                expect(page.locator('#messages')).to_contain_text('How is scoring separated from execution?')
                expect(page.locator('#messages')).to_contain_text('SYNTHETIC manually imported answer')
                page.get_by_label('Your question',exact=True).fill('SYNTHETIC question after process restart')
                page.locator('#message-form button').click()
                expect(page.locator('#messages')).to_contain_text('SYNTHETIC question after process restart')
                report['checks'].append('Actual server process restart preserves and continues conversation')
                page.locator('#thread-actions [data-action="action-state"][data-state="paused"]').click()
                expect(page.locator('#thread-actions .badge')).to_have_text('paused')
                assert page.request.get(base+'/api/today').json()['next_action'] is None
                page.goto(base);ready()
                expect(page.locator('.focus .primary')).to_have_attribute('href',thread_url.removeprefix(base))
                page.locator('.focus .primary').click();ready()
                report['checks'].append('Source fallback opens the only saved item. A paused action leaves the latest conversation as the primary link.')
                page.locator('#thread-actions [data-action="action-state"][data-state="accepted"]').click()
                expect(page.locator('#thread-actions .badge')).to_have_text('accepted')
                page.locator('#thread-actions [data-action="edit-action"]').click()
                modal().get_by_label('What will you do?').fill('SYNTHETIC draw just one box')
                modal().get_by_label('Estimated minutes').fill('3')
                modal().get_by_label('Done when…').fill('One labeled box');submit()
                expect(page.locator('#thread-actions')).to_contain_text('SYNTHETIC draw just one box')
                assert page.request.get(base+'/api/today').json()['next_action']['minutes']==3
                page.goto(item_url);ready()
                profile_before=page.request.get(base+'/api/profile').json()
                page.locator('[data-action="feedback"][data-value="not_now"]').click()
                modal().get_by_label('Reason · optional').fill('SYNTHETIC timing, not changed interest');submit()
                expect(page.locator('#dialog')).not_to_be_visible()
                assert page.request.get(base+'/api/profile').json()==profile_before
                assert item_id not in [i['id'] for i in page.request.get(base+'/api/today').json()['candidates']]
                act('edit-item');modal().get_by_label('Kind',exact=True).select_option('opportunity');submit()
                expect(page.locator('#dialog')).not_to_be_visible()
                act('opportunity')
                modal().get_by_label('Organizer',exact=True).fill('SYNTHETIC opportunity organizer')
                modal().get_by_label('Deadline (include date and time)').fill('2027-01-20 17:00')
                modal().get_by_label('Deadline timezone').fill('America/Vancouver')
                modal().get_by_label('Funding',exact=True).fill('Unknown — not verified');submit()
                expect(page.locator('#dialog')).not_to_be_visible()
                expect(page.locator('#main')).to_contain_text('SYNTHETIC opportunity organizer')
                opportunity=page.request.get(base+'/api/items/'+item_id).json()['opportunity']
                assert opportunity['eligibility']=='' and opportunity['last_verified_at']==''
                assert page.request.get(base+'/api/items/'+item_id).json()['original_text']==original
                page.goto(base+'/library');ready()
                page.get_by_label('Search your library').fill('SYNTHETIC bilingual harness note')
                page.get_by_label('Kind',exact=True).select_option('opportunity')
                page.locator('#search-form button').click();page.wait_for_url('**/library?*');ready()
                expect(page.locator('.library-row')).to_have_count(1)
                expect(page.locator('.library-row')).to_contain_text('SYNTHETIC bilingual harness note')
                report['checks'].append('UI action pause/reaccept/shrink, not_now feedback preserves profile, opportunity editing leaves unknown verification empty, Library search and kind filter')
                page.set_viewport_size({'width':390,'height':844})
                act('capture');modal().get_by_label('Title · optional').fill('SYNTHETIC image-only capture')
                png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=')
                modal().get_by_label('Attachments · optional').set_input_files({'name':'synthetic-pixel.png','mimeType':'image/png','buffer':png})
                count_before=page.request.get(base+'/api/items').json()['total']
                page.route('**/api/items/upload',lambda route:route.fulfill(status=503,content_type='application/json',body=json.dumps({'error':{'code':'synthetic_failure','message':'SYNTHETIC temporary upload failure'}})),times=1)
                submit();expect(modal().locator('.form-error')).to_contain_text('SYNTHETIC temporary upload failure')
                assert page.request.get(base+'/api/items').json()['total']==count_before
                expect(modal().get_by_label('Title · optional')).to_have_value('SYNTHETIC image-only capture')
                submit();page.wait_for_url('**/items/*');ready();fits()
                image_item_id=page.url.rsplit('/',1)[1]
                image_item=page.request.get(base+'/api/items/'+image_item_id).json()
                assert image_item['original_text']=='' and len(image_item['attachments'])==1
                assert page.request.get(base+'/api/items').json()['total']==count_before+1
                expect(page.locator('#main')).to_contain_text('Screenshot saved · not parsed')
                attachment=page.request.get(base+'/api/attachments/'+image_item['attachments'][0]['id'])
                assert attachment.ok and attachment.body()==png
                page.screenshot(path=str(output/'image-capture-mobile.png'),full_page=True,animations='disabled')
                report['checks'].append('Mobile image-only capture: simulated transport failure keeps form/file, retry creates exactly one item with byte-identical PNG and honest unparsed label')
                for route,name in [('/','today'),('/library','library'),('/projects','projects'),(item_url.removeprefix(base),'item'),(thread_url.removeprefix(base),'thread'),('/settings','settings')]:
                    page.goto(base+route);ready();fits()
                    page.screenshot(path=str(output/f'{name}-mobile.png'),full_page=True,animations='disabled')
                page.get_by_label('Goals',exact=True).fill('SYNTHETIC explicit browser goal')
                page.get_by_role('button',name='Save profile',exact=True).click()
                expect(page.locator('#toast')).to_contain_text('Profile updated')
                report['checks'].append('390px mobile widths: Today, Library, Projects, item, conversation, settings; editable profile works')
                # Verify populated pages and real API state as well as the empty page.
                action=page.request.get(base+'/api/today').json()['next_action']
                assert action and action['minutes']==3
                assert page.request.patch(base+'/api/actions/'+action['id'],data={'minutes':30}).ok
                page.goto(base);ready()
                expect(page.locator('.focus h1')).to_have_text(action['description'])
                expect(page.locator('#main .primary:visible')).to_have_count(1)
                assert page.locator('.reading-row').count()<=2
                assert page.locator('#main .badge:visible').count()==0
                action_url=base+'/api/actions/'+action['id']
                page.locator('#duration').select_option('30')
                page.route(action_url,lambda route:route.abort('internetdisconnected'),times=1)
                page.locator('.focus .primary').click()
                expect(page.locator('#toast.error')).to_contain_text('Cannot reach')
                assert page.request.get(base+'/api/today').json()['next_action']['id']==action['id']
                expect(page.locator('.focus .primary')).to_have_text('Mark done')
                page.locator('#duration').select_option('5')
                expect(page.locator('.focus .primary')).to_have_text('Make smaller')
                page.locator('.focus .primary').click()
                expect(modal().get_by_label('Estimated minutes')).to_have_value('30')
                page.keyboard.press('Escape')
                expect(page.locator('#dialog')).not_to_be_visible()
                expect(page.locator('.focus .primary')).to_be_focused()
                page.locator('#duration').select_option('30')
                expect(page.locator('.focus .primary')).to_have_text('Mark done')
                expect(page.locator('.week summary')).to_have_text('Weekly review')
                page.locator('.week summary').press('Enter')
                page.locator('#review-form [name=results]').fill('保留我的草稿')
                page.locator('#duration').select_option('60')
                expect(page.locator('#review-form [name=results]')).to_have_value('保留我的草稿')
                assert page.request.get(base+'/api/today').json()['next_action']['minutes']==30
                page.reload();ready()
                expect(page.locator('#duration')).to_have_value('60')
                report['checks'].append('One primary action, adaptive time choice, keyboard dismissal, retained review field, unchanged estimate and remembered preference')
                hostile='中文学习笔记 <em>literal text</em> ' + 'longtext'*48
                long_record=page.request.post(base+'/api/items',data={'title':hostile,'original_text':'Synthetic body.'})
                assert long_record.ok
                page.emulate_media(reduced_motion='reduce')
                for width in (320,390,768,1440):
                    page.set_viewport_size({'width':width,'height':900})
                    for route,name in ((base,'today'),(base+'/library','library'),(base+'/projects','projects'),(project_url,'project'),(item_url,'item'),(thread_url,'thread'),(base+'/settings','settings')):
                        page.goto(route);ready();fits()
                        if name=='library':
                            expect(page.locator('.library-row').filter(has_text=hostile)).to_have_count(1)
                            assert page.locator('.library-row h3 em').count()==0
                        if name=='project':
                            for summary in page.locator('.project-section summary').all():
                                summary.click();fits()
                        if name=='today':
                            page.locator('.shore').evaluate('(img) => img.decode()')
                            assert page.locator('.shore').evaluate('(img) => img.complete && img.naturalWidth > 0')
                            page.screenshot(path=str(output/f'populated-{width}.png'),full_page=True,animations='disabled')
                report['checks'].append('Seven populated routes at 320, 390, 768 and 1440 pixels, expanded project sections, escaped long bilingual title and local artwork under reduced motion')
                # A failed retrieval can coexist with completed AI processing.
                def failed_retrieval(route):
                    payload=route.fetch().json()
                    row=next(i for i in payload['items'] if i['id']==item_id)
                    row.update(retrieval_state='failed',retrieval_error='Synthetic inaccessible source',processing_state='processed')
                    route.fulfill(json=payload)
                page.route('**/api/items?*',failed_retrieval,times=1)
                page.goto(base+'/library?kind=opportunity');ready()
                expect(page.locator('.library-row .problem')).to_contain_text('Couldn’t read the link')
                for index in range(3):
                    title='SYNTHETIC paging '+str(index)
                    r=page.request.post(base+'/api/items',data={'title':title,'original_text':title,'kind':'note'})
                    assert r.ok
                page.goto(base+'/library?q=paging&kind=note&page_size=2');ready()
                expect(page.locator('.library-row')).to_have_count(2)
                expect(page.locator('.library-row .truncated')).to_have_count(0)
                page.get_by_role('button',name='Next',exact=True).click()
                page.wait_for_url('**/library?**page=2');ready()
                expect(page.locator('.library-row')).to_have_count(1)
                expect(page.locator('[name=q]')).to_have_value('paging')
                expect(page.locator('[name=kind]')).to_have_value('note')
                page.locator('.library-row h3 a').click();ready()
                saved_only_id=page.url.rsplit('/',1)[1]
                assert page.request.patch(base+'/api/items/'+saved_only_id,data={'project_ids':[project_id]}).ok
                assert saved_only_id in [i['id'] for i in page.request.get(base+'/api/today').json()['candidates']]
                act('save-only')
                expect(page.locator('#toast')).to_contain_text('Kept in your library')
                assert page.request.get(base+'/api/items/'+page.url.rsplit('/',1)[1]).json()['saved_only']
                report['checks'].append('Failed action write keeps accepted work. Simulated retrieval failure is visible after classification. Search pagination retains query and kind with no duplicate excerpt.')
                # Saved-only items must remain available in Library and stay off Today.
                assert saved_only_id not in [i['id'] for i in page.request.get(base+'/api/today').json()['candidates']]
                large_title='先确认来源，保留原文和否定词。' * 12 + ' https://example.invalid/' + 'long/'*25
                assert page.request.patch(action_url,data={'description':large_title}).ok
                page.set_viewport_size({'width':320,'height':740})
                page.goto(base);ready();fits()
                page.locator('.focus-copy summary').filter(has_text='Full title').press('Enter')
                expect(page.locator('.focus-copy details[open] p')).to_have_text(large_title)
                fits()
                page.locator('#duration').select_option('none')
                expect(page.locator('.focus .primary')).to_have_text('Mark done')
                assert page.request.patch(action_url,data={'description':action['description']}).ok
                page.goto(project_url);ready()
                for summary in page.locator('.project-section summary').all():
                    summary.press('Enter')
                    assert summary.evaluate('el => el.parentElement.open')
                    fits()
                report['checks'].append('Long CJK and URL action title expands at 320px. Open-ended mode, saved-only exclusion and keyboard project disclosures work.')
                check_refresh_preservation(page,base,thread_url,project_url,report)
                assert not js_errors,js_errors
                report['javascript_errors']=js_errors
                browser.close()
            stop_server(process);process=None;log.close()
            report['result']='passed'
    except Exception as error:
        report['result']='failed_or_environment_blocked';report['error']=f'{type(error).__name__}: {error}'
        raise
    finally:
        if process and process.poll() is None:
            process.terminate();process.wait(timeout=15)
        (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
