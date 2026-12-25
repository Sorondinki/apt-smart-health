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
oldfiles=(onboard/models.py onboard/urls.py onboard/views.py onboard/operations.py onboard/facility.py onboard/tests.py onboard/test_verification.py onboard/templates/screen.html onboard/templates/care_form.html onboard/templates/home.html onboard/templates/operations_workspace.html onboard/templates/consultation_base.html static/health.css)
newfiles=(onboard/identity.py onboard/commercial.py onboard/test_commercial.py onboard/migrations/0010_application_designation_application_institution_kind_and_more.py onboard/migrations/0011_seed_health_plans.py onboard/templates/health_plans.html onboard/templates/provider_profile.html onboard/templates/health_billing.html onboard/templates/health_commercial_office.html onboard/templates/health_quote_review.html static/provider-registration.js)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
90ef35ddaac66a660f55e7a48ee6b92b199eec49bb644bc2c8227d876f993229  onboard/models.py
ae42964ed493965e10e6e6a96241ea5aceba0341a33f3467edea5eba1583a483  onboard/urls.py
7a08adb3b88dacb5eb271463b6f68e2a96139b05229092b3143d2e300674ac5b  onboard/views.py
2e6970b703f3522b2f6a13235ee455068e1bc0abf46301964d142799ead06ca5  onboard/operations.py
72808a68e483b203f993f110e90f9d6c55c66eab0a1d2bf3bb62dc074eb1cd27  onboard/facility.py
5277912fc0115fa718282d4ce554d2b1e16edbd65911ae54c3762088aaf8c982  onboard/tests.py
70e1e3a4cebba76212ff523d22b539177694b3a411db58958791b1a920157ec9  onboard/test_verification.py
f8d0785d9c4b5b01e7892a81b2cd5d2a7c2def7695f64231fec89972b77675a3  onboard/templates/screen.html
8ccc6ef5d76a8a5a9c4598928dfb9888583f213241c04a94e5cfbe02295e9e40  onboard/templates/care_form.html
ab62ae31447f25836d4ab3d49e5fa8d25972f9dc3ea1871237801b434ca5b75e  onboard/templates/home.html
f1739e07144a5819be079b279dd11fa42a32c5c09d0703f9bef91661375474dc  onboard/templates/operations_workspace.html
059c38a3a1e3684643bf822ed78bf2a3c9140010aa2f75bc85d63ee7a3e3bd44  onboard/templates/consultation_base.html
b53c871118010bc6b3e095308931091de692208f5cc0c0c9a28626716801d928  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
b617850b50174362378f1789924fd844dc34d799eaa73e36efb0b172920728c8  onboard/models.py
25f40b2bf55d8eda761c1cc1befa57ffea2d4fc7ff0440baca4b96dd9979eaa1  onboard/urls.py
d835c41e7efc396fccdb78faf11ef8805b158cfe3a5ea873c108b544c7186ee0  onboard/views.py
2617c2b1076c0e7cf0f664ba451ab45223833c178a292d7338de036c7f69bc3b  onboard/operations.py
35f75a17726fafc73924288acb23c7605564b4d6a52e35c60c751b74d60b9363  onboard/facility.py
a87857b19c99d3c9005d0c7aa1becffddda08914755ca4e7db07702b0728c72a  onboard/tests.py
61e62f741349133be213681d4d620689c8d347a4691268df6177de08a6ccb47f  onboard/test_verification.py
47260d5687cd8d08d12fb8268e6b0b11d7b0e97733963a38128103d84779ad78  onboard/templates/screen.html
a90a7e8229c7bd2d4d3410106ff30bfce79123567cf0d9144ea5bc4895cec26a  onboard/templates/care_form.html
daa8ebe3c7c260a6d7e1f17c2f75c8df62c2bbcdbb8a2ed90418bf1c9e781504  onboard/templates/home.html
0818cee6427489c25770a17f41f25858e8b9385f1a2061f7800411332833dd7d  onboard/templates/operations_workspace.html
44fcdaa6a3e42529362067c524d56d7578bc744e82b32cc9b6750f8cefbaa0e4  onboard/templates/consultation_base.html
2aaf2b3266715dc8bd34816e204c037ed4a11e3b19aea0ec7e2461980fb81a57  static/health.css
596e56fb2541226fa213e76d62b53bd45195ca35192d14aeba85cc1f70902bac  onboard/identity.py
45d29bfe64fab05c123823dd973801e35a7f7f14a2e3b1ac16f466ab724c108c  onboard/commercial.py
3396da93bbb89f64eab6e7a34e0001e46c414901f68c99989d92c32c480b0bb4  onboard/test_commercial.py
663deb4b409d570859f20cdf43e14fa20ad27904488c8badcfe88537e9859c98  onboard/migrations/0010_application_designation_application_institution_kind_and_more.py
8b63a9af83402893aea189a17181619dcd5abb669e0520881e24fb5da0de23d7  onboard/migrations/0011_seed_health_plans.py
4637904a66c589193bf245b9205b9e1c924af2908f8cb68653a78048fd9ff58a  onboard/templates/health_plans.html
d895fb5a82af94a18256d1243172ac86b4b2ffb5af0773cd9b4ae3cb50ec746f  onboard/templates/provider_profile.html
fe7973eca744e78c2889d3fe58633aabdd9a3bb4e2ba88c6eab72aa737a6371c  onboard/templates/health_billing.html
ea3886d272e751dd40491712c4fc68e47410dd285a35bccd6d1771247d03e69a  onboard/templates/health_commercial_office.html
4ed16981661cbdc984cb97187044b3d71b03bc70b793724e06ec7b9139165caf  onboard/templates/health_quote_review.html
d18db27eb2628bb6ba017fc5789197686e938c2457c8ceff6b68c1aeedc4213d  static/provider-registration.js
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
backup=$(mktemp -d /root/apt-health-before-commercial.XXXXXX)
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
   echo 'HEALTH COMMERCIAL RELEASE ROLLED BACK — DATABASE BACKUP RETAINED'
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
echo 'HEALTH CMD MD IC LEADERSHIP AND 21 SUBSCRIPTION TIERS LIVE — OWNER PRICING READY'
