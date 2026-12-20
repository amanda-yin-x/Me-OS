"""Rehearse a hosted install with a disposable PostgreSQL cluster on a private Unix socket."""
from pathlib import Path
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


def run():
    import httpx
    import socket
    from uuid import uuid4
    with tempfile.TemporaryDirectory(prefix='meos-pg-', dir='/tmp') as tmp:
        folder = Path(tmp)
        cluster = folder/'postgres'
        def pg(*args):
            subprocess.run(args, stdout=subprocess.DEVNULL, check=True, cwd=folder)
        pg('initdb', '-D', str(cluster), '-A', 'trust', '-U', 'meos', '--no-locale', '-E', 'UTF8')
        pg('pg_ctl','-D',str(cluster),'-l',str(folder/'postgres.log'),'-w','-o',f"-k {folder} -c listen_addresses='' -c shared_buffers=12MB",'start')
        server = None
        try:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0))
                port = sock.getsockname()[1]
            auth=('owner',secrets.token_urlsafe(32))
            data=folder/'scratch'
            env={**os.environ,'DATABASE_URL':'postgresql://meos@/postgres?host='+quote(tmp,safe=''),
                 'HOSTED':'true','APP_USERNAME':auth[0],'APP_PASSWORD':auth[1],'APP_AUTH_DISABLED':'false',
                 'DATA_DIR':str(data),'CAPTURE_ARCHIVE_DIR':str(data/'captures'),'CAPTURE_INBOX_DIR':'',
                 'KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':'','LLM_MODE':'disabled','WORKER_POLL_SECONDS':'1'}
            base=f'http://127.0.0.1:{port}'
            c=httpx.Client(base_url=base,auth=auth,trust_env=False,timeout=15)
            def start():
                nonlocal server
                subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,check=True)
                server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                    '--port',str(port),'--log-level','warning'],cwd=ROOT,env=env)
                for _ in range(100):
                    if server.poll() is not None:raise RuntimeError('Hosted test process exited')
                    try:
                        if c.get('/api/status').status_code == 200:return
                    except httpx.ConnectError:pass
                    time.sleep(.1)
                raise AssertionError('Hosted app unavailable')
            def stop():
                nonlocal server
                if server and server.poll() is None:
                    server.terminate()
                    server.wait(timeout=15)
                server=None
            start()
            assert c.get('/healthz',auth=None).status_code==200
            assert c.get('/api/items',auth=None).status_code==401
            assert c.get('/docs').status_code==404
            assert c.get('/api/items',auth=('owner','bad')).status_code==401
            assert c.post('/api/items',json={'original_text':'wrong origin'},headers={'Origin':'https://elsewhere.invalid'}).status_code==403
            note='SYNTHETIC paper · 保留否定，不要申请。\n20% e\u0301'
            file=b'temporary attachment bytes'
            key=str(uuid4())
            def send():
                return c.post('/api/items/upload',data={'original_text':note},files={'file':('note.txt',file,'text/plain')},
                              headers={'Idempotency-Key':key}).raise_for_status().json()
            item=send()
            assert send()['id']==item['id']
            assert c.get('/api/items',params={'q':'paper'}).json()['total']==1
            project=c.post('/api/projects',json={'title':'SYNTHETIC hosted example','focus_rank':1}).raise_for_status().json()
            c.patch('/api/items/'+item['id'],json={'project_ids':[project['id']]}).raise_for_status()
            attachment=c.get('/api/items/'+item['id']).json()['attachments'][0]
            # One real worker job without an external request: the source guard
            # rejects numeric loopback before connecting. This also tests wake on write.
            test_link=c.post('/api/items',json={'original_url':'http://127.0.0.1/private'}).raise_for_status().json()
            for _ in range(100):
                state=c.get('/api/items/'+test_link['id']).raise_for_status().json()
                if state.get('retrieval_state')=='failed':break
                time.sleep(.1)
            assert state['retrieval_state']=='failed' and state['original_url']=='http://127.0.0.1/private'
            assert c.get('/api/discovery/sources').status_code==200
            assert c.get('/api/planning').status_code==200
            assert c.get('/api/projects/'+project['id']+'/evidence').status_code==200
            assert c.get('/api/deadlines').status_code==200
            assert c.get('/api/inbox').status_code==405
            assert c.post('/api/inbox',json={},auth=None).status_code==400
            original=c.post('/api/captures',json={'schema_version':1,'capture_id':str(uuid4()),
                 'created_at':'2026-12-20T12:00:00Z','original_text':'SYNTHETIC voice','input_method':'dictation'}).raise_for_status().json()
            stop()
            shutil.rmtree(data)
            start()
            assert c.get('/api/attachments/'+attachment['id']).raise_for_status().content==file
            assert c.get('/api/captures/'+original['capture_id']).json()['item_id']==original['item_id']
            assert c.get('/api/projects/'+project['id']).json()['items'][0]['original_text']==note
            assert c.get('/api/items',params={'q':'否定'}).json()['total']==1
            assert send()['id']==item['id']
            assert c.get('/api/items').json()['total']==3
            import psycopg
            with psycopg.connect(env['DATABASE_URL']) as conn:
                assert conn.execute("select count(*) from file_blobs").fetchone()[0]==2
                assert conn.execute("select count(*) from receipts").fetchone()[0]==1
            # Full PostgreSQL backup to an independent database on the disposable socket.
            dump=folder/'check.dump'
            opts=['-h',tmp,'-U','meos']
            pg('pg_dump',*opts,'-Fc','-f',str(dump),'postgres')
            pg('createdb',*opts,'verify')
            pg('pg_restore',*opts,'--exit-on-error','--no-owner','--dbname=verify',str(dump))
            with psycopg.connect(env['DATABASE_URL'].replace('/postgres?', '/verify?')) as restored:
                assert restored.execute('select contents from file_blobs where path=%s',(attachment['path'],)).fetchone()[0]==file
                assert restored.execute('select count(*) from receipts').fetchone()[0]==1
                assert restored.execute('select count(*) from links where owner_id=%s and target_id=%s',(item['id'],project['id'])).fetchone()[0]==1
            print('PASS PostgreSQL migrations, authentication, search, job wake, file and capture persistence, scratch disk loss, independent pg_dump and pg_restore.')
        finally:
            if server and server.poll() is None:
                server.terminate()
                server.wait(timeout=15)
            pg('pg_ctl','-D',str(cluster),'-w','-m','fast','stop')


if __name__=='__main__':
    run()
