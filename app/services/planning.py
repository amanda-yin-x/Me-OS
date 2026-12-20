"""Deterministic daily sessions and selected learning; no model or network calls."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.models import Record, utcnow
from app.services.core import create_record, get_record, update_record, record_dict, profile, digest
from app.services.evidence import feature_links, once, remember, validate_project_records

WEIGHTS = {'relevance': 30, 'actionability': 25, 'evidence_quality': 20, 'skill_gap': 15, 'novelty': 10}


def local_date(s, now=None):
    p = profile(s)
    zone = p.data.get('timezone', 'UTC')
    return (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(zone)).date().isoformat(), zone


def records(s, kind):
    return list(s.scalars(select(Record).where(Record.type == kind).order_by(Record.created_at, Record.id)))


def preferences(s, project_id=None):
    r = next((r for r in records(s, 'planning_preferences') if r.data.get('project_id') == project_id), None)
    return r, r.data if r else {'learning_enabled': True, 'skill_topics': [], 'preferred_kinds': [], 'revision': 1}


def effective_events(events):
    """Undo is append-only. Later undo events supersede one earlier non-undo event."""
    superseded = {e.data['supersedes_id'] for e in events if e.data['kind'] == 'undo'}
    return [e for e in events if e.data['kind'] != 'undo' and e.id not in superseded]


def rank_unlocked(s, items, project_id=None, local_day=None):
    day = local_day or local_date(s)[0]
    pref = preferences(s, project_id)[1]
    project_prefs = {r.data.get('project_id'): r.data for r in records(s, 'planning_preferences') if r.data.get('project_id')}
    interactions = effective_events(records(s, 'ranking_event'))
    legacy = {}
    for event in records(s, 'feedback'):
        legacy[event.data['target_id']] = (event.created_at, {'useful': 2, 'not_now': 0, 'not_relevant': -3, 'less_like_this': -3}.get(event.data['value'], 0))
    ranking = []
    for source in items:
        item = dict(source)
        scope_ids = [project_id] if project_id else [None, *item.get('project_ids', [])]
        item_pref = dict(pref)
        if not project_id:
            linked_prefs = [project_prefs[pid] for pid in item.get('project_ids', []) if pid in project_prefs]
            item_pref['skill_topics'] = list(dict.fromkeys(pref.get('skill_topics', []) + [x for p in linked_prefs for x in p.get('skill_topics', [])]))
            item_pref['preferred_kinds'] = list(dict.fromkeys(pref.get('preferred_kinds', []) + [x for p in linked_prefs for x in p.get('preferred_kinds', [])]))
        events = [e.data for e in interactions if e.data.get('target_id') == item['id'] and e.data.get('project_id') in scope_ids]
        explicit = [(e.created_at, e.data['rating']) for e in interactions if e.data.get('target_id') == item['id'] and e.data.get('project_id') in scope_ids and e.data['kind'] == 'rating']
        if item['id'] in legacy: explicit.append(legacy[item['id']])
        rating = max(explicit, key=lambda pair: pair[0])[1] if explicit else None
        expanded = any(e['kind'] == 'expanded' for e in events)
        exposed = any(e['kind'] == 'impression' for e in events)
        kinds = item_pref.get('preferred_kinds', [])
        text_value = (item.get('title', '') + ' ' + item.get('original_text', '')).casefold()
        features = {
            'relevance': 1.0 if project_id and project_id in item.get('project_ids', []) else 0.6 if item.get('project_ids') else 0.3,
            'actionability': 1.0 if item.get('capture_instruction') else 0.5 if item.get('user_note') else 0.2,
            'evidence_quality': 1.0 if item.get('content_coverage') in ('full_text', 'full', 'extracted_text') else 0.6 if item.get('content_coverage') not in (None, 'unavailable', 'title_only') else 0.1,
            'skill_gap': 1.0 if any(t.casefold() in text_value for t in item_pref.get('skill_topics', [])) else 0.0,
            'novelty': 0.0 if exposed else 1.0}
        if kinds and item.get('kind') in kinds: features['relevance'] = min(1.0, features['relevance'] + 0.3)
        base = sum(WEIGHTS[k] * v for k, v in features.items())
        adjustment = rating if rating is not None else 0.25 if expanded else 0.0
        item['ranking'] = {'score': round(base + adjustment, 2), 'features': features, 'weights': WEIGHTS,
                           'feedback_adjustment': adjustment, 'explanation': 'Experimental ordering of free suggestions; not a career-return estimate.'}
        ranking.append(item)
    ranking.sort(key=lambda r: (-r['ranking']['score'], r['id']))
    # One reproducible optional exploration slot. Previously exposed items do not
    # consume that slot again; missing exposure never creates a negative rating.
    iso = datetime.fromisoformat(day).isocalendar()
    seed = f'{iso.year}-{iso.week}:{project_id or "workspace"}'
    exploration = [r for r in ranking if r.get('kind') in ('idea', 'product') and r['ranking']['features']['novelty'] > 0]
    if exploration and len(ranking) > 2:
        chosen = min(exploration, key=lambda r: digest(seed + ':' + r['id']))
        ranking.remove(chosen); ranking.insert(min(2, len(ranking)), chosen)
        chosen['ranking']['exploration_slot'] = True
    return ranking


def current_session(s, day=None):
    day = day or local_date(s)[0]
    return next((r for r in records(s, 'session') if r.data['local_date'] == day), None)


def session_events(s, session_id):
    return sorted([r for r in records(s, 'session_event') if r.data['session_id'] == session_id], key=lambda r: r.data['revision'])


def replay_session(s, session):
    d = session.data
    queue = list(d['initial_ids'])
    minutes = d['minutes']; completed = []; returned = []; deferrals = {}; evidence = []; state = 'active'; used = 0
    for e in effective_events(session_events(s, session.id)):
        v = e.data; target = v.get('target_id'); kind = v['kind']
        if kind == 'budget': minutes = v['minutes']
        elif kind == 'complete':
            if target in queue: queue.remove(target)
            completed.append(target); used += v['spent_minutes']; evidence.append(v['evidence'])
        elif kind == 'defer':
            deferrals[target] = deferrals.get(target, 0) + 1
            if target in queue: queue.remove(target)
            if deferrals[target] >= 3: returned.append(target)
            else: queue.append(target)
        elif kind == 'swap':
            replacement = v['replacement_id']
            if target in queue: queue.remove(target)
            if replacement in queue: queue.remove(replacement)
            queue.insert(0, replacement)
        elif kind == 'add':
            if v['replacement_id'] not in queue: queue.append(v['replacement_id'])
            state = 'active'
        elif kind == 'end':
            state = 'ended'; used += v.get('spent_minutes', 0)
            if v.get('evidence'): evidence.append(v['evidence'])
        elif kind == 'resume': state = 'active'
    if state == 'active' and not queue and (completed or returned): state = 'finished'
    planned = used + sum(get_record(s, rid, 'action').data.get('minutes', 0) for rid in queue)
    return {'id': session.id, 'local_date': d['local_date'], 'timezone': d['timezone'], 'goal': d['goal'],
            'minutes': minutes, 'spent_minutes': used, 'planned_minutes': planned,
            'over_budget': minutes is not None and planned > minutes,
            'accepted_id': d.get('accepted_id'), 'current_id': queue[0] if queue else None,
            'remaining_ids': queue, 'completed_ids': completed, 'returned_ids': returned,
            'cursor': len(completed) + len(returned), 'completion_evidence': evidence,
            'deferrals': deferrals, 'state': state, 'revision': d.get('revision', 1),
            'events': [record_dict(e) for e in session_events(s, session.id)],
            'actions': [record_dict(get_record(s, rid, 'action')) for rid in dict.fromkeys(queue + completed + returned)]}


def session_payload(s):
    day, zone = local_date(s)
    current = current_session(s, day)
    past = [r for r in records(s, 'session') if r.data['local_date'] < day]
    pref = preferences(s)[1]
    units = [r for r in records(s, 'learning_unit') if r.data.get('selected_for_review')]
    prompts = [e for e in records(s, 'learning_event') if e.data['kind'] == 'prompt' and e.data['local_date'] == day]
    unit = None
    if pref.get('learning_enabled', True) and units and not prompts:
        units.sort(key=lambda r: r.data.get('last_review_at', r.created_at))
        unit = record_dict(units[0])
    return {'local_date': day, 'timezone': zone, 'session': replay_session(s, current) if current else None,
            'previous_session': {'id': past[-1].id, 'local_date': past[-1].data['local_date']} if past else None,
            'learning_enabled': pref.get('learning_enabled', True), 'learning_prompt': unit}


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class SessionInput(Strict):
    goal: str = Field(min_length=1, max_length=5000)
    minutes: int | None = Field(default=20, ge=1, le=1440)
    action_ids: list[str] = Field(default_factory=list, max_length=20)


class EventInput(Strict):
    kind: Literal['complete', 'defer', 'swap', 'end', 'resume', 'budget', 'undo', 'add']
    revision: int = Field(ge=1)
    target_id: str | None = None
    replacement_id: str | None = None
    supersedes_id: str | None = None
    evidence: str = Field(default='', max_length=100000)
    spent_minutes: int = Field(default=0, ge=0, le=1440)
    minutes: int | None = Field(default=None, ge=1, le=1440)


class PreferenceInput(Strict):
    project_id: str | None = None
    learning_enabled: bool = True
    skill_topics: list[str] = Field(default_factory=list, max_length=30)
    preferred_kinds: list[Literal['paper', 'repo', 'opportunity', 'product', 'idea', 'note']] = Field(default_factory=list, max_length=6)


class RankingInput(Strict):
    target_id: str
    project_id: str | None = None
    kind: Literal['impression', 'expanded', 'rating', 'undo']
    rating: Literal[-3, 0, 2] | None = None
    supersedes_id: str | None = None


class UnitInput(Strict):
    project_id: str
    source_version_id: str
    paragraph_id: str
    quote: str = Field(min_length=1, max_length=20000)
    prediction: str = Field(min_length=1, max_length=10000)
    task: str = Field(min_length=1, max_length=10000)
    retrieval_question: str = Field(min_length=1, max_length=10000)
    selected_for_review: bool = False


class LearningEventInput(Strict):
    kind: Literal['prompt', 'exposure', 'explanation', 'application', 'recall', 'review_opt_in', 'review_opt_out']
    body: str = Field(default='', max_length=100000)


class TrialInput(Strict):
    task: str = Field(min_length=1, max_length=5000)
    model: str = Field(min_length=1, max_length=1000)
    version: str = Field(min_length=1, max_length=1000)
    tools: str = Field(default='', max_length=5000)
    elapsed_seconds: int = Field(ge=0)
    cost: str = Field(default='0', max_length=100)
    counterexample: str = Field(min_length=1, max_length=10000)
    decision: Literal['adopt', 'defer']
    observation: str = Field(min_length=1, max_length=100000)


def router(db):
    api = APIRouter(); dep = Depends(db, scope='function')

    @api.get('/api/planning')
    def get_plan(s=dep): return session_payload(s)

    @api.post('/api/sessions')
    def start(data: SessionInput, idempotency_key: str | None = Header(default=None), s=dep):
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        day, zone = local_date(s); d = data.model_dump(); d.update(local_date=day, timezone=zone)
        key = 'session:' + idempotency_key
        old = once(s, key, d)
        if old: return replay_session(s, old)
        existing = current_session(s, day)
        if existing: raise HTTPException(409, 'A session already exists for this local day. Resume or change it explicitly.')
        ids = list(dict.fromkeys(data.action_ids))
        actions = [get_record(s, rid, 'action') for rid in ids]
        accepted = next((r for r in actions if r.data['state'] == 'accepted'), None)
        if any(r.data['state'] in ('done', 'dropped') for r in actions): raise ValueError('Completed/dropped actions cannot enter a new plan')
        if accepted: ids.remove(accepted.id); ids.insert(0, accepted.id)
        d.update(initial_ids=ids, accepted_id=accepted.id if accepted else None, revision=1)
        r = create_record(s, 'session', d); feature_links(s, r, {'initial_ids': ids})
        remember(s, key, {**data.model_dump(), 'local_date': day, 'timezone': zone}, r)
        return replay_session(s, r)

    @api.get('/api/sessions/{session_id}')
    def get_session(session_id: str, s=dep): return replay_session(s, get_record(s, session_id, 'session'))

    @api.post('/api/sessions/{session_id}/events')
    def transition(session_id: str, data: EventInput, idempotency_key: str | None = Header(default=None), s=dep):
        session = get_record(s, session_id, 'session')
        d = data.model_dump(); d['session_id'] = session_id
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'session-event:' + idempotency_key
        old = once(s, key, d)
        if old: return replay_session(s, session)
        if data.revision != session.data.get('revision', 1): raise ValueError('Session revision conflict; reload before changing it')
        current = replay_session(s, session)
        if data.kind not in ('undo', 'resume', 'budget', 'add') and current['state'] != 'active': raise ValueError('This session has ended')
        if data.kind in ('complete', 'defer', 'swap') and (not current['current_id'] or not data.target_id or data.target_id != current['current_id']):
            raise ValueError('Only the selected current step can change')
        action = get_record(s, data.target_id, 'action') if data.target_id else None
        before = None
        if data.kind == 'complete':
            if not data.evidence.strip(): raise ValueError('Completion needs a short observation or evidence link')
            if current['minutes'] is not None and current['planned_minutes'] - action.data['minutes'] + data.spent_minutes > current['minutes']:
                raise ValueError('This exceeds the whole-session budget. Explicitly adjust the budget first.')
            if action.data['state'] not in ('accepted', 'done'): raise ValueError('Accept this action before recording it done')
            before = dict(action.data)
            if action.data['state'] != 'done': update_record(s, action, {'state': 'done'})
            d['action_after_revision'] = action.data.get('revision', 1); d['action_before'] = before
        elif data.kind == 'swap':
            replacement = get_record(s, data.replacement_id, 'action') if data.replacement_id else None
            if not replacement or replacement.data['state'] in ('done', 'dropped'): raise ValueError('Choose an available replacement')
            if action.data['state'] == 'accepted': raise ValueError('Accepted work stays selected. Pause it explicitly before swapping.')
            if current['minutes'] is not None:
                new_queue = list(dict.fromkeys([replacement.id] + [rid for rid in current['remaining_ids'] if rid != action.id]))
                total = current['spent_minutes'] + sum(get_record(s, rid, 'action').data['minutes'] for rid in new_queue)
                if total > current['minutes']: raise ValueError('Replacement exceeds the whole-session budget')
        elif data.kind == 'add':
            replacement = get_record(s, data.replacement_id, 'action') if data.replacement_id else None
            if not replacement or replacement.data['state'] in ('done', 'dropped'): raise ValueError('Choose an available step')
            if replacement.id in current['remaining_ids']: raise ValueError('This step is already in the plan')
            if current['minutes'] is not None and current['planned_minutes'] + replacement.data['minutes'] > current['minutes']:
                raise ValueError('This step exceeds the whole-session budget; explicitly extend the budget first')
        elif data.kind == 'defer':
            if action.data['state'] == 'accepted':
                d['action_before'] = dict(action.data)
                update_record(s, action, {'state': 'paused'})
                d['action_after_revision'] = action.data.get('revision', 1)
            count = current['deferrals'].get(data.target_id, 0) + 1
            if count == 2:
                # A smaller proposal is visible for review; accepted work is never rewritten.
                d['smaller_proposal'] = {'description': 'Write one question that makes this step smaller: ' + action.data['description'],
                                        'minutes': min(5, action.data['minutes']), 'done_condition': 'One written question or a reviewed smaller step'}
            if count >= 3: d['returned_to_project'] = True
        elif data.kind == 'undo':
            event = get_record(s, data.supersedes_id, 'session_event') if data.supersedes_id else None
            events = session_events(s, session_id)
            if not event or event.data['session_id'] != session_id or event.data['kind'] == 'undo': raise ValueError('Choose an event from this session to undo')
            active = effective_events(events)
            if event not in active: raise ValueError('Event is already superseded')
            if active[-1].id != event.id: raise ValueError('Undo the latest effective change first')
            if event.data.get('action_before'):
                previous = event.data.get('action_before'); target = get_record(s, event.data['target_id'], 'action')
                if target.data.get('revision', 1) != event.data.get('action_after_revision'): raise ValueError('Action changed since completion; undo cannot overwrite later edits')
                update_record(s, target, {k: v for k, v in previous.items() if k != 'revision'})
        elif data.kind == 'end':
            if current['minutes'] is not None and current['spent_minutes'] + data.spent_minutes > current['minutes']:
                raise ValueError('Recorded time exceeds the session budget; adjust it explicitly first')
        elif data.kind == 'resume':
            if current['state'] == 'active': raise ValueError('Session is already active')
        r = create_record(s, 'session_event', d)
        feature_links(s, r, {'session_id': [session_id], 'target_id': [data.target_id] if data.target_id else [],
                             'supersedes_id': [data.supersedes_id] if data.supersedes_id else [],
                             'replacement_id': [data.replacement_id] if data.replacement_id else []})
        remember(s, key, data.model_dump() | {'session_id': session_id}, r)
        update_record(s, session, {})
        feature_links(s, session, {'initial_ids': session.data['initial_ids']})
        return replay_session(s, session)

    @api.get('/api/planning/preferences')
    def get_preferences(project_id: str | None = None, s=dep): return dict(preferences(s, project_id)[1])

    @api.patch('/api/planning/preferences')
    def set_preferences(data: PreferenceInput, s=dep):
        d = data.model_dump()
        if data.project_id: get_record(s, data.project_id, 'project')
        r = preferences(s, data.project_id)[0]
        return record_dict(update_record(s, r, d) if r else create_record(s, 'planning_preferences', d))

    @api.post('/api/planning/feedback')
    def rank_feedback(data: RankingInput, idempotency_key: str | None = Header(default=None), s=dep):
        validate_project_records(s, data.project_id, [data.target_id], ('item',), allow_unassigned_items=True)
        d = data.model_dump()
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'rank-event:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        if data.kind == 'rating' and data.rating not in (-3, 0, 2): raise ValueError('Choose +2, 0 or -3')
        if data.kind != 'rating' and data.rating is not None: raise ValueError('Only an explicit rating carries a rating value')
        if data.kind == 'undo':
            target = get_record(s, data.supersedes_id, 'ranking_event') if data.supersedes_id else None
            if not target or target.data['target_id'] != data.target_id or target.data.get('project_id') != data.project_id or target.data['kind'] == 'undo': raise ValueError('Undo must reference an event for this target and project')
        r = create_record(s, 'ranking_event', d); feature_links(s, r, {'target_id': [data.target_id], 'supersedes_id': [data.supersedes_id] if data.supersedes_id else []})
        return record_dict(remember(s, key, data.model_dump(), r))

    @api.post('/api/learning-units')
    def new_unit(data: UnitInput, idempotency_key: str | None = Header(default=None), s=dep):
        d = data.model_dump()
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'learning-unit:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        source = get_record(s, data.source_version_id, 'source')
        validate_project_records(s, data.project_id, [source.data['item_id']], ('item',))
        para = next((p for p in source.data['paragraphs'] if p['id'] == data.paragraph_id), None)
        if not para or data.quote not in para['text']: raise ValueError('Use an exact passage from the saved source version')
        d['item_id'] = source.data['item_id']; d['coverage'] = source.data['coverage']; d['source_url'] = source.data.get('url')
        r = create_record(s, 'learning_unit', d)
        return record_dict(remember(s, key, data.model_dump(), r))

    @api.get('/api/learning-units')
    def list_units(project_id: str | None = None, s=dep):
        units = [record_dict(r) for r in records(s, 'learning_unit') if not project_id or r.data['project_id'] == project_id]
        events = records(s, 'learning_event')
        for unit in units: unit['history'] = [record_dict(e) for e in events if e.data['unit_id'] == unit['id']]
        return {'items': units, 'total': len(units)}

    @api.post('/api/learning-units/{unit_id}/events')
    def learn(unit_id: str, data: LearningEventInput, idempotency_key: str | None = Header(default=None), s=dep):
        unit = get_record(s, unit_id, 'learning_unit'); day, _ = local_date(s)
        d = data.model_dump() | {'unit_id': unit_id, 'project_id': unit.data['project_id'], 'local_date': day}
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'learning-event:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        if data.kind == 'prompt':
            if not preferences(s)[1].get('learning_enabled', True) or not unit.data['selected_for_review']: raise ValueError('Learning prompts are opted out')
            if any(e.data['kind'] == 'prompt' and e.data['local_date'] == day for e in records(s, 'learning_event')): raise HTTPException(409, 'Today’s optional learning prompt was already shown')
        if data.kind in ('explanation', 'application', 'recall') and not data.body.strip(): raise ValueError('Save your own evidence for this learning stage')
        r = create_record(s, 'learning_event', d); feature_links(s, r, {'unit_id': [unit_id]})
        if data.kind in ('review_opt_in', 'review_opt_out'): update_record(s, unit, {'selected_for_review': data.kind == 'review_opt_in'})
        if data.kind == 'recall': update_record(s, unit, {'last_review_at': utcnow()})
        return record_dict(remember(s, key, d, r))

    @api.post('/api/model-trials')
    def log_trial(data: TrialInput, idempotency_key: str | None = Header(default=None), s=dep):
        day, zone = local_date(s); week = datetime.fromisoformat(day).strftime('%G-W%V')
        d = data.model_dump() | {'week': week, 'timezone': zone, 'provenance': 'User-recorded trial; no model call or purchase made by this endpoint.'}
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'model-trial:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        if any(r.data['week'] == week for r in records(s, 'model_trial')): raise HTTPException(409, 'One model trial task is already recorded for this local week')
        return record_dict(remember(s, key, d, create_record(s, 'model_trial', d)))

    return api
