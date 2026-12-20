"""Project-scoped evidence, small experiments and paginated record selection.

All external text and replay instructions are data. This module never executes
instructions, fetches a URL, publishes a draft or invokes a model.
"""
from datetime import datetime, timezone
import random
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from app.models import Record, Link, Idempotency, utcnow
from app.services.core import create_record, get_record, update_record, record_dict, digest, normalized_url

SELECTABLE = ('item', 'message', 'action', 'outcome')


def in_project(record, project_id):
    if not project_id:
        return True
    d = record.data
    return d.get('project_id') == project_id or project_id in d.get('project_ids', [])


def validate_project_records(s, project_id, record_ids, allowed_types=SELECTABLE, allow_unassigned_items=False):
    if project_id:
        get_record(s, project_id, 'project')
    records = []
    for rid in dict.fromkeys(record_ids):
        r = get_record(s, rid)
        if r.type not in allowed_types:
            raise ValueError('Unsupported selected record type')
        unassigned = allow_unassigned_items and r.type == 'item' and not r.data.get('project_ids') and not r.data.get('project_id')
        if not in_project(r, project_id) and not unassigned:
            raise HTTPException(403, 'Record is outside this project. Explicitly link its source to this project first; private records are not shared automatically.')
        records.append(r)
    return records


def record_page(s, project_id='', page=1, page_size=50, q='', types=SELECTABLE, include_unassigned=False):
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError('Invalid pagination')
    if project_id:
        get_record(s, project_id, 'project')
    rows = s.scalars(select(Record).where(Record.type.in_(types)).order_by(Record.created_at.desc(), Record.id.desc())).all()
    selected = []
    query = q.casefold()
    for r in rows:
        if not in_project(r, project_id) and not (include_unassigned and r.type == 'item' and not r.data.get('project_ids') and not r.data.get('project_id')):
            continue
        d = record_dict(r)
        label = str(d.get('title') or d.get('body') or d.get('description') or d.get('original_text') or 'Untitled record')
        if query and query not in (label + '\n' + str(d.get('original_text', ''))).casefold():
            continue
        d['label'] = label[:180]
        selected.append(d)
    start = (page - 1) * page_size
    return {'items': selected[start:start + page_size], 'total': len(selected), 'page': page, 'page_size': page_size,
            'has_more': start + page_size < len(selected)}


def feature_links(s, owner, refs):
    """Attach validated references after core's known-field link synchronization."""
    for relation, ids in refs.items():
        for rid in set(ids):
            get_record(s, rid)
            if not s.get(Link, (owner.id, rid, relation)):
                s.add(Link(owner_id=owner.id, target_id=rid, relation=relation))


def once(s, key, payload):
    if not key:
        raise ValueError('Idempotency-Key is required for this write')
    old = s.get(Idempotency, key)
    if old:
        if old.input_hash != digest(payload):
            raise ValueError('Idempotency key reused with different content')
        return get_record(s, old.record_id)
    return None


def remember(s, key, payload, record):
    s.add(Idempotency(key=key, input_hash=digest(payload), record_id=record.id))
    return record


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class EvidenceInput(Strict):
    kind: Literal['claim', 'correction', 'note', 'decision', 'research']
    body: str = Field(min_length=1, max_length=100000)
    status: Literal['hypothesis', 'observed', 'uncertain', 'rejected'] = 'uncertain'
    selected_record_ids: list[str] = Field(default_factory=list, max_length=30)
    source_version_id: str | None = None
    paragraph_id: str | None = None
    quote: str = Field(default='', max_length=20000)
    replaces_id: str | None = None
    next_test: str = Field(default='', max_length=10000)
    implementation_url: str = Field(default='', max_length=8000)
    evaluation: str = Field(default='', max_length=20000)
    replay_instructions: str = Field(default='', max_length=20000)


class Variant(Strict):
    name: str = Field(min_length=1, max_length=200)
    offer: str = Field(min_length=1, max_length=10000)
    price_cents: int = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    channel: str = Field(min_length=1, max_length=1000)
    fulfillment: str = Field(min_length=1, max_length=10000)


class ExperimentInput(Strict):
    kind: Literal['research', 'business']
    title: str = Field(min_length=1, max_length=300)
    question: str = Field(min_length=1, max_length=10000)
    buyer: str = Field(default='', max_length=5000)
    occasion: str = Field(default='', max_length=5000)
    alternatives: str = Field(default='', max_length=10000)
    stop_rule: str = Field(min_length=1, max_length=10000)
    next_decision: str = Field(default='', max_length=10000)
    variants: list[Variant] = Field(default_factory=list, max_length=2)
    selected_record_ids: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def comparable(self):
        if self.kind == 'business' and (not self.buyer.strip() or not self.occasion.strip()):
            raise ValueError('Business experiments need a buyer and occasion')
        if self.variants:
            if len(self.variants) != 2 or self.variants[0].name == self.variants[1].name:
                raise ValueError('Use two differently named variants')
            for key in ('price_cents', 'currency', 'channel', 'fulfillment'):
                if getattr(self.variants[0], key) != getattr(self.variants[1], key):
                    raise ValueError('Comparable variants must use the same price, currency, channel and fulfillment terms')
        return self


class ResultInput(Strict):
    kind: Literal['hypothesis', 'lead', 'paid', 'refund', 'research_observation']
    body: str = Field(min_length=1, max_length=100000)
    variant: str = Field(default='', max_length=200)
    amount_cents: int = Field(default=0, ge=0)
    cost_cents: int = Field(default=0, ge=0)
    hands_on_minutes: int = Field(default=0, ge=0, le=100000)
    fulfillment_kind: Literal['unknown', 'digital', 'physical'] = 'unknown'
    refund_of: str | None = None
    artifact_url: str = Field(default='', max_length=8000)
    selected_record_ids: list[str] = Field(default_factory=list, max_length=30)


class AssignmentInput(Strict):
    participant_key: str = Field(min_length=1, max_length=200)


def project_evidence(s, project_id):
    get_record(s, project_id, 'project')
    rows = s.scalars(select(Record).where(Record.type.in_(('evidence', 'experiment', 'experiment_result')))
                     .order_by(Record.created_at.desc(), Record.id.desc())).all()
    scoped = [record_dict(r) for r in rows if in_project(r, project_id)]
    entries = [r for r in scoped if r['type'] == 'evidence']
    experiments = [r for r in scoped if r['type'] == 'experiment']
    results = [r for r in scoped if r['type'] == 'experiment_result']
    for e in experiments:
        e['results'] = [r for r in results if r['experiment_id'] == e['id']]
        e['summary'] = {
            'payments_cents': sum(r['amount_cents'] for r in e['results'] if r['kind'] == 'paid'),
            'refunds_cents': sum(r['amount_cents'] for r in e['results'] if r['kind'] == 'refund'),
            'costs_cents': sum(r['cost_cents'] for r in e['results']),
            'hands_on_minutes': sum(r['hands_on_minutes'] for r in e['results']),
            'physical_payment_reported': any(r['kind'] == 'paid' and r['fulfillment_kind'] == 'physical' for r in e['results']),
            'provenance': 'User-reported observations; no external payment verification.'}
    superseded = {r['replaces_id'] for r in entries if r.get('replaces_id')}
    return {'entries': entries, 'experiments': experiments,
            'decision': next((r for r in entries if r['id'] not in superseded and (r['kind'] == 'decision' or r.get('corrected_kind') == 'decision')), None)}


def checkpoint_success(s, item_id, source_version_id, cursor):
    """Called only after successful source retrieval, within its commit transaction."""
    source = get_record(s, source_version_id, 'source')
    if source.data.get('item_id') != item_id:
        raise ValueError('Checkpoint source does not belong to item')
    get_record(s, item_id, 'item')
    old = next((r for r in s.scalars(select(Record).where(Record.type == 'source_checkpoint')) if r.data['item_id'] == item_id), None)
    data = {'item_id': item_id, 'source_version_id': source_version_id, 'content_hash': source.data['hash'],
            'last_successful_cursor': str(cursor), 'last_success_at': utcnow(), 'error': None}
    return update_record(s, old, data) if old else create_record(s, 'source_checkpoint', data)


def checkpoint_failure(s, item_id, error):
    old = next((r for r in s.scalars(select(Record).where(Record.type == 'source_checkpoint')) if r.data['item_id'] == item_id), None)
    if old:
        update_record(s, old, {'error': str(error)[:500], 'failed_at': utcnow()})
    return old


def router(db):
    api = APIRouter()
    dep = Depends(db, scope='function')

    @api.get('/api/projects/{project_id}/evidence')
    def get_evidence(project_id: str, s=dep):
        return project_evidence(s, project_id)

    @api.get('/api/projects/{project_id}/records')
    def project_records(project_id: str, page: int = 1, page_size: int = 50, q: str = '', kind: str = '', include_unassigned: bool = False, s=dep):
        types = ('item',) if kind == 'item' else SELECTABLE
        return record_page(s, project_id, page, page_size, q, types, include_unassigned)

    @api.post('/api/projects/{project_id}/evidence')
    def add_evidence(project_id: str, data: EvidenceInput, idempotency_key: str | None = Header(default=None), s=dep):
        d = data.model_dump(); d['project_id'] = project_id
        key = 'evidence:' + (idempotency_key or '')
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        old = once(s, key, d)
        if old: return record_dict(old)
        input_payload = dict(d)
        validate_project_records(s, project_id, d['selected_record_ids'])
        if d['implementation_url']: normalized_url(d['implementation_url'])
        if data.source_version_id:
            source = get_record(s, data.source_version_id, 'source')
            validate_project_records(s, project_id, [source.data['item_id']], ('item',))
            para = next((p for p in source.data.get('paragraphs', []) if p['id'] == data.paragraph_id), None)
            if not para or not data.quote or data.quote not in para['text']:
                raise ValueError('Evidence quote must occur exactly in the saved source paragraph')
            d['source_url'] = source.data.get('url'); d['coverage'] = source.data['coverage']
        elif data.paragraph_id or data.quote:
            raise ValueError('A quote requires its saved source version and paragraph')
        if data.kind == 'correction' and not data.replaces_id: raise ValueError('Append a correction to an existing evidence record')
        if data.replaces_id:
            prior = get_record(s, data.replaces_id, 'evidence')
            if not in_project(prior, project_id): raise HTTPException(403, 'Correction is outside this project')
            d['corrected_kind'] = prior.data.get('corrected_kind', prior.data['kind'])
        r = create_record(s, 'evidence', d)
        if data.replaces_id: feature_links(s, r, {'replaces_id': [data.replaces_id]})
        remember(s, key, input_payload, r)
        return record_dict(r)

    @api.post('/api/projects/{project_id}/experiments')
    def add_experiment(project_id: str, data: ExperimentInput, idempotency_key: str | None = Header(default=None), s=dep):
        d = data.model_dump(); d['project_id'] = project_id
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'experiment:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        validate_project_records(s, project_id, d['selected_record_ids'])
        r = create_record(s, 'experiment', d)
        return record_dict(remember(s, key, d, r))

    @api.post('/api/experiments/{experiment_id}/results')
    def add_result(experiment_id: str, data: ResultInput, idempotency_key: str | None = Header(default=None), s=dep):
        experiment = get_record(s, experiment_id, 'experiment')
        d = data.model_dump(); d.update(experiment_id=experiment_id, project_id=experiment.data['project_id'])
        if not idempotency_key: raise ValueError('Idempotency-Key is required')
        key = 'experiment-result:' + idempotency_key
        old = once(s, key, d)
        if old: return record_dict(old)
        validate_project_records(s, d['project_id'], d['selected_record_ids'])
        if data.artifact_url: normalized_url(data.artifact_url)
        names = [v['name'] for v in experiment.data.get('variants', [])]
        if data.variant and data.variant not in names: raise ValueError('Unknown experiment variant')
        if data.kind in ('paid', 'refund') and not data.amount_cents: raise ValueError('Payment/refund requires a positive actual amount')
        if data.kind not in ('paid', 'refund') and data.amount_cents: raise ValueError('A lead or hypothesis is not a payment')
        if data.kind == 'refund':
            if not data.refund_of: raise ValueError('Refund must reference a recorded payment')
            paid = get_record(s, data.refund_of, 'experiment_result')
            if paid.data.get('experiment_id') != experiment_id or paid.data['kind'] != 'paid': raise ValueError('Refund must reference this experiment’s payment')
            refunded = sum(r.data['amount_cents'] for r in s.scalars(select(Record).where(Record.type == 'experiment_result')) if r.data.get('refund_of') == data.refund_of)
            if refunded + data.amount_cents > paid.data['amount_cents']: raise ValueError('Refund exceeds the unrefunded payment')
        elif data.refund_of: raise ValueError('Only refunds reference a payment')
        r = create_record(s, 'experiment_result', d)
        feature_links(s, r, {'experiment_id': [experiment_id], 'refund_of': [data.refund_of] if data.refund_of else []})
        return record_dict(remember(s, key, d, r))

    @api.post('/api/experiments/{experiment_id}/assignments')
    def assign(experiment_id: str, data: AssignmentInput, s=dep):
        experiment = get_record(s, experiment_id, 'experiment')
        variants = experiment.data.get('variants', [])
        if len(variants) != 2: raise ValueError('Define two comparable variants first')
        # An opaque participant key is hashed; no buyer contact details are needed.
        key = 'experiment-order:' + experiment_id + ':' + digest(data.participant_key)
        payload = {'experiment_id': experiment_id, 'participant_hash': digest(data.participant_key)}
        old = once(s, key, payload)
        if old: return record_dict(old)
        order = [v['name'] for v in variants]; random.SystemRandom().shuffle(order)
        r = create_record(s, 'experiment_assignment', {**payload, 'project_id': experiment.data['project_id'], 'order': order})
        feature_links(s, r, {'experiment_id': [experiment_id]})
        return record_dict(remember(s, key, payload, r))

    return api
