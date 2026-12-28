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
oldfiles=(onboard/care.py onboard/commercial.py onboard/doctor_schedule.py onboard/facility_directory.py onboard/models.py onboard/operations.py onboard/templates/care_dashboard.html onboard/templates/home.html onboard/templates/office_nav.html onboard/templates/operations_workspace.html onboard/templates/patient.html onboard/templates/screen.html onboard/urls.py onboard/views.py static/health.css)
newfiles=(onboard/migrations/0015_sponsorship.py onboard/migrations/0016_provider_portals.py onboard/navigation.py onboard/provider_directory.py onboard/sponsorship.py onboard/sponsorship_models.py onboard/templates/access_required.html onboard/templates/provider_portal_settings.html onboard/templates/public_provider_directory.html onboard/templates/public_provider_profile.html onboard/templates/service_detail.html onboard/templates/sponsored_listings.html onboard/templates/sponsorship_office.html onboard/templates/sponsorship_pager.html onboard/templates/sponsorship_provider.html onboard/templates/sponsorship_public.html onboard/templates/sponsorship_review.html onboard/test_navigation.py onboard/test_provider_directory.py onboard/test_sponsorship.py)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
33b745d587417ee1d613b66b4002fb31fee58a9c8851a72d6e49306ae47d12e8  onboard/care.py
45d29bfe64fab05c123823dd973801e35a7f7f14a2e3b1ac16f466ab724c108c  onboard/commercial.py
c5f29de408fe3e047fd7cfaf7170f30797d690555bf2f7aa3a58437675468845  onboard/doctor_schedule.py
77864d91a03d3e68d18791cc9624ca2dfc43607753c65faae44d92364f831180  onboard/facility_directory.py
55bfd490567f638ef9d8812b4c5eba798f7f84b8349b4bf3b9de920fb8e4bcd8  onboard/models.py
0b0de3f79b76c150983237b7b5a27a6e3994f22e7ffd42b7d3f29f909b21f896  onboard/operations.py
21b5122b13ccac27bb93ab608554d9aad4b522f22398822ff408ab3b6553e810  onboard/templates/care_dashboard.html
584ddb4b43fd43e20837dc9712269a12a454de153af4b6e433d7b67fff146e7b  onboard/templates/home.html
abe4777970a2888257043a0c4cbc2439729ff11e6e95dddc736890c64820b67b  onboard/templates/office_nav.html
c61bf863afd8efeb4b915266e9f003f1e20bcc582d129d66523bca72c31368f4  onboard/templates/operations_workspace.html
6807c76abc78fc37bae97161ee24b29208eba374eb08e6b597fea8a548a3a654  onboard/templates/patient.html
59147a32236eebc7ae79df85018534749a99ec4eb941eb057bf72b54a24f7305  onboard/templates/screen.html
f28d6d893618990350a40f7cd378c872e1ee3fce7c6f90b728c635f8ca0ea275  onboard/urls.py
9a86c831c6e3b05bb975abf49fe8636992cf5a6f563800b7ebca1a81100277a5  onboard/views.py
b2d7a8b374ec301f22dc503e15e157ad005c0225e4cc0dbe57413c8702f5477f  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
c28cad10b76f836980669f77d23a92f0388fcf931d236a0ac7b6af66f2981019  onboard/care.py
0ac17661a76121d7658a5ce36ffa7e02b515bac93ce73d33b76e3684951b2745  onboard/commercial.py
9a4aa6b936a2b94aba14f4ccdd6a9c18e3bfc163ed33613213b25511ba53eb56  onboard/doctor_schedule.py
f6571040a510891f117033db0f89a6ea0d234b9834a13ac2d791f15986903587  onboard/facility_directory.py
ea842a0b14a094a70424957273971468166c2f635fc0d61a36d45506d8c773ba  onboard/migrations/0015_sponsorship.py
6431153090956c968fc558a61e7cb2f6636748e1fb8f22f660392ef032bf00c2  onboard/migrations/0016_provider_portals.py
a38625bac4b89a57d9a1026c757f12e553c6e5542d504a599aa3cd825921e28b  onboard/models.py
17087650137bf23389005b07af0bf7c5b81ab02833d43c7b0f24943dde3b4dde  onboard/navigation.py
428d703bae10788278eaf80ac77c5e6493cbaf5fd22c52131ef1d28e480575b5  onboard/operations.py
a74376c74e21177f87aad0bd23e2a16aef138bcc79c57ab916ed7af4aaeba533  onboard/provider_directory.py
755d4079341bb7e94927e8335ba868492817e0133b6fb00650e130b51afa2da8  onboard/sponsorship.py
113d168fdfd5dea5f077f2102039b8ae25face28f06637fbf80595222de3574e  onboard/sponsorship_models.py
f8d0ec2cb71f46eb32410d55510518d9445f44df5fa1c2824f897384b85e3b83  onboard/templates/access_required.html
bc62ccd91652f2bb18ff86bccc0f0b52f719ea1da65c039d34e2efa759e41485  onboard/templates/care_dashboard.html
786135959105c7a9c8e1bdecb2b885e54324079df0945c756bf05edd3f00f0c6  onboard/templates/home.html
96309ee9ae284caa59962bcc342db91cb7d5f0871722eb61b8ee890141efcbb6  onboard/templates/office_nav.html
ce6323c14243ee1a0125a10392cb055470f7d93f127e5ab3273d3447a5cd79bd  onboard/templates/operations_workspace.html
1d73a0e6a193eece32e5b509c06ab7ca0846131188944684d879de1d149d80ce  onboard/templates/patient.html
643c7928074bebf63bae6ddaaa1f8dbdab295b5529f0c214f4c498d5471ec1af  onboard/templates/provider_portal_settings.html
24a5efcbfac3a2783d7524cb6838e62645aec05ae24a4249c3bff6de12ce52e9  onboard/templates/public_provider_directory.html
305b2fc4457f780d5566da65f14c2d89de416f06e3e07a74c55ece449d3491d7  onboard/templates/public_provider_profile.html
ddba914a290b682c3a9fecfa8e9ca258ad8213c168b6bf34931a11b692f11920  onboard/templates/screen.html
4fb0faeef2617864e70b1558d3ee42fe196944d193f3248c6082173fecc3646d  onboard/templates/service_detail.html
21262fb12fd9fe4f3d72b7b308d77c361ffc568e1d75c50c0bfdff688f050445  onboard/templates/sponsored_listings.html
603328e065c9591203b9b30e26abe4a54e367e6c63ba4c16ca6992c60afe823f  onboard/templates/sponsorship_office.html
7f110bfe7d606ba79a29987dab1228b64e3884e23168ebedfe9a9b874bd10ae7  onboard/templates/sponsorship_pager.html
67de0665b3b88311e4a414bf8ce4df68de4e7e42dbd7c3ae5c45aa30331088d7  onboard/templates/sponsorship_provider.html
d1cc5f1ad629f3e5ac62005aec44f21e986234aeb1fd9ef1ae1adfb1d1e424ae  onboard/templates/sponsorship_public.html
10c5cbdaeef83f474518b1291cfc2fcc0e43bd614f446f0c528e6a1cdd86da29  onboard/templates/sponsorship_review.html
78a57b5b4ed710ae7fb768e9576bc2fc86423995ebfc0b3f099d9534ea9af86b  onboard/test_navigation.py
f74a56bd3bf7aa5d0c2c6604ceb8c1614fbfaad7e3ab42607c1d91e0a4860883  onboard/test_provider_directory.py
463bc90bfa22f25e19c30b28d2969591bbf07f1077ecd465f672b094f0eac644  onboard/test_sponsorship.py
38422c3e89a5bc837dc172924a0432b29f77ad6c46eb623f58c3a43a0e6fde4e  onboard/urls.py
2840b0190f22b48b090c7b917eef30ba8fa68124d8e0b5061db34d140d511b75  onboard/views.py
2678fd799ed10484f53532e97e37f2e47dc2365fb87857614ee22fcbf2e77c3f  static/health.css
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
backup=$(mktemp -d /root/apt-health-before-provider-portals.XXXXXX)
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
   echo 'HEALTH PROVIDER PORTALS ROLLED BACK — ADDITIVE DB TABLES AND BACKUP RETAINED'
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
ok=yes
echo 'HEALTH PROVIDER PORTALS, SERVICE NAVIGATION AND SPONSORSHIP LIVE — MFA RETAINED'
