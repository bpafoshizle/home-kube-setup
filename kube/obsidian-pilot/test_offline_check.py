"""Synthetic tests only: no SSH, sessions, mounts, devices or credentials."""
import ast
import errno
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2] / "ansible/files/check-obsidian-pilot-cortex-offline.py"
spec = importlib.util.spec_from_file_location("offline_check", SOURCE)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
runner_spec = importlib.util.spec_from_file_location("offline_runner", Path(__file__).with_name("check-offline-cortex.py"))
runner = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner)


class OfflineCheckTests(unittest.TestCase):
    def test_static_and_discovered_records_match_only_the_exact_ipv4_portal(self):
        for name in ["192.168.0.43,3260/default", "192.168.0.43,3260,1/default", "192.168.0.43,3260,-1/default"]:
            self.assertTrue(checker.is_ipv4_record(name))
        for name in ["192.168.0.43,32600/default", "192.168.0.44,3260,1/default", "fe80::1,3260,1/default"]:
            self.assertFalse(checker.is_ipv4_record(name))

    def test_zombie_without_mount_namespace_can_be_skipped(self):
        self.assertTrue(checker.exited_namespace(errno.EINVAL, "State:\tZ (zombie)\n"))

    def test_live_or_permission_denied_namespace_is_not_skipped(self):
        self.assertFalse(checker.exited_namespace(errno.EINVAL, "State:\tS (sleeping)\n"))
        self.assertFalse(checker.exited_namespace(errno.EACCES, "State:\tZ (zombie)\n"))

    def disk(self, **changes):
        return {"type": "disk", "size": 5368709120, "serial": checker.LUN_UUID,
                "fstype": "ext4", "uuid": checker.FS_UUID, "mountpoints": [None], **changes}

    def test_exact_identity_passes(self):
        checker.validate_disk(self.disk())

    def test_wrong_serial_refuses(self):
        with self.assertRaises(RuntimeError):
            checker.validate_disk(self.disk(serial="another-lun"))

    def test_wrong_uuid_refuses(self):
        with self.assertRaises(RuntimeError):
            checker.validate_disk(self.disk(uuid="another-filesystem"))

    def test_wrong_capacity_refuses(self):
        with self.assertRaises(RuntimeError):
            checker.validate_disk(self.disk(size=1024))

    def test_mount_or_partition_refuses(self):
        for change in [{"mountpoints": ["/mounted"]}, {"children": [{}]}]:
            with self.assertRaises(RuntimeError):
                checker.validate_disk(self.disk(**change))

    def test_uncorrected_errors_do_not_become_a_clean_result(self):
        result = subprocess.CompletedProcess([], 4, "Pass 1: Checking\nPRIVATE-FILENAME", "Warning: skipping journal recovery")
        value = checker.summarize_check(result)
        self.assertEqual(value["exitCode"], 4)
        self.assertTrue(value["uncorrectedErrorsFlag"])
        self.assertTrue(value["journalReplaySkipped"])
        self.assertEqual(value["passesObserved"], [1])
        self.assertNotIn("PRIVATE-FILENAME", str(value))

    def test_operational_error_classified_without_raw_output(self):
        result = subprocess.CompletedProcess([], 8, "private path", "Input/output error")
        value = checker.summarize_check(result)
        self.assertTrue(value["operationalErrorFlag"])
        self.assertTrue(value["ioErrorMentioned"])
        self.assertNotIn("private path", str(value))

    def test_subprocess_failure_does_not_include_raw_diagnostics(self):
        with patch.object(checker.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "PRIVATE", "PRIVATE")):
            with self.assertRaisesRegex(RuntimeError, "^OFFLINE_CHECK_REFUSED$"):
                checker.run(["synthetic-command"])

    def test_source_contains_only_readonly_fsck_and_no_mount_or_format_commands(self):
        tree = ast.parse(SOURCE.read_text())
        commands = []
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "run" or not call.args:
                continue
            if isinstance(call.args[0], ast.List):
                commands.append([x.value for x in call.args[0].elts if isinstance(x, ast.Constant)])
        self.assertIn(["e2fsck", "-f", "-n"], commands)
        self.assertTrue(all(c[0] not in ["mount", "mkfs", "mkfs.ext4", "fsck", "reboot"] for c in commands))
        self.assertEqual([c for c in commands if c[0] == "e2fsck"], [["e2fsck", "-f", "-n"]])
        deletes = [c for c in commands if "delete" in c]
        self.assertEqual(deletes, [["iscsiadm", "-m", "node", "-T", "-p", "--op", "delete"]])


class ClusterPreflightTests(unittest.TestCase):
    def resources(self, **changes):
        values = {
            "deployment": {"spec": {"replicas": 0, "template": {"spec": {
                "nodeSelector": {"kubernetes.io/hostname": "bletchley002"},
                "schedulingGates": [{"name": "home-kube/manual-owner-release"}]}}}},
            "pods": {"items": []},
            "pvc": {"status": {"phase": "Bound"}, "spec": {"volumeName": "obsidian-pilot-cortex"}},
            "pv": {"spec": {"persistentVolumeReclaimPolicy": "Retain", "iscsi": {
                "targetPortal": "192.168.0.43:3260", "lun": 1, "fsType": "ext4", "iqn": checker.TARGET}}},
            "node": {"metadata": {}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}},
        }
        values.update(changes)
        return values

    def check(self, values):
        def api(*args):
            return values[args[args.index("get") + 1]]
        with patch.object(runner, "api", side_effect=api):
            runner.cluster_idle()

    def test_zero_replicas_and_exact_bindings_pass(self):
        self.check(self.resources())

    def test_running_deployment_refuses_before_login(self):
        values = self.resources()
        values["deployment"]["spec"]["replicas"] = 1
        with self.assertRaises(AssertionError):
            self.check(values)

    def test_other_active_consumer_refuses(self):
        values = self.resources(pods={"items": [{"spec": {"volumes": [{"persistentVolumeClaim": {"claimName": "cortex-state"}}]},
                                              "status": {"phase": "Running"}}]})
        with self.assertRaises(AssertionError):
            self.check(values)

    def test_changed_target_refuses(self):
        values = self.resources()
        values["pv"]["spec"]["iscsi"]["iqn"] = "another-target"
        with self.assertRaises(AssertionError):
            self.check(values)

    def test_unhealthy_worker_refuses(self):
        values = self.resources()
        values["node"]["status"]["conditions"][0]["status"] = "False"
        with self.assertRaises(AssertionError):
            self.check(values)

    def test_missing_explicit_flag_refuses_without_cluster_access(self):
        with patch.object(runner.sys, "argv", ["runner"]), patch.object(runner, "cluster_idle") as access:
            with self.assertRaises(RuntimeError):
                runner.main()
            access.assert_not_called()


if __name__ == "__main__":
    unittest.main()
