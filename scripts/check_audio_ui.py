"""Use synthetic speech to verify opt-in local audio on macOS in a disposable browser session.

Expected: a real model is invoked only on request, transcript stays unverified,
explicit edited confirmation creates a separate correction, original bytes remain.
"""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import json

import httpx
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',type=Path,default=ROOT/'data/local-models/base.pt')
    args=parser.parse_args()
    if not args.model.is_file():raise SystemExit('Provide --model pointing to an existing local Whisper .pt model')
    out=ROOT/'test-results/audio-ui'
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='meos-audio-ui-') as tmp,(out/'server.log').open('w') as log:
        voice=Path(tmp)/'synthetic.aiff'
        wav=Path(tmp)/'synthetic.wav'
        spoken='This is a test. Do not submit an application. Fifteen minutes.'
        subprocess.run(['say','-v','Fred','-o',str(voice),spoken],check=True)
        subprocess.run(['ffmpeg','-loglevel','error','-i',str(voice),'-ar','16000','-ac','1',str(wav)],check=True)
        env={**os.environ,'APP_AUTH_DISABLED':'true','DATABASE_URL':'sqlite:///'+tmp+'/workspace.db','DATA_DIR':tmp,
             'CAPTURE_ARCHIVE_DIR':tmp+'/captures','CAPTURE_INBOX_DIR':'','LLM_MODE':'disabled','HOSTED':'false',
             'KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':'','TRANSCRIPTION_ENGINE':'whisper',
             'WHISPER_MODEL_PATH':str(args.model.resolve()),'WORKER_POLL_SECONDS':'1'}
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        processes=[]
        def start(*command):
            processes.append(subprocess.Popen([sys.executable,'-m',*command],env=env,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT))
        try:
            start('uvicorn','app.main:app','--host','127.0.0.1','--port',str(port))
            with httpx.Client(base_url=base,trust_env=False) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/status').status_code==200:break
                    except httpx.ConnectError:time.sleep(.1)
                else:raise RuntimeError('Isolated web server unavailable')
                item=api.post('/api/items/upload',data={'title':'SYNTHETIC recording'},files={'file':('synthetic.wav',wav.read_bytes(),'audio/wav')}).raise_for_status().json()
                path='/api/items/'+item['id']
                audio=api.get(path).json()['attachments'][0]
                endpoint='/api/attachments/'+audio['id']
                assert api.get(endpoint+'/transcription').json()['jobs']==[]
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
                    page=browser.new_page(viewport={'width':390,'height':844})
                    page.goto(base+'/items/'+item['id'])
                    page.locator('[data-audio]').click()
                    page.get_by_role('button',name='Transcribe on Mac').click()
                    expect(page.locator('#dialog')).not_to_be_visible()
                    start('app.worker','--once')
                    processes[-1].wait(timeout=240)
                    status=api.get(endpoint+'/transcription').json()
                    assert status['jobs'][0]['state']=='succeeded',status['jobs'][0].get('error')
                    r=status['transcripts'][0]
                    assert r['state']=='unverified' and not api.get(path).json().get('corrected_text')
                    page.locator('[data-audio]').click()
                    expect(page.locator('#modal-form textarea')).to_have_value(r['text'])
                    page.screenshot(path=str(out/'review-mobile.png'),full_page=True)
                    corrected=spoken+' 先别申请。'
                    page.locator('#modal-form textarea').fill(corrected)
                    page.locator('[name=confirmed]').check()
                    page.get_by_role('button',name='Confirm wording').click()
                    expect(page.locator('#dialog')).not_to_be_visible()
                    expect(page.locator('main')).to_contain_text(corrected)
                    assert api.get(endpoint).content==wav.read_bytes()
                    assert api.get('/api/actions').json()['total']==0
                    browser.close()
                    report={'scope':__doc__,'spoken':spoken,'model_text':r['text'],'confirmed':corrected,'result':'passed'}
                    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
                    print(report)
        finally:
            for proc in processes:
                if proc.poll() is None:proc.terminate()
                proc.wait(timeout=15)


if __name__=='__main__':main()
