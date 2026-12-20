"""M4/M5 acceptance uses a fresh database per case; no real service or private data."""
from uuid import uuid4
from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def feature_client(monkeypatch):
    from app import main
    from app.models import Base
    from fastapi.testclient import TestClient
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text('PRAGMA foreign_keys=ON'))
        c.execute(text("CREATE VIRTUAL TABLE item_fts USING fts5(id UNINDEXED,title,body,tokenize='unicode61')"))
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main, 'SessionLocal', factory)
    monkeypatch.setattr(main, 'init_db', lambda: None)
    with TestClient(main.app) as c:
        c.session_factory = factory
        yield c
    engine.dispose()


def post(c, path, payload, key=None):
    r = c.post(path, json=payload, headers={'Idempotency-Key': key or str(uuid4())})
    assert r.status_code == 200, r.text
    return r.json()


def project(c, title='SYNTHETIC project'):
    return post(c, '/api/projects', {'title': title, 'focus_rank': 1})


def item(c, p=None, body='SYNTHETIC exact passage: 不要改写 20%.'):
    r = post(c, '/api/items', {'original_text': body})
    if p: assert c.patch('/api/items/'+r['id'], json={'project_ids':[p['id']]}).status_code == 200
    return r


def action(c, p, minutes=10, state='accepted'):
    return post(c, '/api/actions', {'project_id':p['id'], 'description':'SYNTHETIC one step', 'done_condition':'One diagram', 'minutes':minutes, 'state':state})


def event(c, plan, kind, **extra):
    return post(c, '/api/sessions/'+plan['id']+'/events', {'kind':kind, 'revision':plan['revision'], **extra})


def test_budget_whole_plan_and_completion_undo(feature_client):
    c=feature_client; p=project(c); a=action(c,p,20); b=action(c,p,10,'proposed')
    plan=post(c,'/api/sessions',{'goal':'SYNTHETIC session','minutes':20,'action_ids':[b['id'],a['id']]})
    assert plan['current_id']==a['id'] and plan['over_budget'] and plan['planned_minutes']==30
    assert c.get('/api/actions').json()['items'][1]['minutes']==20
    r=c.post('/api/sessions/'+plan['id']+'/events',json={'kind':'complete','revision':plan['revision'],'target_id':a['id'],'evidence':'diagram','spent_minutes':20},headers={'Idempotency-Key':str(uuid4())})
    assert r.status_code==422
    plan=event(c,plan,'budget',minutes=30)
    plan=event(c,plan,'complete',target_id=a['id'],evidence='SYNTHETIC diagram has two boxes',spent_minutes=20)
    assert plan['cursor']==1 and plan['current_id']==b['id'] and plan['completion_evidence']==['SYNTHETIC diagram has two boxes']
    target=plan['events'][-1]['id'];plan=event(c,plan,'undo',supersedes_id=target)
    assert plan['current_id']==a['id'] and plan['spent_minutes']==0
    assert next(x for x in c.get('/api/actions').json()['items'] if x['id']==a['id'])['state']=='accepted'
    assert len(plan['events'])==3


def test_defer_two_smaller_three_project_no_penalty(feature_client):
    c=feature_client;p=project(c);a=action(c,p,30)
    plan=post(c,'/api/sessions',{'goal':'SYNTHETIC defer','minutes':30,'action_ids':[a['id']]})
    plan=event(c,plan,'defer',target_id=a['id']);plan=event(c,plan,'defer',target_id=a['id'])
    assert plan['events'][-1]['smaller_proposal']['minutes']==5
    assert c.get('/api/actions').json()['items'][0]['minutes']==30
    plan=event(c,plan,'defer',target_id=a['id'])
    assert plan['state']=='finished' and plan['returned_ids']==[a['id']]
    assert c.get('/api/today').json()['next_action'] is None
    assert c.get('/api/actions').json()['items'][0]['state']=='paused'


def test_daily_session_replay_idempotency_and_goal_only_end(feature_client,monkeypatch):
    c=feature_client
    from app.services import planning
    monkeypatch.setattr(planning,'local_date',lambda s,now=None:('2027-03-01','America/Vancouver'))
    key=str(uuid4());payload={'goal':'SYNTHETIC just think','minutes':5,'action_ids':[]}
    plan=post(c,'/api/sessions',payload,key);again=post(c,'/api/sessions',payload,key)
    assert plan['id']==again['id'] and plan['state']=='active'
    plan=event(c,plan,'end',evidence='SYNTHETIC one useful question',spent_minutes=5)
    assert plan['state']=='ended' and plan['completion_evidence']==['SYNTHETIC one useful question']
    assert c.get('/api/planning').json()['session']==plan
    monkeypatch.setattr(planning,'local_date',lambda s,now=None:('2027-03-03','America/Vancouver'))
    nxt=c.get('/api/planning').json();assert nxt['session'] is None and nxt['previous_session']['id']==plan['id']
    assert c.get('/api/sessions/'+plan['id']).json()['state']=='ended'


def test_explicit_swap_keeps_accepted_locked(feature_client):
    c=feature_client;p=project(c);a=action(c,p);b=action(c,p,5,'proposed')
    plan=post(c,'/api/sessions',{'goal':'SYNTHETIC swap','minutes':20,'action_ids':[a['id']]})
    r=c.post('/api/sessions/'+plan['id']+'/events',json={'kind':'swap','revision':plan['revision'],'target_id':a['id'],'replacement_id':b['id']},headers={'Idempotency-Key':str(uuid4())})
    assert r.status_code==422
    assert c.patch('/api/actions/'+a['id'],json={'state':'paused'}).status_code==200
    plan=event(c,plan,'swap',target_id=a['id'],replacement_id=b['id'])
    assert plan['current_id']==b['id']


def test_ranking_feedback_undo_preserves_profile_and_exclusions(feature_client):
    c=feature_client;a=item(c);b=item(c,body='SYNTHETIC second');before=c.get('/api/profile').json()
    post(c,'/api/feedback',{'target_id':b['id'],'value':'not_now'})
    post(c,'/api/planning/feedback',{'target_id':a['id'],'kind':'expanded'})
    post(c,'/api/planning/feedback',{'target_id':a['id'],'kind':'expanded'})
    ranked=c.get('/api/today').json()['candidates'];x=next(r for r in ranked if r['id']==a['id'])
    assert x['ranking']['feedback_adjustment']==0.25 and b['id'] not in [r['id'] for r in ranked]
    rated=post(c,'/api/planning/feedback',{'target_id':a['id'],'kind':'rating','rating':-3})
    assert next(r for r in c.get('/api/today').json()['candidates'] if r['id']==a['id'])['ranking']['feedback_adjustment']==-3
    post(c,'/api/planning/feedback',{'target_id':a['id'],'kind':'undo','supersedes_id':rated['id']})
    assert next(r for r in c.get('/api/today').json()['candidates'] if r['id']==a['id'])['ranking']['feedback_adjustment']==0.25
    assert c.get('/api/profile').json()==before


def test_project_boundary_and_201st_record(feature_client):
    c=feature_client;p=project(c);other=project(c,'SYNTHETIC unrelated');private=item(c,other)
    assert c.post('/api/drafts',json={'project_id':p['id'],'selected_record_ids':[private['id']],'body':'must reject'}).status_code==403
    assert c.post('/api/threads',json={'project_id':p['id'],'item_ids':[private['id']]}).status_code==403
    unassigned=item(c)
    assert c.post('/api/threads',json={'project_id':p['id'],'item_ids':[unassigned['id']]}).status_code==200
    assert c.post('/api/drafts',json={'project_id':p['id'],'selected_record_ids':[unassigned['id']],'body':'no implicit sharing'}).status_code==403
    from app.services.core import create_record
    with c.session_factory.begin() as s:
        for i in range(205): create_record(s,'outcome',{'project_id':p['id'],'body':f'SYNTHETIC observation {i}'})
    pages=[c.get('/api/records',params={'project_id':p['id'],'page':page,'page_size':50}).json() for page in range(1,6)]
    ids=[r['id'] for page in pages for r in page['items']]
    assert len(ids)==205 and len(set(ids))==205 and private['id'] not in ids
    post(c,'/api/drafts',{'project_id':p['id'],'selected_record_ids':[ids[0],ids[-1]],'body':'SYNTHETIC selected records across pages'})


def test_learning_passage_stages_prompt_bound_and_optout(feature_client):
    c=feature_client;p=project(c);i=item(c,p);source=c.get('/api/items/'+i['id']).json()['source_versions'][0]
    payload={'project_id':p['id'],'source_version_id':source['id'],'paragraph_id':'p1','quote':'不要改写 20%','prediction':'SYNTHETIC prediction','task':'Draw a diagram','retrieval_question':'What changes if X doubles?','selected_for_review':True}
    unit=post(c,'/api/learning-units',payload)
    bad={**payload,'quote':'Not actually in the source'}
    assert c.post('/api/learning-units',json=bad,headers={'Idempotency-Key':str(uuid4())}).status_code==422
    assert c.get('/api/planning').json()['learning_prompt']['id']==unit['id']
    post(c,'/api/learning-units/'+unit['id']+'/events',{'kind':'prompt'})
    assert c.get('/api/planning').json()['learning_prompt'] is None
    assert c.post('/api/learning-units/'+unit['id']+'/events',json={'kind':'prompt'},headers={'Idempotency-Key':str(uuid4())}).status_code==409
    for stage in ['exposure','explanation','application','recall']:post(c,'/api/learning-units/'+unit['id']+'/events',{'kind':stage,'body':'SYNTHETIC my observation'})
    history=c.get('/api/learning-units',params={'project_id':p['id']}).json()['items'][0]['history']
    assert {r['kind'] for r in history}=={'prompt','exposure','explanation','application','recall'}
    post(c,'/api/learning-units/'+unit['id']+'/events',{'kind':'review_opt_out'})
    assert c.get('/api/learning-units').json()['items'][0]['selected_for_review'] is False


def test_evidence_quotes_corrections_checkpoint_and_idempotency(feature_client):
    c=feature_client;p=project(c);i=item(c,p);source=c.get('/api/items/'+i['id']).json()['source_versions'][0]
    body={'kind':'claim','body':'SYNTHETIC limited claim','source_version_id':source['id'],'paragraph_id':'p1','quote':'不要改写 20%','selected_record_ids':[i['id']]}
    key=str(uuid4());first=post(c,'/api/projects/'+p['id']+'/evidence',body,key)
    assert post(c,'/api/projects/'+p['id']+'/evidence',body,key)['id']==first['id']
    correction=post(c,'/api/projects/'+p['id']+'/evidence',{'kind':'correction','body':'SYNTHETIC correction','replaces_id':first['id']})
    rows=c.get('/api/projects/'+p['id']+'/evidence').json()['entries'];assert len(rows)==2
    from app.services.evidence import checkpoint_success,checkpoint_failure
    with c.session_factory.begin() as s:
        cp=checkpoint_success(s,i['id'],source['id'],'cursor-1');before=dict(cp.data)
        checkpoint_failure(s,i['id'],'SYNTHETIC failed fetch')
        assert cp.data['last_successful_cursor']==before['last_successful_cursor']
        assert cp.data['source_version_id']==source['id'] and cp.data['content_hash']==source['hash']


def test_business_variants_payments_refunds_and_replay(feature_client):
    c=feature_client;p=project(c)
    common={'price_cents':2000,'currency':'CAD','channel':'SYNTHETIC same channel','fulfillment':'SYNTHETIC digital delivery'}
    data={'kind':'business','title':'SYNTHETIC offer comparison','question':'Would someone pay?','buyer':'SYNTHETIC buyer','occasion':'SYNTHETIC occasion','stop_rule':'Stop after two tests','variants':[{'name':'A','offer':'SYNTHETIC variant A',**common},{'name':'B','offer':'SYNTHETIC variant B',**common}]}
    bad={**data,'variants':[data['variants'][0],{**data['variants'][1],'price_cents':3000}]}
    assert c.post('/api/projects/'+p['id']+'/experiments',json=bad,headers={'Idempotency-Key':str(uuid4())}).status_code==422
    experiment=post(c,'/api/projects/'+p['id']+'/experiments',data)
    first=post(c,'/api/experiments/'+experiment['id']+'/assignments',{'participant_key':'SYNTHETIC anonymous one'})
    repeated=post(c,'/api/experiments/'+experiment['id']+'/assignments',{'participant_key':'SYNTHETIC anonymous one'})
    assert first['order']==repeated['order'] and set(first['order'])=={'A','B'}
    payment=post(c,'/api/experiments/'+experiment['id']+'/results',{'kind':'paid','body':'SYNTHETIC reported receipt','variant':'A','amount_cents':2000,'cost_cents':200,'hands_on_minutes':20,'fulfillment_kind':'digital'})
    post(c,'/api/experiments/'+experiment['id']+'/results',{'kind':'refund','body':'SYNTHETIC refund','amount_cents':500,'refund_of':payment['id']})
    badrefund=c.post('/api/experiments/'+experiment['id']+'/results',json={'kind':'refund','body':'SYNTHETIC too much','amount_cents':1600,'refund_of':payment['id']},headers={'Idempotency-Key':str(uuid4())})
    assert badrefund.status_code==422
    summary=c.get('/api/projects/'+p['id']+'/evidence').json()['experiments'][0]['summary']
    assert summary['payments_cents']==2000 and summary['refunds_cents']==500 and not summary['physical_payment_reported']


def test_missing_current_step_and_repeated_event_do_not_crash_or_duplicate(feature_client):
    c=feature_client
    plan=post(c,'/api/sessions',{'goal':'SYNTHETIC goal only','minutes':5})
    for kind in ('complete','defer','swap'):
        r=c.post('/api/sessions/'+plan['id']+'/events',json={'kind':kind,'revision':plan['revision']},headers={'Idempotency-Key':str(uuid4())})
        assert r.status_code==422
    key=str(uuid4());body={'kind':'end','revision':plan['revision'],'evidence':'SYNTHETIC observation','spent_minutes':5}
    ended=post(c,'/api/sessions/'+plan['id']+'/events',body,key)
    repeat=post(c,'/api/sessions/'+plan['id']+'/events',body,key)
    assert repeat==ended and len(repeat['events'])==1 and repeat['spent_minutes']==5


def test_legacy_positive_feedback_and_project_preferences(feature_client):
    c=feature_client;p=project(c);i=item(c,p,body='SYNTHETIC KV cache selected topic')
    assert c.patch('/api/planning/preferences',json={'project_id':p['id'],'skill_topics':['KV cache'],'preferred_kinds':['note']}).status_code==200
    post(c,'/api/feedback',{'target_id':i['id'],'value':'useful'})
    ranked=next(r for r in c.get('/api/today').json()['candidates'] if r['id']==i['id'])
    assert ranked['ranking']['feedback_adjustment']==2 and ranked['ranking']['features']['skill_gap']==1.0
    assert sum(ranked['ranking']['weights'].values())==100
    assert all(0<=v<=1 for v in ranked['ranking']['features'].values())
