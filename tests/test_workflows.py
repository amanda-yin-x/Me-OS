"""Contract tests: assertions derive from v0.2, never from mock runtime responses."""
import hashlib
from uuid import uuid4
import pytest


def saved(response):
    assert response.status_code in (200,201), response.text
    return response.json()


def test_a_original_and_idempotency_preserve_new_notes(client):
    original = 'SYNTHETIC fellowship: 不要假设有资助 20%\nEnglish e\u0301'
    key = str(uuid4())
    body = {'original_text':original, 'original_url':'https://example.com/opportunity?round=2', 'kind':'opportunity','user_note':'第一次备注'}
    first = saved(client.post('/api/items',json=body,headers={'Idempotency-Key':key}))
    second = saved(client.post('/api/items',json=body,headers={'Idempotency-Key':key}))
    assert first['id'] == second['id']
    conflict = client.post('/api/items',json={**body,'original_text':'different'},headers={'Idempotency-Key':key})
    assert conflict.status_code == 409
    another = saved(client.post('/api/items',json={**body,'user_note':'新的想法不能丢'}))
    assert another['id'] != first['id']
    detail = saved(client.get('/api/items/'+first['id']))
    assert detail['original_text'].encode() == original.encode()
    correction = saved(client.patch('/api/items/'+first['id'],json={'corrected_text':'User corrected wording'}))
    assert correction['original_text'] == original
    revisions = saved(client.get('/api/revisions/'+first['id']))
    assert revisions
    results = saved(client.get('/api/items',params={'q':'fellowship'}))
    assert first['id'] in [x['id'] for x in results['items']]


def test_b_capture_receipt_voice_text_and_filing(client,capture_payload):
    capture_payload['original_text'] = 'SYNTHETIC 听写：做一个 eval harness，不是训练模型。\n只用 15 分钟'
    capture_payload['capture_instruction'] = '放进创业，先别设任务'
    first = saved(client.post('/api/captures',json=capture_payload))
    second = saved(client.post('/api/captures',json=capture_payload))
    item_id = first.get('item_id',first.get('imported_item_id'))
    assert item_id == second.get('item_id',second.get('imported_item_id'))
    assert saved(client.get('/api/captures/'+capture_payload['capture_id']))['capture_id'] == capture_payload['capture_id']
    item = saved(client.get('/api/items/'+item_id))
    assert item['original_text'] == capture_payload['original_text']
    assert item['capture_instruction'] == capture_payload['capture_instruction']
    changed = dict(capture_payload,original_text='changed text')
    assert client.post('/api/captures',json=changed).status_code == 409


def test_c_d_manual_learning_loop_and_selected_draft(client):
    project = saved(client.post('/api/projects',json={'title':'SYNTHETIC Eval project','question':'What does a harness do?','why':'Understand evaluation','success_condition':'Draw one diagram','focus_rank':1,'status':'active'}))
    item = saved(client.post('/api/items',json={'original_text':'SYNTHETIC: A harness coordinates inputs, execution and scoring.','kind':'paper'}))
    saved(client.patch('/api/items/'+item['id'],json={'project_ids':[project['id']]}))
    thread = saved(client.post('/api/threads',json={'title':'Harness question','project_id':project['id'],'item_ids':[item['id']]}))
    question = saved(client.post('/api/threads/'+thread['id']+'/messages',json={'body':'How does this work?'}))
    saved(client.post('/api/threads/'+thread['id']+'/messages',json={'body':'SYNTHETIC manually pasted explanation','role':'external_assistant'}))
    conversation = saved(client.get('/api/threads/'+thread['id']))
    assert any(m['role']=='external_assistant' for m in conversation['messages'])
    assert not any(m['role']=='assistant' for m in conversation['messages']), 'Disabled model must not fabricate answers'
    question_id = question['id']
    assert client.patch('/api/messages/'+question_id,json={'question_state':'checked'}).status_code in (400,422)
    saved(client.patch('/api/messages/'+question_id,json={'question_state':'checked','basis':'Drew a synthetic diagram','understanding':'Coordinates execution','remaining_questions':'How are scores aggregated?'}))
    pack = client.get('/api/threads/'+thread['id']+'/context')
    assert pack.status_code==200 and 'harness' in pack.text.lower()
    proposed = saved(client.post('/api/actions',json={'project_id':project['id'],'item_id':item['id'],'thread_id':thread['id'],'description':'Draw an evaluation flow','minutes':20,'done_condition':'One annotated diagram','state':'proposed'}))
    today = saved(client.get('/api/today'))
    assert today['next_action'] is None or today['next_action']['id'] != proposed['id']
    assert client.patch('/api/actions/'+proposed['id'],json={'state':'done'}).status_code in (400,409,422)
    saved(client.patch('/api/actions/'+proposed['id'],json={'state':'accepted'}))
    saved(client.patch('/api/actions/'+proposed['id'],json={'minutes':5,'description':'Draw just input and scorer'}))
    outcome = saved(client.post('/api/outcomes',json={'project_id':project['id'],'action_id':proposed['id'],'item_id':item['id'],'body':'SYNTHETIC: drew two boxes; scorer semantics still unclear','remaining_questions':'Where does aggregation happen?'}))
    saved(client.patch('/api/actions/'+proposed['id'],json={'state':'done'}))
    draft = saved(client.post('/api/drafts',json={'project_id':project['id'],'format':'short','selected_record_ids':[outcome['id']],'body':'SYNTHETIC manually written reflection; results not claimed.'}))
    assert draft['selected_record_ids'] == [outcome['id']]
    saved(client.patch('/api/drafts/'+draft['id'],json={'body':'SYNTHETIC revised reflection'}))
    detailed = saved(client.get('/api/drafts/'+draft['id']))
    assert len(detailed['versions']) >= 2
    exported = client.get('/api/drafts/'+draft['id']+'/export')
    assert exported.status_code == 200 and 'revised reflection' in exported.text
    assert saved(client.get('/api/drafts/'+draft['id']))['state']=='exported'
    assert saved(client.get('/api/threads/'+thread['id']))['messages'] == conversation['messages'] or len(saved(client.get('/api/threads/'+thread['id']))['messages'])==2


def test_profile_revision_and_feedback_do_not_change_goals(client):
    profile = saved(client.get('/api/profile'))
    updated = saved(client.patch('/api/profile',json={'revision':profile['revision'],'goals':'SYNTHETIC explicit goal'}))
    assert updated['revision'] > profile['revision']
    assert client.patch('/api/profile',json={'revision':profile['revision'],'goals':'stale update'}).status_code == 409
    item = saved(client.post('/api/items',json={'original_text':'SYNTHETIC feedback target'}))
    for value in ('not_now','not_relevant','less_like_this','useful'):
        saved(client.post('/api/feedback',json={'target_id':item['id'],'value':value,'reason':'Synthetic test'}))
    assert saved(client.get('/api/profile'))['goals'] == 'SYNTHETIC explicit goal'
    assert len(saved(client.get('/api/today'))['candidates']) <= 3


@pytest.mark.parametrize('payload',[{}, {'schema_version':99}, {'capture_id':'../../escape','schema_version':1}])
def test_malformed_capture_has_structured_error(client,payload):
    response = client.post('/api/captures',json=payload)
    assert response.status_code in (400,422)
    assert 'error' in response.json()


def test_missing_references_and_invalid_states_rejected(client):
    response = client.post('/api/threads',json={'title':'Invalid','project_id':str(uuid4()),'item_ids':[]})
    assert response.status_code in (400,404,422)
    response = client.post('/api/actions',json={'description':'Invalid','minutes':-1,'done_condition':'x','state':'done'})
    assert response.status_code in (400,422)
    response = client.post('/api/drafts',json={'format':'short','selected_record_ids':[str(uuid4())],'body':'Invalid'})
    assert response.status_code in (400,404,422)
