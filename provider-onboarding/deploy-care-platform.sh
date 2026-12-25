#!/bin/bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
r=/opt/apt-smart-health-onboarding
s=apt-smart-health-onboarding.service
domain=hospital.bjsub.com.ng
db=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
[[ $(id -u) == 0 && ! -L "$r" && $(systemctl show "$s" -p WorkingDirectory --value) == "$r" && -f "$db" ]]
grep -Fxq 'HEALTH_ONBOARD_MODE=public' "$r/service.env"
grep -Eq '^HEALTH_RESEND_KEY=re_[A-Za-z0-9_-]{10,200}$' "$r/service.env"
systemctl is-active --quiet "$s"
oldfiles=(onboard/models.py onboard/views.py onboard/urls.py onboard/tests.py onboard/mail.py onboard/consultation.py onboard/templates/home.html onboard/templates/screen.html onboard/templates/consultation_base.html onboard/templates/patient.html onboard/templates/consultation_room.html static/health.css static/consultation.js)
newfiles=(onboard/care.py onboard/test_care.py onboard/migrations/0003_appointment_carecontrol_patientenrollment_and_more.py onboard/templates/care_form.html onboard/templates/care_dashboard.html onboard/templates/care_office.html onboard/templates/doctor_mfa.html)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
651306999684f126b38e7e149311fbab2833f3c9044f3c133ced0d2ce75db651  onboard/models.py
810a2cb5d443f95a4fd949a77cc2a1e33b564c1559f91444274d7a97a6133f42  onboard/views.py
9921bda114c805bfb6255644fa1eac59ce0e8b79f02b3e8e3dec604ee9024642  onboard/urls.py
c46cd142c4c45beaa92c1e7d0b1599b25bcead309d722141c1b14609b79abe92  onboard/tests.py
9929531432a925cd28e45effc4b2a1b55a36d06cedcb908633cf6021cf922332  onboard/mail.py
214d85da5c9265f78b28293905df6cb812d72e17fb4652dba2db69f2e324b77a  onboard/consultation.py
cd1739bd7c503d1113a8e724fc62084290e49207f1181b7932aacc7f455c4641  onboard/templates/home.html
d0248ebaaf43bb34770fdd0da1990b7d131de3619b6c86680cc0033f5e1cab4b  onboard/templates/screen.html
f94f4695a12ce29b2ecc3e868cb0a404f68bc3a87e1056d3c6810101bd46e048  onboard/templates/consultation_base.html
77db6e51ff86af850d68bdb250e7af2a7d4fa07914c47280aa028166c94cda0b  onboard/templates/patient.html
e66c61b89229cca22177ab945d349c2b887fd358c4b63072451f368d13f7a252  onboard/templates/consultation_room.html
75da6a7c6633de3c98154fd47c7d4bfa939ce59bc42974d5ad22790c6bf47975  static/health.css
48a7e4b7a382c5e0baaecd8e8ae798e16e25d82d7abb7538766c50b816e75d00  static/consultation.js
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
c97cc23f09d2cd69a881bcbb75789c9c80cd9d1892a083cda0ace0696af6daf3  onboard/models.py
40d659d22260957ac4a9eb5da3556a61d2758e522e3fa064912c5f99b37738db  onboard/views.py
128f9fdb219830e443658ceef5d70eb2ba8575e97f50317074a55c363da18394  onboard/urls.py
3371ae1f1c8d9292b95bce22c99e99933a6559ed64c1d3b949aec38214830b81  onboard/tests.py
6a8ef1f7d95c7ab9ed3302a37aa675864234f2580cd3859138620036c15de2e2  onboard/mail.py
6571f65d77e647270a6fd79421364ca98aef0de08948f46437d7aca1b830ba34  onboard/consultation.py
38c2f88b5d43db5e635a599bec0bb82f71bdb22e84cf08c60933546a7f12ecd3  onboard/templates/home.html
ad31298f2acb4fc898ac66c3db59aa4c0ae1aa81c2ebea6d00be4a76415eac21  onboard/templates/screen.html
059c38a3a1e3684643bf822ed78bf2a3c9140010aa2f75bc85d63ee7a3e3bd44  onboard/templates/consultation_base.html
e368028c49c8446e1018c183bd4f6087405589545b4588b8b96e4144ffc5dff4  onboard/templates/patient.html
a18e5f4bdf028d3288e84784ac007fc9218730e86db5119cf6851d5569449444  onboard/templates/consultation_room.html
9f3b75f42a6fe5997f47263f6bf4082c4701604ab033f3cfd4b3bcf9c5b99237  static/health.css
cf351f87032a3ea405549276abfb2f185e508f1e243a98477dcee8f5760f9c40  static/consultation.js
f3d95ed13c21da9e2f45cc9d816e9e58ae4bae471901d3b3b6204ef76d543591  onboard/care.py
970332dab29a6648bb309d034349055f82c5918815784e05c14c1ff3283ed6e1  onboard/test_care.py
a54c9695cf792887a3a945de90b3b58b480a94887739d20b7228feb4cb74bafd  onboard/migrations/0003_appointment_carecontrol_patientenrollment_and_more.py
8ccc6ef5d76a8a5a9c4598928dfb9888583f213241c04a94e5cfbe02295e9e40  onboard/templates/care_form.html
5af55bc19a34ed742bcd77fdc1c6ed9d9244018042149ff6342b1b301c759214  onboard/templates/care_dashboard.html
8df3acb2882208eaccc1d3b8decf42648aaa8d55180e47d29b758301ceeb7047  onboard/templates/care_office.html
8a0073e7b2afff30d1eca32c94c2a7bb2c9062f82e301a39ea7cd4bd4ae611c9  onboard/templates/doctor_mfa.html
NEW
HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test onboard --verbosity 1
)
backup=$(mktemp -d /root/apt-health-before-care-platform.XXXXXX)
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
   echo 'HEALTH CARE PLATFORM ROLLED BACK — DATABASE BACKUP RETAINED'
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
page=$(probe patient/); grep -Fq 'Create patient account' <<<"$page"; grep -Fq 'Verified clinician directory' <<<"$page"; ! grep -iq 'rehearsal' <<<"$page"
page=$(probe patient/register/); grep -Fq 'Create a patient account' <<<"$page"
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/patient/dashboard/") == 302 ]]
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/office/healthcare/") == 403 ]]
ok=yes
echo 'HEALTH REAL PATIENT AND DOCTOR WORKFLOWS LIVE — OFFICE CONTROLS READY'
