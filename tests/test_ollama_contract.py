"""Ollama HTTP/schema fixture checks; no claim of real model inference."""
import json
import httpx
import pytest


def test_ollama_structured_local_request_and_metadata(monkeypatch):
    from app.adapters import ollama
    from app.schemas import Answer
    from app.config import settings
    monkeypatch.setattr(settings,'llm_mode','ollama')
    monkeypatch.setattr(settings,'ollama_model','SYNTHETIC-TEST-MODEL')
    seen=[]
    result={'answer':'SYNTHETIC model test response','citations':[],'coverage':'insufficient','uncertainties':['No actual source'],'suggested_check':None}
    def handle(request):
        seen.append(request)
        payload=json.loads(request.content)
        assert request.url.path=='/api/chat'
        assert payload['model']=='SYNTHETIC-TEST-MODEL' and payload['stream'] is False
        assert payload['format']['type']=='object'
        assert payload['messages'][0]['role']=='system'
        assert payload['messages'][1]['role']=='user'
        assert payload['options']['num_ctx']==settings.ollama_context
        assert payload['options']['num_predict']==settings.ollama_output
        return httpx.Response(200,json={'message':{'content':json.dumps(result)}})
    real_client=httpx.Client
    monkeypatch.setattr(ollama.httpx,'Client',lambda **kw:real_client(transport=httpx.MockTransport(handle),**kw))
    answer,metadata=ollama.generate('answer',{'question':'SYNTHETIC question','sources':[]},Answer)
    assert answer=={**result,'coverage':'no_source_content'} and len(seen)==1
    assert metadata['model']=='SYNTHETIC-TEST-MODEL' and metadata['prompt_version']==ollama.PROMPT_VERSION
    assert len(metadata['input_hash'])==64 and metadata['generated_at']
    assert 'question' not in metadata


@pytest.mark.parametrize('content',['not valid JSON','{"answer":"missing required citation and coverage fields"}'])
def test_ollama_rejects_malformed_outputs(monkeypatch,content):
    from app.adapters import ollama
    from app.schemas import Answer
    from app.config import settings
    monkeypatch.setattr(settings,'llm_mode','ollama')
    monkeypatch.setattr(settings,'ollama_model','SYNTHETIC-TEST-MODEL')
    def handle(request):return httpx.Response(200,json={'message':{'content':content}})
    real_client=httpx.Client
    monkeypatch.setattr(ollama.httpx,'Client',lambda **kw:real_client(transport=httpx.MockTransport(handle),**kw))
    with pytest.raises(ValueError):ollama.generate('answer',{'question':'SYNTHETIC'},Answer)


def test_disabled_ollama_never_calls_network(monkeypatch):
    from app.adapters import ollama
    from app.schemas import Answer
    from app.config import settings
    monkeypatch.setattr(settings,'llm_mode','disabled')
    def forbidden(*args,**kwargs):raise AssertionError('Disabled mode attempted network')
    monkeypatch.setattr(ollama.httpx,'Client',forbidden)
    with pytest.raises(RuntimeError,match='disabled'):ollama.generate('answer',{},Answer)

def test_source_coverage_is_authoritative_not_model_claim(monkeypatch):
    from app.adapters import ollama
    from app.schemas import Answer
    from app.config import settings
    monkeypatch.setattr(settings,'llm_mode','ollama')
    monkeypatch.setattr(settings,'ollama_model','SYNTHETIC-TEST-MODEL')
    model={'answer':'Fixture','citations':[],'coverage':'full_text','uncertainties':[],'suggested_check':None}
    real_client=httpx.Client
    transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'message':{'content':json.dumps(model)}}))
    monkeypatch.setattr(ollama.httpx,'Client',lambda **kw:real_client(transport=transport,**kw))
    output,metadata=ollama.generate('answer',{'question':'Test','sources':[{'source_version_id':'00000000-0000-4000-8000-000000000001','coverage':'abstract_only','paragraphs':[{'id':'p1','text':'A saved abstract'}]}]},Answer)
    assert output=={**model,'coverage':'abstract_only'}
    assert len(metadata['prompt_hash'])==64

def test_json_schema_restricts_citations_to_selected_sources(monkeypatch):
    from app.adapters import ollama
    from app.schemas import Answer
    from app.config import settings
    monkeypatch.setattr(settings,'llm_mode','ollama');monkeypatch.setattr(settings,'ollama_model','SYNTHETIC-TEST-MODEL')
    schemas=[]
    def handle(request):
        schemas.append(json.loads(request.content)['format'])
        return httpx.Response(200,json={'message':{'content':json.dumps({'answer':'Test','citations':[],'coverage':'invented','uncertainties':[],'suggested_check':None})}})
    real=httpx.Client;monkeypatch.setattr(ollama.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    ollama.generate('answer',{'sources':[]},Answer)
    assert schemas[-1]['properties']['citations']['maxItems']==0
    ollama.generate('answer',{'sources':[{'source_version_id':'selected-source','coverage':'abstract_only','paragraphs':[{'id':'p2','text':'Text'}]}]},Answer)
    citation=schemas[-1]['$defs']['Citation']['properties']
    assert citation['source_version_id']['enum']==['selected-source']
    assert citation['paragraph_id']['enum']==['p2']

@pytest.mark.parametrize('format', ['blog', 'youtube', 'podcast'])
def test_long_draft_rejects_one_paragraph_instead_of_required_outline(monkeypatch, format):
    from app.adapters import ollama
    from app.schemas import DraftOutput
    from app.config import settings
    monkeypatch.setattr(settings, 'llm_mode', 'ollama')
    monkeypatch.setattr(settings, 'ollama_model', 'SYNTHETIC-TEST-MODEL')
    real = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'message': {'content': json.dumps({'body': 'One unsupported-format paragraph', 'citations': [], 'uncertainties': []})}}))
    monkeypatch.setattr(ollama.httpx, 'Client', lambda **kw: real(transport=transport, **kw))
    with pytest.raises(ValueError):
        ollama.generate('draft', {'format': format, 'sources': [], 'selected_records': []}, DraftOutput)

def test_draft_keeps_selected_original_attribution_without_model_control():
    from app.adapters.draft_formats import preserve_wording
    original='Acceptance validation record, not a personal research claim: no experiment was performed.\nExact e\u0301 wording.'
    rendered=preserve_wording('AI-organized observations.', {'selected_records':[{'id':'selected-id','type':'outcome','body':original}], 'unselected_secret':'DO NOT READ THIS'})
    assert '> Acceptance validation record, not a personal research claim: no experiment was performed.' in rendered
    assert '> Exact e\u0301 wording.' in rendered
    assert 'DO NOT READ THIS' not in rendered
    assert rendered.index('Selected wording (verbatim excerpts)') < rendered.index('AI-organized draft')
