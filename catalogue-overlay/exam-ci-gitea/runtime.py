import json
import logging
import os
from pathlib import Path

from kubernetes import config

from services.gitea import Gitea
from services.guacamole import Guacamole
from services.helm import Helm
from services.kubernetes import Kubernetes
from services.workstation import Controller
from services.tenancy import namespace


def build_controller():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    config.load_incluster_config()
    catalogue = json.loads(Path("/app/catalogue.json").read_text())
    return Controller(catalogue,
        Kubernetes(int(os.getenv("WORKSTATION_READY_TIMEOUT", "240")), int(os.getenv("WORKSTATION_LOCK_TIMEOUT", "300"))),
        Helm("/app/chart", int(os.getenv("HELM_TIMEOUT", "240"))),
        lambda: Guacamole(os.environ["GUACAMOLE_API"], os.environ["GUAC_PROVISIONER_USER"],
                          os.environ["GUAC_PROVISIONER_PASSWORD"], int(os.getenv("GUACAMOLE_TIMEOUT", "30"))),
        Gitea.from_env())
