#!/bin/bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
r=/opt/apt-smart-health-onboarding
s=apt-smart-health-onboarding.service
domain=hospital.bjsub.com.ng
db=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
clean=/etc/systemd/system/apt-health-consultation-cleanup.service
timer=/etc/systemd/system/apt-health-consultation-cleanup.timer
[[ $(id -u) == 0 && ! -L "$r" && $(systemctl show "$s" -p WorkingDirectory --value) == "$r" && -f "$db" ]]
[[ ! -e "$clean" && ! -L "$clean" && ! -e "$timer" && ! -L "$timer" ]]
u=$(systemctl show "$s" -p User --value)
[[ "$u" =~ ^[a-zA-Z0-9_-]+$ ]]
grep -Fxq 'HEALTH_ONBOARD_MODE=public' "$r/service.env"
grep -Fxq 'HEALTH_SIGNUPS_OPEN=0' "$r/service.env"
systemctl is-active --quiet "$s"
oldfiles=(onboard/settings.py onboard/models.py onboard/views.py onboard/urls.py onboard/templates/home.html onboard/templates/screen.html static/health.css)
newfiles=(onboard/consultation.py onboard/migrations/0002_consultationroom_consultationsignal.py onboard/test_consultation.py onboard/management/commands/purge_consultations.py onboard/templates/consultation_base.html onboard/templates/patient.html onboard/templates/consultation_codes.html onboard/templates/consultation_join.html onboard/templates/consultation_room.html static/consultation.js)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
69562766e2478b011c82888b08c9c66e0569d57e3498282ca28256be2062ca41  onboard/settings.py
f1ffcd6477935628629b0151fb089ff90c0b6e1cf798e4ac0236d82ac7ecae69  onboard/models.py
d6f7ee12f454f4ec25e9dcbcb8cf2b616d9d6c19ab5a8bac9e3042df02c35907  onboard/views.py
16e929a91c0d64970bb325541ad4e09fbc2b6d2b0a9ae3cad3bc6f41a956cce2  onboard/urls.py
f44606b3480a13408b69aaafb903eb316b14f6fb7eb81ec253105368b60e410f  onboard/templates/home.html
c929c3f2b83c85948f3384fcbed1cdfc0e192beb54569809d76880dbb3e04f72  onboard/templates/screen.html
e65c91d8dcb1766bba7c0c3b3f61c1f31f716e4d9560e2cc16b4872ee6e94939  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
85fb9ed1482cf980d84fa794e258a649422ad09e47e0c062243d7e0d2fa77ab2  onboard/settings.py
651306999684f126b38e7e149311fbab2833f3c9044f3c133ced0d2ce75db651  onboard/models.py
810a2cb5d443f95a4fd949a77cc2a1e33b564c1559f91444274d7a97a6133f42  onboard/views.py
9921bda114c805bfb6255644fa1eac59ce0e8b79f02b3e8e3dec604ee9024642  onboard/urls.py
cd1739bd7c503d1113a8e724fc62084290e49207f1181b7932aacc7f455c4641  onboard/templates/home.html
d0248ebaaf43bb34770fdd0da1990b7d131de3619b6c86680cc0033f5e1cab4b  onboard/templates/screen.html
75da6a7c6633de3c98154fd47c7d4bfa939ce59bc42974d5ad22790c6bf47975  static/health.css
214d85da5c9265f78b28293905df6cb812d72e17fb4652dba2db69f2e324b77a  onboard/consultation.py
48ae4d45346884f970a96ffa8c6c0fc5fea0dff21981c161c61c168a09315318  onboard/migrations/0002_consultationroom_consultationsignal.py
a765f0aaba91afcb4b6ba707bd29107611bf551dc321ae26867f769f49d49c73  onboard/test_consultation.py
f9661d3a0712f6339beeb415b5865c74b52f7ae17b60358b88a764826611f153  onboard/management/commands/purge_consultations.py
f94f4695a12ce29b2ecc3e868cb0a404f68bc3a87e1056d3c6810101bd46e048  onboard/templates/consultation_base.html
77db6e51ff86af850d68bdb250e7af2a7d4fa07914c47280aa028166c94cda0b  onboard/templates/patient.html
5224f7f2dacbf4283fde7df98b4fa79eabf97c24c4c6470be6d9abc5b0a78622  onboard/templates/consultation_codes.html
ba9fee4a16750a5eb1bcb3a465453c3826cb0b7d57c863a3a9c5a9694d3efbe2  onboard/templates/consultation_join.html
e66c61b89229cca22177ab945d349c2b887fd358c4b63072451f368d13f7a252  onboard/templates/consultation_room.html
a2ab65706d9906a621b81351d6b4c9fa874d1c0f10909915321a2d49640497bc  static/consultation.js
NEW
HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test --verbosity 1
)
# Database backup remains on the server, root-only; never copied to GitHub.
backup=$(mktemp -d /root/apt-health-before-consultation.XXXXXX)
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
   if [[ $configured == yes ]]; then systemctl disable --now apt-health-consultation-cleanup.timer >/dev/null 2>&1 || true; rm -f "$timer" "$clean"; systemctl daemon-reload || true; fi
   if [[ $changed == yes ]]; then
     for f in "${oldfiles[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
     for f in "${newfiles[@]}"; do rm -f "$r/$f"; done
     # Migration only adds tables. Do not reverse migrations or destroy records.
     systemctl restart "$s" || true
     echo 'HEALTH CONSULTATION RELEASE ROLLED BACK; DATABASE BACKUP RETAINED'
   fi
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
for f in "${oldfiles[@]}"; do mkdir -p "$t/$(dirname "$f")"; cp -p "$r/$f" "$t/$f"; done
changed=yes
for f in "${oldfiles[@]}" "${newfiles[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
systemctl restart "$s"
probe(){ curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for i in {1..30}; do
 if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi
 sleep 2
done
[[ $ready == yes ]]
page=$(probe ''); grep -Fq 'Connect patients.' <<<"$page"; ! grep -Fq 'Office access' <<<"$page"
page=$(probe patient/); grep -Fq 'Join private consultation test' <<<"$page"
page=$(probe consultation/pilot/); grep -Fq 'Private test code' <<<"$page"
page=$(probe register/); grep -Fq 'Registration is not open yet.' <<<"$page"
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/consultation/room/") == 302 ]]
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/consultation/events/") == 403 ]]
configured=yes
cat > "$clean" <<UNIT
[Unit]
Description=Clear expired APT Smart Health private rehearsal signalling
After=$s
[Service]
Type=oneshot
DynamicUser=yes
User=$u
StateDirectory=apt-smart-health-onboarding
StateDirectoryMode=0700
EnvironmentFile=$r/service.env
Environment=HEALTH_ONBOARD_DB=$db
WorkingDirectory=$r
ExecStart=$r/venv/bin/python manage.py purge_consultations
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
UMask=0077
MemoryMax=128M
CPUQuota=25%
UNIT
cat > "$timer" <<'TIMER'
[Unit]
Description=Expire private consultation rehearsal data
[Timer]
OnBootSec=3min
OnUnitActiveSec=15min
AccuracySec=1min
Unit=apt-health-consultation-cleanup.service
[Install]
WantedBy=timers.target
TIMER
chmod 644 "$clean" "$timer"
systemctl daemon-reload
systemd-analyze verify "$clean" "$timer"
systemctl start apt-health-consultation-cleanup.service
systemctl enable --now apt-health-consultation-cleanup.timer
ok=yes
echo 'HEALTH PATIENT AND PRIVATE CONSULTATION ROOMS LIVE — CLINICAL ACCESS NOT ENABLED'
