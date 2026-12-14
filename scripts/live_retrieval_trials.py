"""Bounded real-Internet retrieval trials in an isolated DB, with AI disabled.

Before testing: expect public primary sources to retain original bilingual notes,
create immutable cited paragraphs, preserve Host/TLS identity when IP-pinned,
and label abstract/title/summary coverage accurately. A deliberately nonexistent
path must fail honestly without losing the user's submitted excerpt. Real sites
can refuse access; such failures are reported, never replaced with mock content.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib,json,os
from pathlib import Path
import tempfile,time,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
SAMPLES=[
    {'name':'Ollama official chat API','kind':'note','url':'https://docs.ollama.com/api/chat','expected':['Generate','chat']},
    {'name':'Karakeep official Docker guide','kind':'note','url':'https://docs.karakeep.com/installation/docker/','expected':['Docker','Karakeep']},
    {'name':'Constitutional AI paper abstract','kind':'paper','url':'https://arxiv.org/abs/2212.08073','expected':['Constitutional','self-improvement'],'coverage':'abstract_only'},
    {'name':'EleutherAI harness repository','kind':'repo','url':'https://github.com/EleutherAI/lm-evaluation-harness','expected':['evaluation','harness']},
    {'name':'MATS official opportunity source','kind':'opportunity','url':'https://www.matsprogram.org/','expected':['research','MATS']},
    {'name':'Deliberately inaccessible official path','kind':'note','url':'https://docs.ollama.com/career-workspace-intentionally-missing-9c00c6d2','expected_failure':True},
]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='test-results/live-retrieval.json')
    args=parser.parse_args()
    report={'mode':'actual Internet requests; isolated SQLite; local AI disabled','started_at':datetime.now(timezone.utc).isoformat(),'expectations':__doc__,'trials':[]}
    with tempfile.TemporaryDirectory(prefix='career-real-retrieval-') as temporary:
        data=Path(temporary)
        os.environ.update(DATABASE_URL=f'sqlite:///{data}/workspace.db',DATA_DIR=str(data),CAPTURE_ARCHIVE_DIR=str(data/'captures'),CAPTURE_INBOX_DIR='',LLM_MODE='disabled',APP_AUTH_DISABLED='true',KARAKEEP_BASE_URL='',KARAKEEP_API_KEY='')
        from app.db import init_db,SessionLocal
        from app.models import Record,Job
        from app.services.core import create_item,related
        from app.services.jobs import run_once
        from app.services.retrieval import public_url
        init_db()
        for sample in SAMPLES:
            original='SYNTHETIC live trial note: 不要假设全文已读，funding unknown — 20%\nKeep e\u0301 unchanged.'
            original_hash=hashlib.sha256(original.encode()).hexdigest()
            with SessionLocal.begin() as session:
                item=create_item(session,{'original_text':original,'original_url':sample['url'],'kind':sample['kind'],'user_note':'Synthetic validation note; actual primary-source URL.'})
                item_id=item.id
            start=time.monotonic()
            assert run_once(),'Expected queued retrieval job'
            with SessionLocal() as session:
                item=session.get(Record,item_id)
                sources=related(session,'source','item_id',item_id)
                retrieved=[s for s in sources if s['coverage']!='user_provided_excerpt']
                text='\n'.join(s['text'] for s in retrieved)
                preserved=hashlib.sha256(item.data['original_text'].encode()).hexdigest()==original_hash
                assert preserved,'Original wording changed during real retrieval'
                terms={term:term.casefold() in text.casefold() for term in sample.get('expected',[])}
                coverage_ok=not sample.get('coverage') or any(s['coverage']==sample['coverage'] for s in retrieved)
                state=item.data.get('retrieval_state')
                correct_failure=state=='failed' and item.data['content_coverage']=='user_provided_excerpt' and len(sources)==1
                passed=correct_failure if sample.get('expected_failure') else state=='succeeded' and all(terms.values()) and coverage_ok
                trial={'name':sample['name'],'url':sample['url'],'seconds':round(time.monotonic()-start,3),'result':'passed' if passed else 'failed','retrieval_state':state,'coverage':[s['coverage'] for s in retrieved],'characters':len(text),'source_hashes':[s['hash'] for s in retrieved],'paragraph_count':sum(len(s['paragraphs']) for s in retrieved),'original_preserved':preserved,'expected_terms':terms,'coverage_expectation_met':coverage_ok,'error':item.data.get('retrieval_error')}
                try:trial['validated_public_ip']=public_url(sample['url'])
                except Exception as exc:trial['dns_error']=f'{type(exc).__name__}: {exc}'
                report['trials'].append(trial)
                print(json.dumps(trial,ensure_ascii=False),flush=True)
    report['passed']=sum(x['result']=='passed' for x in report['trials'])
    report['total']=len(report['trials'])
    report['result']='passed' if report['passed']==report['total'] else 'needs_review'
    destination=Path(args.output);destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'result':report['result'],'passed':report['passed'],'total':report['total'],'report':str(destination)},indent=2))
    return 0 if report['result']=='passed' else 1

if __name__=='__main__':raise SystemExit(main())
