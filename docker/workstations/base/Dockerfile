# Adapted from vlopser/TrabajoFinMaster DockerFiles/DockerfileDesktop
# Source revision: cb504d4693a336fda3775086e92bc25fc121d582
# Base fijada por digest (índice multiarquitectura de ubuntu:20.04 consultado el 23-11-2026).
FROM ubuntu:20.04@sha256:8feb4d8ca5354def3d8fce243717141ce31e2c428701f6682bd2fafe15388214

ENV DEBIAN_FRONTEND=noninteractive

# Keep Victoria's desktop stack; install the Xorg backend explicitly.
# git (23-11-2026): exam-ci, clone and push of exam repositories from the remote desktop.
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-server xfce4 xfce4-session xrdp xorgxrdp xfce4-terminal firefox \
    dbus-x11 xauth ca-certificates iproute2 procps x11-xserver-utils \
    x11-utils xvfb wmctrl curl python3 git \
    && rm -rf /var/lib/apt/lists/*

RUN ln -sf /usr/share/zoneinfo/Europe/Madrid /etc/localtime \
    && dpkg-reconfigure -f noninteractive tzdata \
    && sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin no/' /etc/ssh/sshd_config \
    && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication yes/' /etc/ssh/sshd_config \
    && passwd -l root \
    && adduser xrdp ssl-cert \
    && echo 'xfce4-session' > /root/.xsession \
    && echo 'export TERM=xterm' >> /root/.bashrc \
    && echo 'export COLORTERM=xfce4-terminal' >> /root/.bashrc

EXPOSE 3389

# Keep Xauthority/session sockets local when different IDEs share /root on NFS.
RUN sed -i '/^root:/s|:/root:|:/run/workstation-session:|' /etc/passwd \
    && sed -i 's/EnableUserWindowManager=true/EnableUserWindowManager=false/; s|DefaultWindowManager=startwm.sh|DefaultWindowManager=/usr/local/bin/workstation-session|' /etc/xrdp/sesman.ini
COPY start.sh /usr/local/bin/start-workstation
COPY session.sh /usr/local/bin/workstation-session
COPY launch-ide.sh /usr/local/bin/launch-ide
COPY healthcheck.sh /usr/local/bin/workstation-health
RUN chmod +x /usr/local/bin/start-workstation /usr/local/bin/workstation-session \
    /usr/local/bin/launch-ide /usr/local/bin/workstation-health
WORKDIR /root
CMD ["/usr/local/bin/start-workstation"]
