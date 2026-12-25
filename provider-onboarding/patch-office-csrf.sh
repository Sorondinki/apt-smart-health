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
files=(onboard/settings.py onboard/tests.py)
for f in "${files[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
(cd "$r"; sha256sum -c <<'OLD'
1316b823a5a26a6b3a7a557012e0045f16cd594356c8fa7e86fd9b77c1d25ff5  onboard/settings.py
880f22119f848228131638816b66f5f03917658d63a2aa3c51438e50be9cebab  onboard/tests.py
OLD
)
(cd "$src"; sha256sum -c <<'NEW'
78308dbba032e06065c6edf631b75c4802ca889c48e5526feccbf615c3759c93  onboard/settings.py
05868d47a1a2886d46e639c6fb97203e6ff1d24e3ebeb61d372c02f2d01e40dd  onboard/tests.py
NEW
HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test --verbosity 1
)
t=$(mktemp -d); changed=no; ok=no
cleanup(){
 if [[ $changed == yes && $ok != yes ]]; then
   for f in "${files[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
   systemctl restart "$s" || true
   echo 'HEALTH CSRF PATCH ROLLED BACK'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
mkdir -p "$t/onboard"
for f in "${files[@]}"; do cp -p "$r/$f" "$t/$f"; done
changed=yes
for f in "${files[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
systemctl restart "$s"
ready=no
for i in {1..20}; do
 if curl --noproxy '*' -fsS --max-time 5 --resolve "$domain:443:127.0.0.1" -D "$t/headers" -o "$t/login" "https://$domain/office/login/" 2>/dev/null &&
 grep -Eiq '^Referrer-Policy: same-origin' "$t/headers" &&
 grep -Fq 'Office secure sign in' "$t/login"; then ready=yes; break; fi
 sleep 2
done
[[ $ready == yes ]]
grep -Eiq 'set-cookie:.*apt_health_onboard_csrf=.*Secure' "$t/headers"
[[ $(curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' --resolve "$domain:443:127.0.0.1" "https://$domain/office/") == 302 ]]
ok=yes
echo 'HEALTH OFFICE CSRF FIX LIVE — CSRF AND MFA RETAINED'
