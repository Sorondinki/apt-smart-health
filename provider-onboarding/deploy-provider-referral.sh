#!/bin/bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
r=/opt/apt-smart-health-onboarding
s=apt-smart-health-onboarding.service
domain=hospital.bjsub.com.ng
db=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
[[ $(id -u) == 0 && ! -L "$r" && $(systemctl show "$s" -p WorkingDirectory --value) == "$r" && -f "$db" ]]
systemctl is-active --quiet "$s"
exec 9>/run/apt-health-hq-rollout.lock
flock -n 9 || { echo 'STOP: another Health rollout is running'; exit 1; }
if pgrep -f '[m]anage.py rotate_office_mfa' >/dev/null; then echo 'STOP: Authenticator operations active'; exit 1; fi
# First install only: leave current live intake and all other services unchanged.
[[ ! -e "$r/referral.env" && ! -L "$r/referral.env" ]]
[[ $(systemctl show "$s" -p User --value) == apt-smart-health-onboarding ]]
oldfiles=(onboard/models.py onboard/views.py onboard/urls.py onboard/settings.py onboard/templates/screen.html)
newfiles=(onboard/referral.py onboard/migrations/0020_provider_referral.py onboard/management/commands/deliver_provider_referrals.py onboard/test_referral.py static/health-referral.js)
units=(health-referral-worker.service health-referral-worker.timer)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${units[@]}"; do [[ ! -e "/etc/systemd/system/$f" && ! -L "/etc/systemd/system/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
677c95926025ac7412f1ef7a0f719bffff490709ae99b4abc36db3c3b91a8e78  onboard/models.py
65f484cdf582a454d519f177301cd3df365c8a4bd68ccaf7afb4eb91df988910  onboard/views.py
9ffca5cf6f2b6fae79042592e60b2d01824acd75ad71de1b80214ccc122739b6  onboard/urls.py
bdc8293bc04f65e1f2aa4b3882c2d23b5a962440ed440216f5b53635c81c6177  onboard/settings.py
7576e62094449e66a6c8fa0f8145030e1c0fd006dd47e76deb24eaedeacf8c23  onboard/templates/screen.html
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
09164e6879fcc12a7c2e09bc0ac5c6b874389de54e05d4d0d656c0817f2a2b2e  onboard/models.py
5eb08180a949a2ab07ccf80de0cdadd09ddebeb493defb99a369be81aa108a3e  onboard/views.py
3130f5a74c82522da560ccdb4c0872b6b7eaa4bb5619b2c5d892a50ca0d1e579  onboard/urls.py
8e0c69126fc765006900f78e6caebec107ff42f862f11700ab24c933eb20981a  onboard/settings.py
dde0b35d2b1f4c445c7602715578f1dea33107a1a17dd7afb3a6ddd0c7be8808  onboard/templates/screen.html
8cd2b0bcfc399bad2f265229e9762dc7e37ea819510e9ba4c5be1d7f8894b7ae  onboard/referral.py
eca0d4c3d47f4f32a1171e712a3f5c5ba35da7244ea1e60bc8adae5a1c967516  onboard/migrations/0020_provider_referral.py
ffb2c438ff47bc3e140d7351e62ec74941b101eeec85084e9ae1671d06d6353d  onboard/management/commands/deliver_provider_referrals.py
28ce32a76f3cd9a4807093967d100e24a9dac6ead03b24e54144287349873101  onboard/test_referral.py
61e72dd51e03c5c204ce41135dd6b49aad7235488e434a7c02ee71d53d8c1f27  static/health-referral.js
a34928ca688c0484fa0a1986e7dcabce46f6e16c5d043e38dd58721cfa0f53f6  health-referral-worker.service
e532106d713725c1b025f8947234084e16f61ef257dcbd35e01ca4b2aafa8a37  health-referral-worker.timer
NEW
)
wait_for_rooms(){
python3 - "$db" "${1:-0}" <<'CHECK'
import sqlite3,sys,time
deadline=time.monotonic()+int(sys.argv[2])
while True:
    c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=10)
    count=c.execute("SELECT COUNT(*) FROM onboard_consultationroom WHERE ended=0 AND expires > CURRENT_TIMESTAMP").fetchone()[0]
    count+=c.execute("SELECT COUNT(*) FROM onboard_operationsconference WHERE ended=0 AND expires > CURRENT_TIMESTAMP").fetchone()[0]
    c.close()
    if not count:
        print("No active video rooms or conferences.",flush=True)
        break
    if time.monotonic()>=deadline:raise SystemExit("STOP: a video room is still open; no service changes")
    print("Waiting for active rooms or conferences to close or expire.",flush=True)
    time.sleep(min(30,max(1,deadline-time.monotonic())))
CHECK
}
wait_for_rooms 2100
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_REFERRAL_ENABLED=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1)
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_REFERRAL_ENABLED=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py makemigrations --check --dry-run)
backup=$(mktemp -d /root/apt-health-before-provider-referral.XXXXXX)
python3 - "$db" "$backup/onboard.sqlite3" <<'BACKUP'
import sqlite3,sys,os
src=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True,timeout=15)
dst=sqlite3.connect(sys.argv[2])
with dst: src.backup(dst)
assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
dst.close();src.close();os.chmod(sys.argv[2],0o600)
print('Private database backup verified.')
BACKUP
t=$(mktemp -d); changed=no; ok=no
cleanup(){
 if [[ $changed == yes && $ok != yes ]]; then
   for f in "${oldfiles[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
   for f in "${newfiles[@]}"; do rm -f "$r/$f"; done
   for f in "${units[@]}"; do rm -f "/etc/systemd/system/$f"; done
   systemctl daemon-reload || true
   systemctl restart "$s" || true
   echo 'HEALTH REFERRAL STAGING ROLLED BACK — ADDITIVE DB TABLES AND PRIVATE BACKUP RETAINED'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
for f in "${oldfiles[@]}"; do mkdir -p "$t/$(dirname "$f")"; cp -p "$r/$f" "$t/$f"; done
wait_for_rooms 0
changed=yes
for f in "${oldfiles[@]}" "${newfiles[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
for f in "${units[@]}"; do install -m 644 "$src/$f" "/etc/systemd/system/$f"; done
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/health-referral-worker.service /etc/systemd/system/health-referral-worker.timer
systemctl restart "$s"
probe(){ curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
code(){ curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for i in {1..30}; do if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi; sleep 2; done
[[ $ready == yes ]]
page=$(probe 'register/'); ! grep -Fq 'health-referral-choice' <<<"$page"
page=$(probe 'patient/register/'); ! grep -Fq 'health-referral-choice' <<<"$page"
page=$(probe 'plans/?role=hospital'); grep -Fq '14-day software trial' <<<"$page"
[[ $(code 'health-referral.js') == 200 && $(code 'office/security/') == 403 && $(code 'super-admin/') == 302 && $(code 'provider/billing/') == 302 && $(code 'clinical/history/') == 302 ]]
[[ $(code 'provider/referral-lookup/') == 405 ]]
! systemctl is-active --quiet health-referral-worker.timer
ok=yes
echo 'HEALTH REFERRAL CODE AND ADDITIVE MIGRATION STAGED — INTAKE FEATURE AND TIMER DISABLED'
