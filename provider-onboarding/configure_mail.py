#!/usr/bin/env python3
"""Configure an isolated send-only key after delivering one owner-authorized test."""
import getpass,json,os,re,stat,tempfile,urllib.request,urllib.error
from pathlib import Path
CONFIG=Path('/opt/apt-smart-health-onboarding/service.env')
DEST='contact.aprotech@gmail.com'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None

def safe_provider_error(error):
    # Do not echo request/response bodies, arbitrary headers or credentials.
    try:
        body=error.read(8192).decode('utf-8',errors='replace')
        try: payload=json.loads(body)
        except (ValueError,TypeError): payload=None
        if isinstance(payload,dict):
            name=payload.get('name','')
            message=str(payload.get('message','')).lower()
            if 'domain' in message and ('not verified' in message or 'verify your domain' in message or 'unverified' in message):
                return 'SENDER DOMAIN NOT VERIFIED'
            if 'domain' in message and ('permission' in message or 'restricted' in message or 'not authorized' in message):
                return 'KEY DOMAIN SCOPE MISMATCH'
            if 'suspend' in message or 'paused' in message or 'disabled' in message:
                return 'PROVIDER ACCOUNT OR KEY RESTRICTED'
            if 'api key' in message and ('invalid' in message or 'not valid' in message or 'not found' in message):
                return 'API KEY INVALID'
            if name in ('validation_error','restricted_api_key','invalid_api_key','missing_api_key','rate_limit_exceeded','daily_quota_exceeded','monthly_quota_exceeded','security_error','invalid_access'):
                return 'PROVIDER JSON ERROR: '+name
            return 'PROVIDER JSON ERROR: unclassified'
        if 'cloudflare' in body.lower() or '<html' in body.lower() or '<!doctype html' in body.lower():
            return 'HTTP GATEWAY BLOCK (HTML RESPONSE)'
        return 'NON-JSON HTTP RESPONSE'
    except Exception:
        return 'RESPONSE FORMAT UNAVAILABLE'

def verify_and_store(path,key,opener):
    if not re.fullmatch(r're_[A-Za-z0-9_-]{10,200}',key): raise ValueError('Unexpected key format')
    if path.is_symlink() or not path.is_file(): raise ValueError('Invalid service configuration path')
    if stat.S_IMODE(path.stat().st_mode)!=0o600: raise ValueError('Service configuration must be private')
    old=path.read_text()
    if 'HEALTH_ONBOARD_MODE=local\n' not in old or 'HEALTH_SIGNUPS_OPEN=0\n' not in old: raise ValueError('Registration must remain closed during setup')
    if any(line.startswith('HEALTH_RESEND_KEY=') for line in old.splitlines()): raise ValueError('A key is already configured; inspect instead of replacing it')
    data={'from':'APT Smart Health <health@notify.bjsub.com.ng>','to':[DEST],'subject':'APT Smart Health | Email connection test','text':'Alpha Proficiencies Technology — this is the authorized Smart Health email configuration test. No patient or provider account was created.','html':'<div style="font-family:Arial;color:#124f4a"><h2>APT Smart Health</h2><p>Alpha Proficiencies Technology</p><p>This is your email connection test. No account or clinical service was activated.</p></div>'}
    req=urllib.request.Request('https://api.resend.com/emails',data=json.dumps(data).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','User-Agent':'APT-Smart-Health/1.0','Idempotency-Key':'apt-smart-health/initial-mail-test-2026-12-25'},method='POST')
    with opener.open(req,timeout=15) as resp:
        if resp.status not in (200,201) or not json.loads(resp.read(4096)).get('id'): raise RuntimeError('Email test not accepted')
    fd,filename=tempfile.mkstemp(dir=path.parent,prefix='.mail-config-'); t=Path(filename)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w') as f:
            f.write(old.rstrip('\n')+'\nHEALTH_RESEND_KEY='+key+'\n'); f.flush(); os.fsync(f.fileno())
        os.replace(t,path)
    finally: t.unlink(missing_ok=True)

def main():
    if os.geteuid()!=0: raise SystemExit('STOP: use trusted root console')
    if CONFIG.parent.is_symlink() or CONFIG.stat().st_uid!=0: raise SystemExit('STOP: unexpected configuration owner')
    print('This sends ONE test message to the APT company inbox and stores the separate key privately. No production service is restarted.')
    if input('Send the test and save key? Type YES: ').strip()!='YES': raise SystemExit('Cancelled')
    key=getpass.getpass('Paste the Smart Health sending-only Resend key (hidden): ').strip()
    try: verify_and_store(CONFIG,key,urllib.request.build_opener(NoRedirect()))
    except urllib.error.HTTPError as e: raise SystemExit(f'STOP: HTTP {e.code} — {safe_provider_error(e)}; key not saved')
    except (ValueError,RuntimeError,OSError): raise SystemExit('STOP: test/configuration not confirmed; do not retry blindly')
    print('HEALTH EMAIL TEST ACCEPTED — KEY STORED PRIVATELY')
if __name__=='__main__': main()

