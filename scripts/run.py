"""Foreground supervisor: Ctrl-C cleanly stops both owned processes."""
import argparse,os,signal,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT);sys.path.insert(0,str(ROOT))
from app.config import settings

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);args=parser.parse_args()
    subprocess.run([sys.executable,'-m','alembic','upgrade','head'],check=True)
    from app.main import password
    if not settings.app_auth_disabled:password()
    settings.data_dir.mkdir(parents=True,exist_ok=True)
    pidfile=settings.data_dir/'supervisor.pid'
    if pidfile.exists():
        try:os.kill(int(pidfile.read_text()),0)
        except (ProcessLookupError,ValueError):pass
        else:raise SystemExit('An existing supervisor is running. Use scripts/stop.sh before restarting.')
    pidfile.write_text(str(os.getpid()))
    processes=[]
    def stop(*_):
        for p in processes:
            if p.poll() is None:p.terminate()
    signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop)
    try:
        processes.append(subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(args.port)]))
        time.sleep(1)
        if processes[0].poll() is not None:raise SystemExit('Web server could not start. See bind/configuration error above; worker was not started.')
        processes.append(subprocess.Popen([sys.executable,'-m','app.worker']))
        print(f'Open http://127.0.0.1:{args.port} — username {settings.app_username}.',flush=True)
        print(f'Password: read {settings.data_dir / "app-password.txt"} locally, or use APP_PASSWORD from .env. Ctrl-C stops both services.',flush=True)
        while all(p.poll() is None for p in processes):time.sleep(.5)
    finally:
        stop()
        for p in processes:
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait()
        pidfile.unlink(missing_ok=True)
if __name__=='__main__':main()
