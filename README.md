# Reverse HNI bridge add-on (requires the working one-way bridge)
MeshCore configured channel -> Meshtastic configured channel; leaves original MT -> MC bridge in place.
Installs a persistent MeshCore USB listener, routes existing MeshCore radio
sends through a private Unix socket, and preserves the existing RF lock.
Blocks gateway sender names and recognizable automation/bridge prefixes.
MeshCore channel messages expose a display name rather than an authenticated
sender ID. Unknown automated sources/formats cannot be identified with certainty.
The gateway radio's incoming message queue is consumed; public and direct
messages are not forwarded or logged, but are removed from that radio queue.
For a dedicated gateway radio this is expected.

Install:
  sudo bash install.sh
The installer verifies the prior bridge and the original v3 MeshCore sender,
backs up the original sender, starts the new listener in preview, then resumes
the MeshCore sender. It does not restart the existing Meshtastic bridge.
Histories and gateway configuration are not changed. It may briefly delay RF
sends while establishing the new listener.

Test in preview: send from another MeshCore device on the configured channel; monitor:
  sudo journalctl -u hni_meshcore_bridge.service -f
Expected: Reverse bridge preview (not forwarded): [MC:NAME] message
Enable reverse forwarding:
  sudo touch /etc/hni_gateway/data/bridge_reverse.enabled
To pause reverse forwarding:
  sudo rm -f /etc/hni_gateway/data/bridge_reverse.enabled
The first direction remains independently controlled by bridge_forward.enabled.
Verify:
  sudo systemctl status hni_bridge hni_meshcore_bridge hni_meshtastic hni_meshcore --no-pager
  sudo journalctl -u hni_meshcore_bridge.service -n 40 --no-pager
The bridge does not retry uncertain submissions. Dedup is retained for 24 hours.
Forwarded chat and previews appear in the local system journal.
Rollback:
  sudo bash rollback.sh
This restores the previous one-way bridge and MeshCore CLI/API sender.
Offline tests:
  PYTHONPATH=/etc/hni_gateway python3 test_offline.py
No actual radio hardware tested; the installer will check connectivity.

## Prerequisites
Install and verify https://github.com/louie535/hni-bridge first. Use the same
service account and configured channel. Configure BLOCK_NAMES in the gateway
local configuration with the short and long names of both gateway radios.
Run installer/rollback with sudo; use sudo for enable flags if needed.
