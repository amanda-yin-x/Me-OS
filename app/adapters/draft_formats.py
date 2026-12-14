"""Require actual format sections, then render them into the editable draft body."""
from pydantic import Field, create_model
from typing import Annotated
from app.schemas import Strict, Citation

FORMATS = {
    'short': [('body', 'Learning note')],
    'blog': [('question', 'Question'), ('argument', 'Argument / hypothesis'), ('evidence', 'Recorded evidence'), ('limitations', 'Limitations'), ('open_questions', 'Open questions')],
    'youtube': [('opening', '0:00–0:30 · Question and context'), ('demo', '0:30–1:30 · Demo order'), ('observations', '1:30–2:20 · Recorded observations'), ('limits', '2:20–3:00 · Limits and open question'), ('shots', 'Shots to record (planned, not completed)')],
    'podcast': [('theme', 'Theme'), ('context', 'Opening context and evidence'), ('discussion', 'Discussion questions'), ('interview', 'Interview outline and follow-up questions'), ('limits', 'Limits and unresolved questions')],
}

def output_schema(format):
    fields = {key: (str, Field(min_length=1)) for key, _ in FORMATS[format]}
    if format=='podcast':
        question=Annotated[str, Field(min_length=10,pattern=r'[?？]$')]
        for key in ('discussion','interview'):
            fields[key]=(list[question],Field(min_length=3,max_length=6,description='Specific proposed discussion/interview questions, each ending with a question mark. No invented guest or completed interview.'))
    if format=='youtube':
        fields['demo']=(list[str],Field(min_length=2,max_length=5,description='Ordered planned screen demonstration steps. Only actual recorded checks may be described as completed. Matching quote text establishes only quote existence, not system accuracy, semantic support or scientific validity.'))
        fields['shots']=(list[str],Field(min_length=2,max_length=6,description='Concrete screen shots to record in future.'))
    fields.update(citations=(list[Citation], Field(default_factory=list)), uncertainties=(list[str], Field(default_factory=list)))
    return create_model('StructuredDraft_' + format, __base__=Strict, **fields)

def render(format, output):
    if format == 'short': return output
    return {'body': '\n\n'.join('## ' + title + '\n\n' + ('\n'.join(str(i+1)+'. '+value for i,value in enumerate(output[key])) if isinstance(output[key],list) else output[key]) for key,title in FORMATS[format]), 'citations': output['citations'], 'uncertainties': output['uncertainties']}

def preserve_wording(body, context):
    """Keep attribution outside model control, using only the explicit allowlist.

    Excerpts are review context, separate from the requested-length AI text.
    They remain editable as part of the draft; no unselected data is read.
    """
    excerpts = []
    for record in context.get('selected_records', []):
        original = next((record.get(k) for k in ('body', 'original_text', 'user_note', 'description') if record.get(k)), '')
        if not original: continue
        excerpt = original[:400]
        quoted = '\n'.join('> ' + line for line in excerpt.splitlines())
        label = record['type'] + ((' · ' + str(record.get('role') or record.get('state'))) if record.get('role') or record.get('state') else '')
        excerpts.append('Record ' + record['id'] + ' · ' + label + '\n\n' + quoted + ('\n\n[Excerpt truncated; consult selected record for full wording.]' if len(original)>400 else ''))
    if not excerpts: return body
    return '## Selected wording (verbatim excerpts)\n\nReview references, separate from the requested-length draft.\n\n' + '\n\n'.join(excerpts) + '\n\n## AI-organized draft\n\n' + body
