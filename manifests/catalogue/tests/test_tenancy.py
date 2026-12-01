import os
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from kubernetes.client.exceptions import ApiException
from services.kubernetes import Kubernetes
from services.tenancy import namespace, network_policies
import test_lifecycle as lifecycle


class TenancyTests(unittest.TestCase):
    def test_unmapped_users_never_use_infrastructure(self):
        with patch.dict(os.environ, {"USER_NAMESPACES": "{}", "ACTAAS_NAMESPACE": "actaas"}):
            self.assertEqual(namespace("alumno2"), "student-alumno2")
            self.assertEqual(namespace("profesor1"), "student-profesor1")

    def test_shared_or_other_tenant_mapping_is_rejected(self):
        for target in ["actaas", "default", "student-alumno1"]:
            with patch.dict(os.environ, {"USER_NAMESPACES": '{"alumno2":"' + target + '"}'}):
                with self.assertRaises(ValueError):
                    namespace("alumno2")

    def test_invalid_users_rejected(self):
        for user in ["../default", "root-", "A", "", "a" * 41, None]:
            with self.assertRaises(ValueError):
                namespace(user)

    def test_policy_is_default_deny_with_intersected_peers(self):
        deny, rdp, dns, web, gitea = network_policies("student-alumno1")
        self.assertEqual(deny["spec"], {"podSelector": {}, "ingress": [], "egress": [], "policyTypes": ["Ingress", "Egress"]})
        ingress = rdp["spec"]["ingress"][0]
        self.assertEqual(len(ingress["from"]), 1)
        self.assertEqual(set(ingress["from"][0]), {"namespaceSelector", "podSelector"})
        self.assertEqual(ingress["ports"], [{"protocol": "TCP", "port": 3389}])
        egress = dns["spec"]["egress"][0]
        self.assertEqual(set(egress["to"][0]), {"namespaceSelector", "podSelector"})
        self.assertEqual({p["port"] for p in egress["ports"]}, {53})
        self.assertNotIn("ipBlock", str([deny, rdp, dns]))
        egress = gitea["spec"]["egress"][0]
        self.assertEqual(gitea["metadata"]["name"], "actaas-gitea-egress")
        self.assertEqual(egress["to"], [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "git"}},
                                         "podSelector": {"matchLabels": {"app": "gitea"}}}])
        self.assertEqual(egress["ports"], [{"protocol": "TCP", "port": 3000}])


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.k8s = Kubernetes.__new__(Kubernetes)
        self.k8s.core, self.k8s.networking, self.k8s.rbac = Mock(), Mock(), Mock()
        self.k8s.core.read_namespace.return_value = Obj(metadata=Obj(labels={
            "actaas/user": "alumno1", "app.kubernetes.io/part-of": "actaas"}))
        self.k8s.networking.list_namespaced_network_policy.return_value = Obj(items=[
            Obj(metadata=Obj(name=p["metadata"]["name"])) for p in network_policies("student-alumno1")])
        self.k8s.rbac.read_namespaced_role_binding.side_effect = ApiException(status=404)
        self.env = patch.dict(os.environ, {"NETWORK_POLICY_ENFORCED": "true", "USER_NAMESPACES": "{}"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_enforcement_gate_denies_new_tenant_without_mutation(self):
        self.k8s.core.read_namespace.side_effect = ApiException(status=404)
        with patch.dict(os.environ, {"NETWORK_POLICY_ENFORCED": "false"}):
            with self.assertRaisesRegex(RuntimeError, "enforcement"):
                self.k8s.ensure_namespace("alumno2", "student-alumno2")
        self.k8s.core.create_namespace.assert_not_called()
        self.k8s.core.patch_namespace.assert_not_called()
        self.assertFalse(self.k8s.networking.mock_calls)
        self.assertFalse(self.k8s.rbac.mock_calls)

    def test_enforcement_gate_keeps_existing_tenant_working(self):
        with patch.dict(os.environ, {"NETWORK_POLICY_ENFORCED": "false"}):
            self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.k8s.core.create_namespace.assert_not_called()
        self.assertEqual(self.k8s.networking.create_namespaced_network_policy.call_count, 5)

    def test_namespace_labels_not_patched_when_already_correct(self):
        self.k8s.core.read_namespace.return_value.metadata.labels.update({
            "pod-security.kubernetes.io/enforce": "baseline", "pod-security.kubernetes.io/enforce-version": "latest"})
        self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.k8s.core.patch_namespace.assert_not_called()

    def test_namespace_collision_is_not_adopted(self):
        self.k8s.core.read_namespace.return_value.metadata.labels["actaas/user"] = "alumno2"
        with self.assertRaisesRegex(RuntimeError, "ownership"):
            self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.k8s.core.patch_namespace.assert_not_called()
        self.k8s.networking.create_namespaced_network_policy.assert_not_called()

    def test_policies_precede_rolebinding(self):
        calls = Mock()
        calls.attach_mock(self.k8s.networking, "network")
        calls.attach_mock(self.k8s.rbac, "rbac")
        self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.assertEqual(self.k8s.networking.create_namespaced_network_policy.call_count, 5)
        self.assertLess(next(i for i, c in enumerate(calls.mock_calls) if c[0] == "network.list_namespaced_network_policy"),
                        next(i for i, c in enumerate(calls.mock_calls) if c[0] == "rbac.create_namespaced_role_binding"))

    def test_bootstrap_binds_group_not_individual_teacher(self):
        self.k8s.ensure_namespace("alumno1", "student-alumno1")
        bodies = [call.args[1] for call in self.k8s.rbac.create_namespaced_role_binding.call_args_list]
        teacher = next(body for body in bodies if body["metadata"]["name"] == "teachers")
        self.assertEqual(teacher["roleRef"]["name"], "actaas-teacher")
        self.assertEqual(teacher["subjects"], [{"kind": "Group", "name": "oidc:teachers", "apiGroup": "rbac.authorization.k8s.io"}])
        self.assertNotIn("profesor1", str(bodies))

    def test_policy_failure_prevents_rolebinding(self):
        self.k8s.networking.create_namespaced_network_policy.side_effect = ApiException(status=403)
        with self.assertRaises(ApiException):
            self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.k8s.rbac.create_namespaced_role_binding.assert_not_called()

    def test_extra_additive_policy_blocks_provisioning(self):
        self.k8s.networking.list_namespaced_network_policy.return_value.items.append(Obj(metadata=Obj(name="allow-all")))
        with self.assertRaisesRegex(RuntimeError, "Unexpected tenant NetworkPolicy"):
            self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.k8s.rbac.create_namespaced_role_binding.assert_not_called()

    def test_concurrent_namespace_creation_rechecks_owner(self):
        obj = self.k8s.core.read_namespace.return_value
        self.k8s.core.read_namespace.side_effect = [ApiException(status=404), obj]
        self.k8s.core.create_namespace.side_effect = ApiException(status=409)
        self.k8s.ensure_namespace("alumno1", "student-alumno1")
        self.assertEqual(self.k8s.core.read_namespace.call_count, 2)

    def test_namespace_must_match_before_any_api_call(self):
        with self.assertRaises(RuntimeError):
            self.k8s.ensure_namespace("alumno1", "actaas")
        self.assertFalse(self.k8s.core.mock_calls)


class TeacherLifecycleTests(unittest.TestCase):
    setUp = lifecycle.LifecycleTests.setUp
    operation = lifecycle.LifecycleTests.operation

    def test_provisioning_only_grants_owner_access_in_guacamole(self):
        state = self.operation("create")
        self.assertEqual(self.guac.permissions, {("alumno1", state["guacamoleIdentifier"])})

    def test_restart_patches_existing_deployment_without_provisioning(self):
        self.operation("create")
        self.events.clear()
        self.assertEqual(self.operation("restart")["status"], "RUNNING")
        self.assertEqual(self.events, ["deployment_restart", "wait_ready"])

    def test_restart_of_absent_workstation_never_creates_it(self):
        self.assertEqual(self.operation("restart")["status"], "ERROR")
        self.assertFalse(self.events)
        self.assertFalse(self.helm.releases)

    def test_teacher_deletion_keeps_services_release_home_and_guacamole(self):
        self.operation("create")
        self.events.clear()
        result = self.operation("delete-deployment")
        self.assertEqual(result["status"], "STOPPED")
        self.assertEqual(self.events, ["deployment_delete", "deployment_wait_deleted"])
        self.assertIn("alumno1-vscode", self.helm.releases)
        self.assertIn("alumno1-vscode", self.guac.connections)
        self.assertEqual(self.k8s.pvc, "unchanged-home-uid")
        self.assertEqual(self.operation("reconcile")["status"], "STOPPED")
        self.assertIn("alumno1-vscode", self.guac.connections)

    def test_owner_can_recreate_after_teacher_deleted_deployment(self):
        self.operation("create")
        self.operation("delete-deployment")
        self.assertEqual(self.operation("create")["status"], "RUNNING")
        self.assertEqual(self.k8s.pvc, "unchanged-home-uid")

    def test_shared_namespace_is_refused_before_helm(self):
        with self.assertRaises(ValueError):
            self.controller.operate("create", "alumno1", "vscode", "actaas")
        self.assertFalse(self.events)


if __name__ == "__main__":
    unittest.main()


class WebEgressTests(unittest.TestCase):
    def test_web_egress_excludes_cluster_and_platform(self):
        web = network_policies("student-alumno1")[3]
        rule = web["spec"]["egress"][0]
        block = rule["to"][0]["ipBlock"]
        self.assertEqual(block["cidr"], "0.0.0.0/0")
        for private in ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "158.42.104.51/32"]:
            self.assertIn(private, block["except"])
        self.assertEqual({p["port"] for p in rule["ports"]}, {80, 443})
        self.assertEqual(web["spec"]["policyTypes"], ["Egress"])


class MissingTenantReadTests(unittest.TestCase):
    """Un tenant aun no creado responde 403 (sin RoleBinding); debe leerse como ausente."""
    def setUp(self):
        self.k8s = Kubernetes.__new__(Kubernetes)
        self.k8s.core = Mock()

    def test_forbidden_in_missing_namespace_is_absent(self):
        self.k8s.core.read_namespace.side_effect = ApiException(status=404)
        read = Mock(side_effect=ApiException(status=403))
        self.assertIsNone(self.k8s.optional(read, "lifecycle-alumno2-vscode", "student-alumno2"))

    def test_forbidden_in_existing_namespace_still_raises(self):
        self.k8s.core.read_namespace.return_value = Obj(metadata=Obj(labels={}))
        read = Mock(side_effect=ApiException(status=403))
        with self.assertRaises(ApiException):
            self.k8s.optional(read, "x", "student-alumno1")
