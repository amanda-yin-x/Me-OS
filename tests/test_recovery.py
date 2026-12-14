"""Actual application persistence in new processes, plus complete isolated restore.

Expected: original hashes, relationships, attached bytes, conversation questions,
accepted action/outcome/draft links survive a fresh Python/API process and restore.
No model, network server or iPhone is simulated as a live integration here.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from scripts.backup import create_backup,inspect_database
from scripts.restore import restore_backup


def test_application_backup_restore_and_new_process_continuation(client,tmp_path):
    from app.config import settings
    project=client.post('/api/projects',json={'title':'SYNTHETIC recovery project'}).json()
    text='SYNTHETIC restart 不要丢 20%\nOriginal e\u0301'
    item=client.post('/api/items',json={'original_text':text}).json()
    assert client.patch('/api/items/'+item['id'],json={'project_ids':[project['id']]}).status_code==200
    attachment=b'SYNTHETIC attached bytes for end-to-end restore'
    response=client.post('/api/items/'+item['id']+'/attachments',files={'file':('restore.txt',attachment,'text/plain')})
    assert response.status_code==200,response.text
    attached=response.json()
    thread=client.post('/api/threads',json={'project_id':project['id'],'item_ids':[item['id']],'title':'SYNTHETIC restart question'}).json()
    question=client.post('/api/threads/'+thread['id']+'/messages',json={'body':'Will this history survive a restart?'}).json()
    action=client.post('/api/actions',json={'project_id':project['id'],'thread_id':thread['id'],'item_id':item['id'],'description':'SYNTHETIC verify restore','minutes':5,'done_condition':'Same original hash','state':'accepted'}).json()
    outcome=client.post('/api/outcomes',json={'project_id':project['id'],'action_id':action['id'],'item_id':item['id'],'body':'SYNTHETIC evidence recorded'}).json()
    draft=client.post('/api/drafts',json={'project_id':project['id'],'selected_record_ids':[outcome['id']],'format':'short','body':'SYNTHETIC selected outcome draft'}).json()
    database=Path(settings.database_url.removeprefix('sqlite:///'))
    before=inspect_database(database)
    backup=tmp_path/'snapshot.zip'
    created=create_backup(database,settings.data_dir,backup)
    destination=tmp_path/'isolated'
    restored=restore_backup(backup,destination)
    assert restored['inventory']==before
    assert restored['inventory']['original_hashes'][item['id']]==hashlib.sha256(text.encode()).hexdigest()
    assert (destination/attached['path']).read_bytes()==attachment
    env={**os.environ,'DATABASE_URL':f'sqlite:///{destination}/workspace.db','DATA_DIR':str(destination),'CAPTURE_ARCHIVE_DIR':str(destination/'captures'),'APP_AUTH_DISABLED':'true','LLM_MODE':'disabled','CAPTURE_INBOX_DIR':''}
    code="""
import json,sys
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    thread=client.get('/api/threads/'+sys.argv[1]).json()
    assert any(m['id']==sys.argv[2] for m in thread['messages'])
    response=client.post('/api/threads/'+sys.argv[1]+'/messages',json={'body':'SYNTHETIC continued after real process restart'})
    assert response.status_code==200,response.text
    continued=client.get('/api/threads/'+sys.argv[1]).json()
    assert len(continued['messages'])==len(thread['messages'])+1
    draft=client.get('/api/drafts/'+sys.argv[3]).json()
    assert draft['selected_record_ids']==[sys.argv[4]]
    print(json.dumps({'history_before':len(thread['messages']),'history_after':len(continued['messages']),'draft_id':draft['id']}))
"""
    process=subprocess.run([sys.executable,'-c',code,thread['id'],question['id'],draft['id'],outcome['id']],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True,timeout=30)
    assert process.returncode==0,process.stderr
    result=json.loads(process.stdout)
    assert result['history_before']==1 and result['history_after']==2
    assert inspect_database(database)==before,'Isolated restore must not mutate source database'
