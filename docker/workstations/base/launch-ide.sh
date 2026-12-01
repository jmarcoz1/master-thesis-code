#!/usr/bin/env bash
set -euo pipefail
source /etc/workstation-ide.env
export HOME=/root
export QT_XCB_GL_INTEGRATION=none QTWEBENGINE_DISABLE_SANDBOX=1
mkdir -p /root/.config/actaas /run/workstation-session
exec >> /run/workstation-session/ide.log 2>&1
case "$IDE_NAME" in
  codeblocks) exec codeblocks ;;
  geany) exec geany /root ;;
  vscode) exec code --no-sandbox --disable-gpu --user-data-dir=/root/.config/actaas/code /root ;;
  spyder) exec spyder3 --new-instance ;;
  bluej) exec bluej ;;
  eclipse) exec eclipse -data /root/eclipse-workspace -vmargs -Xms128m -Xmx768m ;;
  jupyter)
    export JUPYTER_RUNTIME_DIR=/run/workstation-session/jupyter
    mkdir -p "$JUPYTER_RUNTIME_DIR" /root/.config/actaas/firefox-jupyter
    /opt/jupyter/bin/jupyter notebook --allow-root --no-browser --ip=127.0.0.1 \
      --port=8888 --port-retries=0 --notebook-dir=/root &
    SERVER=$!
    trap 'kill "$SERVER" 2>/dev/null || true' EXIT TERM INT
    for attempt in {1..60}; do
      URL="$(/opt/jupyter/bin/jupyter notebook list --json 2>/dev/null | \
        python3 -c 'import sys,json; rows=[json.loads(s) for s in sys.stdin if s.strip()]; print(rows[0]["url"]+"?token="+rows[0]["token"] if rows else "")')"
      if [[ -n "$URL" ]]; then
        firefox --no-remote --profile /root/.config/actaas/firefox-jupyter "$URL" &
        wait "$SERVER"
        exit $?
      fi
      kill -0 "$SERVER"
      sleep 1
    done
    exit 1 ;;
  *) echo "Unsupported IDE: $IDE_NAME" >&2; exit 1 ;;
esac
