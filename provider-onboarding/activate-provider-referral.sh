#!/bin/bash
set -euo pipefail
umask 077
r=/opt/apt-smart-health-onboarding
svc=apt-smart-health-onboarding.service
timer=health-referral-worker.timer
key=/root/.secrets/apt-health-referral-pair.key
envfile=$r/referral.env
drop=/etc/systemd/system/$svc.d
cfg=$drop/90-provider-referral.conf
domain=hospital.bjsub.com.ng
db=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
[[ $(id -u) == 0 && -f "$key" && ! -L "$key" && $(stat -c '%u:%a' "$key") == 0:600 ]]
[[ ! -e "$envfile" && ! -L "$envfile" && ! -e "$cfg" && ! -L "$cfg" && ! -L "$drop" ]]
systemctl is-active --quiet "$svc"
[[ $(systemctl show "$svc" -p WorkingDirectory --value) == "$r" ]]
if systemctl is-active --quiet "$timer"; then echo "STOP: referral timer already active"; exit 1; fi
exec 9>/run/apt-health-hq-rollout.lock
flock -n 9 || { echo 'STOP: Health deployment still running'; exit 1; }
journalctl -u apt-health-provider-referral-stage -n 40 --no-pager | grep -F 'HEALTH REFERRAL CODE AND ADDITIVE MIGRATION STAGED' >/dev/null
(cd "$r"; sha256sum -c <<'CHECKSUMS'
09164e6879fcc12a7c2e09bc0ac5c6b874389de54e05d4d0d656c0817f2a2b2e  onboard/models.py
5eb08180a949a2ab07ccf80de0cdadd09ddebeb493defb99a369be81aa108a3e  onboard/views.py
3130f5a74c82522da560ccdb4c0872b6b7eaa4bb5619b2c5d892a50ca0d1e579  onboard/urls.py
8e0c69126fc765006900f78e6caebec107ff42f862f11700ab24c933eb20981a  onboard/settings.py
dde0b35d2b1f4c445c7602715578f1dea33107a1a17dd7afb3a6ddd0c7be8808  onboard/templates/screen.html
8cd2b0bcfc399bad2f265229e9762dc7e37ea819510e9ba4c5be1d7f8894b7ae  onboard/referral.py
eca0d4c3d47f4f32a1171e712a3f5c5ba35da7244ea1e60bc8adae5a1c967516  onboard/migrations/0020_provider_referral.py
CHECKSUMS
)
# Read-only signed lookup proves the Global pairing; never output the secret.
python3 - "$key" <<'LOOKUP'
import hashlib,hmac,json,re,sys,time,uuid,urllib.request
from pathlib import Path
s=Path(sys.argv[1]).read_text().strip()
assert re.fullmatch(r'[A-Za-z0-9_-]{64}',s)
p='smart-health'; t=str(int(time.time())); n=str(uuid.uuid4())
raw=json.dumps({'action':'lookup','query':'APT-TEST-NOT-REAL','mode':'exact_code'},separators=(',',':')).encode()
sig=hmac.new(s.encode(),b'\n'.join([p.encode(),t.encode(),n.encode(),raw]),hashlib.sha256).hexdigest()
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k):return None
q=urllib.request.Request('https://global.apnprotocol.ng/api/referrals/product',data=raw,headers={'Content-Type':'application/json','X-APT-Product':p,'X-APT-Timestamp':t,'X-APT-Nonce':n,'X-APT-Signature':sig})
try:
 with urllib.request.build_opener(NoRedirect).open(q,timeout=15) as res:
  assert res.status==200 and json.load(res).get('matches')==[]
except Exception:raise SystemExit('STOP: Global Health lookup did not verify') from None
print('Global Health pairing verified privately.')
LOOKUP
python3 - "$db" <<'ROOMS'
import sqlite3,sys
c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True)
for table in ('onboard_consultationroom','onboard_operationsconference'):
 if c.execute(f'SELECT COUNT(*) FROM {table} WHERE ended=0 AND expires>CURRENT_TIMESTAMP').fetchone()[0]:raise SystemExit('STOP: active video room; retry after it ends')
assert c.execute("SELECT COUNT(*) FROM django_migrations WHERE app='onboard' AND name='0020_provider_referral'").fetchone()[0]==1
print('No active video rooms; additive migration confirmed.')
ROOMS
changed=no;ok=no
cleanup(){
 if [[ $changed == yes && $ok != yes ]]; then
  systemctl disable --now "$timer" >/dev/null 2>&1 || true
  rm -f -- "$cfg" "$envfile"
  systemctl daemon-reload
  systemctl restart "$svc" || true
  echo 'HEALTH REFERRAL ACTIVATION ROLLED BACK'
 fi
}
trap cleanup EXIT
changed=yes
mkdir -p "$drop"
{
 printf 'HEALTH_REFERRAL_ENABLED=1\nAPT_GLOBAL_HEALTH_REFERRAL_SECRET='
 tr -d '\r\n' <"$key"
 printf '\n'
} >"$envfile"
chmod 600 "$envfile"
printf '[Service]\nEnvironmentFile=%s\n' "$envfile" >"$cfg"
chmod 644 "$cfg"
systemctl daemon-reload
systemd-analyze verify "/etc/systemd/system/$svc" /etc/systemd/system/health-referral-worker.service /etc/systemd/system/health-referral-worker.timer
systemctl restart "$svc"
probe(){ curl --noproxy '*' -fsS --max-time 10 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
code(){ curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for i in {1..30}; do if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi; sleep 2; done
[[ $ready == yes ]]
page=$(probe 'register/?ref=APT-TEST-NOT-REAL')
grep -Fq 'health-referral-choice' <<<"$page" || { echo 'STOP: provider intake is closed or referral field missing'; exit 1; }
page=$(probe 'patient/register/'); if grep -Fq 'health-referral-choice' <<<"$page"; then echo 'STOP: unexpected patient referral field'; exit 1; fi
page=$(probe 'plans/?role=hospital'); grep -Fq '14-day software trial' <<<"$page"
[[ $(code 'office/security/') == 403 && $(code 'super-admin/') == 302 && $(code 'health-referral.js') == 200 ]]
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$domain:443:127.0.0.1" -H 'Content-Type: application/json' -d '{"query":"APT-TEST-NOT-REAL","mode":"exact_code"}' "https://$domain/provider/referral-lookup/") == 403 ]]
systemctl start health-referral-worker.service
systemctl enable --now "$timer"
systemctl is-active --quiet "$timer"
ok=yes
echo 'HEALTH REFERRAL LIVE — PROVIDERS ONLY — MFA AND TRIAL RETAINED — DELIVERY TIMER ACTIVE'
