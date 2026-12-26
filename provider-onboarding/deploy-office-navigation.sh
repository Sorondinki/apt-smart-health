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
oldfiles=(onboard/templates/screen.html onboard/templates/consultation_base.html static/health.css onboard/test_commercial.py)
newfiles=(onboard/templates/office_nav.html)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
47260d5687cd8d08d12fb8268e6b0b11d7b0e97733963a38128103d84779ad78  onboard/templates/screen.html
44fcdaa6a3e42529362067c524d56d7578bc744e82b32cc9b6750f8cefbaa0e4  onboard/templates/consultation_base.html
2aaf2b3266715dc8bd34816e204c037ed4a11e3b19aea0ec7e2461980fb81a57  static/health.css
3396da93bbb89f64eab6e7a34e0001e46c414901f68c99989d92c32c480b0bb4  onboard/test_commercial.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
358bb84c050492211c502f4c7b40bc5366f4ed48c28d385394770db8ccf6305f  onboard/templates/screen.html
daf8590b80c637466d953db9eaa320859a866c56e8cd45c5dc0943c0df5b1b16  onboard/templates/consultation_base.html
b2d7a8b374ec301f22dc503e15e157ad005c0225e4cc0dbe57413c8702f5477f  static/health.css
23db3b990323916a19bb4a7ef44bf86c1c87c620f7b5fa8134efa2dddefecf8d  onboard/test_commercial.py
1a378a953dc5a69ff752ca87efea5b5cf5a60bb39f9f53f0096f8344ae64c8e5  onboard/templates/office_nav.html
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
backup=$(mktemp -d /root/apt-health-before-office-navigation.XXXXXX)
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
   echo 'HEALTH OFFICE NAVIGATION ROLLED BACK — DATABASE BACKUP RETAINED'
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
[[ $(code office/health-commercial/) == 403 && $(code office/professional-licences/) == 403 ]]
ok=yes
echo 'HEALTH UNIFIED MD OFFICE NAVIGATION LIVE — MFA RETAINED'
