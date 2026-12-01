import base64
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock

from kubernetes.client.exceptions import ApiException
from services.kubernetes import Kubernetes


def volume(handle="front#pv#shared##", subdir="shared", owner="alumno2"):
    return Obj(metadata=Obj(labels={"actaas/user": owner}), spec=Obj(
        capacity={"storage": "1Gi"}, mount_options=["nfsvers=4.1"], nfs=None,
        claim_ref=Obj(namespace="student-alumno2", name="shared-home"),
        csi=Obj(driver="nfs.csi.k8s.io", volume_handle=handle, read_only=None,
                volume_attributes={"server": "front", "share": "/pv", "subdir": subdir})))


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.k8s = Kubernetes.__new__(Kubernetes)
        self.k8s.core = Mock()
        self.k8s.readiness_timeout = 1
        self.k8s.poll = 0
        self.source = volume()
        self.claim = Obj(status=Obj(phase="Bound"), spec=Obj(volume_name="source"))

    def test_shared_csi_alias_has_unique_handle_same_directory_and_retain(self):
        reads = [self.claim, ApiException(status=404), self.claim, self.claim, self.claim]
        self.k8s.core.read_namespaced_persistent_volume_claim.side_effect = reads
        self.k8s.core.read_persistent_volume.return_value = self.source
        self.k8s.ensure_shared_storage("alumno2", "student-alumno2")
        body = self.k8s.core.create_persistent_volume.call_args.args[0]
        self.assertEqual(body["spec"]["csi"]["volumeHandle"], "front#pv#shared#student-alumno2#")
        self.assertEqual(body["spec"]["csi"]["volumeAttributes"], self.source.spec.csi.volume_attributes)
        self.assertEqual(body["spec"]["persistentVolumeReclaimPolicy"], "Retain")
        self.assertEqual(body["spec"]["claimRef"], {"namespace": "student-alumno2", "name": "shared-home"})
        claim = self.k8s.core.create_namespaced_persistent_volume_claim.call_args.args[1]
        self.assertEqual(claim["spec"]["storageClassName"], "")
        self.assertEqual(claim["spec"]["volumeName"], "actaas-shared-student-alumno2")

    def test_existing_shared_directory_is_never_replaced(self):
        self.k8s.core.read_namespaced_persistent_volume_claim.return_value = self.claim
        self.k8s.core.read_persistent_volume.return_value = self.source
        self.k8s.ensure_shared_storage("alumno2", "student-alumno2")
        self.k8s.core.create_persistent_volume.assert_not_called()
        self.k8s.core.create_namespaced_persistent_volume_claim.assert_not_called()

    def test_existing_claim_pointing_elsewhere_is_rejected(self):
        self.k8s.core.read_namespaced_persistent_volume_claim.return_value = self.claim
        self.k8s.core.read_persistent_volume.side_effect = [self.source, volume(subdir="private-other-user")]
        with self.assertRaisesRegex(RuntimeError, "approved source"):
            self.k8s.ensure_shared_storage("alumno2", "student-alumno2")
        self.k8s.core.create_persistent_volume.assert_not_called()

    def test_pv_collision_is_not_adopted(self):
        self.k8s.core.read_namespaced_persistent_volume_claim.side_effect = [self.claim, ApiException(status=404)]
        self.k8s.core.read_persistent_volume.side_effect = [self.source, volume(owner="alumno1")]
        self.k8s.core.create_persistent_volume.side_effect = ApiException(status=409)
        with self.assertRaisesRegex(RuntimeError, "ownership"):
            self.k8s.ensure_shared_storage("alumno2", "student-alumno2")
        self.k8s.core.create_namespaced_persistent_volume_claim.assert_not_called()

    def test_credentials_are_independent_and_reused_without_logging(self):
        stored = {}
        def read(name, scope, **kwargs):
            if scope not in stored:
                raise ApiException(status=404)
            return Obj(data={"password": stored[scope]})
        def create(scope, body, **kwargs):
            stored[scope] = base64.b64encode(body["stringData"]["password"].encode()).decode()
        self.k8s.core.read_namespaced_secret.side_effect = read
        self.k8s.core.create_namespaced_secret.side_effect = create
        first = self.k8s.credential("student-alumno1")
        second = self.k8s.credential("student-alumno2")
        self.assertNotEqual(first, second)
        self.assertEqual(first, self.k8s.credential("student-alumno1"))
        self.assertEqual(self.k8s.core.create_namespaced_secret.call_count, 2)


if __name__ == "__main__":
    unittest.main()
