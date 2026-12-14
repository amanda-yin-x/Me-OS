"""Expected: real worker stop/add/restart imports once, delayed assets wait; isolated simulated phone packets, no iCloud/model."""
import json,os,shutil,sqlite3,subprocess,sys,tempfile,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='career-worker-') as directory:
        root=Path(directory);data=root/'data';inbox=root/'inbox';data.mkdir();inbox.mkdir()
        env={**os.environ,'DATABASE_URL':'sqlite:///'+str(data/'workspace.db'),'DATA_DIR':str(data),'CAPTURE_ARCHIVE_DIR':str(data/'captures'),'CAPTURE_INBOX_DIR':str(inbox),'LLM_MODE':'disabled','KARAKEEP_BASE_URL':'','KARAKEEP_API_KEY':''}
        def run():
            subprocess.run([sys.executable,'-m','app.worker','--once'],cwd=ROOT,env=env,check=True,capture_output=True,timeout=30)
        def counts():
            with sqlite3.connect(data/'workspace.db') as c:return c.execute("select count(*) from records where type='item'").fetchone()[0],c.execute('select count(*) from receipts').fetchone()[0]
        run();assert counts()==(0,0)
        voice=json.loads((ROOT/'shortcuts/examples/voice.json').read_text());voice['capture_id']=str(uuid.uuid4())
        (inbox/'voice.json').write_text(json.dumps(voice,ensure_ascii=False))
        image_dir=inbox/'image';image_dir.mkdir();image_packet=json.loads((ROOT/'shortcuts/examples/screenshot/capture.json').read_text());image_packet['capture_id']=str(uuid.uuid4());(image_dir/'capture.json').write_text(json.dumps(image_packet))
        run();assert counts()==(1,1), 'Missing attachment must not get a premature receipt'
        shutil.copyfile(inbox/'voice.json',inbox/'repeated-voice.json')
        (image_dir/'assets').mkdir();shutil.copyfile(ROOT/'shortcuts/examples/screenshot/assets/synthetic-pixel.png',image_dir/'assets/synthetic-pixel.png')
        later={**voice,'capture_id':str(uuid.uuid4()),'original_text':'SYNTHETIC capture added while worker stopped. 不要更改原文。'};(inbox/'later.json').write_text(json.dumps(later,ensure_ascii=False))
        run();assert counts()==(3,3)
        run();assert counts()==(3,3), 'Another process restart must not duplicate records'
        with sqlite3.connect(data/'workspace.db') as c:
            items=[json.loads(r[0]) for r in c.execute("select data from records where type='item'")]
            assert any(r.get('original_text')==voice['original_text'] and r.get('capture_instruction')==voice['capture_instruction'] for r in items)
            assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
            assert c.execute('pragma foreign_key_check').fetchall()==[]
        assert (inbox/'voice.json').exists() and (image_dir/'assets/synthetic-pixel.png').exists()
        report={'result':'passed','mode':'real fresh worker subprocesses + real local files/SQLite; explicitly simulated phone payloads; AI disabled; no iCloud or device test','expectations':__doc__,'worker_process_runs':4,'final_items':3,'final_receipts':3,'duplicate_packet_ignored':True,'delayed_attachment_waited':True,'original_voice_wording_and_filing_preserved':True,'inbox_originals_retained':True,'integrity':'ok','foreign_keys':'ok'}
        target=ROOT/'test-results/worker-catchup.json';target.parent.mkdir(exist_ok=True);target.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()
