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
oldfiles=(onboard/models.py onboard/urls.py onboard/care.py onboard/test_care.py onboard/test_records.py onboard/templates/operations_workspace.html onboard/templates/care_dashboard.html)
newfiles=(onboard/facility_directory.py onboard/doctor_schedule.py onboard/test_facility_directory.py onboard/test_doctor_schedule.py onboard/migrations/0013_facility_directory.py onboard/migrations/0014_doctor_availability.py onboard/templates/facility_directory.html onboard/templates/doctor_schedule.html)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
dde7c5a2e5a5c39ef8f42586776ce80e2e2383209d806e5e52a64264b7eccdd4  onboard/models.py
fb711dbff9c190a5bcc0b6c0f148bcdbbd497ea4dcd41a92da931a4f90b657c5  onboard/urls.py
7df496261b36803779a8b5817fe9fa6cf4349897bc6df588b5e1242c587acc60  onboard/care.py
73aa90dacf6baac7f3c1cddb8340136a93d17a92f7432ccd3ba1a4cb9a78df4b  onboard/test_care.py
73a9701723e318c795ba0fc5b0f4c25e0989e15cda9b5cfbad68228e7a72c021  onboard/test_records.py
0818cee6427489c25770a17f41f25858e8b9385f1a2061f7800411332833dd7d  onboard/templates/operations_workspace.html
b7de9678b1b22030a7d0819288ac0cfb58d02848d623f180bfdafdc3e7bd0502  onboard/templates/care_dashboard.html
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
55bfd490567f638ef9d8812b4c5eba798f7f84b8349b4bf3b9de920fb8e4bcd8  onboard/models.py
f28d6d893618990350a40f7cd378c872e1ee3fce7c6f90b728c635f8ca0ea275  onboard/urls.py
33b745d587417ee1d613b66b4002fb31fee58a9c8851a72d6e49306ae47d12e8  onboard/care.py
9c48f1c89683bb9b6f1190cf112bb4fb2a3a978557cc494f36336da1f21ca24d  onboard/test_care.py
861a40952c38466e4d6177a43045aa8af5a09c642dc2f2ef16c6feb4d80936f9  onboard/test_records.py
c61bf863afd8efeb4b915266e9f003f1e20bcc582d129d66523bca72c31368f4  onboard/templates/operations_workspace.html
21b5122b13ccac27bb93ab608554d9aad4b522f22398822ff408ab3b6553e810  onboard/templates/care_dashboard.html
77864d91a03d3e68d18791cc9624ca2dfc43607753c65faae44d92364f831180  onboard/facility_directory.py
c5f29de408fe3e047fd7cfaf7170f30797d690555bf2f7aa3a58437675468845  onboard/doctor_schedule.py
c1d56435d3571e2ad4379f696285aec6468dd49261cf90bf3a67da2c4198672f  onboard/test_facility_directory.py
9e7265f413921c26306ed3ca344f15108e0aa13bd3f3565c4d66035b61905b85  onboard/test_doctor_schedule.py
c7a952d14dba15b49132c68a9a034a2f5495c634f8bdbc8c00df94f2daa7b517  onboard/migrations/0013_facility_directory.py
2c159df93fe9b00f410b0d1bacb47b8c4b373c3d9813d75429341e08fc7cbf0c  onboard/migrations/0014_doctor_availability.py
929ef31370dcc5625e7767bd70eabb7843cb38586fd482f69412053929bbda72  onboard/templates/facility_directory.html
36efcdbdd7cfe8c67ca7f4515662d324d8012458f019dbac229e92e1942a1dbc  onboard/templates/doctor_schedule.html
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
backup=$(mktemp -d /root/apt-health-before-facility-schedule.XXXXXX)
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
   echo 'HEALTH FACILITY/SCHEDULE ROLLED BACK — ADDITIVE DB TABLES AND BACKUP RETAINED'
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
ok=yes
echo 'HEALTH FACILITY DIRECTORY AND APPOINTMENT SCHEDULE LIVE — MFA RETAINED'
