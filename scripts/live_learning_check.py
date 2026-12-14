"""Actual HTTP + browser + worker + local-model acceptance on a real paper abstract.

Uses isolated retained data/live-learning/<uuid>, never the user's library.
Expected: actual retrieved abstract and classifications, exact citations through UI,
original text unchanged, continued conversation after web+worker restart, user-
accepted action/outcome, four selected-only draft formats, real Markdown export.
No model/HTTP/browser mocks. Requires running Ollama and Chrome/Playwright.
"""
import argparse,json,os,socket,subprocess,sys,time,uuid,hashlib
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
def main():
    p=argparse.ArgumentParser();p.add_argument('--model',default='qwen2.5:7b');args=p.parse_args()
    out=ROOT/'test-results/live-learning';out.mkdir(parents=True,exist_ok=True)
    data=ROOT/'data/live-learning'/str(uuid.uuid4());data.mkdir(parents=True)
    report={'mode':'real browser + HTTP + separate worker + local Ollama; real arXiv abstract; isolated acceptance records','model':args.model,'started_at':datetime.now(timezone.utc).isoformat(),'data_dir':str(data),'expectations':__doc__,'checks':[],'result':'running'}
    env={**os.environ,'DATABASE_URL':'sqlite:///'+str(data/'workspace.db'),'DATA_DIR':str(data),'CAPTURE_ARCHIVE_DIR':str(data/'captures'),'CAPTURE_INBOX_DIR':'','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':'','APP_AUTH_DISABLED':'true','LLM_MODE':'ollama','OLLAMA_MODEL':args.model,'OLLAMA_TIMEOUT':'120','WORKER_POLL_SECONDS':'1'}
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}';processes=[]
    import httpx
    from playwright.sync_api import sync_playwright,expect
    api=httpx.Client(base_url=base,timeout=20,trust_env=False)
    log=(out/'services.log').open('w')
    def start():
        processes.append(subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT))
        for _ in range(100):
            try:
                if api.get('/api/status').status_code==200:break
            except httpx.ConnectError:pass
            time.sleep(.1)
        else:raise AssertionError('Test server did not become ready')
        processes.append(subprocess.Popen([sys.executable,'-m','app.worker'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT))
    def stop():
        for proc in processes:
            if proc.poll() is None:proc.terminate()
        for proc in processes:
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        processes.clear()
    def request(method,path,body=None):
        r=api.request(method,path,json=body);r.raise_for_status();return r.json()
    def wait(path,predicate,label,timeout=300):
        start_time=time.monotonic();last=None
        while time.monotonic()-start_time<timeout:
            result=request('GET',path)
            state=result.get('processing_state') or str([(m.get('role'),m.get('generation_state')) for m in result.get('messages',[])])
            if state!=last:print(label,state,flush=True);last=state
            if predicate(result):return result
            if result.get('processing_state')=='failed':raise AssertionError(label+' failed: '+json.dumps(request('GET','/api/jobs')))
            time.sleep(1)
        raise AssertionError(label+' timed out; jobs='+json.dumps(request('GET','/api/jobs')))
    try:
        start()
        project=request('POST','/api/projects',{'title':'ACCEPTANCE · Constitutional AI abstract','question':'What can this abstract establish?','why':'Validate grounded learning','success_condition':'Exact source citations and honest limits','focus_rank':1})
        note='验收记录：只讨论这篇论文摘要，不要假设全文已读。No training experiment was performed.\n保留 15 分钟、否定词和 e\u0301。'
        item=request('POST','/api/items',{'title':'ACCEPTANCE · Real Constitutional AI abstract','kind':'paper','original_url':'https://arxiv.org/abs/2212.08073','original_text':note})
        request('PATCH','/api/items/'+item['id'],{'project_ids':[project['id']]})
        detail=wait('/api/items/'+item['id'],lambda i:i.get('processing_state')=='processed','real retrieval/classification')
        assert detail['original_text']==note
        assert any(v['coverage']=='abstract_only' for v in detail['source_versions'])
        report['classification']={k:detail.get(k) for k in ('summary','tags','unknowns','generation_metadata','content_coverage')}
        report['checks'].append('Real arXiv abstract retrieved/classified; original bilingual wording unchanged')
        thread=request('POST','/api/threads',{'title':'ACCEPTANCE · Actual grounded question','project_id':project['id'],'item_ids':[item['id']]})
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base+'/threads/'+thread['id']);expect(page.locator('#message-form')).to_be_visible()
            page.get_by_label('Your question',exact=True).fill('根据这份摘要，Constitutional AI 的流程包括哪两个阶段？不要假设读到了全文。')
            page.locator('#message-form button').click()
            conversation=wait('/api/threads/'+thread['id'],lambda t:any(m['role']=='assistant' for m in t['messages']),'real grounded answer')
            answers=[m for m in conversation['messages'] if m['role']=='assistant'];answer=answers[-1]
            assert answer['citations'],'A question directly answered by the abstract must have evidence'
            assert 'abstract_only' in answer['coverage'] and 'full_text' not in answer['coverage']
            for cite in answer['citations']:
                source=request('GET','/api/sources/'+cite['source_version_id'])
                para=next(p for p in source['paragraphs'] if p['id']==cite['paragraph_id']);assert cite['quote'] in para['text']
            page.reload();expect(page.locator('#messages')).to_contain_text(answer['body'])
            page.locator('#messages [data-action="source"]').first.click()
            expect(page.locator('#dialog-title')).to_have_text('Saved source version')
            page.screenshot(path=str(out/'actual-citation-desktop.png'),full_page=True,animations='disabled')
            page.locator('#dialog-close').click()
            report['answer']=answer;report['checks'].append('Actual UI question produced local-model answer with exact source citations; citation modal inspected')
            stop();start();page.goto(base+'/threads/'+thread['id']);expect(page.locator('#messages')).to_contain_text(answer['body'])
            page.get_by_label('Your question',exact=True).fill('仅凭摘要，能知道完整的训练超参数吗？请明确区分已知与不知道。')
            page.locator('#message-form button').click()
            continued=wait('/api/threads/'+thread['id'],lambda t:len([m for m in t['messages'] if m['role']=='assistant'])==2,'continued real answer')
            report['continued_answer']=[m for m in continued['messages'] if m['role']=='assistant'][-1]
            report['checks'].append('Actual web and worker process restart preserved complete conversation; second model answer continued it')
            action=request('POST','/api/actions',{'project_id':project['id'],'item_id':item['id'],'thread_id':thread['id'],'description':'ACCEPTANCE: compare response citations with stored abstract','minutes':5,'done_condition':'Every quoted span exists in its saved paragraph','state':'proposed'})
            assert (request('GET','/api/today').get('next_action') or {}).get('id')!=action['id']
            request('PATCH','/api/actions/'+action['id'],{'state':'accepted'})
            outcome=request('POST','/api/outcomes',{'project_id':project['id'],'item_id':item['id'],'action_id':action['id'],'body':'Acceptance validation record, not Amanda’s research claim: I compared the returned citation excerpts with the saved paper abstract; each quoted span matched. I restarted the web process and worker and continued the conversation. I did not train a model or run a research experiment.','learned':'Source citations can be checked independently of an explanation. The available source is only an abstract.','stuck':'The abstract cannot establish every training hyperparameter or validate an experimental result.','remaining_questions':'Which details require reading the full paper?'})
            request('PATCH','/api/actions/'+action['id'],{'state':'done'})
            secret=request('POST','/api/outcomes',{'project_id':project['id'],'body':'UNSELECTED_PRIVATE_CANARY_7c00 — must not appear in drafts'})
            report['drafts']=[]
            draft_failures=[]
            for format in ('short','blog','youtube','podcast'):
                draft=request('POST','/api/drafts',{'project_id':project['id'],'format':format,'selected_record_ids':[outcome['id']]})
                draft=wait('/api/drafts/'+draft['id'],lambda d:d.get('processing_state')=='succeeded','real '+format+' draft')
                try:
                    assert draft['selected_record_ids']==[outcome['id']]
                    assert 'UNSELECTED_PRIVATE_CANARY' not in draft['body'] and draft['body'].strip()
                    assert 'acceptance' in draft['body'].lower(), 'Explicit acceptance provenance must survive all draft formats'
                    if format!='short':assert draft['body'].count('## ')>=5, 'Long formats require a meaningful structured outline'
                    if format=='youtube':assert '0:00' in draft['body'] and '3:00' in draft['body'] and 'Shots to record' in draft['body']
                    if format=='podcast':assert draft['body'].count('?')>=3, 'Podcast must contain actual discussion/interview questions'
                    exported=api.get('/api/drafts/'+draft['id']+'/export');exported.raise_for_status()
                    (out/(format+'-draft.md')).write_text(exported.text)
                    for uncertainty in draft.get('uncertainties',[]):assert uncertainty in exported.text, 'Export must retain uncertainty'
                except AssertionError as exc:draft_failures.append(format+': '+str(exc))
                report['drafts'].append(draft)
            assert not draft_failures, draft_failures
            report['checks'].append('Accepted action/outcome; four real local-model draft formats read selected outcome only; Markdown exports succeeded')
            page.set_viewport_size({'width':390,'height':844});page.goto(base+'/threads/'+thread['id']);expect(page.locator('#messages')).to_contain_text(answer['body'])
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.screenshot(path=str(out/'actual-conversation-mobile.png'),full_page=True,animations='disabled')
            assert not errors,errors
            report['javascript_errors']=errors;browser.close()
        report['result']='passed automated live checks; semantic review in accompanying report'
    except Exception as exc:
        report['result']='failed';report['error']=type(exc).__name__+': '+str(exc)
        raise
    finally:
        stop();api.close();log.close();(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({'result':report['result'],'checks':report['checks'],'report':str(out/'report.json')},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
