"""Failure/order/concurrency contracts independent of a live cluster."""
import copy
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from services.guacamole import GuacamoleError
from services.workstation import Controller


class FakeKubernetes:
    def __init__(self, events):
        self.events, self.states, self.deployments = events, {}, set()
        self.mutex = threading.RLock()
        self.pvc = "unchanged-home-uid"
        self.fail_ready = False
        self.service_missing = False

    def ensure_namespace(self, user, namespace):
        if namespace != "student-" + user:
            raise RuntimeError("Tenant namespace mismatch")
        self.events.append("namespace_and_policies")

    @contextmanager
    def lock(self, *_):
        with self.mutex:
            yield lambda: None

    def deployment(self, name, *_):
        return name in self.deployments

    def service(self, *_):
        return not self.service_missing

    def ready(self, name, *_):
        if self.service_missing:
            raise RuntimeError("Service missing")
        return name in self.deployments and not self.fail_ready

    def wait_ready(self, name, namespace, user, port):
        self.events.append("wait_ready")
        if not self.ready(name):
            raise RuntimeError("Readiness timeout")
        return f"{name}.{namespace}.svc.cluster.local", port

    def wait_deleted(self, *_):
        self.events.append("wait_deleted")

    def ensure_storage(self, *_):
        self.events.append("storage")

    def credential(self, *_):
        self.events.append("credential")
        return "test-only-internal-credential"

    def restart(self, name, *_):
        if name not in self.deployments:
            raise RuntimeError("Cannot restart absent workstation")
        self.events.append("deployment_restart")

    def delete_deployment(self, name, *_):
        self.events.append("deployment_delete")
        self.deployments.discard(name)

    def wait_deployment_deleted(self, *_):
        self.events.append("deployment_wait_deleted")

    def save_state(self, state):
        self.states[(state["user"], state["ide"])] = copy.deepcopy(state)

    def read_state(self, user, ide, *_):
        return copy.deepcopy(self.states.get((user, ide)))


class FakeHelm:
    def __init__(self, k8s, events):
        self.k8s, self.events, self.releases = k8s, events, set()
        self.fail_deploy = self.fail_delete = False
        self.failed_release = False

    def exists(self, name, *_):
        return name in self.releases

    def deployed(self, name, *_):
        return name in self.releases and not self.failed_release

    def deploy(self, user, ide, *_):
        self.events.append("helm_deploy")
        if self.fail_deploy:
            raise RuntimeError("Helm failure")
        self.releases.add(user + "-" + ide)
        self.k8s.deployments.add("workstation-" + user + "-" + ide)

    def delete(self, name, *_):
        self.events.append("helm_delete")
        if self.fail_delete:
            raise RuntimeError("Helm deletion failure")
        self.releases.discard(name)
        self.k8s.deployments.discard("workstation-" + name)


class FakeGuacamole:
    def __init__(self, events):
        self.events, self.connections, self.permissions = events, {}, set()
        self.fail = self.fail_permission = False

    def __enter__(self):
        if self.fail:
            raise GuacamoleError("Guacamole unavailable")
        return self

    def __exit__(self, *_):
        pass

    def get_connection(self, name, *_):
        return self.connections.get(name)

    def create_connection(self, name, parameters):
        self.events.append("guac_create")
        self.connections.setdefault(name, {"identifier": str(len(self.connections) + 1)})
        return self.connections[name]["identifier"]

    def assign_connection(self, user, identifier):
        if self.fail_permission:
            raise GuacamoleError("Permission assignment failed")
        self.permissions.add((user, identifier))

    def has_permission(self, user, identifier):
        return (user, identifier) in self.permissions

    def remove_permission(self, user, identifier):
        self.permissions.discard((user, identifier))

    def delete_connection(self, name, *_):
        self.events.append("guac_delete")
        self.connections.pop(name, None)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.k8s = FakeKubernetes(self.events)
        self.helm = FakeHelm(self.k8s, self.events)
        self.guac = FakeGuacamole(self.events)
        catalogue = json.loads((Path(__file__).parents[1] / "catalogue.json").read_text())
        self.controller = Controller(catalogue, self.k8s, self.helm, lambda: self.guac)

    def operation(self, action, ide="vscode"):
        return self.controller.operate(action, "alumno1", ide, "student-alumno1")

    def test_create_all_ides_waits_before_registration(self):
        for ide in self.controller.catalogue:
            self.events.clear()
            self.assertEqual(self.operation("create", ide)["status"], "RUNNING")
            self.assertLess(self.events.index("namespace_and_policies"), self.events.index("helm_deploy"))
            self.assertLess(self.events.index("wait_ready"), self.events.index("guac_create"))

    def test_duplicate_create_reuses_release_and_connection(self):
        first, second = self.operation("create"), self.operation("create")
        self.assertEqual(first["guacamoleIdentifier"], second["guacamoleIdentifier"])
        self.assertEqual(self.events.count("helm_deploy"), 1)
        self.assertEqual(len(self.guac.connections), 1)

    def test_concurrent_create_is_serialized(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            states = list(executor.map(lambda _: self.operation("create"), range(2)))
        self.assertTrue(all(s["status"] == "RUNNING" for s in states))
        self.assertEqual(self.events.count("helm_deploy"), 1)
        self.assertEqual(len(self.guac.connections), 1)

    def test_delete_twice_preserves_pvc_and_orders_cleanup(self):
        self.operation("create")
        self.events.clear()
        self.assertEqual(self.operation("delete")["status"], "ABSENT")
        self.assertLess(self.events.index("guac_delete"), self.events.index("helm_delete"))
        self.assertEqual(self.operation("delete")["status"], "ABSENT")
        self.assertEqual(self.k8s.pvc, "unchanged-home-uid")

    def test_guacamole_failure_retains_workload_and_reconciles(self):
        self.guac.fail = True
        failed = self.operation("create")
        self.assertEqual((failed["status"], failed["phase"], failed["kubernetes"]),
                         ("ERROR", "REGISTERING_GUACAMOLE", "RUNNING"))
        self.assertIn("workstation-alumno1-vscode", self.k8s.deployments)
        self.guac.fail = False
        self.assertEqual(self.operation("reconcile")["status"], "RUNNING")

    def test_helm_failure_does_not_register(self):
        self.helm.fail_deploy = True
        self.assertEqual(self.operation("create")["phase"], "DEPLOYING")
        self.assertNotIn("guac_create", self.events)

    def test_readiness_failure_does_not_register(self):
        self.k8s.fail_ready = True
        self.assertEqual(self.operation("create")["phase"], "WAITING_FOR_WORKSTATION")
        self.assertFalse(self.guac.connections)

    def test_missing_connection_is_repaired(self):
        self.operation("create")
        self.guac.connections.clear()
        self.assertEqual(self.operation("reconcile")["status"], "RUNNING")

    def test_stale_connection_is_removed(self):
        self.operation("create")
        self.k8s.deployments.clear()
        self.assertEqual(self.operation("reconcile")["status"], "ABSENT")
        self.assertFalse(self.guac.connections)

    def test_permission_failure_is_not_success(self):
        self.guac.fail_permission = True
        self.assertEqual(self.operation("create")["status"], "ERROR")
        self.guac.fail_permission = False
        self.assertEqual(self.operation("reconcile")["status"], "RUNNING")

    def test_failed_delete_reconciliation_continues_delete(self):
        self.operation("create")
        self.helm.fail_delete = True
        failed = self.operation("delete")
        self.assertEqual((failed["status"], failed["phase"]), ("ERROR", "DELETING"))
        self.helm.fail_delete = False
        self.assertEqual(self.operation("reconcile")["status"], "ABSENT")

    def test_missing_service_reports_configuration_error(self):
        self.operation("create")
        self.k8s.service_missing = True
        self.assertEqual(self.operation("reconcile")["status"], "ERROR")

    def test_invalid_ide_creates_nothing(self):
        with self.assertRaises(ValueError):
            self.operation("create", "invalid")
        self.assertFalse(self.helm.releases)

    def test_failed_helm_release_is_not_reported_as_reconciled(self):
        self.operation("create")
        self.helm.failed_release = True
        self.assertEqual(self.operation("reconcile")["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
