#!/bin/bash
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
r=/opt/apt-smart-health-onboarding
s=apt-smart-health-onboarding.service
domain=hospital.bjsub.com.ng
[[ $(id -u) == 0 && ! -L "$r" && $(systemctl show "$s" -p WorkingDirectory --value) == "$r" ]]
grep -Fxq 'HEALTH_ONBOARD_MODE=public' "$r/service.env"
grep -Fxq 'HEALTH_SIGNUPS_OPEN=0' "$r/service.env"
systemctl is-active --quiet "$s"
files=(onboard/settings.py onboard/views.py onboard/urls.py onboard/tests.py onboard/templates/home.html onboard/templates/screen.html)
for f in "${files[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
78308dbba032e06065c6edf631b75c4802ca889c48e5526feccbf615c3759c93  onboard/settings.py
34ebf44c2c8591c8b1dd901e7b52acdbce63b628b2e155fb5e7eaf9e7860415c  onboard/views.py
7831442d3a5dbf99e267dbe77d0689f7145e2df49159f22865dccce9c14eb0a1  onboard/urls.py
05868d47a1a2886d46e639c6fb97203e6ff1d24e3ebeb61d372c02f2d01e40dd  onboard/tests.py
807b8b4d4db48c3587750ed3725c7ea01010e8f90535a635710a6e9d177e5697  onboard/templates/home.html
6f068b72f687dceed34c1ab071982a0c6f128c1b2593de1d4e11a555b17f67c5  onboard/templates/screen.html
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
69562766e2478b011c82888b08c9c66e0569d57e3498282ca28256be2062ca41  onboard/settings.py
d6f7ee12f454f4ec25e9dcbcb8cf2b616d9d6c19ab5a8bac9e3042df02c35907  onboard/views.py
16e929a91c0d64970bb325541ad4e09fbc2b6d2b0a9ae3cad3bc6f41a956cce2  onboard/urls.py
c46cd142c4c45beaa92c1e7d0b1599b25bcead309d722141c1b14609b79abe92  onboard/tests.py
f44606b3480a13408b69aaafb903eb316b14f6fb7eb81ec253105368b60e410f  onboard/templates/home.html
c929c3f2b83c85948f3384fcbed1cdfc0e192beb54569809d76880dbb3e04f72  onboard/templates/screen.html
NEW
HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test --verbosity 1
)
t=$(mktemp -d); changed=no; ok=no
cleanup(){
 if [[ $changed == yes && $ok != yes ]]; then
   for f in "${files[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
   systemctl restart "$s" || true
   echo 'HEALTH OWNER LAYOUT ROLLED BACK'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
mkdir -p "$t/onboard/templates"
for f in "${files[@]}"; do cp -p "$r/$f" "$t/$f"; done
changed=yes
for f in "${files[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
systemctl restart "$s"
ready=no
for i in {1..20}; do
 if curl --noproxy '*' -fsS --max-time 5 --resolve "$domain:443:127.0.0.1" -o "$t/home" "https://$domain/" 2>/dev/null &&
 grep -Fq 'One platform. Six provider pathways.' "$t/home" &&
 ! grep -Fq 'Office access' "$t/home"; then ready=yes; break; fi
 sleep 2
done
[[ $ready == yes ]]
! grep -Fq '/office/login/' "$t/home"
curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" -o "$t/login" "https://$domain/login/"
grep -Fq 'Sign in to APT Smart Health' "$t/login"
[[ $(curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' --resolve "$domain:443:127.0.0.1" "https://$domain/office/") == 302 ]]
[[ $(curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' --resolve "$domain:443:127.0.0.1" "https://$domain/office/mfa/") == 302 ]]
ok=yes
echo 'HEALTH OWNER-ONLY OFFICE LIVE — PUBLIC SIGN IN UNIFIED'
