"""Operator entry point, executed inside the existing catalogue pod via kubectl."""
import argparse
import json
import logging

from runtime import build_controller, namespace


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("create", "delete", "get", "reconcile"))
    parser.add_argument("user", nargs="?")
    parser.add_argument("ide", nargs="?")
    parser.add_argument("--namespace")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    controller = build_controller()
    if args.user and args.ide:
        target = namespace(args.user)
        if args.namespace and args.namespace != target:
            parser.error("Namespace must match student-<username>")
        if args.action == "get":
            result = controller.get_workstation(args.user, args.ide, target)
        else:
            result = controller.operate(args.action, args.user, args.ide, target)
        print(json.dumps(result))
        return int(result["status"] == "ERROR")
    if args.action != "reconcile" or args.user or args.ide:
        parser.error("User and IDE are required except for global reconciliation")
    scopes = controller.k8s.tenant_namespaces()
    failed = False
    with controller.guacamole() as guac:
        connections = list(guac.list_connections().values())
    for scope in sorted(scopes):
        pairs = controller.k8s.inventory(scope)
        for connection in connections:
            for ide in controller.catalogue:
                suffix = "-" + ide
                if connection["name"].endswith(suffix):
                    user = connection["name"][:-len(suffix)]
                    if namespace(user) == scope:
                        pairs.add((user, ide))
        for user, ide in sorted(pairs):
            result = controller.reconcile_workstation(user, ide, scope)
            print(json.dumps(result))
            failed |= result["status"] == "ERROR"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
