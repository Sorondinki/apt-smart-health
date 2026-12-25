#!/bin/bash
# Stage isolated HTTPS before changing DNS; registration remains closed.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd -P)
s=apt-smart-health-onboarding.service
r=/opt/apt-smart-health-onboarding
envfile=$r/service.env
domain=hospital.bjsub.com.ng
conf=/etc/nginx/conf.d/apt-smart-health-onboarding.conf
cert=/etc/letsencrypt/live/$domain
webroot=/var/www/apt-health-acme
[[ $(id -u) == 0 && ! -L "$r" && ! -L "$envfile" && $(stat -c %a "$envfile") == 600 && $(stat -c %u "$envfile") == 0 ]]
[[ $(systemctl show "$s" -p WorkingDirectory --value) == "$r" ]]
systemctl is-active --quiet "$s"
[[ $(curl -fsS --max-time 4 http://127.0.0.1:46185/healthz) == 'APT HEALTH ONBOARDING OK' ]]
grep -Fxq 'HEALTH_ONBOARD_MODE=local' "$envfile"
grep -Fxq 'HEALTH_SIGNUPS_OPEN=0' "$envfile"
grep -Eq '^HEALTH_RESEND_KEY=re_[A-Za-z0-9_-]{10,200}$' "$envfile"
[[ ! -e "$conf" && ! -L "$conf" ]]
if nginx -T 2>/dev/null | grep -E 'server_name[^;]*hospital\.bjsub\.com\.ng' >/dev/null; then echo 'STOP: existing Hospital Nginx host'; exit 1; fi
nginx -t
openssl x509 -in "$cert/fullchain.pem" -noout -checkhost "$domain" | grep -Fq 'does match certificate'
openssl x509 -in "$cert/fullchain.pem" -checkend 604800 -noout
[[ -f "$cert/privkey.pem" ]]
files=(onboard/views.py onboard/mail.py onboard/tests.py static/health.css)
for f in "${files[@]}"; do [[ -f "$r/$f" && ! -L "$r/$f" && -f "$src/$f" && ! -L "$src/$f" ]]; done
[[ ! -e "$r/onboard/templates/home.html" && ! -L "$r/onboard/templates/home.html" ]]
(cd "$r"; sha256sum -c <<'OLD_HASHES'
6c6e72222a63a76efc60b753c3bf1c4ee683e47497d86a45c1cec7225f29153d  onboard/views.py
fc1dbd82fa6c8f0e79b21d33459fa3d78f9fb903aa0975c50bc6fe287eac80f2  onboard/mail.py
ffa156f0a8c2de7838ed38250f96b41e256b79fa8307b9483e92e00785fed0a5  onboard/tests.py
4e242361ec171de51773047701a3337bb82e73e60fdb8c26d416bceaa365d741  static/health.css
OLD_HASHES
)
(cd "$src"; sha256sum -c <<'NEW_HASHES'
34ebf44c2c8591c8b1dd901e7b52acdbce63b628b2e155fb5e7eaf9e7860415c  onboard/views.py
9929531432a925cd28e45effc4b2a1b55a36d06cedcb908633cf6021cf922332  onboard/mail.py
880f22119f848228131638816b66f5f03917658d63a2aa3c51438e50be9cebab  onboard/tests.py
e65c91d8dcb1766bba7c0c3b3f61c1f31f716e4d9560e2cc16b4872ee6e94939  static/health.css
807b8b4d4db48c3587750ed3725c7ea01010e8f90535a635710a6e9d177e5697  onboard/templates/home.html
NEW_HASHES
HEALTH_ONBOARD_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" HEALTH_ONBOARD_MODE=local HEALTH_SIGNUPS_OPEN=0 HEALTH_ONBOARD_DB=:memory: "$r/venv/bin/python" manage.py test --verbosity 1
)
t=$(mktemp -d); changed=no; configured=no; ok=no
cleanup(){
 if [[ $ok != yes ]]; then
   if [[ $configured == yes ]]; then rm -f -- "$conf"; nginx -t && systemctl reload nginx || true; fi
   if [[ $changed == yes ]]; then
     for f in "${files[@]}"; do install -m 644 "$t/$f" "$r/$f.rollback"; mv -f "$r/$f.rollback" "$r/$f"; done
     rm -f -- "$r/onboard/templates/home.html"
     install -m 600 "$t/service.env" "$envfile.rollback"; mv -f "$envfile.rollback" "$envfile"
     systemctl restart "$s" || true
   fi
   echo 'HEALTH HTTPS STAGING ROLLED BACK — DNS UNCHANGED'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
mkdir -p "$t/onboard" "$t/static"
for f in "${files[@]}"; do cp -p "$r/$f" "$t/$f"; done
cp -p "$envfile" "$t/service.env"
changed=yes
for f in "${files[@]}"; do install -m 644 "$src/$f" "$r/$f.new"; mv -f "$r/$f.new" "$r/$f"; done
install -m 644 "$src/onboard/templates/home.html" "$r/onboard/templates/home.html"
# No key is printed, no change to the database, no new signup.
sed 's/^HEALTH_ONBOARD_MODE=local$/HEALTH_ONBOARD_MODE=public/' "$envfile" > "$envfile.new"
chmod 600 "$envfile.new"; mv -f "$envfile.new" "$envfile"
systemctl restart "$s"
for attempt in {1..20}; do
 if [[ $(curl -fsS --max-time 3 -H "Host: $domain" -H 'X-Forwarded-Proto: https' -H 'X-Real-IP: 127.0.0.1' http://127.0.0.1:46185/healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then break; fi
 sleep 1
done
[[ $(curl -fsS --max-time 4 -H "Host: $domain" -H 'X-Forwarded-Proto: https' -H 'X-Real-IP: 127.0.0.1' http://127.0.0.1:46185/healthz) == 'APT HEALTH ONBOARDING OK' ]]
install -d -m 755 "$webroot/.well-known/acme-challenge"
cat > "$t/nginx.conf" <<'NGINX'
server {
 listen 80;
 server_name hospital.bjsub.com.ng;
 access_log off;
 location ^~ /.well-known/acme-challenge/ { root /var/www/apt-health-acme; try_files $uri =404; }
 location / { return 301 https://hospital.bjsub.com.ng$request_uri; }
}
server {
 listen 443 ssl;
 server_name hospital.bjsub.com.ng;
 ssl_certificate /etc/letsencrypt/live/hospital.bjsub.com.ng/fullchain.pem;
 ssl_certificate_key /etc/letsencrypt/live/hospital.bjsub.com.ng/privkey.pem;
 ssl_protocols TLSv1.2 TLSv1.3;
 access_log off;
 error_log /var/log/nginx/apt-health-error.log crit;
 client_max_body_size 16k;
 location / {
  proxy_pass http://127.0.0.1:46185;
  proxy_set_header Host hospital.bjsub.com.ng;
  proxy_set_header X-Forwarded-Proto https;
  proxy_set_header X-Real-IP $remote_addr;
  proxy_set_header X-Forwarded-For "";
  proxy_set_header Forwarded "";
  proxy_set_header X-Forwarded-Host "";
  proxy_connect_timeout 5s;
  proxy_read_timeout 30s;
 }
}
NGINX
configured=yes
install -m 644 "$t/nginx.conf" "$conf"
nginx -t
systemctl reload nginx
# Nginx reload is asynchronous; old workers can briefly serve another SNI certificate.
probe(){ curl --noproxy '*' -fsS --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/$1"; }
ready=no
for attempt in {1..20}; do
  if [[ $(probe healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi
  sleep 2
done
if [[ $ready != yes ]]; then
  echo 'STOP: HTTPS not ready after waiting; observed certificate subject:'
  timeout 5 openssl s_client -connect 127.0.0.1:443 -servername "$domain" </dev/null 2>/dev/null | openssl x509 -noout -subject -ext subjectAltName || true
  probe healthz || true
  exit 1
fi
echo 'Hospital HTTPS certificate and upstream verified'
page=$(probe ''); grep -Fq 'One platform. Six provider pathways.' <<<"$page"
page=$(probe register/); grep -Fq 'Registration is not open yet.' <<<"$page"
page=$(probe office/login/); grep -Fq 'Office secure sign in' <<<"$page"
[[ $(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/office/") == 302 ]]
curl --noproxy '*' -fsS -D "$t/headers" -o /dev/null --max-time 8 --resolve "$domain:443:127.0.0.1" "https://$domain/login/"
grep -Eiq 'set-cookie:.*apt_health_onboard_csrf=.*Secure' "$t/headers"
ok=yes
echo 'APT HEALTH HTTPS STAGED — REGISTRATION CLOSED — DNS UNCHANGED'
