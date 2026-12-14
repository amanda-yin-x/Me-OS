import os,signal,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import settings
p=settings.data_dir/'supervisor.pid'
if not p.exists():raise SystemExit('No workspace supervisor PID file; nothing stopped.')
pid=int(p.read_text())
result=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
if result.returncode or 'scripts/run.py' not in result.stdout:raise SystemExit('PID is stale or belongs to another command; no signal sent.')
os.kill(pid,signal.SIGTERM)
print('Workspace supervisor asked to stop its web server and worker.')
