"""Isolated real-browser M4/M5 checks; no production DB, worker, model or feed calls.
Expect persisted session/end/undo and 3-deferral behavior; >200-record pickers keep
checked IDs across search/pages; project-scoped evidence and learning save; business
comparison distinguishes reported digital payment from physical validation.
"""
from pathlib import Path
import argparse, json, os, socket, subprocess, tempfile, time
import httpx
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    parser.add_argument('--output',type=Path,default=ROOT/'test-results'/'planning-evidence')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    report={'expectations':__doc__,'checks':[],'result':'running'};process=None
    try:
        with tempfile.TemporaryDirectory(prefix='meos-features-') as tmp:
            env={**os.environ,'DATABASE_URL':f'sqlite:///{tmp}/workspace.db','DATA_DIR':tmp,'CAPTURE_ARCHIVE_DIR':tmp+'/captures','APP_AUTH_DISABLED':'true','LLM_MODE':'disabled','HOSTED':'false','CAPTURE_INBOX_DIR':'','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':''}
            seed="""
from app.db import init_db,SessionLocal
from app.services.core import create_record,create_item
init_db()
with SessionLocal.begin() as s:
 p=create_record(s,'project',{'title':'SYNTHETIC feature project','question':'What is supported?','status':'active','focus_rank':1})
 other=create_record(s,'project',{'title':'SYNTHETIC other private project','status':'active','focus_rank':0})
 first=create_item(s,{'original_text':'SYNTHETIC original passage 不要夸大 20%.','title':'SYNTHETIC linked source','project_ids':[p.id]})
 private=create_item(s,{'original_text':'SYNTHETIC PRIVATE EXCLUDED','project_ids':[other.id]})
 for n in range(210):create_item(s,{'original_text':f'SYNTHETIC source number {n}','title':f'SYNTHETIC source {n:03}'})
 for n in range(205):create_record(s,'outcome',{'project_id':p.id,'body':f'SYNTHETIC observation {n:03}'})
 a=create_record(s,'action',{'project_id':p.id,'item_id':first.id,'description':'SYNTHETIC compare two boxes','minutes':10,'done_condition':'One recorded comparison','state':'accepted'})
 print(p.id)
"""
            seeded=subprocess.run([str(ROOT/'.venv/bin/python'),'-c',seed],cwd=ROOT,env=env,text=True,capture_output=True,check=True)
            pid=seeded.stdout.strip().splitlines()[-1]
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            base=f'http://127.0.0.1:{port}';log=(args.output/'server.log').open('w')
            def start():
                child=subprocess.Popen([str(ROOT/'.venv/bin/python'),'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                for _ in range(100):
                    if child.poll() is not None:raise RuntimeError('Test server exited')
                    try:
                        if httpx.get(base+'/api/status',timeout=1).status_code==200:return child
                    except httpx.HTTPError:pass
                    time.sleep(.1)
                raise RuntimeError('Test server did not start')
            process=start()
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=args.browser,headless=True)
                context=browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                modal=lambda:page.locator('#modal-form')
                def submit():modal().locator('button[type=submit]').click()
                def plan(name):page.locator(f'[data-plan="{name}"]:visible').first.click()
                def goto(path):page.goto(base+path);expect(page.locator('#main h1')).to_be_visible()
                def open_section(text):page.locator('#project-evidence summary').filter(has_text=text).first.click()
                def page_to(n):
                    widget=modal().locator('.record-picker-widget')
                    current=1
                    while current<n:
                        widget.get_by_role('button',name='Next',exact=True).click();current+=1
                        expect(widget.locator('.pagination')).to_contain_text(f'Page {current} ·')
                    return widget
                try:
                    goto('/');expect(page.locator('#session-plan')).to_contain_text('Plan a short session')
                    page.locator('.plan-start summary').click();plan('start')
                    modal().get_by_label('Session goal').fill('SYNTHETIC learn one thing')
                    modal().get_by_label('Total session time').select_option('20');submit()
                    expect(page.locator('#session-plan')).to_contain_text('This session')
                    assert page.evaluate("!!(document.getElementById('session-plan').compareDocumentPosition(document.getElementById('today-leads')) & Node.DOCUMENT_POSITION_FOLLOWING)")
                    plan('complete');modal().get_by_label('What changed or what did you produce?').fill('SYNTHETIC diagram explains the two boxes')
                    modal().get_by_label('Actual minutes').fill('10');submit()
                    expect(page.locator('#session-plan')).to_contain_text('Session finished')
                    expect(page.locator('.focus')).not_to_be_visible()
                    expect(page.locator('#today-leads')).not_to_be_visible()
                    assert page.locator('#deadline-line').get_attribute('hidden') is None
                    plan('undo');expect(page.locator('#session-plan')).to_contain_text('This session')
                    expect(page.locator('.focus')).to_be_visible()
                    for n in range(3):
                        plan('defer')
                        expect(page.locator('#session-plan')).to_contain_text('This session' if n<2 else 'Session finished')
                        if n==1:expect(page.locator('#session-plan')).to_contain_text('A smaller proposal after two deferrals')
                    plan('undo');plan('end');modal().get_by_label('What do you want to keep? · optional').fill('SYNTHETIC stop without next task');submit()
                    expect(page.locator('#session-plan')).to_contain_text('Session ended')
                    process.terminate();process.wait(timeout=10);process=start();page.reload()
                    expect(page.locator('#session-plan')).to_contain_text('Session ended')
                    report['checks'].append('Real session controls: complete with evidence, undo restores action, two deferrals suggest reduction without rewriting estimate, third returns to project, explicit end survives server restart')
                    goto('/projects/'+pid)
                    page.locator('.project-section summary').filter(has_text='Sources').click()
                    page.locator('[data-action=project-sources]').click()
                    widget=modal().locator('.record-picker-widget')
                    first=widget.locator('input[type=checkbox]:not(:checked)').first;first_id=first.get_attribute('value');first.check()
                    widget=page_to(5);last=widget.locator('input[type=checkbox]:not(:checked)').first;last_id=last.get_attribute('value');last.check()
                    expect(widget.locator('.picker-summary')).to_contain_text('3 selected');submit()
                    expect(page.locator('#dialog')).not_to_be_visible()
                    linked=page.request.get(base+'/api/projects/'+pid).json()['items']
                    assert first_id in {x['id'] for x in linked} and last_id in {x['id'] for x in linked}
                    page.locator('.project-section summary').filter(has_text='Drafts').click()
                    page.get_by_role('button',name='Create a draft',exact=True).click()
                    expect(page.locator('#dialog-title')).to_have_text('Create a sharing draft')
                    expect(page.locator('#dialog')).to_be_visible()
                    widget=modal().locator('.record-picker-widget');first=widget.locator('input[type=checkbox]').first;choice1=first.get_attribute('value');first.check()
                    widget=page_to(5);last=widget.locator('input[type=checkbox]').last;choice2=last.get_attribute('value');last.check()
                    widget.get_by_label('Find records').fill('PRIVATE EXCLUDED');widget.get_by_role('button',name='Find',exact=True).click()
                    expect(widget.locator('.record-picker')).to_contain_text('No matching records')
                    expect(widget.locator('.picker-summary')).to_contain_text('2 selected')
                    modal().get_by_label('Your draft · for manual mode').fill('SYNTHETIC draft from selected records across pages')
                    with page.expect_response(lambda r:r.url==base+'/api/drafts' and r.request.method=='POST') as response:submit()
                    draft=response.value.json();assert set(draft['selected_record_ids'])=={choice1,choice2}
                    expect(page.locator('#dialog-title')).to_have_text('Your sharing draft');page.locator('#dialog-close').click()
                    report['checks'].append('Source linking and draft selection cross page5 (>200 records); checked IDs survive search/pagination; other-project secret absent; server persisted exact whitelist')
                    open_section('Evidence & decisions');plan('evidence-new')
                    modal().get_by_label('What do you know or decide?').fill('SYNTHETIC decision: keep only the tested claim')
                    modal().get_by_label('Next test · optional').fill('SYNTHETIC test one counterexample')
                    passage=modal().get_by_label('Saved passage · optional');value=passage.locator('option').nth(1).get_attribute('value');passage.select_option(value)
                    submit();expect(page.locator('#project-evidence')).to_contain_text('SYNTHETIC decision: keep only the tested claim')
                    open_section('Learning units');plan('unit-new')
                    modal().get_by_label('What do you predict?').fill('SYNTHETIC prediction before reading')
                    modal().get_by_label('One small task').fill('Draw one source-backed diagram')
                    modal().get_by_label('A question to recall later').fill('What would reverse the conclusion?')
                    modal().locator('input[name=review]').check();submit()
                    expect(page.locator('#dialog')).not_to_be_visible();open_section('Learning units')
                    page.locator('[data-plan=learning-stage][data-kind=explanation]').click()
                    modal().get_by_label('Your evidence for this stage').fill('SYNTHETIC explanation in my own words');submit()
                    expect(page.locator('#dialog')).not_to_be_visible()
                    units=page.request.get(base+'/api/learning-units?project_id='+pid).json()['items']
                    assert len(units)==1 and units[0]['history'][0]['kind']=='explanation'
                    open_section('Experiments');plan('experiment-new')
                    modal().get_by_label('Experiment kind').select_option('business')
                    modal().get_by_label('Experiment title').fill('SYNTHETIC comparable offers')
                    modal().get_by_label('Question / prediction').fill('Does either offer receive a payment?')
                    modal().get_by_label('Stop rule').fill('Stop after two observed offers')
                    modal().locator('summary').filter(has_text='Business comparison').click()
                    for title,value in [('One buyer','SYNTHETIC buyer'),('Occasion','SYNTHETIC occasion'),('Variant A name','A'),('Variant A offer','SYNTHETIC offer A'),('Variant B name','B'),('Variant B offer','SYNTHETIC offer B'),('Equal price (cents)','2000'),('Same channel','SYNTHETIC channel'),('Same fulfillment terms','SYNTHETIC digital delivery')]:modal().get_by_label(title,exact=True).fill(value)
                    submit();expect(page.locator('#dialog')).not_to_be_visible();open_section('Experiments');plan('experiment-result')
                    modal().get_by_label('Observation kind').select_option('paid')
                    modal().get_by_label('Observation and its limits').fill('SYNTHETIC reported digital payment, not physical validation')
                    modal().get_by_label('Actual payment / refund (cents)').fill('2000')
                    modal().get_by_label('Fulfillment',exact=True).select_option('digital');submit()
                    expect(page.locator('#dialog')).not_to_be_visible()
                    summary=page.request.get(base+'/api/projects/'+pid+'/evidence').json()['experiments'][0]['summary']
                    assert summary['payments_cents']==2000 and not summary['physical_payment_reported']
                    report['checks'].append('Native browser forms save scoped source-backed decision/next test, exact-passage learning with separate explanation stage, comparable business variants and honest user-reported digital payment')
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':900});goto('/projects/'+pid)
                        expect(page.locator('#project-evidence')).to_contain_text('Current decision')
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                        page.screenshot(path=str(args.output/f'evidence-{width}.png'),full_page=True,animations='disabled')
                    assert not errors,errors
                    report.update(result='passed',javascript_errors=errors)
                except Exception:
                    page.screenshot(path=str(args.output/'failure.png'),full_page=True,animations='disabled');raise
                finally:browser.close()
            process.terminate();process.wait(timeout=10);process=None;log.close()
    except Exception as exc:
        report['result']='failed';report['error']=str(exc);raise
    finally:
        if process and process.poll() is None:process.terminate();process.wait(timeout=10)
        (args.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
