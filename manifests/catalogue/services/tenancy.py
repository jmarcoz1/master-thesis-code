"""Server-side tenant names and verified teachers-group authorization."""
import json
import os
import re


def validate_user(user):
    if not isinstance(user, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", user) or user.endswith("-"):
        raise ValueError("Invalid tenant identity")
    return user


def shared_writers():
    """Usuarios (profesorado) cuya estación monta /shared_home con escritura; el resto, solo lectura."""
    return {u.strip() for u in os.getenv("SHARED_WRITERS", "").split(",") if u.strip()}


def namespace(user):
    validate_user(user)
    expected = "student-" + user
    mapped = json.loads(os.getenv("USER_NAMESPACES", "{}")).get(user, expected)
    if mapped != expected:
        raise ValueError("Tenant namespace must be student-<username>; shared namespaces are forbidden")
    return expected


def network_policies(scope):
    """NFS is mounted by CSI on the host, never directly from the student pod."""
    def policy(name, spec):
        return {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
                "metadata": {"name": name, "namespace": scope, "labels": {"app.kubernetes.io/part-of": "actaas"}},
                "spec": {"podSelector": {}, "ingress": [], "egress": [], **spec}}
    return [
        policy("actaas-default-deny", {"policyTypes": ["Ingress", "Egress"]}),
        policy("actaas-rdp-from-guacd", {"policyTypes": ["Ingress"], "ingress": [{
            "from": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "default"}},
                      "podSelector": {"matchLabels": {"app": "guacd"}}}],
            "ports": [{"protocol": "TCP", "port": 3389}]}]}),
        policy("actaas-dns", {"policyTypes": ["Egress"], "egress": [{
            "to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}],
            "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]}]}),
        # IDE extensions, pip/npm and documentation: HTTP(S) to the Internet only.
        # Private ranges (pods, Services, nodes) and the platform public IP stay denied.
        policy("actaas-web-egress", {"policyTypes": ["Egress"], "egress": [{
            "to": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": [
                "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
                "100.64.0.0/10", "127.0.0.0/8", "158.42.104.51/32"]}}],
            "ports": [{"protocol": "TCP", "port": 80}, {"protocol": "TCP", "port": 443}]}]}),
        # exam-ci: clone and push exam repositories to the internal Gitea (HTTP :3000, namespace git).
        policy("actaas-gitea-egress", {"policyTypes": ["Egress"], "egress": [{
            "to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "git"}},
                    "podSelector": {"matchLabels": {"app": "gitea"}}}],
            "ports": [{"protocol": "TCP", "port": 3000}]}]})]
