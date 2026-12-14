"""Real browser workflow checks against an isolated local application.

Requires Playwright and an installed Chromium/Chrome. No production data is used.
Expected: desktop1440/mobile390 fit viewport, no JavaScript errors; real controls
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
