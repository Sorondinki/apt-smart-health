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
flock -n 9 || { echo 'STOP: another Health HQ rollout is running'; exit 1; }
# Allow an earlier verification release to finish, never deploy in parallel.
for i in {1..80}; do
 if ! systemctl is-active --quiet apt-health-kyc-kyb.service && ! systemctl is-active --quiet apt-health-kyc-kyb-retry.service; then break; fi
 echo 'Waiting for the previous Health verification rollout'; sleep 30
done
! systemctl is-active --quiet apt-health-kyc-kyb.service
! systemctl is-active --quiet apt-health-kyc-kyb-retry.service
# If KYC/KYB has not been installed, apply its original isolated, pinned release first.
if [[ ! -e "$r/onboard/verification.py" ]]; then
 [[ $(sha256sum "$r/onboard/models.py" | cut -d' ' -f1) == c97cc23f09d2cd69a881bcbb75789c9c80cd9d1892a083cda0ace0696af6daf3 ]]
 k=$(mktemp -d)
 h=4af332cfc1ab12fd805599c05e4623079ca8e430
 git init -q "$k"
 git -C "$k" fetch -q --depth=1 https://github.com/Sorondinki/apt-smart-health.git "$h"
 [[ $(git -C "$k" rev-parse FETCH_HEAD) == "$h" ]]
 git -C "$k" archive FETCH_HEAD provider-onboarding | tar -xf - -C "$k"
 install -m 644 "$src/deploy-provider-verification.sh" "$k/provider-onboarding/deploy-provider-verification.sh"
 /bin/bash "$k/provider-onboarding/deploy-provider-verification.sh"
 rm -rf -- "$k"
fi
oldfiles=(onboard/models.py onboard/views.py onboard/urls.py onboard/mail.py onboard/consultation.py onboard/templates/screen.html onboard/templates/consultation_room.html onboard/management/commands/purge_consultations.py static/consultation.js static/health.css)
newfiles=(onboard/operations.py onboard/conferencing.py onboard/test_operations.py onboard/migrations/0005_operationsaudit_operationsmeeting_and_more.py onboard/migrations/0006_operationsconference_conferenceparticipant_and_more.py onboard/templates/operations_team.html onboard/templates/operations_workspace.html onboard/templates/operations_mfa.html onboard/templates/operations_communications.html onboard/templates/operations_conferences.html onboard/templates/conference_room.html static/conference.js)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
703c4368e869740c26f3d3ca0a7b3d12a624accef13b4eb856e8e877eb696706  onboard/models.py
e692efab6a520b9d538c3664dec99a9f75d52bf67ad66f81b99374629bae4b14  onboard/views.py
e0aaac71e7db79949c7e1d7416c9ac463b49a9a7a47d425b2dcbc9bcf5bc9e55  onboard/urls.py
6a8ef1f7d95c7ab9ed3302a37aa675864234f2580cd3859138620036c15de2e2  onboard/mail.py
6571f65d77e647270a6fd79421364ca98aef0de08948f46437d7aca1b830ba34  onboard/consultation.py
8d9d1de8df841586f50695b6d34214946ca1430fe0c45af95d1deb5dbd3474bf  onboard/templates/screen.html
a18e5f4bdf028d3288e84784ac007fc9218730e86db5119cf6851d5569449444  onboard/templates/consultation_room.html
ed0c9edd5aef9d35f9b2890466d3baa9be6d605de1eefd7b23ce1115fa02dec5  onboard/management/commands/purge_consultations.py
cf351f87032a3ea405549276abfb2f185e508f1e243a98477dcee8f5760f9c40  static/consultation.js
9f3b75f42a6fe5997f47263f6bf4082c4701604ab033f3cfd4b3bcf9c5b99237  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
5f2aade39b96131960ec0af5c51e11c161cebde1eeab71066cc1074acb70194c  onboard/models.py
7a08adb3b88dacb5eb271463b6f68e2a96139b05229092b3143d2e300674ac5b  onboard/views.py
a3e99301723bbc72f9fc60b54778e51cbefe88738d6de388e6d92de8742a5e6d  onboard/urls.py
28fce0965705e4c2abacefb3a2fa119a2aa91588733f0875cbf6bd8d5b4f0206  onboard/mail.py
6d604baba06bd0a44fd8f28c6d8fb1f4c272ac7c0a3ec844d119fabc727908c1  onboard/consultation.py
b9e3a1b8b35ea5386ab4ce51cf1b03c76e5c66e1febb6b5c36f8d9590abdbb23  onboard/templates/screen.html
2fb40db442e8cf59f388e9b2918ba7823f4c42ba47f01355a79d27fe9ba52d3b  onboard/templates/consultation_room.html
ddd0318d071f34d4c12bfba78cfec77b139c4cf75089081092c57a956518120c  onboard/management/commands/purge_consultations.py
0ffd6ad9c3ef05d2bb6fc8e1861e12e83fe910ed4137f94559c8b5162860683c  static/consultation.js
1016ef6bb22392cca01aaa2bcfe140c1f7ceedb91708bc6c6308b58479a63e19  static/health.css
2e6970b703f3522b2f6a13235ee455068e1bc0abf46301964d142799ead06ca5  onboard/operations.py
1af800b6e64b13b44e5331523bb21f9417880008363cd93e2d1a1ec99fb1fdb8  onboard/conferencing.py
e10b7cc03684d5be463abe5377daa047ebe594856e6350a2628c997424d18a3e  onboard/test_operations.py
7898708a721aee52d474e8d6ae1832432ef3170119a0293a375628d6d9ab7ed2  onboard/migrations/0005_operationsaudit_operationsmeeting_and_more.py
14c6d0932114e87f18b2054706ff6c2d8c2e10a272ba715221b0fe682db420d7  onboard/migrations/0006_operationsconference_conferenceparticipant_and_more.py
3b5769a7dc853c8e08eb71f5e76e9e45432a2e7e7d15ff22869ed2a76944c5a6  onboard/templates/operations_team.html
09d9892b7b34ff1b8e3fa36f01b2b59af3d8e7130bdd2e7dcabe901d579df5b0  onboard/templates/operations_workspace.html
ffb5bbfaa8431c1eadd4f52ace54d39cf45fc2327e957229bb142dbd19068cf1  onboard/templates/operations_mfa.html
5234a4de151c333a3e6b1c5773e5f933bafd90191e6009865703e4e10f637bdb  onboard/templates/operations_communications.html
aafda2fb3f6ee8c4e1c92bc1df3c7259eab47fd2bd9cb3d62b2e3aef8da2098b  onboard/templates/operations_conferences.html
46a9afc5b43ebacbf4ed7ed8b035e0d0ead5618cecb523254789076abc9ec393  onboard/templates/conference_room.html
bd0d09932858f800e3baaa23da760a5afb32e73716f6e7e0147ceb01bf697404  static/conference.js
NEW
)
wait_for_rooms(){
python3 - "$db" "${1:-0}" <<'CHECK'
import sqlite3,sys,time
deadline=time.monotonic()+int(sys.argv[2])
while True:
    c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=10)
    count=c.execute("SELECT COUNT(*) FROM onboard_consultationroom WHERE ended=0 AND expires > CURRENT_TIMESTAMP").fetchone()[0]
    c.close()
    if not count:
        print("No active consultation rooms.",flush=True)
        break
    if time.monotonic()>=deadline:raise SystemExit("STOP: consultation room still open; no HQ service changes")
    print("Waiting for existing consultation rooms to close or expire.",flush=True)
    time.sleep(min(30,max(1,deadline-time.monotonic())))
CHECK
}
wait_for_rooms 2100
"$r/venv/bin/python" -c 'import cryptography,cffi,pycparser; from importlib.metadata import version; assert version("cryptography")=="50.0.0" and version("cffi")=="2.1.1" and version("pycparser")=="3.12"; print("Pinned verification dependencies available.")'
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1)
backup=$(mktemp -d /root/apt-health-before-hq.XXXXXX)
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
   echo 'HEALTH HQ ROLLED BACK — DATABASE BACKUP RETAINED'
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
[[ $(code provider/verification/) == 302 && $(code office/evidence/1/) == 403 ]]
[[ $(code office/) == 302 && $(code operations/team/) == 302 && $(code operations/conferences/) == 302 && $(code office/provider-invite/) == 403 ]]
js=$(probe conference.js); grep -Fq 'RTCPeerConnection' <<<"$js"
ok=yes
echo 'HEALTH MD OFFICE TEAM OPERATIONS AND PRIVATE CONFERENCE LIVE'
