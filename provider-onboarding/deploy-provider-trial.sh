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
a2518641becbb5b93d657eb6e4bc1cc2388bb0d9e6863523e21e8a472ea389a0  onboard/templates/provider_usage.html
078128cd62625d71d71648b7caae8609ef4fd4352202fb3b4b75bf19eba3b212  onboard/templates/provider_usage_detail.html
9033796a4c61761e40068c8565c5a4ca510fc28371540cf6e3b8378fc4575230  onboard/templates/health_billing.html
d1cce404e54ed6df1497768f254bea62c0c46ce9220afa684e541109f2f44755  onboard/templates/screen.html
625bdd7a84a5957b40439988f6f6304f16a1f85c51c8a929ebfef1e284854b8e  onboard/templates/home.html
eec050b873357822d1977aca9195b2642ea88443ed718912fd29eef11672f381  onboard/templates/health_plans.html
23db3b990323916a19bb4a7ef44bf86c1c87c620f7b5fa8134efa2dddefecf8d  onboard/test_commercial.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
677c95926025ac7412f1ef7a0f719bffff490709ae99b4abc36db3c3b91a8e78  onboard/models.py
65f484cdf582a454d519f177301cd3df365c8a4bd68ccaf7afb4eb91df988910  onboard/views.py
7237d0139a45d551dd715426f307e32a9ffe13d09eb7ccdd7bec4060fa8d59be  onboard/commercial.py
9391a4a56bc042e4583b2de6034c55b6f39430f8bb4e8d0da13cdafce5cf7139  onboard/provider_usage.py
06b794c33babda6a6dd4f768c6ece0c982ee59e4a383d88f33d2ba7714a7ca96  onboard/templates/provider_usage.html
e554b2fe0c1a0751acc9f46615bb73988188d25ef4d1f666527ef9f40da191fc  onboard/templates/provider_usage_detail.html
29eb66a2900f7a30393487c10cc9cf4fe815be622089f0b8130d5fa4a83430f6  onboard/templates/health_billing.html
7576e62094449e66a6c8fa0f8145030e1c0fd006dd47e76deb24eaedeacf8c23  onboard/templates/screen.html
e7fff9be52e78991fc4bc94f9cf9a8e8e5a6b2cb6e61dd2e9a0ae41c3ff675d1  onboard/templates/home.html
15a198625d43a0e83b4e2e5997864b97231672ec9e1967ce7a7651747e06d5cc  onboard/templates/health_plans.html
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
