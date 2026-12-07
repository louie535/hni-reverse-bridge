#!/bin/bash
set -euo pipefail
[[ $EUID == 0 ]] || exit 1
target=/etc/hni_gateway
[[ -f "$target/meshcore_sender.py.pre-reverse" ]]
systemctl stop hni_meshcore.service
exec 9>>"$target/data/rf.lock"
flock -x 9
systemctl disable --now hni_meshcore_bridge.service || true
rm -f "$target/data/bridge_reverse.enabled"
rm -f /etc/systemd/system/hni_meshcore_bridge.service /etc/systemd/system/hni_meshcore.service.d/bridge.conf
cp -p "$target/meshcore_sender.py.pre-reverse" "$target/meshcore_sender.py"
systemctl daemon-reload
flock -u 9
systemctl start hni_meshcore.service
echo "Restored one-way bridge; histories retained."
