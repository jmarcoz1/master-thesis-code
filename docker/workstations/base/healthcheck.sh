#!/usr/bin/env bash
set -euo pipefail
pgrep -x xrdp >/dev/null
pgrep -x xrdp-sesman >/dev/null
# Daemon health, not GUI/IDE activity: idle desktops should not be restarted.
timeout 2 bash -c 'exec 3<>/dev/tcp/127.0.0.1/3389'
