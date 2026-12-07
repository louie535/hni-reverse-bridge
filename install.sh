#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo "Run with sudo"; exit 1; }
target=/etc/hni_gateway
user=$(cat "$target/service-user")
group=$(id -gn "$user")
home=$(getent passwd "$user" | cut -d: -f6)
unit=/etc/systemd/system/hni_meshcore_bridge.service
dropin=/etc/systemd/system/hni_meshcore.service.d/bridge.conf
backup="$target/meshcore_sender.py.pre-reverse"
[[ -f "$target/hni_bridge.py" ]] || { echo "Install the working one-way bridge first"; exit 1; }
grep -q 'hni_bridge.py' "$target/sender.py" || { echo "Meshtastic sender does not use the bridge socket"; exit 1; }
[[ ! -e "$backup" && ! -e "$unit" && ! -e "$dropin" ]] || { echo "Existing reverse bridge or backup; refusing to overwrite"; exit 1; }
systemctl is-active --quiet hni_bridge.service
sudo -u "$user" /usr/bin/python3 "$target/hni_bridge.py" --ping
echo "922a4283f52f7e5492de8a3f4e61bb32286533384748e4b5198d403fe5bd7d35  $target/meshcore_sender.py" | sha256sum -c -
python="$(dirname "$(readlink -f $home/.local/bin/meshcli)")/python"
sudo -u "$user" "$python" -c 'from meshcore import MeshCore'
# Existing v3 senders use this file lock for every radio transmission.
sudo -u "$user" touch "$target/data/rf.lock"
cp -p "$target/meshcore_sender.py" "$backup"
recover() {
  echo "Installation failed; restoring original MeshCore sender"
  flock -x 9
  systemctl disable --now hni_meshcore_bridge.service 2>/dev/null || true
  cp -p "$backup" "$target/meshcore_sender.py"
  rm -f "$unit" "$dropin" "$target/meshcore_bridge.py"
  systemctl daemon-reload
  flock -u 9 || true
  systemctl start hni_meshcore.service || true
}
exec 9>>"$target/data/rf.lock"
systemctl stop hni_meshcore.service
flock -x 9
trap 'recover' ERR
install -o root -g "$group" -m 640 meshcore_bridge.py meshcore_sender.py "$target/"
cat > "$unit" <<EOF
[Unit]
Description=HNI MeshCore persistent twin bridge
After=network.target

[Service]
Type=simple
User=$user
Group=$group
WorkingDirectory=$target
ExecStart=$python -u $target/meshcore_bridge.py --serve
Restart=always
RestartSec=10
UMask=0077
Environment=PYTHONDONTWRITEBYTECODE=1

[Install]
WantedBy=multi-user.target
EOF
mkdir -p "$(dirname "$dropin")"
cat > "$dropin" <<'EOF'
[Unit]
Wants=hni_meshcore_bridge.service
After=hni_meshcore_bridge.service
EOF
rm -f "$target/data/bridge_reverse.enabled"
systemctl daemon-reload
systemctl enable --now hni_meshcore_bridge.service
ready=false
for i in $(seq 1 35); do
  if sudo -u "$user" /usr/bin/python3 "$target/meshcore_bridge.py" --ping 2>/dev/null; then ready=true; break; fi
  sleep 2
done
[[ $ready == true ]]
flock -u 9
systemctl start hni_meshcore.service
systemctl is-active --quiet hni_meshcore.service
trap - ERR
echo "Reverse bridge installed in preview mode; existing forward bridge unchanged."
