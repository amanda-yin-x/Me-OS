from app.prompts import PROMPT_VERSION
import json,secrets,hmac,hashlib,time,os
from pathlib import Path
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from fastapi import FastAPI,Request,Depends,HTTPException,UploadFile,File,Form,Header
from fastapi.responses import JSONResponse,HTMLResponse,FileResponse,Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBasic,HTTPBasicCredentials
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select,text,func
from sqlalchemy.exc import IntegrityError
from app.config import settings
from app.db import SessionLocal,init_db,begin_write,postgres,store_original,search_ids
from app.models import Record,Revision,Receipt,Job,FileBlob,utcnow,uid
from app.schemas import *
from app.services.core import *
from app.services.jobs import job_dict,answer_context,check_thread_scope

security=HTTPBasic(auto_error=False)
def password():
    if settings.app_password:return settings.app_password
    p=settings.data_dir/'app-password.txt'
    if not p.exists():
        p.parent.mkdir(parents=True,exist_ok=True)
        try:
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(24))
        except FileExistsError:pass
    return p.read_text().strip()
def authenticate(request:Request,credentials:HTTPBasicCredentials|None=Depends(security)):
    if request.method=='GET' and request.url.path=='/healthz':return
    if request.method=='POST' and request.url.path=='/api/inbox':return  # scoped Bearer check in quick_capture
    if settings.app_auth_disabled:return
    if not credentials or not hmac.compare_digest(credentials.username.encode(),settings.app_username.encode()) or not hmac.compare_digest(credentials.password.encode(),password().encode()):raise HTTPException(401,'Authentication required',headers={'WWW-Authenticate':'Basic realm="Amanda Workspace"'})
@asynccontextmanager
async def lifespan(app):
    init_db()
    if not settings.app_auth_disabled:password()
    with SessionLocal.begin() as s:profile(s)
    if settings.hosted:
        from app.services.runtime import hosted_runner
        with hosted_runner():
            yield
    else:
        yield
app=FastAPI(title='Amanda · Career Workspace',version='0.3.0',docs_url=None if settings.hosted else '/docs',redoc_url=None if settings.hosted else '/redoc',openapi_url=None if settings.hosted else '/openapi.json',lifespan=lifespan,dependencies=[Depends(authenticate)])
app.mount('/static',StaticFiles(directory=Path(__file__).parent/'static'),name='static')
templates=Jinja2Templates(directory=Path(__file__).parent/'templates')
@app.middleware('http')
async def guard(request,call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin')
        if origin and urlsplit(origin).netloc!=request.headers.get('host'):
            return JSONResponse({'error':{'code':'origin_rejected','message':'Cross-origin writes are not allowed'}},status_code=403)
        length=request.headers.get('content-length')
        if length and not length.isdigit():return JSONResponse({'error':{'code':'invalid_input','message':'Content-Length must be a nonnegative integer'}},status_code=400)
        if length and int(length)>27_000_000:return JSONResponse({'error':{'code':'too_large','message':'Request too large'}},status_code=413)
    response=await call_next(request)
    if settings.hosted and request.method in ('POST','PATCH','PUT') and response.status_code<300:
        from app.services.runtime import wake
        wake.set()
    response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='no-referrer';response.headers['X-Frame-Options']='DENY';response.headers['Cache-Control']='no-store'
    return response
@app.exception_handler(HTTPException)
async def http_error(request,exc):return JSONResponse({'error':{'code':str(exc.status_code),'message':str(exc.detail)}},status_code=exc.status_code,headers=exc.headers)
@app.exception_handler(RequestValidationError)
async def input_error(request,exc):return JSONResponse({'error':{'code':'invalid_input','message':'; '.join('.'.join(map(str,e['loc']))+': '+e['msg'] for e in exc.errors())}},status_code=422)
@app.exception_handler(ValueError)
async def value_error(request,exc):
    message=str(exc);code=404 if message=='Record not found' else 409 if 'already imported' in message or 'reused' in message or 'revision' in message.lower() else 422
    return JSONResponse({'error':{'code':'invalid_input','message':message}},status_code=code)
@app.exception_handler(IntegrityError)
async def conflict(request,exc):return JSONResponse({'error':{'code':'conflict','message':'Concurrent or duplicate write; retry with the same idempotency key'}},status_code=409)
@app.exception_handler(Exception)
async def internal(request,exc):return JSONResponse({'error':{'code':'internal','message':'Operation could not be completed; original saved records are retained'}},status_code=500)

def db(request:Request):
    with SessionLocal.begin() as s:
        if request.method not in ('GET','HEAD','OPTIONS'):begin_write(s)
        yield s

@app.get('/healthz')
def health():
    return {'status':'ok'}

from app.services import deadlines, discovery, evidence, planning, quick_capture, review, transcription
for service in (deadlines, discovery, evidence, planning, quick_capture, review, transcription):
    app.include_router(service.router(db))

def ensure_refs(s,data):
    for k,t in [('project_id','project'),('item_id','item'),('thread_id','thread'),('action_id','action')]:
        if data.get(k):get_record(s,data[k],t)

def page(request,name,id=''):
    return templates.TemplateResponse(request=request,name='shell.html',context={'page':name,'record_id':id,'llm_mode':settings.llm_mode,'model':settings.ollama_model})
@app.get('/',response_class=HTMLResponse)
def home(request:Request):return page(request,'today')
@app.get('/library',response_class=HTMLResponse)
def library(request:Request):return page(request,'library')
@app.get('/projects',response_class=HTMLResponse)
def projects_page(request:Request):return page(request,'projects')
@app.get('/settings',response_class=HTMLResponse)
def settings_page(request:Request):return page(request,'settings')
@app.get('/items/{id}',response_class=HTMLResponse)
def item_page(request:Request,id:str):return page(request,'item',id)
@app.get('/projects/{id}',response_class=HTMLResponse)
def project_page(request:Request,id:str):return page(request,'project',id)
@app.get('/threads/{id}',response_class=HTMLResponse)
def thread_page(request:Request,id:str):return page(request,'thread',id)
@app.get('/api/status')
def status(s=Depends(db,scope='function')):
    jobs=dict(s.execute(select(Job.state,func.count()).group_by(Job.state)).all())
    inbox={}
    status_path=settings.data_dir/'inbox-status.json'
    if status_path.is_file():
        try:
            inbox=json.loads(status_path.read_text(encoding='utf-8'))
            if not isinstance(inbox,dict):inbox={'error':'Importer status is not readable; next scan will refresh it'}
        except (OSError,ValueError):inbox={'error':'Importer status is not readable; next scan will refresh it'}
    return {'hosted':settings.hosted,'llm_mode':settings.llm_mode,'model':settings.ollama_model,'inbox_configured':bool(settings.capture_inbox_dir),'inbox':inbox,'karakeep_configured':bool(settings.karakeep_base_url and settings.karakeep_api_key),'jobs':jobs}
@app.get('/api/profile')
def get_profile(s=Depends(db,scope='function')):return record_dict(profile(s))
@app.patch('/api/profile')
def patch_profile(data:ProfilePatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    p=profile(s)
    if data.get('revision')!=p.data['revision']:raise ValueError('Profile revision conflict; reload before saving')
    allowed={'revision','goals','values','constraints','interests','time_budget','timezone','focus_limit','review'}
    if set(data)-allowed:raise ValueError('Unsupported profile field')
    if 'time_budget' in data and (not isinstance(data['time_budget'],int) or not 0<=data['time_budget']<=10080):raise ValueError('Invalid time budget')
    if 'focus_limit' in data and (not isinstance(data['focus_limit'],int) or not 1<=data['focus_limit']<=20):raise ValueError('Focus limit must be 1–20')
    from zoneinfo import ZoneInfo
    if 'timezone' in data:
        try:ZoneInfo(data['timezone'])
        except Exception:raise ValueError('Unknown timezone')
    return record_dict(update_record(s,p,{k:v for k,v in data.items() if k!='revision'}))
@app.get('/api/projects')
def list_projects(s=Depends(db,scope='function')):
    rows=all_records(s,'project');return {'items':rows,'total':len(rows)}
@app.post('/api/projects')
def new_project(data:ProjectInput,s=Depends(db,scope='function')):return record_dict(create_record(s,'project',data.model_dump()))
@app.patch('/api/projects/{id}')
def patch_project(id:str,data:ProjectPatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    p=get_record(s,id,'project')
    merged=ProjectInput.model_validate({**{k:v for k,v in p.data.items() if k in ProjectInput.model_fields},**data})
    return record_dict(update_record(s,p,merged.model_dump()))
@app.get('/api/projects/{id}')
def get_project(id:str,s=Depends(db,scope='function')):
    p=record_dict(get_record(s,id,'project'))
    return {**p,'open_questions':[m for m in related(s,'message','project_id',id) if m.get('question_state') in ('open','discussed')],'items':related(s,'item','project_ids',id),**{t+'s':related(s,t,'project_id',id) for t in ('thread','action','outcome','draft')}}
@app.post('/api/items')
def new_item(data:ItemInput,idempotency_key:str|None=Header(default=None),s=Depends(db,scope='function')):
    return record_dict(create_item(s,data.model_dump(),idempotency_key))
@app.get('/api/items')
def list_items(q:str='',kind:str='',page:int=1,page_size:int=24,s=Depends(db,scope='function')):
    if page<1 or not 1<=page_size<=100:raise ValueError('Invalid pagination')
    rows=all_records(s,'item')
    if kind:rows=[r for r in rows if r.get('kind')==kind]
    if q:
        # FTS handles word search; literal fallback supports Chinese substring and URLs.
        tokens=re.findall(r'\w+',q)
        ids=set()
        if tokens:
            ids=search_ids(s,tokens)
        rows=[r for r in rows if r['id'] in ids or q.casefold() in json.dumps(r,ensure_ascii=False).casefold()]
    return {'items':rows[(page-1)*page_size:page*page_size],'total':len(rows),'page':page,'page_size':page_size}
@app.get('/api/items/{id}')
def get_item(id:str,s=Depends(db,scope='function')):
    item=record_dict(get_record(s,id,'item'))
    from app.services.url_capture import public_targets
    item['url_sources']=public_targets(s,id)
    threads=related(s,'thread','item_ids',id)
    return {**item,'source_versions':related(s,'source','item_id',id),'attachments':related(s,'attachment','item_id',id),'threads':threads,'actions':related(s,'action','item_id',id),'outcomes':related(s,'outcome','item_id',id),'revisions':revisions(id,s),'jobs':[job_dict(j) for j in s.scalars(select(Job)).all() if j.payload.get('item_id')==id]}
@app.patch('/api/items/{id}')
def patch_item(id:str,data:ItemPatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    item=get_record(s,id,'item');allowed={'title','kind','user_note','project_ids','opportunity','corrected_text','saved_only'}
    if set(data)-allowed:raise ValueError('Original content is immutable; use corrected_text to record a revision')
    if 'kind' in data and data['kind'] not in KINDS:raise ValueError('Unsupported item kind')
    for project_id in data.get('project_ids',[]):get_record(s,project_id,'project')
    if 'opportunity' in data:
        opp=data['opportunity'];keys={'organizer','official_url','deadline','timezone','eligibility','funding','last_verified_at','evidence'}
        if not isinstance(opp,dict) or set(opp)-keys:raise ValueError('Unsupported opportunity field')
        if opp.get('last_verified_at') and not opp.get('evidence'):raise ValueError('Verification requires official evidence supplied by you')
        if opp.get('official_url'):normalized_url(opp['official_url'])
    if data.get('corrected_text'):
        add_source(s,id,data['corrected_text'],'user_correction',item.data.get('original_url') or None)
    return record_dict(update_record(s,item,data))
@app.post('/api/items/{id}/retry')
def retry_item(id:str,s=Depends(db,scope='function')):
    item=get_record(s,id,'item');kind='retrieve' if item.data.get('original_url') else 'classify'
    if kind=='retrieve':
        from app.services.url_capture import retry_target
        return job_dict(retry_target(s,item))
    if kind=='classify' and settings.llm_mode=='disabled':raise ValueError('AI is disabled; configure Ollama before retrying')
    j=enqueue(s,kind,{'item_id':id},f'{kind}:{id}:{uid()}:{PROMPT_VERSION}');update_record(s,item,{'processing_state':'queued'});return job_dict(j)
@app.post('/api/items/{id}/urls/{url_id}/retry')
def retry_item_url(id:str,url_id:str,s=Depends(db,scope='function')):
    from app.services.url_capture import retry_target
    return job_dict(retry_target(s,get_record(s,id,'item'),url_id))
@app.post('/api/items/{id}/attachments')
async def upload(id:str,file:UploadFile=File(...),s=Depends(db,scope='function')):
    from app.services.captures import ALLOWED_SUFFIXES
    get_record(s,id,'item');raw=await file.read(25*1024*1024+1)
    if len(raw)>25*1024*1024:raise ValueError('Attachment exceeds 25 MiB')
    mime=file.content_type or 'application/octet-stream'
    if Path(file.filename or '').suffix.lower() not in ALLOWED_SUFFIXES:raise ValueError('Unsupported attachment type')
    filename=Path(file.filename or 'attachment').name
    sha=hashlib.sha256(raw).hexdigest()
    existing=next((a for a in related(s,'attachment','item_id',id) if a.get('sha256')==sha and a.get('filename')==filename),None)
    if existing:return existing
    attachment_id=uid();relative=Path('attachments')/id/(attachment_id+Path(filename).suffix.lower())
    path=settings.data_dir/relative
    store_original(s,path,raw)
    r=create_record(s,'attachment',{'item_id':id,'path':str(relative),'filename':filename,'mime':mime,'size':len(raw),'sha256':sha,'parse_state':'saved_unparsed'})
    return record_dict(r)
@app.get('/api/attachments/{id}')
def attachment(id:str,s=Depends(db,scope='function')):
    r=get_record(s,id,'attachment');path=(settings.data_dir/r.data['path']).resolve()
    if postgres:
        from urllib.parse import quote
        blob=s.get(FileBlob,r.data['path'])
        if blob is None:raise ValueError('Attachment not available')
        return Response(blob.contents,media_type='application/octet-stream',headers={
            'Content-Disposition': "attachment; filename*=UTF-8''"+quote(r.data['filename'],safe='')})
    if not path.is_relative_to(settings.data_dir.resolve()) or not path.is_file():raise ValueError('Attachment not available locally')
    return FileResponse(path,media_type=r.data['mime'],filename=r.data['filename'])
@app.post('/api/captures')
async def capture(request:Request):
    import asyncio
    from starlette.concurrency import run_in_threadpool
    from app.services.captures import ingest_capture
    buffer=bytearray()
    try:
        async with asyncio.timeout(30):
            async for chunk in request.stream():
                if len(buffer)+len(chunk)>2_000_000:raise ValueError('Capture JSON exceeds 2 MB')
                buffer.extend(chunk)
    except TimeoutError:raise HTTPException(408,'Capture upload timed out. Retry the original package.')
    raw=bytes(buffer)
    try:payload=json.loads(raw)
    except (ValueError,UnicodeDecodeError):raise ValueError('Malformed capture JSON')
    def save_capture():
        with SessionLocal.begin() as s:
            begin_write(s)
            return ingest_capture(s,payload,source_transport='api',raw_bytes=raw)
    return await run_in_threadpool(save_capture)
@app.get('/api/captures/{id}')
def get_capture(id:str,s=Depends(db,scope='function')):
    from app.services.captures import receipt_dict
    r=s.get(Receipt,id)
    if not r:raise HTTPException(404,'Mac has not imported this capture')
    return receipt_dict(r)|{'processing_state':get_record(s,r.imported_item_id,'item').data.get('processing_state')}
@app.get('/api/sources/{id}')
def source(id:str,s=Depends(db,scope='function')):return record_dict(get_record(s,id,'source'))
@app.get('/api/threads')
def list_threads(s=Depends(db,scope='function')):
    rows=all_records(s,'thread');return {'items':rows,'total':len(rows)}
@app.post('/api/threads')
def new_thread(data:ThreadInput,s=Depends(db,scope='function')):
    d=data.model_dump();ensure_refs(s,d)
    evidence.validate_project_records(s,d['project_id'],d['item_ids'],('item',),allow_unassigned_items=True)
    return record_dict(create_record(s,'thread',d))
@app.get('/api/threads/{id}')
def get_thread(id:str,s=Depends(db,scope='function')):
    return {**record_dict(get_record(s,id,'thread')),'messages':list(reversed(related(s,'message','thread_id',id))),'actions':related(s,'action','thread_id',id),'jobs':[job_dict(j) for j in s.scalars(select(Job)).all() if j.payload.get('message_id') in {m['id'] for m in related(s,'message','thread_id',id)}]}
@app.post('/api/threads/{id}/messages')
def new_message(id:str,data:MessageInput,s=Depends(db,scope='function')):
    thread=get_record(s,id,'thread');d=data.model_dump();state='ai_disabled' if settings.llm_mode=='disabled' else 'queued'
    msg=create_record(s,'message',{**d,'thread_id':id,'project_id':thread.data.get('project_id'),'question_state':'open' if d['role']=='user' else None,'citations':[],'generation_state':state if d['role']=='user' else 'external','understanding':d.get('user_understanding','')})
    if d['role']=='user' and settings.llm_mode=='ollama':enqueue(s,'answer',{'message_id':msg.id},f'answer:{msg.id}:{PROMPT_VERSION}')
    update_record(s,thread,{'last_message_at':utcnow()});return record_dict(msg)
@app.patch('/api/messages/{id}')
def patch_message(id:str,data:MessagePatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    msg=get_record(s,id,'message')
    if set(data)-{'question_state','basis','understanding','remaining_questions'}:raise ValueError('Unsupported message change')
    state=data.get('question_state')
    if state and (msg.data['role']!='user' or state not in ('open','discussed','checked','parked')):raise ValueError('Invalid question state')
    if state=='checked' and not (data.get('basis') or msg.data.get('basis') or '').strip():raise ValueError('A checked question needs your explanation, experiment, artifact, or judgment basis')
    return record_dict(update_record(s,msg,data))
@app.get('/api/threads/{id}/context')
def context_pack(id:str,s=Depends(db,scope='function')):
    thread=get_record(s,id,'thread')
    check_thread_scope(s,thread)
    pieces=['# Selected learning context',json.dumps(record_dict(thread),ensure_ascii=False,indent=2)]
    if thread.data.get('project_id'):pieces+=['## Project',json.dumps(record_dict(get_record(s,thread.data['project_id'],'project')),ensure_ascii=False,indent=2)]
    for item in thread.data.get('item_ids',[]):
        pieces+=['## Selected source',json.dumps(record_dict(get_record(s,item,'item')),ensure_ascii=False,indent=2)]
        pieces += [json.dumps(v,ensure_ascii=False,indent=2) for v in related(s,'source','item_id',item)]
    pieces+=['## Conversation']+[m['role']+': '+m['body'] for m in reversed(related(s,'message','thread_id',id))]
    return Response('\n\n'.join(pieces),media_type='text/markdown; charset=utf-8',headers={'Content-Disposition':'attachment; filename="context-pack.md"'})
@app.get('/api/actions')
def list_actions(s=Depends(db,scope='function')):
    rows=all_records(s,'action');return {'items':rows,'total':len(rows)}
@app.post('/api/actions')
def new_action(data:ActionInput,s=Depends(db,scope='function')):
    d=data.model_dump();ensure_refs(s,d);return record_dict(create_record(s,'action',d))
@app.patch('/api/actions/{id}')
def patch_action(id:str,data:ActionPatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    r=get_record(s,id,'action')
    if set(data)-{'state','description','minutes','done_condition'}:raise ValueError('Unsupported action change')
    transitions={'proposed':{'accepted','dropped'},'accepted':{'done','paused','dropped'},'paused':{'accepted','dropped'},'done':set(),'dropped':set()}
    if 'state' in data and data['state']!=r.data['state'] and data['state'] not in transitions[r.data['state']]:raise ValueError('Invalid action state transition')
    if 'minutes' in data and (not isinstance(data['minutes'],int) or not 1<=data['minutes']<=480):raise ValueError('Minutes must be 1–480')
    for key in ('description','done_condition'):
        if key in data and not str(data[key]).strip():raise ValueError('Action and completion condition cannot be empty')
    return record_dict(update_record(s,r,data))
@app.get('/api/outcomes')
def list_outcomes(s=Depends(db,scope='function')):
    rows=all_records(s,'outcome');return {'items':rows,'total':len(rows)}
@app.post('/api/outcomes')
def new_outcome(data:OutcomeInput,s=Depends(db,scope='function')):
    d=data.model_dump();ensure_refs(s,d)
    if d.get('artifact_url'):normalized_url(d['artifact_url'])
    return record_dict(create_record(s,'outcome',d))
@app.get('/api/records')
def selectable(project_id:str='',page:int=1,page_size:int=100,q:str='',s=Depends(db,scope='function')):
    from app.services.evidence import record_page
    return record_page(s,project_id,page,page_size,q)
@app.post('/api/drafts')
def new_draft(data:DraftInput,s=Depends(db,scope='function')):
    from app.services.evidence import validate_project_records
    d=data.model_dump();get_record(s,d['project_id'],'project')
    validate_project_records(s,d['project_id'],d['selected_record_ids'])
    for rid in d['selected_record_ids']:
        if get_record(s,rid).type not in ('item','message','action','outcome'):raise ValueError('Unsupported draft record')
    manual=d['body'] is not None
    d.update({'body':d['body'] or '','state':'draft','revision':1,'citations':[],'processing_state':'manual' if manual else 'queued' if settings.llm_mode=='ollama' else 'ai_disabled','metadata':{'origin':'user' if manual else 'ai_pending'}})
    r=create_record(s,'draft',d)
    if not manual and settings.llm_mode=='ollama':enqueue(s,'draft',{'draft_id':r.id},f'draft:{r.id}:{PROMPT_VERSION}')
    return record_dict(r)
@app.get('/api/drafts')
def list_drafts(s=Depends(db,scope='function')):
    rows=all_records(s,'draft');return {'items':rows,'total':len(rows)}
@app.get('/api/drafts/{id}')
def get_draft(id:str,s=Depends(db,scope='function')):return record_dict(get_record(s,id,'draft'))|{'versions':[{'revision':get_record(s,id,'draft').data.get('revision',1),'data':get_record(s,id,'draft').data,'created_at':get_record(s,id,'draft').updated_at}]+revisions(id,s)}
@app.patch('/api/drafts/{id}')
def patch_draft(id:str,data:DraftPatch,s=Depends(db,scope='function')):
    data=data.model_dump(exclude_unset=True)
    r=get_record(s,id,'draft')
    if set(data)-{'body','public_url'}:raise ValueError('Unsupported draft change')
    if data.get('public_url'):normalized_url(data['public_url'])
    if 'body' in data:
        data={**data,'state':'draft','processing_state':'manual'}
        for job in s.scalars(select(Job).where(Job.kind=='draft',Job.state.in_(['queued','retry_wait','running']))):
            if job.payload.get('draft_id')==id:
                job.state='failed';job.lease_token=None;job.lease_until=None;job.error='Draft edited by you; generation cancelled to preserve your edit'
    return record_dict(update_record(s,r,data))
@app.get('/api/drafts/{id}/export')
def export_draft(id:str,s=Depends(db,scope='function')):
    r=get_record(s,id,'draft');d=r.data
    body='# '+d['format'].capitalize()+' draft\n\n'+d['body']+'\n'
    if d.get('uncertainties'):
        body+='\n## Uncertainties and questions to verify\n\n'+'\n'.join('- '+uncertainty.replace('\n','\n  ') for uncertainty in d['uncertainties'])+'\n'
    if d.get('citations'):body+='\n## Source citations\n'+json.dumps(d['citations'],ensure_ascii=False,indent=2)+'\n'
    body+='\n---\nSelected records: '+', '.join(d['selected_record_ids'])+'\n\nExported for manual review; not published.\n'
    update_record(s,r,{'state':'exported'});return Response(body,media_type='text/markdown; charset=utf-8',headers={'Content-Disposition':'attachment; filename="sharing-draft.md"'})
@app.post('/api/feedback')
def new_feedback(data:FeedbackInput,s=Depends(db,scope='function')):
    d=data.model_dump();get_record(s,d['target_id']);return record_dict(create_record(s,'feedback',d))
@app.get('/api/today')
def today(s=Depends(db,scope='function')):
    p=profile(s);projects=all_records(s,'project');rank={r['id']:r.get('focus_rank',0) for r in projects if r.get('status')=='active' and r.get('focus_rank',0)>0}
    focus_ids=set(sorted(rank,key=rank.get)[:p.data.get('focus_limit',2)])
    threads=all_records(s,'thread');threads.sort(key=lambda t:t.get('last_message_at',t['updated_at']),reverse=True)
    if threads:
        messages=related(s,'message','thread_id',threads[0]['id'])
        questions=[m for m in messages if m.get('role')=='user']
        threads[0]['last_question']=questions[0]['body'] if questions else ''
        threads[0]['open_questions']=[m for m in questions if m.get('question_state') in ('open','discussed')][:4]
    actions=[r for r in all_records(s,'action') if r['state']=='accepted'];actions.sort(key=lambda r:(r.get('project_id') not in focus_ids,r['created_at']))
    feedback=all_records(s,'feedback');latest={}
    for f in feedback:latest.setdefault(f['target_id'],f)
    candidates=[];seen=set()
    items=all_records(s,'item');items.sort(key=lambda r:(not bool(set(r.get('project_ids',[]))&focus_ids),not bool(r.get('project_ids')),r.get('kind') not in ('product','idea')))
    for r in items:
        f=latest.get(r['id']);hidden=f and f['value'] in ('not_relevant','less_like_this')
        if f and f['value']=='not_now':
            from datetime import datetime,timezone,timedelta
            hidden=datetime.fromisoformat(f['created_at'])>datetime.now(timezone.utc)-timedelta(days=7)
        if r.get('saved_only') or hidden:continue
        key=r.get('external_id') or r.get('normalized_url') or r['id']
        if key in seen:continue
        seen.add(key);r['reason']='Related to your current focus' if set(r.get('project_ids',[]))&focus_ids else 'Connected to a project' if r.get('project_ids') else 'Optional product / idea exploration' if r.get('kind') in ('product','idea') else 'Saved in your library; available when useful'
        candidates.append(r)
    candidates=planning.rank_unlocked(s,candidates)
    candidates.sort(key=lambda r:not bool(set(r.get('project_ids',[]))&focus_ids))
    # Keep the latest unexposed exploration available without reranking an accepted action.
    free=[r for r in candidates if r.get('kind') in ('product','idea') and not set(r.get('project_ids',[]))&focus_ids]
    exploration=max(free,key=lambda r:(r['ranking']['features']['novelty'],r['created_at']),default=None)
    candidates=candidates[:3]
    if exploration and exploration not in candidates:
        candidates=candidates[:2]+[exploration]
    return {'continue_thread':threads[0] if threads else None,'next_action':actions[0] if actions else None,'candidates':candidates,'recent_outcomes':all_records(s,'outcome')[:3],'projects':sorted([r for r in projects if r['id'] in focus_ids],key=lambda r:r['focus_rank']),'review':p.data.get('review',{})}
@app.post('/api/imports/karakeep')
def import_karakeep(s=Depends(db,scope='function')):
    if not settings.karakeep_base_url or not settings.karakeep_api_key:raise ValueError('Configure KARAKEEP_BASE_URL and KARAKEEP_API_KEY first; local captures remain available')
    return job_dict(enqueue(s,'karakeep_import',{},f'karakeep:{uid()}:{PROMPT_VERSION}'))
@app.get('/api/jobs')
def jobs(s=Depends(db,scope='function')):
    rows=[job_dict(j) for j in s.scalars(select(Job).order_by(Job.created_at.desc()).limit(100))];return {'items':rows,'total':len(rows)}
@app.get('/api/jobs/{id}')
def get_job(id:str,s=Depends(db,scope='function')):
    j=s.get(Job,id)
    if not j:raise HTTPException(404,'Job not found')
    return job_dict(j)
@app.post('/api/jobs/{id}/retry')
def retry_job(id:str,s=Depends(db,scope='function')):
    j=s.get(Job,id)
    if not j:raise HTTPException(404,'Job not found')
    if j.state not in ('failed','retry_wait'):raise ValueError('Only failed or waiting jobs can be retried')
    if j.kind in ('answer','classify','draft','review') and settings.llm_mode=='disabled':raise ValueError('AI is disabled; configure Ollama first')
    if j.kind=='draft' and get_record(s,j.payload['draft_id'],'draft').data.get('processing_state')=='manual':raise ValueError('This draft has your edits. Create a new draft to generate another version safely')
    j.state='queued';j.attempts=0;j.next_run_at=0;j.error=None;return job_dict(j)
@app.get('/api/revisions/{record_id}')
def revisions(record_id:str,s=Depends(db,scope='function')):
    return [{'id':r.id,'revision':r.revision,'data':r.data,'created_at':r.created_at} for r in s.scalars(select(Revision).where(Revision.record_id==record_id).order_by(Revision.revision.desc())).all()]
@app.get('/api/export')
def export(format:str='json',s=Depends(db,scope='function')):
    records=[record_dict(r) for r in s.scalars(select(Record).where(Record.type!='capture_token')).all()]
    payload={'schema_version':'0.2','exported_at':utcnow(),'records':records,'revisions':[{'id':r.id,'record_id':r.record_id,'revision':r.revision,'data':r.data,'created_at':r.created_at} for r in s.scalars(select(Revision))],'receipts':[{c.name:getattr(r,c.name) for c in Receipt.__table__.columns} for r in s.scalars(select(Receipt))],'jobs':[job_dict(j) for j in s.scalars(select(Job))],'note':'Use a PostgreSQL dump for all originals.' if postgres else 'Use a full backup to include original files.'}
    if format=='markdown':body='# Workspace export\n\n'+'\n\n'.join('## '+r['type']+' · '+r['id']+'\n\n'+json.dumps(r,ensure_ascii=False,indent=2) for r in records);ext='md';mime='text/markdown'
    else:body=json.dumps(payload,ensure_ascii=False,indent=2);ext='json';mime='application/json'
    return Response(body,media_type=mime,headers={'Content-Disposition':f'attachment; filename="workspace-export.{ext}"'})

@app.post('/api/items/upload')
async def upload_capture(file:UploadFile=File(...),original_text:str=Form(''),original_url:str=Form(''),user_note:str=Form(''),capture_instruction:str=Form(''),title:str=Form(''),kind:str=Form('note'),idempotency_key:str|None=Header(default=None),s=Depends(db,scope='function')):
    from app.services.captures import ALLOWED_SUFFIXES,MAX_ATTACHMENT
    if Path(file.filename or '').suffix.lower() not in ALLOWED_SUFFIXES:raise ValueError('Unsupported attachment type')
    raw=await file.read(MAX_ATTACHMENT+1)
    if len(raw)>MAX_ATTACHMENT:raise ValueError('Attachment exceeds 25 MiB')
    sha=hashlib.sha256(raw).hexdigest()
    data=ItemInput(original_text=original_text,original_url=original_url,user_note=user_note,capture_instruction=capture_instruction,title=title,kind=kind).model_dump()
    data.update(allow_empty=True,upload_hash=sha,attachment_status='saved_unparsed')
    item=create_item(s,data,idempotency_key)
    old=[a for a in related(s,'attachment','item_id',item.id) if a.get('sha256')==sha]
    if not old:
        filename=Path(file.filename or 'attachment').name
        relative=Path('attachments')/item.id/(sha+Path(filename).suffix.lower())
        path=settings.data_dir/relative;path.parent.mkdir(parents=True,exist_ok=True)
        store_original(s,path,raw)
        create_record(s,'attachment',{'item_id':item.id,'path':str(relative),'filename':filename,'mime':file.content_type or 'application/octet-stream','size':len(raw),'sha256':sha,'processing_state':'saved_unparsed'})
    return record_dict(item)
