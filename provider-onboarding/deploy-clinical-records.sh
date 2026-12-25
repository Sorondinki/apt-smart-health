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
flock -n 9 || { echo 'STOP: Health rollout already running'; exit 1; }
oldfiles=(onboard/models.py onboard/urls.py onboard/care.py onboard/templates/care_office.html onboard/templates/care_dashboard.html onboard/templates/operations_workspace.html onboard/templates/screen.html onboard/templates/home.html onboard/templates/patient.html onboard/management/commands/purge_consultations.py static/health.css)
newfiles=(onboard/records.py onboard/facility.py onboard/test_records.py onboard/migrations/0007_carecontrol_clinical_records_clinicalorder_and_more.py onboard/migrations/0008_appointment_facility_appointment_facility_consent_at_and_more.py onboard/migrations/0009_encounternote_corrects.py onboard/templates/records_encounter.html onboard/templates/records_order.html onboard/templates/records_professional.html onboard/templates/records_review.html onboard/templates/records_inbox.html onboard/templates/records_history.html onboard/templates/facility_roster.html onboard/templates/facility_affiliations.html onboard/templates/facility_schedule.html)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
5f2aade39b96131960ec0af5c51e11c161cebde1eeab71066cc1074acb70194c  onboard/models.py
a3e99301723bbc72f9fc60b54778e51cbefe88738d6de388e6d92de8742a5e6d  onboard/urls.py
f70653b8300e97b7733ad93094846045aecca68e7f02a2c0f4668d433c00c9ec  onboard/care.py
9a604b8d7e5c8a1b91b7f36785098c7d290bbefa7a844b53edfcd6e23a8eb36a  onboard/templates/care_office.html
75c3173bdf8080c23c782727ca8e987ca21db994973a0da4542899809b7e888f  onboard/templates/care_dashboard.html
09d9892b7b34ff1b8e3fa36f01b2b59af3d8e7130bdd2e7dcabe901d579df5b0  onboard/templates/operations_workspace.html
b9e3a1b8b35ea5386ab4ce51cf1b03c76e5c66e1febb6b5c36f8d9590abdbb23  onboard/templates/screen.html
38c2f88b5d43db5e635a599bec0bb82f71bdb22e84cf08c60933546a7f12ecd3  onboard/templates/home.html
e368028c49c8446e1018c183bd4f6087405589545b4588b8b96e4144ffc5dff4  onboard/templates/patient.html
ddd0318d071f34d4c12bfba78cfec77b139c4cf75089081092c57a956518120c  onboard/management/commands/purge_consultations.py
1016ef6bb22392cca01aaa2bcfe140c1f7ceedb91708bc6c6308b58479a63e19  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
90ef35ddaac66a660f55e7a48ee6b92b199eec49bb644bc2c8227d876f993229  onboard/models.py
ae42964ed493965e10e6e6a96241ea5aceba0341a33f3467edea5eba1583a483  onboard/urls.py
7df496261b36803779a8b5817fe9fa6cf4349897bc6df588b5e1242c587acc60  onboard/care.py
1db43c81d9a5263874fe96d3fb36580abb4c132e995708ffad785b61230444d2  onboard/templates/care_office.html
b7de9678b1b22030a7d0819288ac0cfb58d02848d623f180bfdafdc3e7bd0502  onboard/templates/care_dashboard.html
f1739e07144a5819be079b279dd11fa42a32c5c09d0703f9bef91661375474dc  onboard/templates/operations_workspace.html
f8d0785d9c4b5b01e7892a81b2cd5d2a7c2def7695f64231fec89972b77675a3  onboard/templates/screen.html
ab62ae31447f25836d4ab3d49e5fa8d25972f9dc3ea1871237801b434ca5b75e  onboard/templates/home.html
6807c76abc78fc37bae97161ee24b29208eba374eb08e6b597fea8a548a3a654  onboard/templates/patient.html
399dd722cc353ee9487992f3c596d8cf5aef1c04f4defdeaa5ca9db027359590  onboard/management/commands/purge_consultations.py
b53c871118010bc6b3e095308931091de692208f5cc0c0c9a28626716801d928  static/health.css
7a01152be4a401daf292c22e81f371fde9890fbc6c7f64b1551a4505587550c7  onboard/records.py
72808a68e483b203f993f110e90f9d6c55c66eab0a1d2bf3bb62dc074eb1cd27  onboard/facility.py
73a9701723e318c795ba0fc5b0f4c25e0989e15cda9b5cfbad68228e7a72c021  onboard/test_records.py
4107653a8c3044a840da10ebc50bb336eddd260426a780460b5f4e846fb29e62  onboard/migrations/0007_carecontrol_clinical_records_clinicalorder_and_more.py
b30d2658f8a61f19e1feec66a1f4c612c0b33e4f4d282dc6c2403d988e23fa9f  onboard/migrations/0008_appointment_facility_appointment_facility_consent_at_and_more.py
d36dc6b272f45d36d122aabc8de4f2881eafb6c94b3d7f759fa7b7dcbd490b94  onboard/migrations/0009_encounternote_corrects.py
58d4c1f8ab2bfb51d376cc53413651d16a9c001e2570fcbbfe93a0c339802fcf  onboard/templates/records_encounter.html
8353b3ba0ef5899ac87c5511ebfb48f3ac6f2202cc2f6343e296b19b9209cb0c  onboard/templates/records_order.html
f249dd20601c7a0ed2f6763296f71ba384d175d505a60b24abbe250b3d1b416b  onboard/templates/records_professional.html
029c7a1299798ba0b174e0a6c8c08b687a7841170067ac050aedec5054d47b60  onboard/templates/records_review.html
15de8c4c8f55e73572e68bc4fa52e69f3079627802f37380bf0214d4cfbe0ac4  onboard/templates/records_inbox.html
4d374fe56673cb0d44d1334e21254723a74a370c1dd19dfa443611194758213a  onboard/templates/records_history.html
053481fc8ad695937d7658cab7720f4e668827dc2fe92a57bd499b0ba7eb8c1f  onboard/templates/facility_roster.html
fb4f7424f11e129613a2ce67cc7f9b2b4075715bef329eb83bf4084310f96a39  onboard/templates/facility_affiliations.html
c9df26cdd25be5f2bab7e1ad04e59eb36373d7737b166e15658ddf910678d27c  onboard/templates/facility_schedule.html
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
"$r/venv/bin/python" -c 'import cryptography; from importlib.metadata import version; assert version("cryptography")=="50.0.0"; print("Existing pinned encryption dependency available.")'
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1)
backup=$(mktemp -d /root/apt-health-before-records.XXXXXX)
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
   echo 'HEALTH CLINICAL RELEASE ROLLED BACK — DATABASE BACKUP RETAINED'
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
page=$(probe patient/); grep -Fq 'Create patient account' <<<"$page"
[[ $(code office/) == 302 && $(code operations/team/) == 302 && $(code operations/conferences/) == 302 ]]
[[ $(code provider/verification/) == 302 && $(code office/evidence/1/) == 403 ]]
[[ $(code clinical/history/) == 302 && $(code clinical/service/inbox/) == 302 && $(code facility/clinicians/) == 302 && $(code facility/appointments/) == 302 && $(code provider/evidence/professional-licence/) == 302 && $(code office/professional-licences/) == 403 ]]
ok=yes
echo 'HEALTH CLINICAL RECORDS REFERRALS AND FACILITY BOOKING LIVE — OWNER CONTROLS READY'
