#!/bin/bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
r=/opt/apt-smart-health-onboarding
s=apt-smart-health-onboarding.service
domain=hospital.bjsub.com.ng
db=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
conf=/etc/nginx/conf.d/apt-smart-health-onboarding.conf
[[ $(id -u) == 0 && ! -L "$r" && $(systemctl show "$s" -p WorkingDirectory --value) == "$r" && -f "$db" && -f "$conf" && ! -L "$conf" ]]
systemctl is-active --quiet "$s"
oldfiles=(onboard/models.py onboard/views.py onboard/care.py onboard/urls.py onboard/settings.py onboard/tests.py onboard/test_care.py onboard/templates/screen.html onboard/templates/care_office.html onboard/templates/care_dashboard.html onboard/management/commands/purge_consultations.py)
newfiles=(onboard/verification.py onboard/test_verification.py onboard/migrations/0004_providerevidence.py onboard/templates/verification.html requirements-verification.txt)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
c97cc23f09d2cd69a881bcbb75789c9c80cd9d1892a083cda0ace0696af6daf3  onboard/models.py
40d659d22260957ac4a9eb5da3556a61d2758e522e3fa064912c5f99b37738db  onboard/views.py
f3d95ed13c21da9e2f45cc9d816e9e58ae4bae471901d3b3b6204ef76d543591  onboard/care.py
128f9fdb219830e443658ceef5d70eb2ba8575e97f50317074a55c363da18394  onboard/urls.py
85fb9ed1482cf980d84fa794e258a649422ad09e47e0c062243d7e0d2fa77ab2  onboard/settings.py
3371ae1f1c8d9292b95bce22c99e99933a6559ed64c1d3b949aec38214830b81  onboard/tests.py
970332dab29a6648bb309d034349055f82c5918815784e05c14c1ff3283ed6e1  onboard/test_care.py
ad31298f2acb4fc898ac66c3db59aa4c0ae1aa81c2ebea6d00be4a76415eac21  onboard/templates/screen.html
8df3acb2882208eaccc1d3b8decf42648aaa8d55180e47d29b758301ceeb7047  onboard/templates/care_office.html
5af55bc19a34ed742bcd77fdc1c6ed9d9244018042149ff6342b1b301c759214  onboard/templates/care_dashboard.html
f9661d3a0712f6339beeb415b5865c74b52f7ae17b60358b88a764826611f153  onboard/management/commands/purge_consultations.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
703c4368e869740c26f3d3ca0a7b3d12a624accef13b4eb856e8e877eb696706  onboard/models.py
e692efab6a520b9d538c3664dec99a9f75d52bf67ad66f81b99374629bae4b14  onboard/views.py
f70653b8300e97b7733ad93094846045aecca68e7f02a2c0f4668d433c00c9ec  onboard/care.py
e0aaac71e7db79949c7e1d7416c9ac463b49a9a7a47d425b2dcbc9bcf5bc9e55  onboard/urls.py
bdc8293bc04f65e1f2aa4b3882c2d23b5a962440ed440216f5b53635c81c6177  onboard/settings.py
5277912fc0115fa718282d4ce554d2b1e16edbd65911ae54c3762088aaf8c982  onboard/tests.py
73aa90dacf6baac7f3c1cddb8340136a93d17a92f7432ccd3ba1a4cb9a78df4b  onboard/test_care.py
8d9d1de8df841586f50695b6d34214946ca1430fe0c45af95d1deb5dbd3474bf  onboard/templates/screen.html
9a604b8d7e5c8a1b91b7f36785098c7d290bbefa7a844b53edfcd6e23a8eb36a  onboard/templates/care_office.html
75c3173bdf8080c23c782727ca8e987ca21db994973a0da4542899809b7e888f  onboard/templates/care_dashboard.html
ed0c9edd5aef9d35f9b2890466d3baa9be6d605de1eefd7b23ce1115fa02dec5  onboard/management/commands/purge_consultations.py
5d5c5d60706346d6439d7029a52ef9a5b86d6009c4f32098675ad53bd83f46d6  onboard/verification.py
70e1e3a4cebba76212ff523d22b539177694b3a411db58958791b1a920157ec9  onboard/test_verification.py
2bdc91a09d2a993fb3c0d368f763eeac8d086485b10db2623ed0cfea1797c586  onboard/migrations/0004_providerevidence.py
4185929aef5f49d46dd512c2bb46f085511ea65f758fd026900f55a6e7efcc6e  onboard/templates/verification.html
c97086aae47caa37e1883bd836b22a64fe69a2f99b30fa9b2fbc3885a65c20ff  requirements-verification.txt
NEW
)
wait_for_rooms(){
python3 - "$db" "${1:-0}" <<'CHECK'
import sqlite3,sys,time
deadline=time.monotonic()+int(sys.argv[2])
while True:
    with sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=10) as c:
        count=c.execute("SELECT COUNT(*) FROM onboard_consultationroom WHERE ended=0 AND expires > CURRENT_TIMESTAMP").fetchone()[0]
    if not count:
        print("No active consultation rooms.",flush=True)
        break
    if time.monotonic()>=deadline:
        raise SystemExit("STOP: a consultation room is still open; no service changes")
    print("Waiting for existing consultation rooms to close or expire.",flush=True)
    time.sleep(min(30,max(1,deadline-time.monotonic())))
CHECK
}
wait_for_rooms 2100
# Only new, pinned binary dependencies in this dedicated venv.
# The isolated Health venv was originally created --without-pip. Use the
# same exact, hash-verified temporary wheel as its original installer.
wheel_dir=$(mktemp -d)
trap 'rm -rf -- "$wheel_dir"' EXIT
wheel="$wheel_dir/pip-26.3.1-py3-none-any.whl"
curl -fLsS --retry 2 --max-time 60 --proto '=https' --proto-redir '=https' 'https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl' -o "$wheel"
printf '%s  %s\n' '5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb' "$wheel" | sha256sum -c -
PYTHONPATH="$wheel" "$r/venv/bin/python" -m pip --isolated install --index-url https://pypi.org/simple --disable-pip-version-check --no-cache-dir --only-binary=:all: --require-hashes -r "$src/requirements-verification.txt"
PYTHONPATH="$wheel" "$r/venv/bin/python" -m pip --isolated check
rm -rf -- "$wheel_dir"
trap - EXIT
# The service runs as DynamicUser; the dedicated package tree must be readable.
chmod -R a+rX "$r/venv"
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1)
backup=$(mktemp -d /root/apt-health-before-verification.XXXXXX)
python3 - "$db" "$backup/onboard.sqlite3" <<'BACKUP'
import sqlite3,sys,os
src=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True,timeout=15)
dst=sqlite3.connect(sys.argv[2])
with dst: src.backup(dst)
assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
dst.close();src.close();os.chmod(sys.argv[2],0o600)
print('Private database backup verified.')
BACKUP
t=$(mktemp -d); changed=no; configured=no; ok=no
cleanup(){
 if [[ $ok != yes ]]; then
   if [[ $configured == yes ]]; then install -m 644 "$t/nginx.old" "$conf"; nginx -t && systemctl reload nginx || true; fi
   if [[ $changed == yes ]]; then
     for f in "${oldfiles[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
     for f in "${newfiles[@]}"; do rm -f "$r/$f"; done
     systemctl restart "$s" || true
   fi
   echo 'HEALTH VERIFICATION ROLLED BACK — DATABASE BACKUP RETAINED'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
cp -p "$conf" "$t/nginx.old"
python3 - "$conf" "$t/nginx.new" <<'NGINX'
from pathlib import Path
import sys,re
s=Path(sys.argv[1]).read_text()
assert s.count('client_max_body_size 16k;')==1 and 'location ^~ /provider/evidence/' not in s
matches=list(re.finditer(r'( location / \{\n)([^{}]+)(\n \})',s))
matches=[m for m in matches if 'proxy_pass http://127.0.0.1:46185;' in m[2] and 'proxy_set_header X-Real-IP $remote_addr;' in m[2]]
assert len(matches)==1
m=matches[0]
block=' location ^~ /provider/evidence/ {\n  client_max_body_size 600k;\n  client_body_buffer_size 600k;\n'+m[2]+m[3]
s=s[:m.start()]+block+'\n'+s[m.start():]
Path(sys.argv[2]).write_text(s)
NGINX
for f in "${oldfiles[@]}"; do mkdir -p "$t/$(dirname "$f")"; cp -p "$r/$f" "$t/$f"; done
wait_for_rooms 0
changed=yes
for f in "${oldfiles[@]}" "${newfiles[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
systemctl restart "$s"
probe(){ curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for i in {1..30}; do if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi; sleep 2; done
[[ $ready == yes ]]
configured=yes
install -m 644 "$t/nginx.new" "$conf"
nginx -t; systemctl reload nginx
sleep 2
[[ $(probe healthz) == 'APT HEALTH ONBOARDING OK' ]]
page=$(probe patient/); grep -Fq 'Create patient account' <<<"$page"
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/office/evidence/1/") == 403 ]]
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/provider/verification/") == 302 ]]
ok=yes
echo 'HEALTH KYC KYB VERIFICATION LIVE — OFFICE REVIEW AND PRIVATE CERTIFICATES'
