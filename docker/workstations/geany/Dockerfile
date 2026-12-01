# Adapted from Gary Alarcon's dockerfiles/Dockerfile.geany-rdp (galarconm/TFM at 811c657):
# same packages (Geany, build-essential, git, xterm), on the common workstation base instead of python:3.9-slim.
ARG BASE_IMAGE=actaas-workstation-base:1.0.0
FROM ${BASE_IMAGE}
ENV IDE_NAME=geany
RUN apt-get update && apt-get install -y --no-install-recommends geany build-essential xterm \
    && rm -rf /var/lib/apt/lists/*
