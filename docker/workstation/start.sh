#!/bin/bash
set -euo pipefail

mkdir -p /data /root/.vnc
x11vnc -storepasswd "${VNC_PASSWORD:-CHANGE_ME}" /root/.vnc/passwd

export DISPLAY=:1
Xvfb :1 -screen 0 1280x800x24 -ac +extension GLX +render -noreset &
sleep 1
openbox &

case "${APP:-geany}" in
  jupyter)
    jupyter notebook --allow-root --ip=127.0.0.1 --port=8888 --notebook-dir=/data --no-browser --NotebookApp.token='' --NotebookApp.password='' &
    (sleep 8; firefox-esr --no-remote http://127.0.0.1:8888/tree) &
    ;;
  spyder)
    export QTWEBENGINE_DISABLE_SANDBOX=1
    spyder --workdir=/data &
    ;;
  *)
    geany /data &
    ;;
esac

exec x11vnc -display :1 -forever -shared -rfbport 5901 -rfbauth /root/.vnc/passwd -noxdamage -repeat -xkb
