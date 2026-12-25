#!/bin/bash
# Isolated synthetic-data pilot. Does not change any DNS, Nginx, firewall or existing service.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd)
base=/opt/apt-smart-health-onboarding
unit=/etc/systemd/system/apt-smart-health-onboarding.service
service=apt-smart-health-onboarding.service
port=46185
[[ $(id -u) == 0 ]] || { echo 'STOP: root console required'; exit 1; }
for cmd in python3 systemctl systemd-analyze curl ss awk cmp sha256sum; do command -v "$cmd" >/dev/null || { echo "STOP: missing $cmd"; exit 1; }; done
[[ ! -e "$unit" && ! -e /var/lib/apt-smart-health-onboarding ]] || { echo 'STOP: existing Health onboarding service or data; inspect before upgrading'; exit 1; }
if [[ -e "$base" ]]; then
  # Only archive the exact failed pre-ensurepip installation; no existing service or database.
  [[ -d "$base" && ! -L "$base" && -f "$base/venv/pyvenv.cfg" && ! -e "$base/service.env" && ! -e "$base/onboard.sqlite3" ]] || { echo 'STOP: existing installation cannot be safely identified'; exit 1; }
  cmp -s "$base/manage.py" "$src/manage.py" && cmp -s "$base/requirements.txt" "$src/requirements.txt" || { echo 'STOP: existing source mismatch'; exit 1; }
  mv -T -- "$base" "${base}-incomplete-$(date +%s)"
  echo 'Archived incomplete onboarding installation for diagnosis'
fi
[[ -z $(ss -H -ltn "sport = :$port") ]] || { echo 'STOP: onboarding port occupied'; exit 1; }
[[ $(awk '/MemAvailable:/{print $2}' /proc/meminfo) -ge 1048576 ]] || { echo 'STOP: less than 1GiB available RAM'; exit 1; }
[[ $(df -Pk / | awk 'NR==2{print $4}') -ge 4194304 ]] || { echo 'STOP: less than 4GiB available disk'; exit 1; }
[[ -f "$src/manage.py" && -f "$src/requirements.txt" ]]
# Root-owned immutable application code, DynamicUser-owned persistent test database.
install -d -m 755 "$base"
cp -R -- "$src/onboard" "$src/static" "$src/manage.py" "$src/requirements.txt" "$base/"
chmod -R a+rX "$base"
# Ubuntu can provide venv without ensurepip. Bootstrap an exact, hash-verified
# pip wheel in temporary storage; do not install anything system-wide.
python3 -m venv --without-pip "$base/venv"
wheel_dir=$(mktemp -d)
trap 'rm -rf -- "$wheel_dir"' EXIT
wheel="$wheel_dir/pip-26.3.1-py3-none-any.whl"
curl -fLsS --retry 2 --max-time 60 --proto '=https' --proto-redir '=https' 'https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl' -o "$wheel"
printf '%s  %s\n' '5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb' "$wheel" | sha256sum -c -
PYTHONPATH="$wheel" "$base/venv/bin/python" -m pip --isolated install --index-url https://pypi.org/simple --disable-pip-version-check --no-cache-dir --only-binary=:all: --require-hashes -r "$base/requirements.txt"
rm -rf -- "$wheel_dir"
trap - EXIT
chmod -R a+rX "$base/venv"
python3 -c 'import secrets; print("HEALTH_ONBOARD_SECRET="+secrets.token_urlsafe(64))' > "$base/service.env"
printf '%s\n' 'HEALTH_ONBOARD_MODE=local' 'HEALTH_SIGNUPS_OPEN=0' >> "$base/service.env"
chmod 600 "$base/service.env"
# Test on an ephemeral in-memory database before any service change.
( set -a; source "$base/service.env"; set +a; cd "$base"; HEALTH_ONBOARD_DB=:memory: "$base/venv/bin/python" manage.py test --verbosity 1 )
cat > "$unit" <<'UNIT'
[Unit]
Description=APT Smart Health provider onboarding local installation
After=network.target
[Service]
Type=simple
DynamicUser=yes
StateDirectory=apt-smart-health-onboarding
StateDirectoryMode=0700
WorkingDirectory=/opt/apt-smart-health-onboarding
EnvironmentFile=/opt/apt-smart-health-onboarding/service.env
Environment=HEALTH_ONBOARD_DB=/var/lib/apt-smart-health-onboarding/onboard.sqlite3
Environment=PYTHONDONTWRITEBYTECODE=1
UMask=0077
ExecStartPre=/opt/apt-smart-health-onboarding/venv/bin/python manage.py migrate --noinput
ExecStart=/opt/apt-smart-health-onboarding/venv/bin/python -m gunicorn --bind 127.0.0.1:46185 --workers 1 --threads 2 --timeout 30 onboard.wsgi:application
Restart=on-failure
RestartSec=5
MemoryMax=256M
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
cleanup(){ if [[ "$ok" != yes ]]; then systemctl disable --now "$service" >/dev/null 2>&1 || true; echo 'ONBOARDING NOT STARTED; retained files for diagnosis; existing portals untouched'; fi; }
trap cleanup EXIT
systemd-analyze verify "$unit"
systemctl daemon-reload
systemctl start "$service"
for i in $(seq 1 25); do
 if [[ $(curl -fsS --max-time 2 http://127.0.0.1:46185/healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then
  systemctl enable "$service"; ok=yes; echo 'APT HEALTH ONBOARDING OK — LOCAL ONLY'; exit 0
 fi
 sleep 1
done
exit 1
