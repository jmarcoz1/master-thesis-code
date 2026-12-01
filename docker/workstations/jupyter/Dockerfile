# Adapted from Victoria's DockerFiles/Dockerfile_jupyter at cb504d4693a336fda3775086e92bc25fc121d582.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=jupyter
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv python3-dev gcc \
    && python3 -m venv /opt/jupyter \
    && /opt/jupyter/bin/pip install --no-cache-dir pip==24.3.1 \
    && /opt/jupyter/bin/pip install --no-cache-dir --only-binary=pyzmq notebook==6.5.7 ipykernel==6.29.5 pyzmq==26.0.3 \
    && rm -rf /var/lib/apt/lists/*
