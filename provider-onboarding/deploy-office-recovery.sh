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
oldfiles=(onboard/views.py onboard/urls.py onboard/mail.py onboard/templates/screen.html)
newfiles=(onboard/office_recovery.py onboard/templates/office_recovery.html static/office-recovery.js onboard/test_office_recovery.py)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
b40139236dca9d9147d35769278cf212e1e05627a3a0c4e35a87ed70014a26e1  onboard/views.py
6379ad0d72acc213df0d83b255fc6197418eb0073db89c1595a374cf93dbcf0d  onboard/urls.py
28fce0965705e4c2abacefb3a2fa119a2aa91588733f0875cbf6bd8d5b4f0206  onboard/mail.py
59d66e00ae005229f41a1937295fdab5e0f7cd1708e0751ca507653f24206b40  onboard/templates/screen.html
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
9a86c831c6e3b05bb975abf49fe8636992cf5a6f563800b7ebca1a81100277a5  onboard/views.py
fb711dbff9c190a5bcc0b6c0f148bcdbbd497ea4dcd41a92da931a4f90b657c5  onboard/urls.py
bd769e5fb870e48a2b5c47715a28a60ed4bcd746b24c6f7a807905162d2e9cc7  onboard/mail.py
59147a32236eebc7ae79df85018534749a99ec4eb941eb057bf72b54a24f7305  onboard/templates/screen.html
da6eff8bdf2a35f47072f713e07c7da3fc22cb629fceda698fd7695cd545c5c2  onboard/office_recovery.py
75c5a63620686cbeff7ac25de3c37343ba3d6334b39959ee006aa902a20b5f9b  onboard/templates/office_recovery.html
0ccca6bdb5fe49675c29679c561987ae8f70980a9bdf84d43ba55be8833355f8  static/office-recovery.js
972c9943f3a04101569e30e1d3817569236ea2a3688ecf40a5a2df879a85fcd9  onboard/test_office_recovery.py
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
backup=$(mktemp -d /root/apt-health-before-recovery.XXXXXX)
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
   echo 'HEALTH RECOVERY RELEASE ROLLED BACK — DATABASE BACKUP RETAINED'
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
ok=yes
echo 'HEALTH FOUNDER AUTHENTICATOR RECOVERY LIVE — EXISTING MFA RETAINED'
