from app.prompts import PROMPT_VERSION
import hashlib,json,re
from urllib.parse import urlsplit,urlunsplit
from sqlalchemy import select,text,delete
from app.models import Record,Revision,Link,Job,Idempotency,utcnow
from app.config import settings

KINDS={'paper','repo','opportunity','product','idea','note'}
def digest(v):
    return hashlib.sha256((v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))).encode('utf-8')).hexdigest()
def record_dict(r): return {'id':r.id,'type':r.type,'created_at':r.created_at,'updated_at':r.updated_at,**r.data}
def get_record(s,id,type=None):
    r=s.get(Record,id)
    if not r or (type and r.type!=type): raise ValueError('Record not found')
    return r

def sync_links(s,r):
    s.flush(); s.execute(delete(Link).where(Link.owner_id==r.id))
    refs={}
    for key in ('project_id','item_id','thread_id','action_id','source_version_id','parent_item_id','discovery_lead_id','lead_id','experiment_id','replaces_id','session_id','unit_id','attachment_id'):
        if r.data.get(key):refs[key]=[r.data[key]]
    for key in ('project_ids','item_ids','selected_record_ids','initial_ids'):
        if r.data.get(key): refs[key]=r.data[key]
    for key,ids in refs.items():
        for target in set(ids):
            get_record(s,target)
            s.add(Link(owner_id=r.id,target_id=target,relation=key))

def index_item(s,r):
    if r.type!='item':return
    s.execute(text('DELETE FROM item_fts WHERE id=:id'),{'id':r.id})
    body='\n'.join(str(r.data.get(k,'') or '') for k in ('original_text','user_note','capture_instruction','corrected_text','original_url','summary','tags'))
    sources=s.scalars(select(Record).where(Record.type=='source')).all()
    body+='\n'+'\n'.join(x.data.get('text','') for x in sources if x.data.get('item_id')==r.id)
    s.execute(text('INSERT INTO item_fts(id,title,body) VALUES (:id,:title,:body)'),{'id':r.id,'title':r.data.get('title',''),'body':body})

def create_record(s,type,data,id=None):
    r=Record(type=type,data=dict(data),**({'id':id} if id else {}));s.add(r);s.flush();sync_links(s,r);index_item(s,r);return r

def update_record(s,r,changes):
    revision=int(r.data.get('revision',1))
    s.add(Revision(record_id=r.id,revision=revision,data=dict(r.data)))
    r.data={**r.data,**changes,'revision':revision+1};r.updated_at=utcnow();sync_links(s,r);index_item(s,r);return r

def enqueue(s,kind,payload,key):
    old=s.scalar(select(Job).where(Job.idempotency_key==key))
    if old:return old
    j=Job(kind=kind,payload=payload,idempotency_key=key);s.add(j);s.flush();return j

def add_source(s,item_id,text_value,coverage,url=None):
    h=digest({'text':text_value,'coverage':coverage,'url':url})
    for r in s.scalars(select(Record).where(Record.type=='source')).all():
        if r.data.get('item_id')==item_id and r.data.get('hash')==h:return r
    paragraphs=[{'id':f'p{i+1}','text':p} for i,p in enumerate(re.split(r'\n\s*\n',text_value)) if p.strip()]
    r=create_record(s,'source',{'item_id':item_id,'text':text_value,'coverage':coverage,'url':url,'hash':h,'paragraphs':paragraphs,'obtained_at':utcnow()})
    index_item(s,get_record(s,item_id,'item'));return r

def normalized_url(url):
    if not url:return ''
    x=urlsplit(url)
    if x.scheme not in ('http','https') or not x.hostname or x.username or x.password:raise ValueError('Use an http(s) URL without credentials')
    return urlunsplit((x.scheme.lower(),x.netloc.lower(),x.path or '/',x.query,''))

def create_item(s,data,idempotency_key=None):
    data=dict(data);original=data.get('original_text','');url=data.get('original_url') or ''
    h=digest(data)
    if not isinstance(original,str) or len(original.encode('utf-8'))>2_000_000:raise ValueError('Original text must be UTF-8 text up to 2 MB')
    from app.services.url_capture import urls_for_item,ensure_targets
    captured_urls,urls_truncated=urls_for_item(data)
    if not url and captured_urls:url=captured_urls[0]
    if not original and not url and not data.get('attachments') and not data.get('allow_empty'):raise ValueError('Provide text, URL, or attachment')
    norm=normalized_url(url)
    if idempotency_key:
        old=s.get(Idempotency,'item:'+idempotency_key)
        if old:
            if old.input_hash!=h:raise ValueError('Idempotency key reused with different content')
            return get_record(s,old.record_id,'item')
    kind=data.get('kind','note')
    if kind not in KINDS:raise ValueError('Unsupported item kind')
    data={**data,'kind':kind,'original_text':original,'original_url':url,'normalized_url':norm,'content_hash':digest(original),'captured_at':data.get('captured_at',utcnow()),'title':data.get('title') or (original[:90] if original else url or 'Attachment capture'),'user_note':data.get('user_note',''),'capture_instruction':data.get('capture_instruction',''),'content_coverage':data.get('content_coverage') or ('user_provided_excerpt' if original else 'unavailable'),'processing_state':'queued' if url or settings.llm_mode=='ollama' else 'ai_disabled','project_ids':data.get('project_ids',[]),'revision':1}
    data['urls']=data.get('urls',captured_urls);data['urls_truncated']=urls_truncated
    instruction=data.get('capture_instruction','')
    matched=[]
    for project in s.scalars(select(Record).where(Record.type=='project')).all():
        title=project.data.get('title','')
        pattern=r'(?:^|[，,。;；\n])\s*(?:please\s+)?(?:放进|归档到|加入|file in\s+|add to\s+)\s*'+re.escape(title)+r'(?:$|[，,。;；\s])'
        if title and re.search(pattern,instruction,re.I):matched.append(project.id)
    data['project_ids']=list(dict.fromkeys(data.get('project_ids',[])+matched))
    data['filing_state']='matched_explicit_project' if matched else 'instruction_saved_for_review' if instruction else 'no_instruction'
    r=create_record(s,'item',data)
    if original:add_source(s,r.id,original,data['content_coverage'],url or None)
    if url:ensure_targets(s,r,queue=True)
    elif settings.llm_mode=='ollama':enqueue(s,'classify',{'item_id':r.id},f'classify:{r.id}:{h}:{PROMPT_VERSION}')
    if idempotency_key:s.add(Idempotency(key='item:'+idempotency_key,input_hash=h,record_id=r.id))
    return r

def all_records(s,type):return [record_dict(r) for r in s.scalars(select(Record).where(Record.type==type).order_by(Record.created_at.desc())).all()]
def related(s,type,key,value):return [r for r in all_records(s,type) if r.get(key)==value or isinstance(r.get(key),list) and value in r[key]]
def profile(s):
    r=s.scalar(select(Record).where(Record.type=='profile'))
    if not r:r=create_record(s,'profile',{'goals':'','values':'','constraints':'','interests':'AI safety, evals, AI control, MLE, technical products','time_budget':15,'timezone':settings.user_timezone,'focus_limit':2,'revision':1})
    return r
