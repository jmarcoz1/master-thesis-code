"""Helm owns workloads, not persistent claims or Guacamole connections."""
import json
import os
import subprocess

from .tenancy import shared_writers


class Helm:
    def __init__(self, chart, timeout=240):
        self.chart, self.timeout = chart, timeout

    def run(self, *args):
        try:
            result = subprocess.run(["helm", *args], capture_output=True, text=True,
                                    timeout=self.timeout + 15,
                                    env={**os.environ, "HELM_DRIVER": "configmap", "HELM_CACHE_HOME": "/tmp/helm/cache",
                                         "HELM_CONFIG_HOME": "/tmp/helm/config", "HELM_DATA_HOME": "/tmp/helm/data"})
        except subprocess.TimeoutExpired:
            raise RuntimeError("Helm command timed out") from None
        if result.returncode:
            # Helm errors can contain rendered Secret contents. Return a bounded diagnostic.
            raise RuntimeError("Helm operation failed; inspect release and Kubernetes events")
        return result.stdout

    def exists(self, name, namespace):
        releases = json.loads(self.run("list", "-n", namespace, "--all", "-o", "json"))
        return any(r["name"] == name for r in releases)

    def deployed(self, name, namespace):
        releases = json.loads(self.run("list", "-n", namespace, "--all", "-o", "json"))
        return any(r["name"] == name and r["status"] == "deployed" for r in releases)

    def deploy(self, user, ide, namespace, metadata):
        name = user + "-" + ide
        self.run("upgrade", "--install", name, self.chart, "-f", self.chart + "/" + metadata["chartValues"],
                 "-n", namespace, "--set-string", "userName=" + user,
                 "--set", "storage.sharedReadOnly=" + ("false" if user in shared_writers() else "true"),
                 "--timeout", str(self.timeout) + "s")

    def delete(self, name, namespace):
        if self.exists(name, namespace):
            self.run("uninstall", name, "-n", namespace, "--wait", "--timeout", str(self.timeout) + "s")
