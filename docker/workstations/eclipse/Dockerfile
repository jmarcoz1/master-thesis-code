# Adapted from Victoria's DockerFiles/Dockerfile_eclipse at cb504d4693a336fda3775086e92bc25fc121d582.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=eclipse
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jdk libgtk-3-0 libxtst6 \
    && case "$(dpkg --print-architecture)" in \
      arm64) ARCH=aarch64; HASH=eb6b97162a9e427477f59471afceefd6b1ba41ea52f94e3bad7a4bd5e6d0e546b62d906819156187ca908874124b1c915015989e89b0fe528624ea9019f39bd3 ;; \
      amd64) ARCH=x86_64; HASH=973c94a0a029c29d717823a53c3a65f99fa53d51f605872c5dd854620e16cd4cb2c2ff8a5892cd550a70ab19e1a0a0d2e792661e936bd3d2bef4532bc533048b ;; \
      *) exit 1 ;; esac \
    && curl -fsSL "https://archive.eclipse.org/technology/epp/downloads/release/2024-03/R/eclipse-java-2024-03-R-linux-gtk-${ARCH}.tar.gz" -o /tmp/eclipse.tar.gz \
    && echo "$HASH  /tmp/eclipse.tar.gz" | sha512sum -c - \
    && tar -xzf /tmp/eclipse.tar.gz -C /opt \
    && ln -s /opt/eclipse/eclipse /usr/local/bin/eclipse \
    && rm /tmp/eclipse.tar.gz && rm -rf /var/lib/apt/lists/*
RUN printf '\n-Duser.home=/root\n' >> /opt/eclipse/eclipse.ini
