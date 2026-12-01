FROM debian:bookworm-slim AS base

ENV DEBIAN_FRONTEND=noninteractive \
    VNC_PASSWORD=CHANGE_ME

RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb \
        x11vnc \
        openbox \
        xterm \
        xfonts-base \
        procps \
        netcat-openbsd \
        ca-certificates \
        python3 \
    && rm -rf /var/lib/apt/lists/*

COPY start.sh /usr/local/bin/start.sh
RUN chmod +x /usr/local/bin/start.sh

EXPOSE 5901
WORKDIR /data
CMD ["/usr/local/bin/start.sh"]

FROM base AS geany
ENV APP=geany
RUN apt-get update && apt-get install -y --no-install-recommends geany \
    && rm -rf /var/lib/apt/lists/*

FROM base AS jupyter
ENV APP=jupyter
RUN apt-get update && apt-get install -y --no-install-recommends jupyter-notebook firefox-esr \
    && rm -rf /var/lib/apt/lists/*

FROM base AS spyder
ENV APP=spyder QTWEBENGINE_DISABLE_SANDBOX=1
RUN apt-get update && apt-get install -y --no-install-recommends spyder \
    && rm -rf /var/lib/apt/lists/*
