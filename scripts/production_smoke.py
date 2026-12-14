"""Read-only real-browser smoke of the documented primary app; never logs secrets."""
from pathlib import Path
import sys,json,time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from playwright.sync_api import sync_playwright
from app.config import settings
password=settings.app_password or (settings.data_dir/'app-password.txt').read_text().strip()
base='http://127.0.0.1:8765';out=ROOT/'test-results';out.mkdir(exist_ok=True)
with httpx.Client(base_url=base,auth=(settings.app_username,password),trust_env=False) as c:
    r=c.get('/api/status');r.raise_for_status();status=r.json()
    assert status['llm_mode']==settings.llm_mode and status['model']==settings.ollama_model
    assert status['inbox_configured'] and status['karakeep_configured']
    assert httpx.get(base+'/api/status',trust_env=False).status_code==401
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
    ctx=browser.new_context(http_credentials={'username':settings.app_username,'password':password},viewport={'width':1440,'height':1000})
    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    for route in ('/','/library','/projects','/settings'):
        response=page.goto(base+route);assert response.status==200
        page.wait_for_timeout(400);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        if route=='/':page.screenshot(path=str(out/'production-today.png'),full_page=True)
    assert not errors,errors
    browser.close()
report={'result':'passed','url':base,'authenticated_status':200,'unauthenticated_status':401,'llm_mode':status['llm_mode'],'model':status['model'],'inbox_configured':status['inbox_configured'],'karakeep_configured':status['karakeep_configured'],'routes_checked':['/','/library','/projects','/settings'],'browser_javascript_errors':errors,'production_data_mutated':False}
(out/'production-startup.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
