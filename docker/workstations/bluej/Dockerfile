# Adapted from Victoria's DockerFiles/Dockerfile_bluej at cb504d4693a336fda3775086e92bc25fc121d582.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=bluej
# Extract the original Java payload, replacing its bundled amd64 JDK/JavaFX
# with native Java 17 libraries. This retains 5.3.0 on the common Ubuntu base.
COPY javafx-*.sha256 /tmp/
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jdk \
    && case "$(dpkg --print-architecture)" in \
      arm64) ARCH=linux-aarch64 ;; \
      amd64) ARCH=linux ;; \
      *) exit 1 ;; esac \
    && curl -fsSL https://www.bluej.org/download/files/BlueJ-linux-530.deb -o /tmp/bluej.deb \
    && echo 'cb0b67b6df365158686e3d325aa8e6c818aa3087b8798583624645bd2bed8bf0  /tmp/bluej.deb' | sha256sum -c - \
    && dpkg-deb -x /tmp/bluej.deb / \
    && rm -rf /usr/share/bluej/jdk /usr/share/bluej/javafx* \
    && ln -s "/usr/lib/jvm/java-17-openjdk-$(dpkg --print-architecture)" /usr/share/bluej/jdk \
    && for module in base controls fxml graphics media swing web; do \
      curl -fsSL "https://repo.maven.apache.org/maven2/org/openjfx/javafx-${module}/17.0.2/javafx-${module}-17.0.2-${ARCH}.jar" \
        -o "/usr/share/bluej/javafx-${module}-17.0.2-${ARCH}.jar" || exit 1; \
    done \
    && sha256sum -c "/tmp/javafx-${ARCH}.sha256" \
    && rm /tmp/bluej.deb /tmp/javafx-*.sha256 && rm -rf /var/lib/apt/lists/*
RUN sed -i 's|"$JAVAPATH/bin/java"|"$JAVAPATH/bin/java" -Duser.home=/root|' /usr/bin/bluej \
    && printf '\nblackbox.uuid=optout\n' >> /usr/share/bluej/bluej.defs
