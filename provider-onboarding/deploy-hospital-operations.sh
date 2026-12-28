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
oldfiles=(onboard/facility_directory.py onboard/models.py onboard/navigation.py onboard/templates/access_required.html onboard/templates/care_dashboard.html onboard/templates/health_commercial_office.html onboard/templates/home.html onboard/templates/office_nav.html onboard/templates/operations_workspace.html onboard/templates/screen.html onboard/urls.py onboard/views.py static/health.css)
newfiles=(onboard/finance.py onboard/finance_models.py onboard/inpatient.py onboard/inpatient_models.py onboard/inpatient_urls.py onboard/migrations/0017_inpatient_operations.py onboard/migrations/0018_medical_finance.py onboard/provider_usage.py onboard/templates/finance_dashboard.html onboard/templates/finance_detail.html onboard/templates/finance_issue.html onboard/templates/finance_pager.html onboard/templates/finance_patient.html onboard/templates/finance_print.html onboard/templates/inpatient_admission.html onboard/templates/inpatient_consent.html onboard/templates/inpatient_doctor.html onboard/templates/inpatient_leadership.html onboard/templates/inpatient_nursing.html onboard/templates/inpatient_reception.html onboard/templates/inpatient_reconciliation.html onboard/templates/provider_usage.html onboard/templates/provider_usage_detail.html onboard/templates/workspace_preview.html onboard/test_finance.py onboard/test_inpatient.py onboard/test_provider_usage.py onboard/test_workspace_preview.py onboard/workspace_preview.py onboard/workspace_preview_urls.py static/finance-print.css)
for f in "${oldfiles[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
for f in "${newfiles[@]}"; do [[ ! -e "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
f6571040a510891f117033db0f89a6ea0d234b9834a13ac2d791f15986903587  onboard/facility_directory.py
a38625bac4b89a57d9a1026c757f12e553c6e5542d504a599aa3cd825921e28b  onboard/models.py
17087650137bf23389005b07af0bf7c5b81ab02833d43c7b0f24943dde3b4dde  onboard/navigation.py
f8d0ec2cb71f46eb32410d55510518d9445f44df5fa1c2824f897384b85e3b83  onboard/templates/access_required.html
bc62ccd91652f2bb18ff86bccc0f0b52f719ea1da65c039d34e2efa759e41485  onboard/templates/care_dashboard.html
1e0d8ed0061a6ad4140868d078faec98ae34ba6622d383770155ab3a2961b5ff  onboard/templates/health_commercial_office.html
786135959105c7a9c8e1bdecb2b885e54324079df0945c756bf05edd3f00f0c6  onboard/templates/home.html
96309ee9ae284caa59962bcc342db91cb7d5f0871722eb61b8ee890141efcbb6  onboard/templates/office_nav.html
ce6323c14243ee1a0125a10392cb055470f7d93f127e5ab3273d3447a5cd79bd  onboard/templates/operations_workspace.html
ddba914a290b682c3a9fecfa8e9ca258ad8213c168b6bf34931a11b692f11920  onboard/templates/screen.html
38422c3e89a5bc837dc172924a0432b29f77ad6c46eb623f58c3a43a0e6fde4e  onboard/urls.py
2840b0190f22b48b090c7b917eef30ba8fa68124d8e0b5061db34d140d511b75  onboard/views.py
2678fd799ed10484f53532e97e37f2e47dc2365fb87857614ee22fcbf2e77c3f  static/health.css
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
1666bce169b669880e22c2e38e6e3006fb100b868f678a868941235be75c9a29  onboard/facility_directory.py
f501d4f7b5083c08384a97c67889a46d3c8629dfa28de4d4aa7b9c072b82993b  onboard/models.py
2799b4b96c487c04bd3037acda54b617a9657d3cdde5c22010e60983de915a8c  onboard/navigation.py
de4c4f3996e542fb12461b4d63a9946b425582f0bb3d01a70e4f0792e7a011ac  onboard/templates/access_required.html
ae0df5af8a40b80ea91a35bb30c1b45b9b960fcb14fd144139be45aca37fd799  onboard/templates/care_dashboard.html
3863d57e7f1cc292d9a9a68d7a8d92ca866f606b72fa21b6518debbadc50bef3  onboard/templates/health_commercial_office.html
be03c282630875491ee7a65d2cebd81d26ebd767e4d23605ca1bd8e64e7ecbe2  onboard/templates/home.html
54548097501afec9cd3505f7b65d5e51be49ff050d1966aef41740ee0c7b5f23  onboard/templates/office_nav.html
0ff7069e92008ff46152b18f9bb3ed2b95f140052a3d809420f7d7e4580ccb31  onboard/templates/operations_workspace.html
57135e3e99ac4f8e876d7dfe1e0a28e491523ac05245239332e0cba7740bbef8  onboard/templates/screen.html
9ffca5cf6f2b6fae79042592e60b2d01824acd75ad71de1b80214ccc122739b6  onboard/urls.py
1535455d8e9090486a0ba8bd7922ef2aba2d429a27051e9ef61eec6aef015129  onboard/views.py
1832929ae5f075c15ddfc621ac5b5b5a233e3dbc27d6f194ba462068805041f0  static/health.css
01de46c5f8f9d4c4fb3e383e801712da2f3d2572614ccdd853ec99a047a2843b  onboard/finance.py
dd7634935bec0bc0fc1bbf23a62f07ba164b6830b695b34d993e4669026caca0  onboard/finance_models.py
5b18192e71741248cbb042c8aa73e5574c3d737f9f05cf8812fd2f853bdfa5e2  onboard/inpatient.py
d283862aca367b91fd1174a36d24d5f0f26090d75252e05ebb622a71a81ec55b  onboard/inpatient_models.py
54575b4e28a777e2ac40b86d2be1cccae4cdb236f3b3b5c47ac2bce7d16db992  onboard/inpatient_urls.py
f4c08f97547c6d24feca06f3ae5fb0ab3898e4ef09dd05ee387c716e3daae31d  onboard/migrations/0017_inpatient_operations.py
728616dbb2891ab63fd1038057510dd63e8e0a855d861b443ce302cdf94f22cf  onboard/migrations/0018_medical_finance.py
6d872c793c0b5387b987b262cf7aeb889a6d5b3df7aa3f5c18160f74a88ec65d  onboard/provider_usage.py
11ed7ff3329b599be4f2e9aaee52873c47e651bd436332f7048a2e71b4382a50  onboard/templates/finance_dashboard.html
42e76a82947002e9e74f31f0bd04ae37e25732a2426cc9c4149119f88dde9134  onboard/templates/finance_detail.html
14689e4baef10483c877fa35357b2e7a420fcb0617bf04312ca7584bc53be496  onboard/templates/finance_issue.html
7f110bfe7d606ba79a29987dab1228b64e3884e23168ebedfe9a9b874bd10ae7  onboard/templates/finance_pager.html
a0902c1f465172aeba6310ee5664cc7b175fdaae77b64f341f02af3ef6d58d85  onboard/templates/finance_patient.html
9cc98d213c08b94dbcf626fdd5305b810816c7881ec3bdd1fda20eb9cecfa768  onboard/templates/finance_print.html
eaf6a0912407fe77e9cb8e28bd6dfa29812f6b5a2e87b4837cf0f4ddf436fc52  onboard/templates/inpatient_admission.html
4b070cb9ca873bfb8b11b29bf94cd28fa226ec4f293514912ee0095b7a3a547e  onboard/templates/inpatient_consent.html
7d43ab80f781807b0b5ff9b9ad912a397b27ef84b4dbae8b213a332ba95abd39  onboard/templates/inpatient_doctor.html
61b4b171310fade5f8a9c8d894c7213ad6874bd445f0a18b9d38e7de45606663  onboard/templates/inpatient_leadership.html
4c51928b74ee17da21a6f9478bb146b692b903380af699ce6c39cca864185e95  onboard/templates/inpatient_nursing.html
6097e4c5e2e73d8735ac9c246b674816c0644e396529ac0ee3cdaed469820116  onboard/templates/inpatient_reception.html
f3666fd7da6e58a95cb3757e05402c8a66a9cc90985182412a17abf2138fb343  onboard/templates/inpatient_reconciliation.html
4cd909782290f2585709a48f7d48e443bc87f6c29a94b7d01620d0f6dda6b623  onboard/templates/provider_usage.html
d44358e98f62f3dd3d5ea3e3b15305a183c148afc910e8543f9fb4bb8b0db309  onboard/templates/provider_usage_detail.html
ee319cadd94ce92547b7ad50c46cdaf2763b76272ad7ed29db23762c58d8efdb  onboard/templates/workspace_preview.html
44f9efe965fd0ebbb2673dade9e30b2cf569dd455f07c58cf1cb425c49ff53c0  onboard/test_finance.py
98f0d4e56b1520242b06e30f942a78b10fe8fabcfeb325f12b98a893be90419b  onboard/test_inpatient.py
b63a0d49e13399bbf44edf41aa92d51935255a8079c75fa1ea4f0b30d9c8c1a4  onboard/test_provider_usage.py
30d6f477272297415453d191e50ee14bc582cde6f515f21e74e0699c2ff7c032  onboard/test_workspace_preview.py
c147d5c381cc6dd0651fa43859b382a84f36f2af2f578f787b761c0b89cc82f8  onboard/workspace_preview.py
05bfedd1dc26c1e008a93be93af7e13a7466b360d6dbb41018cc5b810ad18496  onboard/workspace_preview_urls.py
ffacf302c8a843b0c478ff180339d46e4548fcea0057edbfa5c6cf64332c3e18  static/finance-print.css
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
(cd "$src"; HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py makemigrations --check --dry-run)
backup=$(mktemp -d /root/apt-health-before-hospital-ops.XXXXXX)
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
   echo 'HEALTH HOSPITAL OPERATIONS ROLLED BACK — ADDITIVE DB TABLES AND BACKUP RETAINED'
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
page=$(probe ''); grep -Fq '/pathways/hospital/' <<<"$page"; grep -Fq '/services/facility-operations/' <<<"$page"
page=$(probe providers/); grep -Fq 'Find your healthcare provider.' <<<"$page"
page=$(probe pathways/hospital/); grep -Fq 'Hospital' <<<"$page"
page=$(probe services/finance-billing/); grep -Fq 'Finance &amp; billing' <<<"$page"
page=$(probe sponsored/); grep -Fq 'Sponsored' <<<"$page"
[[ $(code provider/public-portal/) == 302 && $(code provider/sponsorship/) == 302 && $(code office/sponsorship/) == 403 ]]
for path in facility/ward-management/ facility/reception/ doctor/inpatient/ facility/nurse-station/ facility/finance/ patient/billing/ office/workspace-preview/; do [[ $(code "$path") == 302 ]]; done
[[ $(code office/providers-billing/) == 403 && $(code finance-print.css) == 200 ]]
ok=yes
echo 'HEALTH HOSPITAL OPERATIONS, PATIENT BILLING, FOUNDER SUPPORT AND APT USAGE LIVE — MFA RETAINED'
