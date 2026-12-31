import copy
import datetime as dt
import importlib.util
import json
import shlex
from unittest.mock import MagicMock
from pathlib import Path
import unittest
from unittest.mock import patch

script = Path(__file__).with_name("weekly-backup.py")
spec = importlib.util.spec_from_file_location("weekly", script)
weekly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(weekly)


class StopEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.when = dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc)
        self.running = {
            "metadata": {"uid": "fresh"},
            "spec": {"nodeName": "worker"},
            "status": {"containerStatuses": [
                {"name": name, "containerID": name + "-id", "restartCount": 0, "ready": True,
                 "state": {"running": {}}} for name in ("livesync", "cortex")]},
        }
        self.stopped = copy.deepcopy(self.running)
        for container in self.stopped["status"]["containerStatuses"]:
            container["state"] = {"terminated": {"exitCode": 0, "containerID": container["containerID"],
                                                 "finishedAt": self.when.isoformat()}}

    def check(self, stopped):
        return weekly.exact_exits(stopped, self.running, weekly.APPS, self.when)

    def test_actual_current_clean_exits_required(self):
        self.assertEqual(self.check(self.stopped), {"livesync": 0, "cortex": 0})
        self.assertIsNone(self.check(self.running))
        old_state = copy.deepcopy(self.running)
        old_state["status"]["containerStatuses"][0]["lastState"] = self.stopped["status"]["containerStatuses"][0]["state"]
        self.assertIsNone(self.check(old_state))

    def test_wrong_uid_or_worker_refuses(self):
        for parent, name in [("metadata", "uid"), ("spec", "nodeName")]:
            with self.subTest(name=name):
                obj = copy.deepcopy(self.stopped)
                obj[parent][name] = "other"
                with self.assertRaises(RuntimeError):
                    self.check(obj)

    def test_failed_signaled_stale_or_replaced_container_refuses(self):
        for name, value in [("exitCode", 1), ("signal", 9), ("containerID", "different"),
                            ("finishedAt", "2026-12-26T23:59:59Z")]:
            with self.subTest(name=name):
                obj = copy.deepcopy(self.stopped)
                obj["status"]["containerStatuses"][0]["state"]["terminated"][name] = value
                with self.assertRaises(RuntimeError):
                    self.check(obj)

    def test_held_original_is_rejected_before_api_or_ssh_access(self):
        with patch.object(weekly, "command") as command:
            with self.assertRaises(RuntimeError):
                weekly.WeeklyBackup({"namespace": "obsidian-pilot", "deployment": "obsidian-pilot",
                                     "vault": "obsidian-pilot", "keySecret": "recovery-capture-key"})
            command.assert_not_called()

    def test_scale_is_armed_by_running_watch_and_requires_termination_update(self):
        for event_type in ("MODIFIED", "DELETED"):
            with self.subTest(event_type=event_type):
                target = weekly.WeeklyBackup({
                    "namespace": "obsidian-weekly-fixture", "deployment": "obsidian-weekly-fixture",
                    "vault": "obsidian-weekly-fixture", "context": "fixture", "keySecret": "weekly-key",
                    "node": "worker", "workers": {"worker": "fixture"},
                })
                self.running["metadata"]["name"] = "fresh-pod"
                final = copy.deepcopy(self.stopped)
                final["metadata"]["deletionTimestamp"] = self.when.isoformat()
                child = MagicMock()
                child.poll.return_value = None
                target.read_lease = MagicMock()
                target.deployment = MagicMock()
                target.consumers = MagicMock()
                watch = None

                def start_watch(args, stdout, stderr):
                    nonlocal watch
                    watch = stdout
                    watch.write(json.dumps({"type": "ADDED", "object": self.running}).encode())
                    watch.flush()
                    return child

                def scale(*args):
                    self.assertIsNotNone(watch)
                    watch.write(json.dumps({"type": event_type, "object": final}).encode())
                    watch.flush()

                with patch.object(weekly.subprocess, "Popen", side_effect=start_watch), \
                     patch.object(weekly, "now", return_value=self.when), patch.object(target, "patch", side_effect=scale):
                    if event_type == "DELETED":
                        with self.assertRaises(RuntimeError):
                            target.stop(self.running)
                    else:
                        self.assertEqual(target.stop(self.running)["actualContainerExitsObserved"],
                                         {"livesync": 0, "cortex": 0})


class BlockMaintenanceTests(unittest.TestCase):
    def test_pod_worker_probe_checks_exact_exit_and_cleans_up_on_refusal(self):
        backup = weekly.WeeklyBackup({
            "namespace": "obsidian-weekly-fixture", "deployment": "obsidian-weekly-fixture",
            "vault": "obsidian-weekly-fixture", "context": "in-cluster", "keySecret": "weekly-key",
            "node": "worker", "workers": {"worker": "worker"},
            "kubernetesProbeImage": "example.com/probe@sha256:" + "1" * 64,
        })
        created = {"metadata": {"uid": "new", "name": "probe"}, "spec": {"nodeName": "worker"}}
        failed = {**created, "status": {"phase": "Failed", "containerStatuses": [
            {"name": "check", "restartCount": 0, "state": {"terminated": {"exitCode": 1}}},
        ]}}
        with patch.object(backup, "create", return_value=created) as create, \
             patch.object(backup, "get", return_value=failed), \
             patch.object(backup, "clean_up_pod") as cleanup, patch.object(backup, "call") as call:
            with self.assertRaises(RuntimeError):
                backup.probe_pod("worker", {"node": "worker"}, "CODE")
            cleanup.assert_called_once_with(created)
            call.assert_not_called()
        pod = create.call_args.args[2]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertNotIn("volumes", pod)
        self.assertEqual(pod["nodeName"], "worker")

    def test_api_defaulted_http1_readiness_probe_matches_template(self):
        name = "readinessProbe"
        template = {name: {"httpGet": {"path": "/healthz", "port": 8000}}}
        pod = copy.deepcopy(template)
        pod[name]["httpGet"]["protocol"] = "HTTP1"
        self.assertEqual(weekly.normalized_probe(pod, name), weekly.normalized_probe(template, name))
        pod[name]["httpGet"]["protocol"] = "HTTP2"
        self.assertNotEqual(weekly.normalized_probe(pod, name), weekly.normalized_probe(template, name))

    def test_worker_check_probes_every_node_using_its_configured_ssh_host(self):
        workers = {"worker-one": "ubuntu@host-a", "worker-two": "ubuntu@host-b"}
        backup = weekly.WeeklyBackup({
            "namespace": "obsidian-weekly-fixture", "deployment": "obsidian-weekly-fixture",
            "vault": "obsidian-weekly-fixture", "context": "fixture", "keySecret": "weekly-key",
            "node": "worker-one", "workers": workers,
        })
        backup.block = {}
        backup.nfs = {}
        backup.initial_bindings = {role: ({}, {"metadata": {"name": role}}) for role in weekly.SOURCES}
        conditions = [{"type": key, "status": value} for key, value in {
            "Ready": "True", "DiskPressure": "False", "MemoryPressure": "False", "PIDPressure": "False",
        }.items()]
        backup.get = MagicMock(return_value={"items": [
            {"metadata": {"name": name, "labels": {"kubernetes.io/arch": "arm64"}},
             "spec": {}, "status": {"conditions": conditions}} for name in workers
        ]})

        def probe(args, payload, timeout):
            node = json.loads(shlex.split(args[-1])[-1])["node"]
            self.assertEqual(args[-2], workers[node])
            return json.dumps({"node": node, "idle": True})

        with patch.object(weekly, "command", side_effect=probe) as command:
            self.assertEqual(set(backup.worker_check()), workers.keys())
            self.assertEqual(command.call_count, len(workers))

    def test_both_block_bindings_are_checked_before_changing_either_mount_policy(self):
        backup = weekly.WeeklyBackup({
            "namespace": "obsidian-weekly-fixture", "deployment": "obsidian-weekly-fixture",
            "vault": "obsidian-weekly-fixture", "context": "fixture", "keySecret": "weekly-key",
            "node": "worker", "workers": {"worker": "fixture"},
        })
        backup.block = {"sync": {}, "cortex": {}}
        backup.initial_bindings = {
            role: ({}, {"metadata": {"name": role}, "spec": {"mountOptions": weekly.NORMAL}})
            for role in backup.block
        }
        changed = copy.deepcopy(backup.initial_bindings)
        changed["cortex"][1]["spec"]["mountOptions"] = ["unexpected"]
        with patch.object(backup, "bindings", side_effect=[changed, backup.initial_bindings]), \
             patch.object(backup, "read_lease"), patch.object(backup, "patch") as apply:
            with self.assertRaises(RuntimeError):
                backup.set_block_options(weekly.NORMAL, weekly.READ_ONLY)
            apply.assert_not_called()
            backup.set_block_options(weekly.NORMAL, weekly.READ_ONLY)
        self.assertEqual([call.args[1]["metadata"]["name"] for call in apply.call_args_list], ["sync", "cortex"])


if __name__ == "__main__":
    unittest.main()
