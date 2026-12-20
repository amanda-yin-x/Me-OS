"""Inspect actual generated draft artifacts in a real browser, using retained isolated acceptance DB."""
import json,os,socket,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from playwright.sync_api import sync_playwright,expect

def main():
    out=ROOT/'test-results/live-learning';report=json.loads((out/'report.json').read_text());data=Path(report['data_dir'])
    assert report['drafts'] and len(report['drafts'])==4
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    env={**os.environ,'DATABASE_URL':'sqlite:///'+str(data/'workspace.db'),'DATA_DIR':str(data),'CAPTURE_ARCHIVE_DIR':str(data/'captures'),'APP_AUTH_DISABLED':'true','LLM_MODE':'disabled','CAPTURE_INBOX_DIR':'','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':''}
    base=f'http://127.0.0.1:{port}';checks=[]
    with (out/'draft-ui-server.log').open('w') as log:
        process=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                try:
                    if httpx.get(base+'/api/status',trust_env=False).status_code==200:break
                except httpx.ConnectError:pass
                time.sleep(.1)
            else:raise AssertionError('Isolated artifact server unavailable')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
                page=browser.new_page(viewport={'width':390,'height':844});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(base+'/projects/'+report['drafts'][0]['project_id'])
                page.locator('.project-section summary').filter(has_text='Drafts').click()
                for draft in report['drafts']:
                    page.locator('[data-action="edit-draft"][data-id="'+draft['id']+'"]').click()
                    expect(page.get_by_label('Editable draft',exact=True)).to_have_value(draft['body'])
                    assert 'Selected wording (verbatim excerpts)' in draft['body']
                    for uncertainty in draft.get('uncertainties',[]):expect(page.locator('#draft-uncertainties')).to_contain_text(uncertainty)
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    with page.expect_download() as downloading:page.get_by_role('link',name='Export Markdown',exact=True).click()
                    download=downloading.value;path=out/(draft['format']+'-browser-export.md');download.save_as(path)
                    exported=path.read_text();assert draft['body'] in exported
                    for uncertainty in draft.get('uncertainties',[]):assert uncertainty in exported
                    page.screenshot(path=str(out/(draft['format']+'-draft-mobile.png')),full_page=True)
                    page.locator('#dialog-close').click();checks.append(draft['format']+' real generated body, original attribution, uncertainties and browser download preserved at390px')
                assert not errors,errors;browser.close()
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
    result={'result':'passed','mode':'real browser; existing real-model isolated acceptance artifacts; no mock model','checks':checks,'javascript_errors':errors};(out/'draft-ui-report.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
