from app.prompts import PROMPT_VERSION
import time,json
from uuid import uuid4
from sqlalchemy import select,text,or_,and_
from app.db import SessionLocal,begin_write
from app.models import Job,Record,utcnow
from app.config import settings
from app.services.evidence import validate_project_records
from app.schemas import Answer,Classification,DraftOutput
from app.services.core import get_record,record_dict,all_records,related,update_record,create_record,add_source,enqueue,digest
from app.adapters import ollama
from app.services.retrieval import retrieve

def job_dict(j):return {c.name:getattr(j,c.name) for c in Job.__table__.columns if c.name!='lease_token'}
def claim_job():
    now=time.time()
    with SessionLocal() as s:
        begin_write(s)
        expired=s.scalars(select(Job).where(Job.state=='running',Job.lease_until<now)).all()
        for j in expired:
            j.state='failed' if j.attempts>=settings.job_max_attempts else 'retry_wait';j.next_run_at=now;j.error='Worker interrupted; expired lease recovered';j.lease_until=None;j.lease_token=None
            ref=j.payload.get('message_id') if j.kind=='answer' else j.payload.get('draft_id') if j.kind=='draft' else j.payload.get('item_id') if j.kind=='classify' else None
            record=s.get(Record,ref) if ref else None
            if record:update_record(s,record,{'generation_state' if j.kind=='answer' else 'processing_state':j.state})
        busy=s.scalar(select(Job.id).where(Job.state=='running',Job.lease_until>=now).limit(1))
        if busy:s.commit();return None
        j=s.scalar(select(Job).where(Job.state.in_(['queued','retry_wait']),Job.next_run_at<=now).order_by(Job.created_at).limit(1))
        if not j:s.commit();return None
        j.state='running';j.attempts+=1;j.lease_until=now+max(settings.job_lease_seconds,settings.ollama_timeout*(2 if j.kind=='review' else 1)+60);j.lease_token=str(uuid4());j.updated_at=utcnow();s.commit();return job_dict(j)|{'lease_token':j.lease_token}

def source_context(s,item_ids):
    output=[];budget=min(5000,max(1000,settings.ollama_context-3000));candidates=[]
    for item_id in item_ids:
        item=get_record(s,item_id,'item')
        versions=related(s,'source','item_id',item_id)
        from app.services.url_capture import targets
        url_versions=[get_record(s,r['source_version_id'],'source') for r in targets(s,item_id) if r.get('source_version_id')]
        selected=[record_dict(v) for v in url_versions] or versions[:1]
        # Explicit user corrections keep priority; fetched URLs retain independent evidence.
        if versions and versions[0]['coverage']=='user_correction':selected=[versions[0]]+[v for v in selected if v['id']!=versions[0]['id']]
        original=next((v for v in versions if v['coverage']=='user_provided_excerpt'),None)
        if original and original not in selected and selected and selected[0]['coverage']=='user_correction':selected.append(original)
        for v in selected:
            if not any(c[1]['id']==v['id'] for c in candidates):candidates.append((item_id,v))
    # Keep the existing ten-source and character budgets; reserve room for each
    # selected URL instead of letting the first full paper consume all context.
    candidates=candidates[:10]
    for n,(item_id,v) in enumerate(candidates):
        paras=[];allowance=budget//max(1,len(candidates)-n)
        for p in v['paragraphs']:
            if allowance<=0:break
            snippet=p['text'][:min(allowance,2400)];budget-=len(snippet);allowance-=len(snippet)
            paras.append({'id':p['id'],'text':snippet})
        if paras:output.append({'source_version_id':v['id'],'item_id':item_id,'url':v.get('url'),'coverage':v['coverage'],'paragraphs':paras})
    return output

def validate_citations(s,citations,allowed_sources):
    allowed={v['source_version_id']:v for v in allowed_sources}
    for cite in citations:
        if cite['source_version_id'] not in allowed:raise ValueError('Citation references a source outside selected context')
        v=allowed[cite['source_version_id']]
        p=next((p for p in v['paragraphs'] if p['id']==cite['paragraph_id']),None)
        if not p or cite['quote'] not in p['text']:raise ValueError('Citation paragraph/quote is outside the allowed source excerpt')
        # Selected messages can contribute disjoint excerpts of one paragraph.
        # Their context representation may join excerpts with a newline; that
        # artificial join is never itself a verbatim quotation from the source.
        saved=get_record(s,cite['source_version_id'],'source')
        original=next((paragraph for paragraph in saved.data['paragraphs'] if paragraph['id']==cite['paragraph_id']),None)
        if not original or cite['quote'] not in original['text']:raise ValueError('Citation quote does not occur verbatim in the immutable source paragraph')
        original_url=saved.data.get('url')
        if v.get('url')!=original_url or cite.get('url') not in (None,original_url):raise ValueError('Citation URL does not match saved source')
        cite['url']=original_url

def check_thread_scope(s,thread):
    validate_project_records(s,thread.data.get('project_id'),thread.data.get('item_ids',[]),
                             ('item',),allow_unassigned_items=True)


def check_draft_scope(s,draft):
    # Older drafts could explicitly select a standalone answer. Its frozen
    # citation excerpts remain usable, but it cannot pull in a different thread.
    project_id=draft.data.get('project_id')
    for rid in draft.data['selected_record_ids']:
        row=get_record(s,rid)
        if project_id and row.type=='message' and not row.data.get('project_id'):
            thread=get_record(s,row.data['thread_id'],'thread')
            if not thread.data.get('project_id'):
                continue
        validate_project_records(s,project_id,[rid])


def answer_context(s,thread,question):
    check_thread_scope(s,thread)
    d=thread.data
    context={'question':question.data['body'][:3000],'question_truncated':len(question.data['body'])>3000,'sources':source_context(s,d.get('item_ids',[])),'project':None,'open_questions':[],'recent_messages':[],'user_notes':[]}
    context['user_notes']=[{'item_id':id,'text':get_record(s,id,'item').data.get('original_text','')[:500],'note':get_record(s,id,'item').data.get('user_note','')[:300]} for id in d.get('item_ids',[])[:5]]
    if d.get('project_id'):
        p=get_record(s,d['project_id'],'project');context['project']={k:p.data.get(k,'')[:400] for k in ('title','question','why','success_condition')}
    messages=related(s,'message','thread_id',thread.id)
    context['recent_messages']=[{'role':m['role'],'body':m['body'][:400],'understanding':m.get('understanding','')[:150],'remaining_questions':m.get('remaining_questions','')[:150]} for m in reversed(messages[:4]) if m['id']!=question.id]
    context['open_questions']=[m['body'][:300] for m in messages if m.get('question_state')=='open'][:4]
    return context

def selected_context(s,draft):
    check_draft_scope(s,draft)
    selected=[];sources=[]
    for rid in draft.data['selected_record_ids']:
        r=get_record(s,rid)
        if r.type not in ('item','message','outcome','action'):raise ValueError('Unsupported draft record')
        # Only the allowlist is read. No profile, project summary, linked chats, or unselected outcomes.
        fields={'item':('original_text','original_url','user_note','capture_instruction'),'message':('body','role','understanding','remaining_questions','citations'),'outcome':('body','learned','stuck','worth_continuing','artifact_url','remaining_questions'),'action':('description','state','done_condition')}[r.type]
        selected.append({'id':r.id,'type':r.type,**{k:r.data.get(k) for k in fields}})
        if r.type=='item':sources.extend(source_context(s,[r.id]))
        if r.type=='message':
            # A selected answer includes its own recorded citation excerpts; do not
            # expand them into full unselected source documents.
            for cite in r.data.get('citations',[]):
                version=get_record(s,cite['source_version_id'],'source')
                paragraph=next((p for p in version.data['paragraphs'] if p['id']==cite['paragraph_id']),None)
                if not paragraph or cite['quote'] not in paragraph['text']:raise ValueError('Selected message has an invalid stored citation')
                sources.append({'source_version_id':version.id,'url':version.data.get('url'),'coverage':'quoted_excerpt_in_selected_record','paragraphs':[{'id':cite['paragraph_id'],'text':cite['quote']}]})
    combined={}
    for source in sources:
        sid=source['source_version_id']
        if sid not in combined:combined[sid]={**source,'paragraphs':list(source['paragraphs'])}
        else:
            known={p['id']:p for p in combined[sid]['paragraphs']}
            for para in source['paragraphs']:
                if para['id'] not in known:combined[sid]['paragraphs'].append(para)
                elif para['text'] not in known[para['id']]['text']:known[para['id']]['text']+='\n'+para['text']
    return {'format':draft.data['format'],'short_length':draft.data.get('short_length'),'selected_records':selected,'sources':list(combined.values())}

def execute_job(job):
    kind=job['kind'];p=job['payload'];metadata={};result={}
    if kind=='transcribe':
        from app.services.transcription import execute
        return execute(job)
    if kind=='review':
        from app.services.review import execute
        return execute(job)
    if kind=='discovery':
        from app.services.discovery import execute
        return execute(job)
    if kind=='karakeep_import':
        # Adapter performs database-only writes and external reads in this transaction.
        from app.adapters.karakeep import import_bookmarks,fetch_snapshot
        snapshot=fetch_snapshot()
        with SessionLocal.begin() as s:
            begin_write(s)
            current=s.get(Job,job['id'])
            if current.state!='running' or current.lease_token!=job['lease_token']:return
            result=import_bookmarks(s,snapshot=snapshot);current.state='succeeded';current.lease_until=None;current.lease_token=None;current.error=None;current.updated_at=utcnow()
        return
    with SessionLocal() as s:
        if kind=='retrieve':
            item=get_record(s,p['item_id'],'item')
            target=get_record(s,p['url_id'],'capture_url') if p.get('url_id') else None
            if target and target.data['item_id']!=item.id:raise ValueError('URL does not belong to item')
            try:result=retrieve(target.data['url'] if target else item.data['original_url'])
            except Exception as e:
                result={'retrieval_error':f'{type(e).__name__}: content could not be retrieved. Add a pasted excerpt or screenshot.','coverage':'unavailable'}
        elif kind=='classify':
            item=get_record(s,p['item_id'],'item')
            if not item.data.get('original_text') and not related(s,'source','item_id',item.id):
                result={'kind':item.data['kind'],'tags':[],'summary':'','unknowns':['No readable text available; attachments saved without OCR.'],'project_suggestions':[]}
            else:
                context={'original_text':item.data.get('original_text','')[:3000],'user_note':item.data.get('user_note','')[:1000],'capture_instruction':item.data.get('capture_instruction',''),'sources':source_context(s,[item.id]),'projects':[{'id':x['id'],'title':x['title']} for x in all_records(s,'project')[:10]]}
                result,metadata=ollama.generate('classify',context,Classification)
        elif kind=='answer':
            question=get_record(s,p['message_id'],'message');thread=get_record(s,question.data['thread_id'],'thread')
            context=answer_context(s,thread,question);result,metadata=ollama.generate('answer',context,Answer);validate_citations(s,result['citations'],context['sources'])
        elif kind=='draft':
            draft=get_record(s,p['draft_id'],'draft');context=selected_context(s,draft);draft_revision=draft.data.get('revision',1);result,metadata=ollama.generate('draft',context,DraftOutput);validate_citations(s,result['citations'],context['sources'])
        else:raise ValueError('Unknown job kind')
    with SessionLocal.begin() as s:
        begin_write(s)
        current=s.get(Job,job['id'])
        if current.state!='running' or current.lease_token!=job['lease_token']:return
        if kind=='retrieve':
            item=get_record(s,p['item_id'],'item')
            from app.services.url_capture import job_target,commit_retrieval
            target=job_target(s,item,p)
            commit_retrieval(s,item,target,result)
        elif kind=='classify':
            item=get_record(s,p['item_id'],'item')
            # Filing is executed once by the explicit user-intent parser at capture.
            # AI project suggestions remain suggestions, never implicit writes.
            kind=result.pop('kind')
            changes={**result,'ai_kind':kind,'generation_metadata':metadata,'processing_state':'processed'}
            if item.data.get('kind')=='note':changes['kind']=kind
            update_record(s,item,changes)
        elif kind=='answer':
            question=get_record(s,p['message_id'],'message');thread=get_record(s,question.data['thread_id'],'thread')
            check_thread_scope(s,thread)
            message=create_record(s,'message',{'thread_id':thread.id,'project_id':thread.data.get('project_id'),'role':'assistant','body':result['answer'],'citations':result['citations'],'coverage':result['coverage'],'uncertainties':result['uncertainties'],'suggested_check':result['suggested_check'],'metadata':metadata,'reply_to':question.id})
            update_record(s,question,{'generation_state':'succeeded'})
            if result['suggested_check']:
                create_record(s,'action',{**result['suggested_check'],'state':'proposed','thread_id':thread.id,'project_id':thread.data.get('project_id'),'item_id':(thread.data.get('item_ids') or [None])[0]})
            update_record(s,thread,{'last_message_at':utcnow()})
        elif kind=='draft':
            draft=get_record(s,p['draft_id'],'draft')
            check_draft_scope(s,draft)
            if draft.data.get('revision',1)!=draft_revision:
                current.state='failed';current.error='Draft edited during generation; your edit was preserved';current.lease_until=None;current.lease_token=None;return
            update_record(s,draft,{'body':result['body'],'citations':result['citations'],'uncertainties':result['uncertainties'],'metadata':metadata,'processing_state':'succeeded'})
        current.state='succeeded';current.error=None;current.lease_until=None;current.lease_token=None;current.updated_at=utcnow()

def run_once():
    job=claim_job()
    if not job:return False
    try:execute_job(job)
    except Exception as exc:
        with SessionLocal.begin() as s:
            begin_write(s)
            j=s.get(Job,job['id'])
            if j.lease_token!=job['lease_token']:return True
            scope_error=getattr(exc,'status_code',None)==403
            j.state='failed' if scope_error or j.attempts>=settings.job_max_attempts else 'retry_wait';j.next_run_at=time.time()+min(300,5*2**j.attempts);j.lease_until=None;j.lease_token=None
            # Do not log requests, captured text, credentials, or full exception URLs.
            j.error=f'{type(exc).__name__}: '+(('Selected context is too large; choose fewer records' if 'too large' in str(exc) else 'Model output failed schema/citation validation') if isinstance(exc,ValueError) else 'Service unavailable or timed out; check local configuration and retry')
            if scope_error:j.error='The selected material moved outside this project. Review project links before retrying.'
            j.updated_at=utcnow()
            if job['kind']=='answer':update_record(s,get_record(s,job['payload']['message_id']),{'generation_state':j.state})
            if job['kind']=='draft':update_record(s,get_record(s,job['payload']['draft_id']),{'processing_state':j.state})
            if job['kind']=='classify':update_record(s,get_record(s,job['payload']['item_id']),{'processing_state':j.state})
    return True
