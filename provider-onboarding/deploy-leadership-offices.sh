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
oldfiles=(onboard/identity.py onboard/models.py onboard/operations.py onboard/templates/consultation_base.html onboard/templates/health_commercial_office.html onboard/templates/home.html onboard/templates/office_nav.html onboard/templates/office_security.html onboard/templates/operations_conferences.html onboard/templates/screen.html onboard/test_operations.py onboard/urls.py onboard/views.py)
newfiles=(onboard/management_office.py onboard/templates/apt_management.html onboard/migrations/0012_apt_management_role.py)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
596e56fb2541226fa213e76d62b53bd45195ca35192d14aeba85cc1f70902bac  onboard/identity.py
b617850b50174362378f1789924fd844dc34d799eaa73e36efb0b172920728c8  onboard/models.py
2617c2b1076c0e7cf0f664ba451ab45223833c178a292d7338de036c7f69bc3b  onboard/operations.py
daf8590b80c637466d953db9eaa320859a866c56e8cd45c5dc0943c0df5b1b16  onboard/templates/consultation_base.html
ea3886d272e751dd40491712c4fc68e47410dd285a35bccd6d1771247d03e69a  onboard/templates/health_commercial_office.html
daa8ebe3c7c260a6d7e1f17c2f75c8df62c2bbcdbb8a2ed90418bf1c9e781504  onboard/templates/home.html
0ddae677f1856530732cf0079c257a066fcf892bdc19943470e37e69c2dc217a  onboard/templates/office_nav.html
5a20882f0de78fc468d2699a0c8a81275eb908600a881a87754c09fd4cc87016  onboard/templates/office_security.html
aafda2fb3f6ee8c4e1c92bc1df3c7259eab47fd2bd9cb3d62b2e3aef8da2098b  onboard/templates/operations_conferences.html
358bb84c050492211c502f4c7b40bc5366f4ed48c28d385394770db8ccf6305f  onboard/templates/screen.html
e10b7cc03684d5be463abe5377daa047ebe594856e6350a2628c997424d18a3e  onboard/test_operations.py
e16c58ef07ef692392708af14417d0ac8b39c1a9a96c60a254eceb264f8f550d  onboard/urls.py
d835c41e7efc396fccdb78faf11ef8805b158cfe3a5ea873c108b544c7186ee0  onboard/views.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
2fcbd34428b49f3b3978947bdd34149dccdc48c9d1cd24dc064263777a029e20  onboard/identity.py
dde7c5a2e5a5c39ef8f42586776ce80e2e2383209d806e5e52a64264b7eccdd4  onboard/models.py
0b0de3f79b76c150983237b7b5a27a6e3994f22e7ffd42b7d3f29f909b21f896  onboard/operations.py
33748adf8e6450dbc2dc1b4abd948aeec4d4f79f2183ab522debe3092b6a145c  onboard/templates/consultation_base.html
1e0d8ed0061a6ad4140868d078faec98ae34ba6622d383770155ab3a2961b5ff  onboard/templates/health_commercial_office.html
584ddb4b43fd43e20837dc9712269a12a454de153af4b6e433d7b67fff146e7b  onboard/templates/home.html
abe4777970a2888257043a0c4cbc2439729ff11e6e95dddc736890c64820b67b  onboard/templates/office_nav.html
53dbfa7ce47225ebe995f17ac3080de27be10c803d5fd5ae86e42ed55b48dc1d  onboard/templates/office_security.html
b79ffda0379ead90e790ddd3f89609ad6043a10aec2156a858acc97efe0d59f3  onboard/templates/operations_conferences.html
59d66e00ae005229f41a1937295fdab5e0f7cd1708e0751ca507653f24206b40  onboard/templates/screen.html
559ce8fa9fc511c0545c4acd653dcd58e3a985fede3152c2e418e21025a52a92  onboard/test_operations.py
6379ad0d72acc213df0d83b255fc6197418eb0073db89c1595a374cf93dbcf0d  onboard/urls.py
b40139236dca9d9147d35769278cf212e1e05627a3a0c4e35a87ed70014a26e1  onboard/views.py
b86b4ef6af1c2d91bd120a29f81d885f0b158c9fb39239ae16c5dcb0c6e715f2  onboard/management_office.py
be77051ace6ab8eb7f29cef94f9cd4f77a9c85cdd43ecd679b361e0be9699552  onboard/templates/apt_management.html
65daa06a76c87ced705d7ddae123ef7fa002028b7b6d0c63eb9f453ca3dbe7e3  onboard/migrations/0012_apt_management_role.py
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
backup=$(mktemp -d /root/apt-health-before-leadership.XXXXXX)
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
   echo 'HEALTH LEADERSHIP RELEASE ROLLED BACK — DATABASE BACKUP RETAINED'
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
ok=yes
echo 'HEALTH FOUNDER SUPER ADMIN AND APT MD OFFICE LIVE — MFA RETAINED'
