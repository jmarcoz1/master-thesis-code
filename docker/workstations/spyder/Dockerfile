# Adapted from Victoria's DockerFiles/Dockerfile_spyder at cb504d4693a336fda3775086e92bc25fc121d582.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=spyder QT_XCB_GL_INTEGRATION=none QTWEBENGINE_DISABLE_SANDBOX=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    spyder3 python3-pyqt5 python3-pyqt5.qtwebengine python3-matplotlib python3-pandas \
    && rm -rf /var/lib/apt/lists/*
