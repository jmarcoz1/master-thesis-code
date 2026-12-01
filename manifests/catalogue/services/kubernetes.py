"""Namespaced ownership, readiness, durable status and cross-process leases."""
import base64
import json
import os
import copy
import secrets
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from kubernetes import client
from kubernetes.client.exceptions import ApiException

from .tenancy import namespace as tenant_namespace, network_policies


class Kubernetes:
    def __init__(self, readiness_timeout=240, lock_timeout=300, poll=2):
        self.core, self.apps = client.CoreV1Api(), client.AppsV1Api()
        self.coordination = client.CoordinationV1Api()
        self.networking = client.NetworkingV1Api()
        self.rbac = client.RbacAuthorizationV1Api()
        self.readiness_timeout, self.lock_timeout, self.poll = readiness_timeout, lock_timeout, poll

    def optional(self, read, *args, **kwargs):
        try:
            return read(*args, _request_timeout=15, **kwargs)
        except ApiException as error:
            if error.status == 404:
                return None
            # Un tenant aun no creado no tiene RoleBinding: la API responde 403, no 404.
            # Solo se trata como ausente si el namespace realmente no existe.
            if error.status == 403 and len(args) >= 2 and isinstance(args[1], str) and self.namespace_missing(args[1]):
                return None
            raise

    def namespace_missing(self, namespace):
        try:
            self.core.read_namespace(namespace, _request_timeout=15)
            return False
        except ApiException as error:
            if error.status == 404:
                return True
            raise

    @staticmethod
    def owned(obj, user):
        if obj and (obj.metadata.labels or {}).get("actaas/user") != user:
            raise RuntimeError("Kubernetes resource ownership mismatch")

    def deployment(self, name, namespace, user):
        obj = self.optional(self.apps.read_namespaced_deployment, name, namespace)
        self.owned(obj, user)
        return obj

    def service(self, name, namespace, user):
        obj = self.optional(self.core.read_namespaced_service, name, namespace)
        self.owned(obj, user)
        return obj

    def tenant_namespaces(self):
        objects = self.core.list_namespace(label_selector="app.kubernetes.io/part-of=actaas", _request_timeout=15).items
        scopes = []
        for obj in objects:
            user = (obj.metadata.labels or {}).get("actaas/user")
            if user and obj.metadata.name == tenant_namespace(user):
                scopes.append(obj.metadata.name)
        return sorted(scopes)

    def student_resources(self, user, namespace):
        if namespace != tenant_namespace(user):
            raise RuntimeError("Tenant namespace mismatch")
        self.owned(self.core.read_namespace(namespace, _request_timeout=15), user)
        # Explicit summaries only: never serialize full Pod/Deployment specs,
        # whose environment variables could contain secrets from older images.
        rows = []
        for kind, read in [("Pod", self.core.list_namespaced_pod),
                           ("Service", self.core.list_namespaced_service),
                           ("PersistentVolumeClaim", self.core.list_namespaced_persistent_volume_claim),
                           ("Deployment", self.apps.list_namespaced_deployment)]:
            for obj in read(namespace, _request_timeout=15).items:
                row = {"kind": kind, "name": obj.metadata.name, "namespace": namespace}
                if kind in {"Pod", "PersistentVolumeClaim"}:
                    row["phase"] = obj.status.phase
                if kind == "Deployment":
                    row["replicas"] = obj.spec.replicas or 0
                    row["availableReplicas"] = obj.status.available_replicas or 0
                rows.append(row)
        return rows

    def restart(self, name, namespace, user):
        if not self.deployment(name, namespace, user):
            raise RuntimeError("Cannot restart an absent workstation")
        body = {"spec": {"template": {"metadata": {"annotations": {
            "actaas/restarted-at": datetime.now(timezone.utc).isoformat()}}}}}
        self.apps.patch_namespaced_deployment(name, namespace, body, _request_timeout=15)

    def delete_deployment(self, name, namespace, user):
        if self.deployment(name, namespace, user):
            try:
                self.apps.delete_namespaced_deployment(name, namespace, propagation_policy="Foreground", _request_timeout=15)
            except ApiException as error:
                if error.status != 404:
                    raise

    def wait_deployment_deleted(self, name, namespace, user):
        deadline = time.monotonic() + self.readiness_timeout
        selector = "app.kubernetes.io/instance=" + name.removeprefix("workstation-")
        while time.monotonic() < deadline:
            if not self.deployment(name, namespace, user) and not self.core.list_namespaced_pod(
                    namespace, label_selector=selector, _request_timeout=15).items:
                return
            time.sleep(self.poll)
        raise RuntimeError("Timed out waiting for Deployment and its Pods to disappear")

    def ensure_namespace(self, user, namespace):
        if namespace != tenant_namespace(user):
            raise RuntimeError("Tenant namespace mismatch")
        labels = {"actaas/user": user, "app.kubernetes.io/part-of": "actaas",
                  "pod-security.kubernetes.io/enforce": "baseline",
                  "pod-security.kubernetes.io/enforce-version": "latest"}
        obj = self.optional(self.core.read_namespace, namespace)
        if not obj:
            # Flannel alone does not implement NetworkPolicy. New tenants are created
            # on the fly only after the operator has installed and verified an
            # enforcement engine; until then unmapped users are denied (H3) instead
            # of falling back to a shared namespace. Existing tenants keep working.
            if os.getenv("NETWORK_POLICY_ENFORCED", "false") != "true":
                raise RuntimeError("No workstation namespace for this user yet; automatic tenant "
                                   "creation is disabled until NetworkPolicy enforcement is verified")
            try:
                self.core.create_namespace({"apiVersion": "v1", "kind": "Namespace",
                    "metadata": {"name": namespace, "labels": labels}}, _request_timeout=15)
            except ApiException as error:
                if error.status != 409:
                    raise
            obj = self.core.read_namespace(namespace, _request_timeout=15)
        self.owned(obj, user)
        if (obj.metadata.labels or {}).get("app.kubernetes.io/part-of") != "actaas":
            raise RuntimeError("Namespace is not managed by ACTaaS")
        # Patch only labels, never replace/adopt an infrastructure namespace.
        if any((obj.metadata.labels or {}).get(key) != value for key, value in labels.items()):
            self.core.patch_namespace(namespace, {"metadata": {"labels": labels}}, _request_timeout=15)
        # Policy precedes RBAC, credentials, PVCs and Helm. A partial bootstrap
        # cannot launch a workstation. Repeated calls repair managed policies.
        for body in network_policies(namespace):
            name = body["metadata"]["name"]
            try:
                self.networking.create_namespaced_network_policy(namespace, body, _request_timeout=15)
            except ApiException as error:
                if error.status != 409:
                    raise
                self.networking.patch_namespaced_network_policy(name, namespace, body, _request_timeout=15)
        # Policies are additive: fail closed if another policy widens access.
        expected = {p["metadata"]["name"] for p in network_policies(namespace)}
        actual = self.networking.list_namespaced_network_policy(namespace, _request_timeout=15)
        if {p.metadata.name for p in actual.items} != expected:
            raise RuntimeError("Unexpected tenant NetworkPolicy; operator review required")
        bindings = [
            ("actaas-catalogue-provisioner", "actaas-provisioner",
             {"kind": "ServiceAccount", "name": "actaas-catalogue", "namespace": "actaas"}),
            ("teachers", "actaas-teacher",
             {"kind": "Group", "name": "oidc:teachers", "apiGroup": "rbac.authorization.k8s.io"})]
        for name, role, subject in bindings:
            binding = {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding",
                "metadata": {"name": name},
                "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role},
                "subjects": [subject]}
            existing = self.optional(self.rbac.read_namespaced_role_binding, name, namespace)
            if existing:
                if (existing.role_ref.name != role or existing.role_ref.kind != "ClusterRole" or
                        len(existing.subjects or []) != 1 or any(getattr(existing.subjects[0],
                            {"apiGroup": "api_group"}.get(key, key), None) != value for key, value in subject.items())):
                    raise RuntimeError("Unexpected tenant RoleBinding")
            else:
                try:
                    self.rbac.create_namespaced_role_binding(namespace, binding, _request_timeout=15)
                except ApiException as error:
                    if error.status != 409:
                        raise
                    # Concurrent bootstrap is checked before any Helm operation.
                    return self.ensure_namespace(user, namespace)

    def ensure_shared_storage(self, user, namespace):
        source_claim = self.core.read_namespaced_persistent_volume_claim("shared-home", "actaas", _request_timeout=15)
        if source_claim.status.phase != "Bound":
            raise RuntimeError("Source shared-home must be Bound")
        source = self.core.read_persistent_volume(source_claim.spec.volume_name, _request_timeout=15)
        name = "actaas-shared-" + namespace
        target = self.optional(self.core.read_namespaced_persistent_volume_claim, "shared-home", namespace)
        if target:
            volume = self.core.read_persistent_volume(target.spec.volume_name, _request_timeout=15) if target.spec.volume_name else None
            if not volume:
                raise RuntimeError("Shared claim is not bound; retry after CSI binding")
            if self.shared_location(volume) != self.shared_location(source):
                raise RuntimeError("Shared volume does not match the approved source")
            return
        spec = {"capacity": source.spec.capacity, "accessModes": ["ReadWriteMany"],
                "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "",
                "claimRef": {"namespace": namespace, "name": "shared-home"}}
        if source.spec.csi:
            csi = source.spec.csi
            if csi.driver != "nfs.csi.k8s.io":
                raise RuntimeError("Only the NFS CSI driver is supported")
            # NFS CSI volume IDs are server#share#subdir#uuid#onDelete.
            # Change only the optional UUID, not the directory or deletion mode.
            handle = csi.volume_handle.split("#")
            if len(handle) < 3 or len(handle) > 5:
                raise RuntimeError("Unexpected NFS CSI volume handle")
            handle += [""] * (5 - len(handle))
            handle[3] = namespace
            attrs = copy.deepcopy(csi.volume_attributes or {})
            attrs = {key: attrs[key] for key in ("server", "share", "subdir", "mountPermissions") if key in attrs}
            spec["csi"] = {"driver": csi.driver, "volumeHandle": "#".join(handle),
                           "volumeAttributes": attrs, "readOnly": bool(csi.read_only)}
        elif source.spec.nfs:
            spec["nfs"] = {"server": source.spec.nfs.server, "path": source.spec.nfs.path, "readOnly": bool(source.spec.nfs.read_only)}
        else:
            raise RuntimeError("Only NFS shared volumes are supported")
        if source.spec.mount_options:
            spec["mountOptions"] = source.spec.mount_options
        try:
            self.core.create_persistent_volume({"apiVersion": "v1", "kind": "PersistentVolume",
                "metadata": {"name": name, "labels": {"actaas/user": user}}, "spec": spec}, _request_timeout=15)
        except ApiException as error:
            if error.status != 409:
                raise
            existing = self.core.read_persistent_volume(name, _request_timeout=15)
            self.owned(existing, user)
            if (self.shared_location(existing) != self.shared_location(source) or not existing.spec.claim_ref or
                    existing.spec.claim_ref.namespace != namespace or existing.spec.claim_ref.name != "shared-home"):
                raise RuntimeError("Shared PV ownership mismatch")
        try:
            self.core.create_namespaced_persistent_volume_claim(namespace, {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                "metadata": {"name": "shared-home", "labels": {"actaas/user": user}},
                "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": "", "volumeName": name,
                         "resources": {"requests": {"storage": source.spec.capacity["storage"]}}}}, _request_timeout=15)
        except ApiException as error:
            if error.status != 409:
                raise
        deadline = time.monotonic() + self.readiness_timeout
        while time.monotonic() < deadline:
            target = self.core.read_namespaced_persistent_volume_claim("shared-home", namespace, _request_timeout=15)
            if target.status.phase == "Bound":
                return self.ensure_shared_storage(user, namespace)
            time.sleep(self.poll)
        raise RuntimeError("Timed out waiting for shared storage binding")

    @staticmethod
    def shared_location(volume):
        if volume.spec.csi and volume.spec.csi.driver == "nfs.csi.k8s.io":
            attrs = volume.spec.csi.volume_attributes or {}
            return (attrs.get("server"), attrs.get("share"), attrs.get("subdir"))
        if volume.spec.nfs:
            return (volume.spec.nfs.server, volume.spec.nfs.path, None)
        raise RuntimeError("Unsupported shared storage source")

    def ensure_storage(self, user, namespace):
        name = "home-" + user
        pvc = self.optional(self.core.read_namespaced_persistent_volume_claim, name, namespace)
        self.owned(pvc, user)
        if not pvc:
            body = {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": {
                "name": name, "labels": {"actaas/user": user, "app.kubernetes.io/part-of": "actaas"}},
                "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": os.getenv("WORKSTATION_STORAGE_CLASS", "managed-nfs-storage"),
                         "resources": {"requests": {"storage": "1Gi"}}}}
            try:
                self.core.create_namespaced_persistent_volume_claim(namespace, body, _request_timeout=15)
            except ApiException as error:
                if error.status != 409:
                    raise
                self.owned(self.core.read_namespaced_persistent_volume_claim(name, namespace), user)
        self.ensure_shared_storage(user, namespace)
        shared = self.optional(self.core.read_namespaced_persistent_volume_claim, "shared-home", namespace)
        if not shared or shared.status.phase != "Bound":
            raise RuntimeError("Shared storage must be bound by namespace setup")
        self.credential(namespace)

    def credential(self, namespace):
        obj = self.optional(self.core.read_namespaced_secret, "workstation-credentials", namespace)
        if not obj:
            try:
                self.core.create_namespaced_secret(namespace, {"apiVersion": "v1", "kind": "Secret",
                    "metadata": {"name": "workstation-credentials"}, "type": "Opaque",
                    "stringData": {"password": secrets.token_urlsafe(32)}}, _request_timeout=15)
            except ApiException as error:
                if error.status != 409:
                    raise
            obj = self.core.read_namespaced_secret("workstation-credentials", namespace, _request_timeout=15)
        return base64.b64decode(obj.data["password"]).decode()

    def ready(self, name, namespace, user, port):
        deployment = self.deployment(name, namespace, user)
        if not deployment:
            return False
        status = deployment.status
        desired = deployment.spec.replicas or 0
        if (not desired or (status.observed_generation or 0) < deployment.metadata.generation or
                (status.updated_replicas or 0) != desired or (status.available_replicas or 0) != desired or
                not any(c.type == "Available" and c.status == "True" for c in (status.conditions or []))):
            return False
        selector = "app.kubernetes.io/instance=" + name.removeprefix("workstation-")
        pods = self.core.list_namespaced_pod(namespace, label_selector=selector, _request_timeout=15).items
        if not pods or not any(not p.metadata.deletion_timestamp and
                any(c.type == "Ready" and c.status == "True" for c in (p.status.conditions or [])) for p in pods):
            return False
        service = self.service(name, namespace, user)
        if not service:
            raise RuntimeError("Deployment exists but workstation Service is missing")
        if service.spec.type != "ClusterIP" or not any(p.name == "rdp" and p.port == port for p in service.spec.ports):
            raise RuntimeError("Workstation must expose catalogue RDP port through ClusterIP")
        endpoints = self.optional(self.core.read_namespaced_endpoints, name, namespace)
        return bool(endpoints and any(s.addresses and any(p.port == port for p in s.ports or [])
                                     for s in endpoints.subsets or []))

    def wait_ready(self, name, namespace, user, port):
        deadline = time.monotonic() + self.readiness_timeout
        hostname = f"{name}.{namespace}.svc.cluster.local"
        while time.monotonic() < deadline:
            if self.ready(name, namespace, user, port):
                # The kubelet RDP readiness probe plus endpoints is sufficient.
                # Only guacd may connect to RDP across namespaces.
                return hostname, port
            time.sleep(self.poll)
        raise RuntimeError("Timed out waiting for Deployment, RDP readiness probe and endpoints")

    def wait_deleted(self, name, namespace, user):
        deadline = time.monotonic() + self.readiness_timeout
        selector = "app.kubernetes.io/instance=" + name.removeprefix("workstation-")
        while time.monotonic() < deadline:
            if (not self.deployment(name, namespace, user) and not self.service(name, namespace, user) and
                    not self.core.list_namespaced_pod(namespace, label_selector=selector, _request_timeout=15).items):
                return
            time.sleep(self.poll)
        raise RuntimeError("Timed out waiting for workstation removal")

    def save_state(self, state):
        namespace, user, ide = state["namespace"], state["user"], state["ide"]
        name = "lifecycle-" + user + "-" + ide
        body = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name,
                "labels": {"actaas/lifecycle": "true", "actaas/user": user, "actaas/ide": ide}},
                "data": {"state": json.dumps(state)}}
        current = self.optional(self.core.read_namespaced_config_map, name, namespace)
        if current:
            self.owned(current, user)
            self.core.patch_namespaced_config_map(name, namespace, body, _request_timeout=15)
        else:
            self.core.create_namespaced_config_map(namespace, body, _request_timeout=15)

    def read_state(self, user, ide, namespace):
        obj = self.optional(self.core.read_namespaced_config_map, "lifecycle-" + user + "-" + ide, namespace)
        self.owned(obj, user)
        return json.loads(obj.data["state"]) if obj else None

    def inventory(self, namespace):
        states = self.core.list_namespaced_config_map(namespace, label_selector="actaas/lifecycle=true", _request_timeout=15).items
        pairs = {(s.metadata.labels["actaas/user"], s.metadata.labels["actaas/ide"]) for s in states}
        deployments = self.apps.list_namespaced_deployment(namespace,
            label_selector="app.kubernetes.io/part-of=actaas,actaas/user", _request_timeout=15).items
        for d in deployments:
            labels = d.metadata.labels
            pairs.add((labels["actaas/user"], labels["app.kubernetes.io/name"]))
        return pairs

    @contextmanager
    def lock(self, user, namespace):
        # Per-user, rather than per-IDE: credential/PVC creation also needs serialization.
        name, holder = "provision-" + user, str(uuid.uuid4())
        deadline = time.monotonic() + self.lock_timeout
        stop, lost = threading.Event(), threading.Event()
        lease = None
        while time.monotonic() < deadline:
            now = datetime.now(timezone.utc)
            lease = self.optional(self.coordination.read_namespaced_lease, name, namespace)
            if lease and lease.spec.holder_identity and lease.spec.renew_time and (
                    now - lease.spec.renew_time).total_seconds() < (lease.spec.lease_duration_seconds or 60):
                time.sleep(self.poll)
                continue
            body = client.V1Lease(metadata=client.V1ObjectMeta(name=name,
                resource_version=lease.metadata.resource_version if lease else None),
                spec=client.V1LeaseSpec(holder_identity=holder, lease_duration_seconds=60, renew_time=now))
            try:
                if lease:
                    self.coordination.replace_namespaced_lease(name, namespace, body, _request_timeout=15)
                else:
                    self.coordination.create_namespaced_lease(namespace, body, _request_timeout=15)
                break
            except ApiException as error:
                if error.status != 409:
                    raise
        else:
            raise RuntimeError("Another workstation operation holds the user lease")

        def renew():
            while not stop.wait(15):
                try:
                    current = self.coordination.read_namespaced_lease(name, namespace, _request_timeout=10)
                    if current.spec.holder_identity != holder:
                        lost.set()
                        return
                    current.spec.renew_time = datetime.now(timezone.utc)
                    self.coordination.replace_namespaced_lease(name, namespace, current, _request_timeout=10)
                except Exception:
                    lost.set()
                    return

        thread = threading.Thread(target=renew, daemon=True)
        thread.start()

        def check():
            if lost.is_set():
                raise RuntimeError("Provisioning lease lost; retry reconciliation")

        try:
            yield check
            check()
        finally:
            stop.set()
            thread.join(timeout=25)
            try:
                current = self.coordination.read_namespaced_lease(name, namespace, _request_timeout=10)
                if current.spec.holder_identity == holder:
                    current.spec.holder_identity = None
                    self.coordination.replace_namespaced_lease(name, namespace, current, _request_timeout=10)
            except ApiException:
                pass  # Expiration recovers a crashed/restarted worker.
