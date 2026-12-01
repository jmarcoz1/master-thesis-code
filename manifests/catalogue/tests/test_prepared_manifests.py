"""Static guards for the network policy engine and the repository's teacher RBAC model."""
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).parents[3]


def documents(path):
    return [obj for obj in yaml.safe_load_all(path.read_text()) if obj]


class PreparedManifestTests(unittest.TestCase):
    def test_teacher_role_matches_existing_design_without_secrets_or_creation(self):
        original = next(o for o in documents(ROOT / "manifests/auth/rbac/roles.yaml")
                        if o["kind"] == "ClusterRole" and o["metadata"]["name"] == "actaas-teacher")
        prepared = next(o for o in documents(ROOT / "manifests/tenancy-upv/10-bootstrap-rbac.yaml")
                        if o["kind"] == "ClusterRole" and o["metadata"]["name"] == "actaas-teacher")
        self.assertEqual(prepared["rules"], original["rules"])
        for rule in prepared["rules"]:
            self.assertNotIn("secrets", rule["resources"])
            self.assertNotIn("create", rule["verbs"])

    def test_engine_draft_cannot_replace_cni_routes_or_service_proxy(self):
        docs = documents(ROOT / "manifests/network-policy-engine/kube-router.yaml")
        daemon = next(o for o in docs if o["kind"] == "DaemonSet")
        pod = daemon["spec"]["template"]["spec"]
        self.assertNotIn("initContainers", pod)
        self.assertFalse(any("/etc/cni" in v["hostPath"]["path"] for v in pod["volumes"]))
        container = pod["containers"][0]
        self.assertIn(":v2.12.0@sha256:", container["image"])
        self.assertTrue(set(["--run-firewall=true", "--run-router=false", "--run-service-proxy=false",
                             "--enable-cni=false", "--run-loadbalancer=false", "--netpol-default-deny=false"])
                        .issubset(container["args"]))
        self.assertNotIn("--cleanup-config", container["args"])
        terms = pod["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"]
        nodes = [t["matchFields"][0]["values"] for t in terms]
        self.assertEqual(nodes, [["vnode-1.localdomain"], ["vnode-2.localdomain"]])
        for role in (o for o in docs if o["kind"] == "ClusterRole"):
            for rule in role["rules"]:
                self.assertEqual(set(rule["verbs"]), {"get", "list", "watch"})


if __name__ == "__main__":
    unittest.main()
