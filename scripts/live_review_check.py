"""One bounded local-only trial of the two-source review, using isolated synthetic evidence."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    with tempfile.TemporaryDirectory(prefix='meos-review-') as d:
        os.environ.update(HOSTED='false',DATABASE_URL=f'sqlite:///{d}/workspace.db',DATA_DIR=d,
                          CAPTURE_ARCHIVE_DIR=d+'/captures',CAPTURE_INBOX_DIR='',APP_AUTH_DISABLED='true',
                          KARAKEEP_BASE_URL='',KARAKEEP_API_KEY='',LLM_MODE='disabled',
                          OLLAMA_BASE_URL='http://127.0.0.1:11434',OLLAMA_MODEL='qwen2.5:7b')
        from fastapi.testclient import TestClient
        from app.main import app
        from app.config import settings
        from app.services.jobs import run_once
        with TestClient(app) as client:
            pid=client.post('/api/projects',json={'title':'SYNTHETIC conflicting claims'}).json()['id']
            material=['The original report states that eight people attended the workshop.',
                      'The signed attendance ledger lists seven people. The headcount was seven, not eight.']
            ids=[]
            for original in material:
                rid=client.post('/api/items',json={'original_text':original}).json()['id']
                client.patch('/api/items/'+rid,json={'project_ids':[pid]}).raise_for_status()
                ids.append(rid)
            settings.llm_mode='ollama'
            path='/api/projects/'+pid+'/reviews'
            client.post(path,json={'claim':'Eight people attended the workshop.', 'item_ids':ids,'local_model':True}).raise_for_status()
            assert run_once()
            row=client.get(path).json()['items'][0]
            out=ROOT/'test-results/v03-review.json'
            out.parent.mkdir(exist_ok=True)
            out.write_text(json.dumps({'scope':__doc__,'expected':['supports','contradicts'],'result':row},indent=2))
            assert row['state']=='succeeded',row.get('error')
            assert [f['verdict'] for f in row['findings']]==['supports','contradicts']
            assert row['comparison']=='Conflicting evidence'
            for i,f in enumerate(row['findings']):
                assert f['citations'] and all(c['quote'] in material[i] for c in f['citations'])
            print('Passed live Qwen two-source comparison with exact independent quotations.')

if __name__=='__main__':main()
