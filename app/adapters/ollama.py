import json
from pathlib import Path
import httpx
from app.config import settings
from app.services.core import digest
from app.models import utcnow
from app.prompts import PROMPT_VERSION
from app.adapters import draft_formats
def generate(kind,context,schema):
    if settings.llm_mode!='ollama':raise RuntimeError('AI disabled; saved records remain available for manual work')
    if not settings.ollama_model:raise RuntimeError('No local Ollama model configured')
    prompt=(Path(__file__).parents[1]/'prompts'/f'{kind}.{PROMPT_VERSION}.txt').read_text()
    content=json.dumps(context,ensure_ascii=False)
    # A conservative character bound leaves headroom for bilingual tokens and output.
    if len(content)>max(4000,settings.ollama_context*2):raise ValueError('Selected context is too large; choose fewer sources or shorter records')
    if kind=='draft':schema=draft_formats.output_schema(context['format'])
    response_schema=schema.model_json_schema()
    if 'citations' in response_schema.get('properties',{}):
        allowed=context.get('sources',[])
        if not allowed:response_schema['properties']['citations']['maxItems']=0
        else:
            citation=response_schema.get('$defs',{}).get('Citation',{}).get('properties',{})
            if citation:
                citation['source_version_id']['enum']=list(dict.fromkeys(v['source_version_id'] for v in allowed))
                citation['paragraph_id']['enum']=list(dict.fromkeys(p['id'] for v in allowed for p in v['paragraphs']))
    with httpx.Client(timeout=settings.ollama_timeout,trust_env=False) as client:
        response=client.post(settings.ollama_base_url.rstrip('/')+'/api/chat',json={'model':settings.ollama_model,'stream':False,'format':response_schema,'messages':[{'role':'system','content':prompt+'\nRequired JSON schema:\n'+json.dumps(response_schema,ensure_ascii=False)},{'role':'user','content':content}],'options':{'temperature':0,'num_ctx':settings.ollama_context,'num_predict':settings.ollama_output}})
        response.raise_for_status()
    parsed=schema.model_validate_json(response.json()['message']['content'])
    output=parsed.model_dump()
    if kind=='draft':
        output=draft_formats.render(context['format'],output)
        output['body']=draft_formats.preserve_wording(output['body'],context)
    if kind=='answer':
        # Access coverage is a measured property of stored sources, never an LLM judgment.
        labels=list(dict.fromkeys(s.get('coverage','unknown') for s in context.get('sources',[])))
        output['coverage']='; '.join(labels) if labels else 'no_source_content'
    return output,{'model':settings.ollama_model,'prompt_version':PROMPT_VERSION,'input_hash':digest(content),'prompt_hash':digest(prompt),'generated_at':utcnow()}
