#!/bin/bash
set -euo pipefail
umask 077
domain=hospital.bjsub.com.ng
cert=/etc/letsencrypt/live/$domain
if [[ ${1:-} == hook ]]; then
  [[ ${CERTBOT_DOMAIN:-} == "$domain" && ${CERTBOT_VALIDATION:-} =~ ^[A-Za-z0-9_-]{20,100}$ ]] || { echo 'STOP: unexpected ACME challenge'; exit 1; }
  f=$(mktemp /run/apt-health-cert-challenge.XXXXXX)
  printf 'HEALTH DNS TXT name: _acme-challenge.%s\nHEALTH DNS TXT value: %s\n' "$domain" "$CERTBOT_VALIDATION" > "$f"
  mv -f "$f" /run/apt-health-cert-challenge.txt
  cat /run/apt-health-cert-challenge.txt
  echo 'Waiting up to 25 minutes for exact TXT at both public resolvers; console may be closed.'
  python3 - "$domain" <<'PY'
import urllib.request,urllib.parse,json,os,re,sys,time
domain=sys.argv[1]; expected=os.environ['CERTBOT_VALIDATION']
query=urllib.parse.urlencode({'name':'_acme-challenge.'+domain,'type':'TXT'})
deadline=time.monotonic()+1500
def matches(base):
    try:
        req=urllib.request.Request(base+'?'+query,headers={'Accept':'application/dns-json','User-Agent':'APT-Smart-Health-Certificate/1.0'})
        with urllib.request.urlopen(req,timeout=8) as r: d=json.load(r)
        return d.get('Status')==0 and any(a.get('type')==16 and a.get('data','').strip('"')==expected for a in d.get('Answer',[]))
    except (OSError,ValueError,TypeError): return False
while time.monotonic()<deadline:
    if matches('https://dns.google/resolve') and matches('https://cloudflare-dns.com/dns-query'):
        print('HEALTH DNS VERIFIED AT BOTH RESOLVERS',flush=True); sys.exit(0)
    time.sleep(10)
print('STOP: expected TXT not visible before deadline',flush=True);sys.exit(1)
PY
  exit 0
fi
[[ $(id -u) == 0 ]] || { echo 'STOP: use root console'; exit 1; }
if [[ -s "$cert/fullchain.pem" ]] && openssl x509 -in "$cert/fullchain.pem" -checkend 604800 -noout && openssl x509 -in "$cert/fullchain.pem" -noout -checkhost "$domain" | grep -Fq 'does match certificate'; then
  echo 'HEALTH CERTIFICATE READY'; exit 0
fi
# End only the exact disconnected, owner-started manual Certbot operation.
if [[ ${1:-} =~ ^[0-9]+$ ]]; then
  python3 - "$1" <<'PY'
import os,sys,signal,time
from pathlib import Path
pid=int(sys.argv[1]); path=Path(f'/proc/{pid}/cmdline')
if path.exists():
    expected=[b'/usr/bin/python3',b'/usr/bin/certbot',b'certonly',b'--manual',b'--preferred-challenges',b'dns',b'--cert-name',b'hospital.bjsub.com.ng',b'-d',b'hospital.bjsub.com.ng']
    if path.read_bytes().split(b'\0')[:-1]!=expected:
        raise SystemExit('STOP: PID does not match the disconnected Hospital certificate command')
    os.kill(pid,signal.SIGTERM)
    for i in range(30):
        if not path.exists() or not path.read_bytes(): break
        time.sleep(0.5)
    else: raise SystemExit('STOP: previous Certbot process is still active')
    print('Disconnected Hospital certificate attempt closed.')
PY
fi
self=$(readlink -f -- "$0")
[[ "$self" =~ ^/[A-Za-z0-9_./-]+$ ]] || exit 1
rm -f /run/apt-health-cert-challenge.txt
certbot certonly --non-interactive --manual --preferred-challenges dns --manual-auth-hook "/bin/bash $self hook" --manual-cleanup-hook /bin/true --cert-name "$domain" -d "$domain"
[[ -s "$cert/fullchain.pem" ]]
openssl x509 -in "$cert/fullchain.pem" -noout -checkhost "$domain" | grep -Fq 'does match certificate'
echo 'HEALTH CERTIFICATE READY'

