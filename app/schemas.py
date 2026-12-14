from pydantic import BaseModel,ConfigDict,Field,model_validator
from typing import Literal
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')
class ItemInput(Strict):
    original_text:str=Field(default='',max_length=2_000_000)
    original_url:str=Field(default='',max_length=8000)
    title:str=Field(default='',max_length=500)
    user_note:str=Field(default='',max_length=100000)
    capture_instruction:str=Field(default='',max_length=10000)
    kind:Literal['paper','repo','opportunity','product','idea','note']='note'
class ProjectInput(Strict):
    title:str=Field(min_length=1,max_length=300)
    question:str=''
    why:str=''
    success_condition:str=''
    status:Literal['active','paused','done']='active'
    focus_rank:int=Field(default=0,ge=0,le=100)
class ThreadInput(Strict):
    project_id:str|None=None
    item_ids:list[str]=Field(default_factory=list,max_length=10)
    title:str=Field(default='A question to explore',max_length=300)
class MessageInput(Strict):
    body:str=Field(min_length=1,max_length=100000)
    role:Literal['user','external_assistant']='user'
    user_understanding:str=''
class ActionInput(Strict):
    project_id:str|None=None
    item_id:str|None=None
    thread_id:str|None=None
    description:str=Field(min_length=1,max_length=10000)
    minutes:int=Field(default=15,ge=1,le=480)
    done_condition:str=Field(min_length=1,max_length=10000)
    why:str=''
    state:Literal['proposed','accepted']='proposed'
class OutcomeInput(Strict):
    project_id:str|None=None
    item_id:str|None=None
    action_id:str|None=None
    body:str=Field(default='',max_length=100000)
    learned:str=''
    stuck:str=''
    worth_continuing:str=''
    artifact_url:str=''
    remaining_questions:str=''
class DraftInput(Strict):
    project_id:str
    format:Literal['short','blog','youtube','podcast']='short'
    short_length:int|None=Field(default=None,ge=100,le=1000)
    selected_record_ids:list[str]=Field(min_length=1,max_length=30)
    body:str|None=Field(default=None,max_length=100000)
class FeedbackInput(Strict):
    target_id:str
    value:Literal['useful','not_relevant','not_now','less_like_this']
    reason:str=''
class Citation(Strict):
    source_version_id:str
    paragraph_id:str
    url:str|None=None
    quote:str=Field(min_length=1,max_length=800)
class Suggestion(Strict):
    description:str
    minutes:int=Field(ge=1,le=480)
    done_condition:str
    why:str
class Answer(Strict):
    answer:str=Field(min_length=1)
    citations:list[Citation]
    coverage:str
    uncertainties:list[str]
    suggested_check:Suggestion|None=None
class Classification(Strict):
    kind:Literal['paper','repo','opportunity','product','idea','note']
    tags:list[str]=Field(max_length=6)
    summary:str=Field(max_length=3000)
    project_suggestions:list[str]=Field(default_factory=list,max_length=3)
    unknowns:list[str]=Field(default_factory=list)
class DraftOutput(Strict):
    body:str
    citations:list[Citation]=Field(default_factory=list)
    uncertainties:list[str]=Field(default_factory=list)

# PATCH fields are omitted by default, but explicit null and coercion are rejected.
# model_dump(exclude_unset=True) preserves intentional empty strings and false.
class StrictPatch(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class ReviewPatch(StrictPatch):
    results: str = Field(default='', max_length=100000)
    pause: str = Field(default='', max_length=100000)
    next: str = Field(default='', max_length=100000)
    dismiss_sharing: bool = False

class ProfilePatch(StrictPatch):
    revision: int = Field(ge=1)
    goals: str = Field(default=None, max_length=100000)
    values: str = Field(default=None, max_length=100000)
    constraints: str = Field(default=None, max_length=100000)
    interests: str = Field(default=None, max_length=100000)
    time_budget: int = Field(default=None, ge=0, le=10080)
    timezone: str = Field(default=None, min_length=1, max_length=100)
    focus_limit: int = Field(default=None, ge=1, le=20)
    review: ReviewPatch = None

class ProjectPatch(StrictPatch):
    title: str = Field(default=None, min_length=1, max_length=300)
    question: str = Field(default=None, max_length=100000)
    why: str = Field(default=None, max_length=100000)
    success_condition: str = Field(default=None, max_length=100000)
    status: Literal['active','paused','done'] = None
    focus_rank: int = Field(default=None, ge=0, le=100)

class OpportunityPatch(StrictPatch):
    organizer: str = Field(default='', max_length=5000)
    official_url: str = Field(default='', max_length=8000)
    deadline: str = Field(default='', max_length=300)
    timezone: str = Field(default='', max_length=100)
    eligibility: str = Field(default='', max_length=100000)
    funding: str = Field(default='', max_length=100000)
    last_verified_at: str = Field(default='', max_length=300)
    evidence: str = Field(default='', max_length=100000)

class ItemPatch(StrictPatch):
    title: str = Field(default=None, max_length=500)
    kind: Literal['paper','repo','opportunity','product','idea','note'] = None
    user_note: str = Field(default=None, max_length=100000)
    project_ids: list[str] = Field(default=None, max_length=100)
    opportunity: OpportunityPatch = None
    corrected_text: str = Field(default=None, max_length=2_000_000)
    saved_only: bool = None

class MessagePatch(StrictPatch):
    question_state: Literal['open','discussed','checked','parked'] = None
    basis: str = Field(default=None, max_length=100000)
    understanding: str = Field(default=None, max_length=100000)
    remaining_questions: str = Field(default=None, max_length=100000)

class ActionPatch(StrictPatch):
    state: Literal['proposed','accepted','done','paused','dropped'] = None
    description: str = Field(default=None, min_length=1, max_length=10000)
    minutes: int = Field(default=None, ge=1, le=480)
    done_condition: str = Field(default=None, min_length=1, max_length=10000)

class DraftPatch(StrictPatch):
    body: str = Field(default=None, max_length=100000)
    public_url: str = Field(default=None, max_length=8000)
