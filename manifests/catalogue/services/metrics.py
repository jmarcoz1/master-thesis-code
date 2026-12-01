"""Bounded lifecycle metrics, shared by Gunicorn workers and the operator CLI."""
import os

from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, multiprocess
from prometheus_client.core import GaugeMetricFamily

CREATE = Counter("actaas_workstation_create_total", "Completed create attempts", ["ide"])
CREATE_FAILURE = Counter("actaas_workstation_create_failures_total", "Failed create attempts", ["ide"])
DELETE = Counter("actaas_workstation_delete_total", "Completed delete attempts", ["ide"])
DELETE_FAILURE = Counter("actaas_workstation_delete_failures_total", "Failed delete attempts", ["ide"])
RECONCILE = Counter("actaas_reconciliation_total", "Completed reconciliation attempts", ["ide"])
RECONCILE_FAILURE = Counter("actaas_reconciliation_failures_total", "Failed reconciliation attempts", ["ide"])
RESTART = Counter("actaas_workstation_restart_total", "Completed restart attempts", ["ide"])
RESTART_FAILURE = Counter("actaas_workstation_restart_failures_total", "Failed restart attempts", ["ide"])
GUAC_FAILURE = Counter("actaas_guacamole_registration_failures_total", "Failed Guacamole registrations", ["ide"])
DURATION = Histogram("actaas_workstation_provision_seconds", "Create duration including readiness and registration",
                     ["ide", "result"], buckets=(1, 5, 10, 30, 60, 120, 240, 600, 1200))
for ide in ("codeblocks", "vscode", "spyder", "jupyter", "bluej", "eclipse", "geany"):
    for counter in (CREATE, CREATE_FAILURE, DELETE, DELETE_FAILURE, RECONCILE, RECONCILE_FAILURE, RESTART, RESTART_FAILURE, GUAC_FAILURE):
        counter.labels(ide)
    for result in ("success", "failure"):
        DURATION.labels(ide, result)


def record(action, ide, failed, seconds, guacamole_failed=False):
    counters = {"create": (CREATE, CREATE_FAILURE), "delete": (DELETE, DELETE_FAILURE),
                "reconcile": (RECONCILE, RECONCILE_FAILURE), "restart": (RESTART, RESTART_FAILURE),
                "delete-deployment": (DELETE, DELETE_FAILURE)}
    total, failures = counters[action]
    total.labels(ide).inc()
    if failed:
        failures.labels(ide).inc()
    if action == "create":
        DURATION.labels(ide, "failure" if failed else "success").observe(seconds)
    if guacamole_failed:
        GUAC_FAILURE.labels(ide).inc()


def exposition(kubernetes, scopes, catalogue):
    registry = CollectorRegistry()
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        multiprocess.MultiProcessCollector(registry)
    else:
        for metric in (CREATE, CREATE_FAILURE, DELETE, DELETE_FAILURE, RECONCILE,
                       RECONCILE_FAILURE, RESTART, RESTART_FAILURE, GUAC_FAILURE, DURATION):
            registry.register(metric)
    # Derive the gauge from current Deployments, never from process-local counters.
    active = GaugeMetricFamily("actaas_workstations_active", "Available workstation replicas", labels=["ide"])
    counts = dict.fromkeys(catalogue, 0)
    for scope in sorted(set(scopes)):
        deployments = kubernetes.apps.list_namespaced_deployment(scope,
            label_selector="app.kubernetes.io/component=workstation", _request_timeout=15).items
        for deployment in deployments:
            ide = (deployment.metadata.labels or {}).get("actaas/ide")
            if ide in counts:
                counts[ide] += deployment.status.available_replicas or 0
    for ide, count in counts.items():
        active.add_metric([ide], count)
    class ActiveCollector:
        def collect(self):
            yield active
    registry.register(ActiveCollector())
    return generate_latest(registry)
