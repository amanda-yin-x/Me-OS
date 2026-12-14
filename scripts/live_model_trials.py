"""Small REAL Ollama trials, isolated database. No mock responses, no downloads.
Expected: classification/answer/draft schemas valid, citation quote matches stored
paragraph, original bilingual text unchanged, draft inputs limited to chosen record.
Semantic claims still require human inspection of printed/persisted output.
"""
import argparse,json,os,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    p=argparse.ArgumentParser();p.add_argument('--model',default='llama3.2:latest');p.add_argument('--base-url',default='http://127.0.0.1:11434');p.add_argument('--output',default='test-results/live-model.json');a=p.parse_args()
    report={'mode':'real local Ollama, no mocked responses','model':a.model,'expectations':['all three structured schemas valid','citations point to provided exact text','original UTF-8 unchanged','draft only reads selected outcome'],'trials':[]}
    with tempfile.TemporaryDirectory(prefix='career-live-model-') as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+tmp+'/workspace.db',DATA_DIR=tmp,CAPTURE_ARCHIVE_DIR=tmp+'/captures',LLM_MODE='ollama',OLLAMA_MODEL=a.model,OLLAMA_BASE_URL=a.base_url,APP_AUTH_DISABLED='true')
        import httpx
        from app.db import init_db,SessionLocal
        from app.services.core import create_record,create_item,digest
        from app.services.jobs import answer_context,selected_context,validate_citations
        from app.adapters.ollama import generate
        from app.schemas import Classification,Answer,DraftOutput
        try:
            r=httpx.get(a.base_url+'/api/tags',timeout=5,trust_env=False);r.raise_for_status();models=[m['name'] for m in r.json()['models']]
            if a.model not in models:raise RuntimeError('Selected model is not installed: '+a.model)
            init_db()
            text='SYNTHETIC trial: A harness coordinates inputs, execution and scoring.\n我不是要训练模型；先用 15 分钟理解 execution 和 scoring 的区别。'
            with SessionLocal.begin() as s:
                item=create_item(s,{'original_text':text,'kind':'paper'})
                project=create_record(s,'project',{'title':'SYNTHETIC live trial','question':'What does a harness do?'})
                thread=create_record(s,'thread',{'project_id':project.id,'item_ids':[item.id]})
                question=create_record(s,'message',{'thread_id':thread.id,'role':'user','body':'这段资料中的 harness 负责什么？请引用原文。','question_state':'open'})
                outcome=create_record(s,'outcome',{'project_id':project.id,'body':'SYNTHETIC trial: I only wrote a question. I have not run an experiment.','remaining_questions':'What distinguishes execution from scoring?'})
                draft=create_record(s,'draft',{'project_id':project.id,'format':'short','selected_record_ids':[outcome.id]})
                cases=[('classify',{'original_text':text,'capture_instruction':'先别设任务','sources':[],'projects':[]},Classification),('answer',answer_context(s,thread,question),Answer),('draft',selected_context(s,draft),DraftOutput)]
                for kind,context,schema in cases:
                    start=time.perf_counter();out,meta=generate(kind,context,schema)
                    if kind in ('answer','draft'):validate_citations(s,out['citations'],context['sources'])
                    if kind=='answer':assert out['citations'],'Grounded question expected at least one citation'
                    assert item.data['original_text'].encode()==text.encode()
                    report['trials'].append({'kind':kind,'result':'schema/citation checks passed; semantic review pending','seconds':time.perf_counter()-start,'output':out,'metadata':meta})
            report['result']='automated checks passed; human semantic review required'
        except Exception as e:report['result']='blocked or failed';report['error']=type(e).__name__+': '+str(e);report['real_model_outputs_obtained']=len(report['trials'])
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['result'].startswith('automated') else 1
if __name__=='__main__':raise SystemExit(main())
