import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock

from services.kubernetes import Kubernetes


class TeacherResourceTests(unittest.TestCase):
    def setUp(self):
        self.k8s = Kubernetes.__new__(Kubernetes)
        self.k8s.core, self.k8s.apps = Mock(), Mock()
        self.k8s.core.read_namespace.return_value = Obj(metadata=Obj(labels={"actaas/user": "alumno1"}))

    def test_inventory_omits_secrets_and_full_specs(self):
        obj = Obj(metadata=Obj(name="test"), status=Obj(phase="Running", available_replicas=1),
                  spec=Obj(replicas=1, env={"PASSWORD": "must-never-be-serialized"}))
        for read in [self.k8s.core.list_namespaced_pod, self.k8s.core.list_namespaced_service,
                     self.k8s.core.list_namespaced_persistent_volume_claim, self.k8s.apps.list_namespaced_deployment]:
            read.return_value = Obj(items=[obj])
        rows = self.k8s.student_resources("alumno1", "student-alumno1")
        self.assertEqual({r["kind"] for r in rows}, {"Pod", "Service", "PersistentVolumeClaim", "Deployment"})
        self.assertNotIn("PASSWORD", str(rows))
        self.assertNotIn("must-never-be-serialized", str(rows))
        self.k8s.core.list_namespaced_secret.assert_not_called()
        self.k8s.core.read_namespaced_secret.assert_not_called()

    def test_inventory_cannot_target_infrastructure(self):
        with self.assertRaises(RuntimeError):
            self.k8s.student_resources("alumno1", "default")
        self.assertFalse(self.k8s.core.mock_calls)

    def test_discovery_excludes_unowned_and_infrastructure_namespaces(self):
        def ns(name, user=None):
            return Obj(metadata=Obj(name=name, labels={"actaas/user": user} if user else {}))
        self.k8s.core.list_namespace.return_value = Obj(items=[ns("default"), ns("actaas"),
            ns("student-alumno1", "alumno1"), ns("student-alumno2", "alumno2"),
            ns("student-impostor", "alumno1"), ns("student-test")])
        self.assertEqual(self.k8s.tenant_namespaces(), ["student-alumno1", "student-alumno2"])

    def test_restart_only_patches_pod_template_annotation(self):
        self.k8s.deployment = Mock(return_value=True)
        self.k8s.restart("workstation-alumno1-vscode", "student-alumno1", "alumno1")
        body = self.k8s.apps.patch_namespaced_deployment.call_args.args[2]
        self.assertEqual(set(body), {"spec"})
        self.assertEqual(set(body["spec"]), {"template"})
        self.assertIn("actaas/restarted-at", body["spec"]["template"]["metadata"]["annotations"])
        self.k8s.apps.create_namespaced_deployment.assert_not_called()
        self.assertFalse(self.k8s.core.mock_calls)

    def test_delete_only_deletes_deployment(self):
        self.k8s.deployment = Mock(return_value=True)
        self.k8s.delete_deployment("workstation-alumno1-vscode", "student-alumno1", "alumno1")
        self.k8s.apps.delete_namespaced_deployment.assert_called_once()
        self.assertFalse(self.k8s.core.mock_calls)


if __name__ == "__main__":
    unittest.main()
