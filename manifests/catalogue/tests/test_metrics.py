"""Check failed operations and independent worker/CLI aggregation."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from prometheus_client import REGISTRY
import test_lifecycle


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.lifecycle = test_lifecycle.LifecycleTests()
        self.lifecycle.setUp()
        self.guac = self.lifecycle.guac
        self.operation = self.lifecycle.operation
    def test_failure_counts_once_and_preserves_recovery(self):
        before = REGISTRY.get_sample_value("actaas_workstation_create_failures_total", {"ide": "vscode"})
        guac_before = REGISTRY.get_sample_value("actaas_guacamole_registration_failures_total", {"ide": "vscode"})
        self.guac.fail = True
        self.assertEqual(self.operation("create")["status"], "ERROR")
        self.assertEqual(REGISTRY.get_sample_value("actaas_workstation_create_failures_total", {"ide": "vscode"}), before + 1)
        self.assertEqual(REGISTRY.get_sample_value("actaas_guacamole_registration_failures_total", {"ide": "vscode"}), guac_before + 1)
        self.guac.fail = False
        self.assertEqual(self.operation("reconcile")["status"], "RUNNING")

    def test_independent_processes_aggregate(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": directory,
                   "PYTHONPATH": str(Path(__file__).parents[1])}
            for _ in range(2):
                subprocess.run([sys.executable, "-c", "from services.metrics import record; record('create','vscode',False,2)"], env=env, check=True)
            result = subprocess.check_output([sys.executable, "-c", "from prometheus_client import CollectorRegistry,generate_latest,multiprocess; r=CollectorRegistry(); multiprocess.MultiProcessCollector(r); print(generate_latest(r).decode())"], env=env, text=True)
            self.assertIn('actaas_workstation_create_total{ide="vscode"} 2.0', result)
            self.assertIn('actaas_workstation_provision_seconds_sum{ide="vscode",result="success"} 4.0', result)
            self.assertNotIn('username=', result)
            self.assertNotIn('request_id=', result)
