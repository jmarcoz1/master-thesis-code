"""One generic lifecycle for all six catalogue entries."""
import json
import logging
import re
import time
import uuid
from contextlib import contextmanager

from .guacamole import GuacamoleError
from .metrics import record
from .tenancy import namespace as tenant_namespace, shared_writers

logger = logging.getLogger("actaas.lifecycle")


class Controller:
    def __init__(self, catalogue, kubernetes, helm, guacamole_factory, gitea=None):
        self.catalogue, self.k8s, self.helm, self.guacamole = catalogue, kubernetes, helm, guacamole_factory
        self.gitea = gitea

    def exam_repositories(self, user):
        """exam-ci: Gitea account and exam repositories of the student. Best effort: never blocks a workstation."""
        if not self.gitea or user in shared_writers():
            # Las cuentas de profesorado (SHARED_WRITERS) no reciben repositorios de examen.
            return None
        try:
            return self.gitea.ensure_student(user)
        except Exception as error:
            logger.warning(json.dumps({"event": "gitea", "user": user, "result": "ERROR",
                                       "error": str(error) if isinstance(error, RuntimeError) else type(error).__name__}))
            return {"error": str(error) if isinstance(error, RuntimeError) else type(error).__name__}

    def validate(self, user, ide):
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", user) or user.endswith("-") or ide not in self.catalogue:
            raise ValueError("Invalid user or catalogue IDE")

    def base(self, user, ide, namespace):
        return {"user": user, "username": user, "ide": ide, "namespace": namespace,
                "pvc": "home-" + user, "workstation": "workstation-" + user + "-" + ide,
                "guacamoleConnection": user + "-" + ide, "guacamoleIdentifier": None,
                "kubernetes": "UNKNOWN", "guacamole": "UNKNOWN", "status": "PENDING", "phase": "PENDING"}

    def inspect(self, user, ide, namespace):
        self.validate(user, ide)
        state = self.base(user, ide, namespace)
        previous = self.k8s.read_state(user, ide, namespace)
        if previous:
            state.update(previous)
        deployment = self.k8s.deployment(state["workstation"], namespace, user)
        port = self.catalogue[ide]["remote"]["port"]
        ready = self.k8s.ready(state["workstation"], namespace, user, port) if deployment else False
        state["kubernetes"] = "RUNNING" if ready else "WAITING" if deployment else "MISSING"
        hostname = f'{state["workstation"]}.{namespace}.svc.cluster.local'
        with self.guacamole() as guac:
            connection = guac.get_connection(state["guacamoleConnection"], hostname)
            assigned = bool(connection and guac.has_permission(user, connection["identifier"]))
            state["guacamole"] = "PRESENT" if assigned else "UNASSIGNED" if connection else "MISSING"
            state["guacamoleIdentifier"] = connection["identifier"] if connection else None
        release_ready = self.helm.deployed(user + "-" + ide, namespace) if deployment else False
        if ready and assigned and release_ready and state["status"] not in ("DELETING",):
            state.update(status="RUNNING", phase="RUNNING")
            state.pop("error", None)
        elif not deployment and state["phase"] == "STOPPED":
            state.update(status="STOPPED", phase="STOPPED")
        elif not deployment and not connection and state["status"] not in ("ERROR", "DELETING"):
            state.update(status="ABSENT", phase="ABSENT")
        elif state["status"] in ("RUNNING", "ABSENT", "PENDING"):
            state.update(status="ERROR", phase="RECONCILING", error="Workstation lifecycle is inconsistent")
        return state

    def operate(self, action, user, ide, namespace, request_id=None):
        self.validate(user, ide)
        if action not in {"create", "delete", "reconcile", "restart", "delete-deployment"}:
            raise ValueError("Invalid workstation action")
        if namespace != tenant_namespace(user):
            raise ValueError("Tenant namespace mismatch")
        requested_action = action
        guacamole_failed = False
        state, started = self.base(user, ide, namespace), time.monotonic()
        state["requestId"] = request_id or str(uuid.uuid4())

        def phase(value):
            state.update(status=value, phase=value)
            self.k8s.save_state(state)
            logger.info(json.dumps({"event": action, "request_id": state["requestId"], "user": user,
                "ide": ide, "phase": value, "result": "IN_PROGRESS", "duration_ms": round((time.monotonic()-started)*1000)}))

        def failure(error):
            nonlocal guacamole_failed
            state["status"] = "ERROR"
            if isinstance(error, GuacamoleError):
                state["guacamole"] = "ERROR"
                guacamole_failed = state["phase"] == "REGISTERING_GUACAMOLE"
            state["error"] = str(error) if isinstance(error, (RuntimeError, ValueError)) else type(error).__name__

        @contextmanager
        def persist_failure():
            try:
                yield
            except Exception as error:
                failure(error)
                try:
                    check()
                    self.k8s.save_state(state)
                except Exception:
                    logger.error("Lifecycle status could not be persisted")
                raise

        try:
            if action in {"create", "reconcile"}:
                self.k8s.ensure_namespace(user, namespace)
                repositories = self.exam_repositories(user)
                if repositories is not None:
                    state["gitea"] = repositories
            with self.k8s.lock(user, namespace) as check, persist_failure():
                name, release = state["workstation"], user + "-" + ide
                hostname = f"{name}.{namespace}.svc.cluster.local"
                # Check ownership before any destructive or adoption operation.
                deployment = self.k8s.deployment(name, namespace, user)
                self.k8s.service(name, namespace, user)
                previous = self.k8s.read_state(user, ide, namespace)
                if action == "reconcile" and previous and previous["phase"] == "DELETING":
                    action = "delete"
                if action == "reconcile" and previous and previous["phase"] == "DELETING_DEPLOYMENT":
                    action = "delete-deployment"
                if action == "reconcile" and not deployment and previous and previous["phase"] == "STOPPED":
                    state.update(status="STOPPED", phase="STOPPED", kubernetes="MISSING", retained_pvc="home-" + user)
                elif action == "delete" or (action == "reconcile" and not deployment):
                    phase("DELETING")
                    with self.guacamole() as guac:
                        guac.delete_connection(release, hostname)
                    state["guacamole"] = "MISSING"
                    check()
                    self.helm.delete(release, namespace)
                    self.k8s.wait_deleted(name, namespace, user)
                    state.update(status="ABSENT", phase="ABSENT", kubernetes="MISSING", retained_pvc="home-" + user)
                elif action == "delete-deployment":
                    phase("DELETING_DEPLOYMENT")
                    check()
                    self.k8s.delete_deployment(name, namespace, user)
                    self.k8s.wait_deployment_deleted(name, namespace, user)
                    state.update(status="STOPPED", phase="STOPPED", kubernetes="MISSING",
                                 retained_pvc="home-" + user)
                elif action == "restart":
                    if not deployment:
                        raise RuntimeError("Cannot restart an absent workstation")
                    phase("RESTARTING")
                    check()
                    self.k8s.restart(name, namespace, user)
                    self.k8s.wait_ready(name, namespace, user, self.catalogue[ide]["remote"]["port"])
                    # Deployment patch only: no credentials, Guacamole or Helm.
                    state.update(status="RUNNING", phase="RUNNING", kubernetes="RUNNING")
                else:
                    if action == "create":
                        phase("DEPLOYING")
                        self.k8s.ensure_storage(user, namespace)
                        # A healthy existing release is reused, without another Helm revision.
                        if not (deployment and self.helm.deployed(release, namespace) and
                                self.k8s.ready(name, namespace, user, self.catalogue[ide]["remote"]["port"])):
                            check()
                            self.helm.deploy(user, ide, namespace, self.catalogue[ide])
                    elif not self.helm.deployed(release, namespace):
                        raise RuntimeError("Deployment lacks a deployed Helm release; use create to repair")
                    state["kubernetes"] = "WAITING"
                    phase("WAITING_FOR_WORKSTATION")
                    host, port = self.k8s.wait_ready(name, namespace, user, self.catalogue[ide]["remote"]["port"])
                    state["kubernetes"] = "RUNNING"
                    check()
                    phase("REGISTERING_GUACAMOLE")
                    parameters = {"hostname": host, "port": str(port), "username": "root",
                        "password": self.k8s.credential(namespace), **self.catalogue[ide]["remote"].get("parameters", {})}
                    with self.guacamole() as guac:
                        identifier = guac.create_connection(release, parameters)
                        check()
                        guac.assign_connection(user, identifier)
                    state.update(status="RUNNING", phase="RUNNING", guacamole="PRESENT", guacamoleIdentifier=identifier)
                check()
                self.k8s.save_state(state)
        except Exception as error:
            # Keep the failed phase and running workload for later reconciliation.
            failure(error)
        state["duration_ms"] = round((time.monotonic() - started) * 1000)
        record(requested_action, ide, state["status"] == "ERROR", time.monotonic() - started, guacamole_failed)
        logger.info(json.dumps({"event": action, "request_id": state["requestId"], "user": user, "ide": ide,
                               "phase": state["phase"], "result": state["status"], "duration_ms": state["duration_ms"]}))
        return state

    def create_workstation(self, user, ide, namespace, request_id=None):
        return self.operate("create", user, ide, namespace, request_id)

    def delete_workstation(self, user, ide, namespace, request_id=None):
        return self.operate("delete", user, ide, namespace, request_id)

    def reconcile_workstation(self, user, ide, namespace, request_id=None):
        return self.operate("reconcile", user, ide, namespace, request_id)

    def get_workstation(self, user, ide, namespace):
        try:
            return self.inspect(user, ide, namespace)
        except Exception as error:
            state = self.k8s.read_state(user, ide, namespace) or self.base(user, ide, namespace)
            state.update(status="ERROR", error=str(error) if isinstance(error, RuntimeError) else type(error).__name__)
            return state

    def list_workstations(self, user, namespace):
        return [self.get_workstation(user, ide, namespace) for ide in self.catalogue]
