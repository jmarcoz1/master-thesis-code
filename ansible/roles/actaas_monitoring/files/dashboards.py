"""Git-managed dashboard definitions, rendered to Grafana ConfigMaps on deployment."""
import json

# Catalogue workstations (provisioner). Kubeapps desktops (Victoria charts) carry component=kubeapps-workstation.
WS = 'kube_pod_labels{label_app_kubernetes_io_component="workstation"}'
WS_ALL = 'kube_pod_labels{label_app_kubernetes_io_component=~"workstation|kubeapps-workstation"}'
PLATFORM = 'kube_pod_labels{label_app_kubernetes_io_part_of="actaas",label_app_kubernetes_io_component!~"workstation|kubeapps-workstation",label_app_kubernetes_io_component!=""}'
USAGE_BY = "namespace,label_app_kubernetes_io_instance,label_actaas_ide"
USAGE_LEGEND = "{{namespace}} {{label_actaas_ide}} {{label_app_kubernetes_io_instance}}"
INSTANCE = ",label_app_kubernetes_io_instance"
DS = {"type": "prometheus", "uid": "prometheus"}


def resource(metric, scope, by, extra=""):
    return f'sum by ({by}) (({metric}) * on(namespace,pod) group_left(label_actaas_ide,label_app_kubernetes_io_component{extra}) {scope})'


def dashboard(uid, title, definitions, description):
    panels = []
    for index, (name, query, unit, *legend) in enumerate(definitions):
        panels.append({"id": index + 1, "title": name, "type": "timeseries", "datasource": DS,
            "gridPos": {"x": (index % 2) * 12, "y": (index // 2) * 8, "w": 12, "h": 8},
            "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
            "targets": [{"refId": "A", "expr": query, "legendFormat": legend[0] if legend else "{{pod}}{{node}}{{deployment}}{{label_actaas_ide}}{{label_app_kubernetes_io_component}}{{phase}}{{ide}}{{result}}"}],
            "options": {"legend": {"displayMode": "list", "placement": "bottom"}}})
    return {"uid": uid, "title": title, "description": description, "schemaVersion": 39,
            "version": 1, "tags": ["actaas"], "timezone": "browser", "refresh": "15s",
            "time": {"from": "now-1h", "to": "now"}, "panels": panels}


def dashboards():
    cpu = 'rate(container_cpu_usage_seconds_total{container!="",container!="POD"}[2m])'
    memory = 'container_memory_working_set_bytes{container!="",container!="POD"}'
    return [
        dashboard("actaas-cluster", "ACTaaS - Cluster Overview", [
            ("Node CPU used", '1 - avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[2m]))', "percentunit"),
            ("Node RAM used", 'node_memory_MemTotal_bytes-node_memory_MemAvailable_bytes', "bytes"),
            ("Running Pods", 'sum(kube_pod_status_phase{phase="Running"})', "short"),
            ("Pending / Failed Pods", 'sum by(phase)(kube_pod_status_phase{phase=~"Pending|Failed"})', "short"),
            ("Pod restarts (10m)", 'sum by(namespace,pod)(increase(kube_pod_container_status_restarts_total[10m]))', "short"),
            ("Deployments unavailable", 'kube_deployment_spec_replicas-kube_deployment_status_replicas_available', "short"),
            ("PVC state", 'sum by(namespace,phase)(kube_persistentvolumeclaim_status_phase)', "short"),
            ("Filesystem used, only where kubelet reports it", 'kubelet_volume_stats_used_bytes', "bytes"),
        ], "PVC state is always available. NFS filesystem usage may be absent; capacity requests are not usage."),
        dashboard("actaas-workstations", "ACTaaS - Workstations", [
            ("Active workstations", 'sum(actaas_workstations_active)', "short"),
            ("Running by IDE", resource('kube_pod_status_phase{phase="Running"}', WS, "label_actaas_ide"), "short"),
            ("Workstations by state", resource('kube_pod_status_phase', WS, "phase"), "short"),
            ("CPU per workstation", resource(cpu, WS, "namespace,pod,label_actaas_ide"), "cores"),
            ("RAM by IDE", resource(memory, WS, "label_actaas_ide"), "bytes"),
            ("RAM per workstation", resource(memory, WS, "namespace,pod"), "bytes"),
            ("Restarts (10m)", resource('increase(kube_pod_container_status_restarts_total[10m])', WS, "namespace,pod"), "short"),
            ("Failed workstations", resource('kube_pod_status_phase{phase="Failed"}', WS, "label_actaas_ide"), "short"),
            ("Personal and shared PVC states", 'sum by(namespace,phase)(kube_persistentvolumeclaim_status_phase{persistentvolumeclaim=~"home-.*|shared-home"})', "short"),
        ], "Internal administrator view. Pod names identify workstations; username is not a custom metric label."),
        dashboard("actaas-provisioning", "ACTaaS - Provisioning", [
            ("Create attempts since process start", 'sum by(ide)(actaas_workstation_create_total)', "short"),
            ("Failed creates", 'sum by(ide)(actaas_workstation_create_failures_total)', "short"),
            ("Create success ratio (10m)", '1 - sum(rate(actaas_workstation_create_failures_total[10m])) / clamp_min(sum(rate(actaas_workstation_create_total[10m])), 0.000001)', "percentunit"),
            ("Average create duration", 'sum by(ide,result)(actaas_workstation_provision_seconds_sum)/clamp_min(sum by(ide,result)(actaas_workstation_provision_seconds_count),1)', "s"),
            ("P95 create duration (10m)", 'histogram_quantile(0.95,sum by(le,ide)(rate(actaas_workstation_provision_seconds_bucket{result="success"}[10m])))', "s"),
            ("Guacamole registration failures", 'sum by(ide)(actaas_guacamole_registration_failures_total)', "short"),
            ("Reconciliation failures", 'sum by(ide)(actaas_reconciliation_failures_total)', "short"),
            ("Delete attempts / failures", 'sum by(ide)({__name__=~"actaas_workstation_delete(_failures)?_total"})', "short"),
        ], "Counters reset on provisioner Pod restart; use increase/rate for time windows. Duration includes readiness and Guacamole registration."),
        dashboard("actaas-platform", "ACTaaS - Platform Services", [
            ("Ready Pods by service", resource('kube_pod_status_ready{condition="true"}', PLATFORM, "label_app_kubernetes_io_component"), "short"),
            ("CPU by service", resource(cpu, PLATFORM, "label_app_kubernetes_io_component"), "cores"),
            ("RAM by service", resource(memory, PLATFORM, "label_app_kubernetes_io_component"), "bytes"),
            ("Restarts (10m)", resource('increase(kube_pod_container_status_restarts_total[10m])', PLATFORM, "label_app_kubernetes_io_component"), "short"),
            ("Monitoring targets", 'up', "short"),
        ], "Kubernetes-level health for MySQL, PostgreSQL, Keycloak, Guacamole, guacd, Jenkins, OAuth2 Proxy and provisioner."),
        # Victoria López Servera's "TFM" panel (Panel/modelo.json): usage time of each IDE per student, measured as
        # CPU minutes. Here grouped by the student namespace and the actaas/ide label instead of the pod name. It includes
    # the Kubeapps desktops (namespace kubeapps-apps), told apart by their Helm release (app.kubernetes.io/instance).
        dashboard("actaas-usage", "ACTaaS - Workstation usage by student and IDE", [
            ("CPU minutes per student and IDE (24 h)", resource('increase(container_cpu_usage_seconds_total{container!="",container!="POD"}[24h]) / 60', WS_ALL, USAGE_BY, INSTANCE), "m", USAGE_LEGEND),
            ("CPU minutes per student and IDE (7 d)", resource('increase(container_cpu_usage_seconds_total{container!="",container!="POD"}[7d]) / 60', WS_ALL, USAGE_BY, INSTANCE), "m", USAGE_LEGEND),
            ("Running workstations per student and IDE", resource('kube_pod_status_phase{phase="Running"}', WS_ALL, USAGE_BY, INSTANCE), "short", USAGE_LEGEND),
            ("RAM per student and IDE", resource(memory, WS_ALL, USAGE_BY, INSTANCE), "bytes", USAGE_LEGEND),
        ], "Usage per student namespace (student-<user>) and IDE, plus Kubeapps desktops (namespace kubeapps-apps, one series per Helm release). CPU minutes reproduce the usage-time panels of the previous IDE work; they measure processing time, not session time."),
    ]


def configmaps(namespace):
    return [{"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": d["uid"], "namespace": namespace,
             "labels": {"grafana_dashboard": "1", "app.kubernetes.io/part-of": "actaas"}},
             "data": {d["uid"] + ".json": json.dumps(d)}} for d in dashboards()]
