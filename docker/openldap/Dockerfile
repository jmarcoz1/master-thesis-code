FROM debian:bookworm-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends slapd ldap-utils gettext-base ca-certificates && rm -rf /var/lib/apt/lists/*
COPY slapd.conf /etc/ldap/actaas.conf
COPY bootstrap.ldif /bootstrap.ldif
COPY start.sh /start.sh
ENTRYPOINT ["bash", "/start.sh"]
