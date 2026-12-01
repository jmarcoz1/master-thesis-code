# Adapted from Victoria's DockerFiles/Dockerfile_codeblocks at cb504d4693a336fda3775086e92bc25fc121d582.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=codeblocks
RUN apt-get update && apt-get install -y --no-install-recommends codeblocks build-essential \
    && rm -rf /var/lib/apt/lists/*
