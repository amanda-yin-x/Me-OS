"""Inspect only known capture/Tailscale paths; never read unrelated iCloud files.

--prepare-inbox may create CareerInbox ONLY inside an existing native Shortcuts
container. It does not sign in, install apps, edit .env, or claim phone sync works.
"""
import argparse,json,shutil,subprocess
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-inbox',action='store_true')
    args=parser.parse_args()
    home=Path.home()
    candidates=[home/'Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents',home/'Library/Mobile Documents/com~apple~CloudDocs/Shortcuts']
    existing=[p for p in candidates if p.is_dir()]
    report={'scope':'Known-directory existence checks only; no unrelated file contents read','existing_shortcuts_directories':[str(p) for p in existing],'candidate_inboxes':[{'path':str(p/'CareerInbox'),'exists':(p/'CareerInbox').is_dir()} for p in existing],'phone_verification':'Not performed','icloud_sync_verification':'Not performed'}
    if args.prepare_inbox:
        if len(existing)!=1:
            raise SystemExit('Cannot choose unambiguously: select existing Shortcuts directory in Finder; no new inbox created')
        inbox=existing[0]/'CareerInbox'
        inbox.mkdir(mode=0o700,exist_ok=True)
        report['prepared_inbox']=str(inbox)
        report['next_configuration']='Set CAPTURE_INBOX_DIR to this actual path; select the matching Shortcuts/CareerInbox folder in iPhone Files'
    cli=shutil.which('tailscale')
    if not cli:
        cli=next((str(p) for p in [Path('/Applications/Tailscale.app/Contents/MacOS/Tailscale'),home/'Applications/Tailscale.app/Contents/MacOS/Tailscale'] if p.is_file()),None)
    report['tailscale_cli']=cli
    if cli:
        try:
            result=subprocess.run([cli,'status','--json'],capture_output=True,text=True,timeout=5)
        except subprocess.TimeoutExpired:
            report['tailscale_status']='Installed; status timed out while macOS permission/onboarding or sign-in is pending'
            print(json.dumps(report,ensure_ascii=False,indent=2));return
        if result.returncode==0:
            state=json.loads(result.stdout)
            self=state.get('Self') or {}
            report['tailscale']={'backend_state':state.get('BackendState'),'self_dns_name':self.get('DNSName'),'online':self.get('Online')}
            serve=subprocess.run([cli,'serve','status'],capture_output=True,text=True,timeout=20)
            report['serve_status']=serve.stdout.strip() if serve.returncode==0 else 'Unavailable'
        else:report['tailscale_status']='CLI present, daemon/status unavailable; human sign-in may be required'
    else:report['tailscale_status']='Not installed in standard paths; no private HTTPS URL available'
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
