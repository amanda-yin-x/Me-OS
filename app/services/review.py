"""Compare two independently selected sources, keeping each review context separate."""
from datetime import datetime, timezone
from time import monotonic
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, begin_write
from app.models import Record, Job, utcnow
from app.services.core import create_record, get_record, record_dict, digest, update_record, enqueue, related
from app.services.evidence import validate_project_records
from app.services.jobs import validate_citations
from app.adapters import ollama
from app.schemas import Citation

class RequestReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    claim: str=Field(min_length=1,max_length=1500)
    item_ids: list[str]=Field(min_length=2,max_length=2)
    local_model: bool=False

class Finding(BaseModel):
    model_config=ConfigDict(extra='forbid')
    verdict: Literal['supports','contradicts','insufficient']
    observation: str=Field(min_length=1,max_length=3000)
    citations: list[Citation]=Field(max_length=3)

class ManualFindings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    findings: list[Finding]=Field(min_length=2,max_length=2)
    decision: str=Field(min_length=1,max_length=5000)


def sources_for(s, pid, item_ids):
    validate_project_records(s,pid,item_ids,('item',))
    sources=[]
    for item_id in item_ids:
        versions=related(s,'source','item_id',item_id)
        allowed=[v for v in versions if v['paragraphs'] and v['coverage'] not in
                 ('title_only','unavailable','aggregator_ai_summary','summary_only')]
        if not allowed:raise ValueError('Each source needs a readable passage. Paste an excerpt or wait for retrieval.')
        v=allowed[0]
        if sources and (sources[0]['text_hash']==digest(v['text'].strip()) or
                        (v.get('url') and v.get('url')==sources[0]['url'])):
            raise ValueError('Choose two distinct sources. Matching copies are the same evidence.')
        remaining=4500
        paragraphs=[]
        for p in v['paragraphs']:
            part=p['text'][:remaining]
            if not part:break
            paragraphs.append({'id':p['id'],'text':part})
            remaining-=len(part)
        sources.append({'item_id':item_id,'source_version_id':v['id'],'url':v.get('url'),
                        'text_hash':digest(v['text'].strip()),'coverage':v['coverage'],'paragraphs':paragraphs})
    return sources


def validate(s, finding, source):
    if finding['verdict']!='insufficient' and not finding['citations']:
        raise ValueError('A verdict requires an exact source quotation.')
    validate_citations(s,finding['citations'],[source])


def merge(findings):
    verdicts={f['verdict'] for f in findings}
    if 'insufficient' in verdicts:return 'Evidence incomplete'
    if len(verdicts)>1:return 'Conflicting evidence'
    return 'Both readings agree. Verify the evidence independently.'


def execute(job):
    review_id=job['payload']['review_id']
    with SessionLocal() as s:
        review=get_record(s,review_id,'review').data
        validate_project_records(s,review['project_id'],review['item_ids'],('item',))
    findings=[]
    for role,source in zip(('Check the original claim','Check the alternative evidence'),review['sources']):
        start=monotonic()
        context={'claim':review['claim'],'role':role,'sources':[source]}
        output,meta=ollama.generate('review',context,Finding)
        with SessionLocal() as s:validate(s,output,source)
        findings.append({**output,'metadata':meta,'seconds':round(monotonic()-start,2)})
    with SessionLocal.begin() as s:
        begin_write(s)
        current=s.get(Job,job['id'])
        if current.state!='running' or current.lease_token!=job['lease_token']:return
        row=get_record(s,review_id,'review')
        validate_project_records(s,row.data['project_id'],row.data['item_ids'],('item',))
        update_record(s,row,{'findings':findings,'comparison':merge(findings)})
        current.state='succeeded'
        current.error=current.lease_token=current.lease_until=None
        current.updated_at=utcnow()


def router(db):
    routes=APIRouter(prefix='/api/projects/{project_id}/reviews')
    dep=Depends(db,scope='function')

    @routes.get('')
    def index(project_id:str,s=dep):
        get_record(s,project_id,'project')
        rows=related(s,'review','project_id',project_id)
        for row in rows:
            if row.get('job_id'):
                j=s.get(Job,row['job_id'])
                row.update(state=j.state,error=j.error)
            else:row['state']='reviewed' if row.get('findings') else 'manual'
        return {'items':rows}

    @routes.post('')
    def new(project_id:str,data:RequestReview,s=dep):
        if data.local_model and settings.llm_mode!='ollama':raise ValueError('Local AI is unavailable. Use manual review.')
        if not data.claim.strip():raise ValueError('Enter one claim.')
        sources=sources_for(s,project_id,data.item_ids)
        row=create_record(s,'review',{**data.model_dump(),'sources':sources,'project_id':project_id})
        if data.local_model:
            job=enqueue(s,'review',{'review_id':row.id},'review:'+row.id)
            row.data={**row.data,'job_id':job.id}
        return record_dict(row)

    @routes.put('/{id}')
    def manual(project_id:str,id:str,data:ManualFindings,s=dep):
        row=get_record(s,id,'review')
        if row.data['project_id']!=project_id:raise ValueError('Review is outside this project')
        if row.data['local_model']:raise ValueError('Keep local AI findings separate from manual review.')
        validate_project_records(s,project_id,row.data['item_ids'],('item',))
        findings=[f.model_dump() for f in data.findings]
        for finding,source in zip(findings,row.data['sources']):validate(s,finding,source)
        return record_dict(update_record(s,row,{'findings':findings,'comparison':merge(findings),'decision':data.decision}))
    return routes
