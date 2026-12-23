#!/bin/bash
# Prepares a new Ubuntu server (Lightsail or Azure). Safe to run again after uploading a newer package.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run it with sudo: sudo bash competition-server/server/setup.sh"; exit 1; }
. /etc/os-release
[ "$ID" = ubuntu ] || { echo "This needs a plain Ubuntu server. This one is $PRETTY_NAME."; exit 1; }
FROM="$(cd "$(dirname "$0")/.." && pwd)"
TO=/opt/competitions
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a

echo "== 1 of 4: Linux updates and Docker"
apt-get -q update
apt-get -qy upgrade
apt-get -qy install ca-certificates curl python3 unattended-upgrades
if ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get -q update
  apt-get -qy install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

echo "== 2 of 4: automatic security updates, clock and spare memory"
# Linux security fixes install by themselves. If one needs a restart, it happens at 4:30 am
# and the competitions start again on their own.
cat > /etc/apt/apt.conf.d/52competitions <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
CONF
timedatectl set-timezone Australia/Melbourne
if [ -z "$(swapon --show --noheadings)" ] && [ ! -e /swapfile ]; then
  if fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile; then
    echo "/swapfile none swap sw 0 0" >> /etc/fstab
  else
    rm -f /swapfile; echo "Could not add spare memory. Continuing without it."
  fi
fi

echo "== 3 of 4: competition software"
# Competitions, backups and server-data already on this server are never touched.
mkdir -p "$TO"; chmod 700 "$TO"
cp -r "$FROM/." "$TO/"
chown -R root:root "$TO/manager.py" "$TO/server.py" "$TO/server" "$TO/stack"
cat > /usr/local/bin/competition <<'CMD'
#!/bin/sh
exec sudo /usr/bin/python3 -B /opt/competitions/manager.py "$@"
CMD
chmod 755 /usr/local/bin/competition

echo "== 4 of 4: nightly backup at 3:15 am"
cp "$TO/server/competition-backup.service" "$TO/server/competition-backup.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now competition-backup.timer

echo
[ -f "$TO/PACKAGED" ] && echo "Installed the software packaged $(cat "$TO/PACKAGED")."
if ls "$TO"/competitions/*.json >/dev/null 2>&1; then
  echo "Your competitions have not changed. To see them: competition list"
else
  echo "This server is ready. Next: competition restore NAME"
fi
