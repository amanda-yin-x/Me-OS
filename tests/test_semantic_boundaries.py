"""Regression evidence from real-model semantic review, using explicit fixtures."""
import pytest


def test_disjoint_selected_quotes_cannot_form_new_verbatim_citation():
    from app.db import init_db,SessionLocal
    from app.services.core import create_item,create_record,add_source
    from app.services.jobs import selected_context,validate_citations
    init_db()
    with SessionLocal.begin() as session:
        item=create_item(session,{'original_text':'SYNTHETIC citation-join source'})
        source=add_source(session,item.id,'First observation. Intervening detail not selected. Last observation.','user_provided_excerpt','https://example.org/synthetic')
        common={'source_version_id':source.id,'paragraph_id':'p1','url':source.data['url']}
        message=create_record(session,'message',{'role':'assistant','body':'SYNTHETIC selected excerpts',
            'citations':[{**common,'quote':'First observation.'},{**common,'quote':'Last observation.'}]})
        draft=create_record(session,'draft',{'format':'short','selected_record_ids':[message.id]})
        context=selected_context(session,draft)
        joined='First observation.\nLast observation.'
        assert joined in context['sources'][0]['paragraphs'][0]['text']
        assert joined not in source.data['paragraphs'][0]['text']
        with pytest.raises(ValueError,match='immutable source paragraph'):
            validate_citations(session,[{**common,'quote':joined}],context['sources'])
        # Each genuinely selected, genuinely verbatim quote remains valid.
        validate_citations(session,[{**common,'quote':'First observation.'},{**common,'quote':'Last observation.'}],context['sources'])
        # Reading the stored paragraph for validation must not expand model input.
        assert 'Intervening detail not selected.' not in context['sources'][0]['paragraphs'][0]['text']


def test_draft_export_preserves_uncertainties_and_selected_provenance(client):
    from app.db import SessionLocal
    from app.models import Record
    project=client.post('/api/projects',json={'title':'SYNTHETIC uncertainty export'}).json()
    outcome=client.post('/api/outcomes',json={'project_id':project['id'],'body':'SYNTHETIC verified quotation only; no training experiment.'}).json()
    draft=client.post('/api/drafts',json={'project_id':project['id'],'format':'short','selected_record_ids':[outcome['id']],'body':'SYNTHETIC concise sharing body.'}).json()
    uncertainties=['Only an abstract was checked; no training experiment was run.','Which implementation details require the full paper?']
    with SessionLocal.begin() as session:
        record=session.get(Record,draft['id'])
        record.data={**record.data,'uncertainties':uncertainties}
    exported=client.get('/api/drafts/'+draft['id']+'/export')
    assert exported.status_code==200
    assert '## Uncertainties and questions to verify' in exported.text
    assert all(text in exported.text for text in uncertainties)
    assert 'Selected records: '+outcome['id'] in exported.text
    assert 'not published' in exported.text
    current=client.get('/api/drafts/'+draft['id']).json()
    assert current['uncertainties']==uncertainties and current['selected_record_ids']==[outcome['id']]
