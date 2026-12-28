#!/bin/bash
# One-time optional wildcard host. Public profiles only; all authentication stays on main hostname.
set -euo pipefail
umask 077
domain=hospital.bjsub.com.ng
cert=/etc/letsencrypt/live/hospital-provider-portals
name=apt-health-provider-portals
conf=/etc/nginx/conf.d/$name.conf
service=apt-smart-health-onboarding.service
probe="provider-check-$(date +%s).$domain"
[[ $(id -u) == 0 && ! -e "$conf" && ! -L "$conf" ]]
systemctl is-active --quiet "$service"
[[ $(getent ahostsv4 "$probe"|awk '{print $1}'|sort -u) == 64.227.14.127 ]] || { echo "STOP: wildcard DNS does not resolve to the Health VPS"; exit 1; }
openssl x509 -in "$cert/fullchain.pem" -noout -checkhost "$probe" | grep -Fq 'does match certificate'
openssl x509 -in "$cert/fullchain.pem" -checkend 604800 -noout
[[ -f "$cert/privkey.pem" ]]
nginx -t
[[ $(curl -sS --max-time 10 --resolve "$domain:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$domain/providers/") == 200 ]]
t=$(mktemp -d); ok=no; installed=no
cleanup(){ if [[ $installed == yes && $ok != yes ]]; then rm -f -- "$conf"; nginx -t && systemctl reload nginx || true; echo "HEALTH WILDCARD ROLLED BACK — MAIN DOMAIN UNCHANGED"; fi; rm -rf "$t"; }
trap cleanup EXIT
cat > "$t/config" <<'NGINX'
# Use native wildcard server selection for TLS; extract only single-label provider slugs.
map $host $apt_health_provider_slug {
 default "";
 "~^(?<apt_health_host_slug>[a-z0-9][a-z0-9-]{0,58}[a-z0-9])\.hospital\.bjsub\.com\.ng$" $apt_health_host_slug;
}
server {
 listen 80;
 server_name *.hospital.bjsub.com.ng;
 if ($apt_health_provider_slug = "") { return 404; }
 access_log off;
 location / { return 301 https://$host$request_uri; }
}
server {
 listen 443 ssl;
 server_name *.hospital.bjsub.com.ng;
 if ($apt_health_provider_slug = "") { return 404; }
 ssl_certificate /etc/letsencrypt/live/hospital-provider-portals/fullchain.pem;
 ssl_certificate_key /etc/letsencrypt/live/hospital-provider-portals/privkey.pem;
 ssl_protocols TLSv1.2 TLSv1.3;
 access_log off;
 error_log /var/log/nginx/apt-health-provider-portals-error.log crit;
 client_max_body_size 1k;
 # Never pass browser authentication, cookies, request bodies or user-provided proxy headers.
 proxy_set_header Host hospital.bjsub.com.ng;
 proxy_set_header X-Forwarded-Proto https;
 proxy_set_header X-Real-IP $remote_addr;
 proxy_set_header X-Forwarded-For "";
 proxy_set_header Forwarded "";
 proxy_set_header X-Forwarded-Host "";
 proxy_set_header Cookie "";
 proxy_set_header Authorization "";
 proxy_set_header Content-Length "";
 proxy_pass_request_body off;
 proxy_hide_header Set-Cookie;
 proxy_connect_timeout 5s;
 proxy_read_timeout 15s;
 location = / {
   if ($request_method !~ ^(GET|HEAD)$) { return 405; }
   proxy_pass http://127.0.0.1:46185/providers/$apt_health_provider_slug/;
 }
 location = /health.css {
   if ($request_method !~ ^(GET|HEAD)$) { return 405; }
   proxy_pass http://127.0.0.1:46185/health.css;
 }
 location / {
   if ($request_method !~ ^(GET|HEAD)$) { return 405; }
   return 302 https://hospital.bjsub.com.ng$request_uri;
 }
}
NGINX
install -m 644 "$t/config" "$conf"; installed=yes
nginx -t && systemctl reload nginx
code(){ curl -sS --max-time 10 --resolve "$probe:443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$probe/$1"; }
# Reload is asynchronous: old workers can still answer the first TLS request.
# Wait for the new configuration without weakening certificate verification.
ready=no
for attempt in {1..20}; do
 if [[ $(code '' 2>"$t/probe-error") == 404 && $(code health.css 2>"$t/probe-error") == 200 && $(code login/ 2>"$t/probe-error") == 302 ]]; then
  ready=yes; break
 fi
 sleep 1
done
if [[ $ready != yes ]]; then
 echo 'STOP: wildcard TLS or route verification failed'
 cat "$t/probe-error"
 exit 1
fi
[[ $(curl -sS --max-time 10 --resolve "$probe:443:127.0.0.1" -o /dev/null -w '%{redirect_url}' "https://$probe/login/") == "https://$domain/login/" ]]
echo 'Wildcard TLS and upstream verified'
[[ $(curl -sS --max-time 10 --resolve "$probe:443:127.0.0.1" -X POST -o /dev/null -w '%{http_code}' "https://$probe/") == 405 ]]
[[ $(curl -fsS --max-time 10 --resolve "$domain:443:127.0.0.1" "https://$domain/healthz") == 'APT HEALTH ONBOARDING OK' ]]
install -m 644 /dev/null /opt/apt-smart-health-onboarding/.provider-wildcard-ready
ok=yes
echo 'HEALTH WILDCARD PROVIDER PORTALS READY — SIGN IN REMAINS ON MAIN DOMAIN'
