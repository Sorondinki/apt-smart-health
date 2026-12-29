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
if pgrep -f '[m]anage.py rotate_office_mfa' >/dev/null; then echo 'STOP: cancel the earlier interactive Authenticator setup first'; exit 1; fi
oldfiles=(onboard/models.py onboard/views.py onboard/commercial.py onboard/provider_usage.py onboard/templates/provider_usage.html onboard/templates/provider_usage_detail.html onboard/templates/health_billing.html onboard/templates/screen.html onboard/templates/home.html onboard/templates/health_plans.html onboard/test_commercial.py)
newfiles=(onboard/migrations/0019_provider_trial.py)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
f501d4f7b5083c08384a97c67889a46d3c8629dfa28de4d4aa7b9c072b82993b  onboard/models.py
1535455d8e9090486a0ba8bd7922ef2aba2d429a27051e9ef61eec6aef015129  onboard/views.py
0ac17661a76121d7658a5ce36ffa7e02b515bac93ce73d33b76e3684951b2745  onboard/commercial.py
6d872c793c0b5387b987b262cf7aeb889a6d5b3df7aa3f5c18160f74a88ec65d  onboard/provider_usage.py
4cd909782290f2585709a48f7d48e443bc87f6c29a94b7d01620d0f6dda6b623  onboard/templates/provider_usage.html
d44358e98f62f3dd3d5ea3e3b15305a183c148afc910e8543f9fb4bb8b0db309  onboard/templates/provider_usage_detail.html
fe7973eca744e78c2889d3fe58633aabdd9a3bb4e2ba88c6eab72aa737a6371c  onboard/templates/health_billing.html
57135e3e99ac4f8e876d7dfe1e0a28e491523ac05245239332e0cba7740bbef8  onboard/templates/screen.html
be03c282630875491ee7a65d2cebd81d26ebd767e4d23605ca1bd8e64e7ecbe2  onboard/templates/home.html
4637904a66c589193bf245b9205b9e1c924af2908f8cb68653a78048fd9ff58a  onboard/templates/health_plans.html
23db3b990323916a19bb4a7ef44bf86c1c87c620f7b5fa8134efa2dddefecf8d  onboard/test_commercial.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
677c95926025ac7412f1ef7a0f719bffff490709ae99b4abc36db3c3b91a8e78  onboard/models.py
65f484cdf582a454d519f177301cd3df365c8a4bd68ccaf7afb4eb91df988910  onboard/views.py
7237d0139a45d551dd715426f307e32a9ffe13d09eb7ccdd7bec4060fa8d59be  onboard/commercial.py
9391a4a56bc042e4583b2de6034c55b6f39430f8bb4e8d0da13cdafce5cf7139  onboard/provider_usage.py
9750c6cb44a9824ffbac71da7ef7ee755d8e25593ee751f7c94662a8df412d5b  onboard/templates/provider_usage.html
e81ab18ff8104c22dbbbdeb7371ac5cc27d8c5a247196636fdaa631c08c831c1  onboard/templates/provider_usage_detail.html
e6cec3750f40f5e09715ee6393d4caac46be123222315aa0ceacf8a362f7fac2  onboard/templates/health_billing.html
3ccbd345ff7f1ff2ac415e488f6a49116df08f094f310b9f91ac75f1ffcc20ff  onboard/templates/screen.html
311200e3dc3c61c05d2b4c67610407e726bacbac40e93e708d1edb50b31bdf69  onboard/templates/home.html
5e03eecaa1cce02be00939572492dc1b8ab88211989f1b32e117254c04fee846  onboard/templates/health_plans.html
a57aa3aaf26dbb43c8ab508d395d1ab87813270c0456eb6175edae56bba2e4fa  onboard/test_commercial.py
db34012336f3105e9a0c896663deee89db7a0f522b51586005b2e5e84057ba9b  onboard/migrations/0019_provider_trial.py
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
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1)
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py makemigrations --check --dry-run)
backup=$(mktemp -d /root/apt-health-before-provider-trial.XXXXXX)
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
   systemctl restart "$s" || true
   echo 'HEALTH PROVIDER TRIAL ROLLED BACK — ADDITIVE DB TABLES AND BACKUP RETAINED'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
for f in "${oldfiles[@]}"; do mkdir -p "$t/$(dirname "$f")"; cp -p "$r/$f" "$t/$f"; done
wait_for_rooms 0
changed=yes
for f in "${oldfiles[@]}" "${newfiles[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
systemctl restart "$s"
probe(){ curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
code(){ curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for i in {1..30}; do if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi; sleep 2; done
[[ $ready == yes ]]
page=$(probe 'plans/?role=hospital'); grep -Fq 'Hospital Core' <<<"$page"
page=$(probe 'plans/?role=medical_center'); grep -Fq 'Medical Centre Essential' <<<"$page"
page=$(probe 'plans/?role=clinic'); grep -Fq 'Clinic Essential' <<<"$page"
for path in provider/profile/ provider/billing/ operations/team/ clinical/history/ facility/clinicians/; do [[ $(code "$path") == 302 ]]; done
[[ $(code office/health-commercial/) == 403 && $(code office/professional-licences/) == 403 && $(code office/security/) == 403 && $(code super-admin/) == 302 && $(code management/) == 403 ]]
[[ $(code office/mfa/recover/) == 302 ]]
[[ $(code office-recovery.js) == 200 ]]
page=$(probe office-recovery.js); grep -Fq "Copied. Paste directly into Google Authenticator" <<<"$page"
[[ $(code facility/directory/) == 302 && $(code doctor/schedule/) == 302 ]]
page=$(probe patient/); grep -Fq 'Create patient account' <<<"$page"
page=$(probe ''); grep -Fq '/pathways/hospital/' <<<"$page"; grep -Fq '/services/facility-operations/' <<<"$page"
page=$(probe providers/); grep -Fq 'Find your healthcare provider.' <<<"$page"
page=$(probe pathways/hospital/); grep -Fq 'Hospital' <<<"$page"
page=$(probe services/finance-billing/); grep -Fq 'Finance &amp; billing' <<<"$page"
page=$(probe sponsored/); grep -Fq 'Sponsored' <<<"$page"
[[ $(code provider/public-portal/) == 302 && $(code provider/sponsorship/) == 302 && $(code office/sponsorship/) == 403 ]]
for path in facility/ward-management/ facility/reception/ doctor/inpatient/ facility/nurse-station/ facility/finance/ patient/billing/ office/workspace-preview/; do [[ $(code "$path") == 302 ]]; done
[[ $(code office/providers-billing/) == 403 && $(code finance-print.css) == 200 ]]
page=$(probe 'plans/?role=hospital'); grep -Fq '14-day software trial' <<<"$page"
[[ $(code provider/billing/) == 302 ]]
ok=yes
echo 'HEALTH 14-DAY VERIFIED PROVIDER TRIAL LIVE — NO AUTOMATIC CHARGES'
