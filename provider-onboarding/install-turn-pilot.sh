#!/bin/bash
# Dedicated APT Smart Health relay for private test rooms. Other services and firewall unchanged.
set -euo pipefail
umask 077
export LC_ALL=C
ip=64.227.14.127
health=apt-smart-health-onboarding.service
r=/opt/apt-smart-health-onboarding
envfile=$r/service.env
turn=apt-smart-health-turn.service
unit=/etc/systemd/system/$turn
confdir=/etc/apt-smart-health-turn
conf=$confdir/turnserver.conf
[[ $(id -u) == 0 && ! -L "$r" && ! -L "$envfile" && $(stat -c '%a:%u' "$envfile") == 600:0 ]]
[[ $(systemctl show "$health" -p WorkingDirectory --value) == "$r" ]]
systemctl is-active --quiet "$health"
grep -Fxq 'HEALTH_ONBOARD_MODE=public' "$envfile"
grep -Fxq 'HEALTH_SIGNUPS_OPEN=0' "$envfile"
! grep -q '^HEALTH_TURN_SECRET=' "$envfile"
[[ ! -e "$confdir" && ! -L "$confdir" && ! -e "$unit" && ! -L "$unit" ]]
ip -o -4 addr show | grep -F " $ip/" >/dev/null
[[ -z $(ss -H -lntu | awk '$5 ~ /:(3478|5349|491[6-7][0-9])$/ {print}') ]] || { echo 'STOP: reserved TURN port occupied'; exit 1; }
[[ $(awk '/MemAvailable:/{print $2}' /proc/meminfo) -ge 1048576 ]] || { echo 'STOP: less than 1GiB RAM available'; exit 1; }
[[ $(df -Pk / | awk 'NR==2{print $4}') -ge 4194304 ]] || { echo 'STOP: less than 4GiB free disk'; exit 1; }
# Do not touch any prior TURN installation. Prevent the package's generic daemon from starting.
if command -v turnserver >/dev/null || systemctl is-active --quiet coturn.service; then echo 'STOP: existing TURN installation; inspect separately'; exit 1; fi
plan=$(apt-get -s --no-install-recommends install coturn)
grep -Eq '^0 upgraded, [0-9]+ newly installed, 0 to remove' <<<"$plan" || { echo 'STOP: TURN package would modify existing packages'; exit 1; }
systemctl mask coturn.service
DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get install -y --no-remove --no-install-recommends coturn
[[ $(systemctl is-enabled coturn.service 2>/dev/null || true) == masked ]]
! systemctl is-active --quiet coturn.service
command -v turnserver >/dev/null && command -v turnutils_uclient >/dev/null
t=$(mktemp -d); changed=no; configured=no; ok=no
cleanup(){
 if [[ "$ok" != yes ]]; then
   if [[ "$changed" == yes ]]; then install -m 600 "$t/env" "$envfile.rollback"; mv -f "$envfile.rollback" "$envfile"; systemctl restart "$health" || true; fi
   if [[ "$configured" == yes ]]; then systemctl disable --now "$turn" >/dev/null 2>&1 || true; rm -f -- "$unit" "$conf"; rmdir "$confdir" 2>/dev/null || true; systemctl daemon-reload || true; fi
   echo 'HEALTH TURN NOT ENABLED — OTHER SERVICES UNCHANGED — generic coturn remains masked'
 fi
 rm -rf -- "$t"
}
trap cleanup EXIT
cp -p "$envfile" "$t/env"
secret=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
configured=yes
install -d -m 700 "$confdir"
cat > "$conf" <<CONFIG
listening-port=3478
listening-ip=$ip
relay-ip=$ip
min-port=49160
max-port=49179
realm=hospital.bjsub.com.ng
fingerprint
use-auth-secret
static-auth-secret=$secret
stale-nonce=600
user-quota=4
total-quota=12
max-bps=750000
bps-capacity=6000000
max-allocate-lifetime=600
relay-threads=2
no-tls
no-dtls
no-tcp-relay
no-multicast-peers
no-cli
# Relay-only clients on this dedicated server may reach only the server's public relay IP.
# Coturn allowed IP entries override denied ranges; private and arbitrary destinations remain denied.
denied-peer-ip=0.0.0.0-255.255.255.255
allowed-peer-ip=$ip
userdb=/var/lib/apt-smart-health-turn/turndb
pidfile=/run/apt-smart-health-turn/turnserver.pid
simple-log
log-file=/dev/null
no-stdout-log
CONFIG
chmod 600 "$conf"
cat > "$unit" <<UNIT
[Unit]
Description=APT Smart Health private consultation TURN relay
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
DynamicUser=yes
RuntimeDirectory=apt-smart-health-turn
StateDirectory=apt-smart-health-turn
StateDirectoryMode=0700
LoadCredential=turn.conf:$conf
ExecStart=/usr/bin/turnserver -c %d/turn.conf
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
MemoryMax=256M
CPUQuota=50%
TasksMax=64
UMask=0077
[Install]
WantedBy=multi-user.target
UNIT
chmod 644 "$unit"
systemctl daemon-reload
systemd-analyze verify "$unit"
systemctl start "$turn"
for i in {1..15}; do
 if systemctl is-active --quiet "$turn" && ss -H -lnu | grep -F "$ip:3478" >/dev/null && ss -H -lnt | grep -F "$ip:3478" >/dev/null; then break; fi
 sleep 1
done
systemctl is-active --quiet "$turn"
ss -H -lnu | grep -F "$ip:3478" >/dev/null
ss -H -lnt | grep -F "$ip:3478" >/dev/null
# Derive short-lived diagnostic credentials, never display or pass the master secret.
python3 - "$conf" "$ip" <<'PY'
import base64,hashlib,hmac,re,subprocess,sys,time
secret=next(x.split('=',1)[1] for x in open(sys.argv[1]) if x.startswith('static-auth-secret=')).strip()
ip=sys.argv[2]
for mode in ([],['-t']):
    u=f'{int(time.time())+120}:health-diagnostic'
    pw=base64.b64encode(hmac.new(secret.encode(),u.encode(),hashlib.sha1).digest()).decode()
    try:
        p=subprocess.run(['turnutils_uclient',*mode,'-y','-c','-m','2','-n','3','-l','64','-p','3478','-u',u,'-w',pw,ip],capture_output=True,text=True,timeout=30)
        output=p.stdout+p.stderr
        counts=re.findall(r'tot_send_msgs\s*=\s*(\d+)\s*,\s*tot_recv_msgs\s*=\s*(\d+)',output)
        if p.returncode or not counts or int(counts[-1][0])<1 or counts[-1][0]!=counts[-1][1]: raise ValueError()
    except (OSError,ValueError,subprocess.TimeoutExpired):
        raise SystemExit('STOP: authenticated '+('TCP' if mode else 'UDP')+' relay packet test did not pass')
    print('Authenticated '+('TCP' if mode else 'UDP')+' relay packet test passed.')
PY
# Only activate browser relay credentials after both local packet tests pass.
changed=yes
printf 'HEALTH_TURN_SECRET=%s\n' "$secret" >> "$t/env.new"
cat "$t/env" "$t/env.new" > "$envfile.new"; chmod 600 "$envfile.new"; mv -f "$envfile.new" "$envfile"
unset secret
systemctl restart "$health"
ready=no
for i in {1..20}; do
 if [[ $(curl --noproxy '*' -fsS --max-time 5 --resolve hospital.bjsub.com.ng:443:127.0.0.1 https://hospital.bjsub.com.ng/healthz 2>/dev/null || true) == 'APT HEALTH ONBOARDING OK' ]]; then ready=yes; break; fi
 sleep 2
done
[[ "$ready" == yes ]]
systemctl enable "$turn"
ok=yes
echo 'HEALTH TURN RELAY READY — LOCAL AUTHENTICATED UDP/TCP TESTS PASSED'
