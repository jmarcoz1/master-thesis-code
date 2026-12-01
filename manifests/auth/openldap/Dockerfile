FROM debian:bookworm-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends slapd ldap-utils gettext-base ca-certificates && rm -rf /var/lib/apt/lists/*
COPY code/auth/openldap/slapd.conf /etc/ldap/actaas.conf
COPY code/auth/openldap/bootstrap.ldif /bootstrap.ldif
COPY code/auth/openldap/start.sh /start.sh
ENTRYPOINT ["bash", "/start.sh"]
