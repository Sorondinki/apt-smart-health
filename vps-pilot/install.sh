#!/bin/bash
# Isolated synthetic-data pilot. Does not change any DNS, Nginx, firewall or existing service.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd)
base=/opt/apt-smart-health-pilot
unit=/etc/systemd/system/apt-smart-health-pilot.service
service=apt-smart-health-pilot.service
port=46184
[[ $(id -u) == 0 ]] || { echo 'STOP: root console required'; exit 1; }
for cmd in python3 systemctl systemd-analyze curl ss awk; do command -v "$cmd" >/dev/null || { echo "STOP: missing $cmd"; exit 1; }; done
[[ ! -e "$base" && ! -e "$unit" && ! -e /var/lib/apt-smart-health-pilot ]] || { echo 'STOP: existing Health pilot; inspect before upgrading'; exit 1; }
[[ -z $(ss -H -ltn "sport = :$port") ]] || { echo 'STOP: pilot port occupied'; exit 1; }
[[ $(awk '/MemAvailable:/{print $2}' /proc/meminfo) -ge 1048576 ]] || { echo 'STOP: less than 1GiB available RAM'; exit 1; }
[[ $(df -Pk / | awk 'NR==2{print $4}') -ge 4194304 ]] || { echo 'STOP: less than 4GiB available disk'; exit 1; }
[[ -f "$src/manage.py" && -f "$src/requirements.txt" ]]
# Root-owned immutable application code, DynamicUser-owned persistent test database.
install -d -m 755 "$base"
cp -R -- "$src/healthpilot" "$src/static" "$src/manage.py" "$src/requirements.txt" "$base/"
chmod -R a+rX "$base"
python3 -m venv "$base/venv" || { echo 'STOP: Python venv unavailable; no other service modified'; exit 1; }
"$base/venv/bin/pip" install --disable-pip-version-check --no-cache-dir --only-binary=:all: --require-hashes -r "$base/requirements.txt"
chmod -R a+rX "$base/venv"
python3 -c 'import secrets; print("HEALTH_PILOT_SECRET="+secrets.token_urlsafe(64))' > "$base/service.env"
chmod 600 "$base/service.env"
# Test on an ephemeral in-memory database before any service change.
( set -a; source "$base/service.env"; set +a; cd "$base"; HEALTH_PILOT_DB=:memory: "$base/venv/bin/python" manage.py test --verbosity 1 )
cat > "$unit" <<'UNIT'
[Unit]
Description=APT Smart Health local synthetic pilot
After=network.target
[Service]
Type=simple
DynamicUser=yes
StateDirectory=apt-smart-health-pilot
StateDirectoryMode=0700
WorkingDirectory=/opt/apt-smart-health-pilot
EnvironmentFile=/opt/apt-smart-health-pilot/service.env
Environment=HEALTH_PILOT_DB=/var/lib/apt-smart-health-pilot/pilot.sqlite3
Environment=PYTHONDONTWRITEBYTECODE=1
UMask=0077
ExecStartPre=/opt/apt-smart-health-pilot/venv/bin/python manage.py migrate --noinput
ExecStart=/opt/apt-smart-health-pilot/venv/bin/gunicorn --bind 127.0.0.1:46184 --workers 1 --threads 2 --timeout 30 healthpilot.wsgi:application
Restart=on-failure
RestartSec=5
MemoryMax=288M
CPUQuota=50%
TasksMax=20
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
[Install]
WantedBy=multi-user.target
UNIT
chmod 644 "$unit"
ok=no
cleanup(){ if [[ "$ok" != yes ]]; then systemctl disable --now "$service" >/dev/null 2>&1 || true; echo 'PILOT NOT STARTED; retained files for diagnosis; existing portals untouched'; fi; }
trap cleanup EXIT
systemd-analyze verify "$unit"
systemctl daemon-reload
systemctl start "$service"
for i in $(seq 1 25); do
 if [[ $(curl -fsS --max-time 2 http://127.0.0.1:46184/healthz 2>/dev/null || true) == 'APT HEALTH PILOT OK' ]]; then
  systemctl enable "$service"; ok=yes; echo 'APT HEALTH PILOT OK — LOCAL ONLY'; exit 0
 fi
 sleep 1
done
exit 1
