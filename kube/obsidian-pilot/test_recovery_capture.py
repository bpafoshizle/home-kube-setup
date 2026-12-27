"""Synthetic orchestration policy tests; never create resources or read credentials."""
import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name("capture-recovery.py")
spec = importlib.util.spec_from_file_location("recovery_capture", SOURCE)
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class RecoveryCaptureTests(unittest.TestCase):
    def test_preparation_resume_cannot_accept_a_mount_armed_or_foreign_transaction(self):
        lease = {"metadata": {"uid": "expected", "annotations": {"home-kube/recovery-phase": "preparation"}},
                 "spec": {"holderIdentity": "transaction"}}
        capture.preparation_resumable(lease, "transaction", "expected")
        with self.assertRaises(RuntimeError):
            capture.preparation_resumable(lease, "foreign", "expected")
        lease["metadata"]["annotations"]["home-kube/recovery-phase"] = "source-mount-armed"
        with self.assertRaises(RuntimeError):
            capture.preparation_resumable(lease, "transaction", "expected")

    def test_api_default_false_readonly_omission_is_handled(self):
        capture.source_pv_unarmed({"spec": {"mountOptions": capture.NORMAL_OPTIONS, "iscsi": {}}})
        capture.source_pv_unarmed({"spec": {"mountOptions": capture.NORMAL_OPTIONS, "iscsi": {"readOnly": False}}})
        with self.assertRaises(RuntimeError):
            capture.source_pv_unarmed({"spec": {"mountOptions": capture.NORMAL_OPTIONS, "iscsi": {"readOnly": True}}})

    def test_sources_are_readonly_gated_same_worker_and_no_token(self):
        manifest = capture.job_manifest("synthetic-job", "synthetic-plan")
        job = manifest["spec"]
        pod = job["template"]["spec"]
        self.assertEqual(job["backoffLimit"], 0)
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertEqual(pod["nodeSelector"]["kubernetes.io/hostname"], "bletchley002")
        self.assertEqual(pod["schedulingGates"], [{"name": "home-kube/manual-owner-release"}])
        self.assertNotIn("fsGroup", pod["securityContext"])
        volumes = {v["name"]: v for v in pod["volumes"]}
        for name in ["vault", "sync", "cortex"]:
            self.assertTrue(volumes[name]["persistentVolumeClaim"]["readOnly"])
        self.assertEqual(volumes["workspace"]["emptyDir"]["medium"], "Memory")
        for container in pod["initContainers"] + pod["containers"]:
            self.assertIn("@sha256:", container["image"])
            for mount in container["volumeMounts"]:
                if mount["name"] in ["vault", "sync", "cortex"]:
                    self.assertTrue(mount["readOnly"])
        self.assertEqual(pod["containers"][0]["securityContext"]["capabilities"], {"drop": ["ALL"]})
        self.assertEqual(pod["securityContext"]["supplementalGroups"], [0])
        self.assertEqual(volumes["key"]["secret"]["defaultMode"], 0o440)

    def test_holding_mount_policy_includes_noload_and_ro(self):
        self.assertEqual(set(capture.HOLD_OPTIONS), {"ro", "noload", "nosuid", "nodev", "noexec"})
        self.assertNotIn("rw", capture.HOLD_OPTIONS)

    def test_client_keeps_tls_verification_and_uses_stdin_for_private_payloads(self):
        calls = []
        def run(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 0, '{"kind":"Secret"}', "")
        payload = {"kind": "Secret", "data": {"key": "synthetic-private-value"}}
        with patch.object(capture.subprocess, "run", side_effect=run):
            capture.Client(True).create(payload)
        for args, kwargs in calls:
            self.assertNotIn("--insecure-skip-tls-verify", args)
            self.assertIn("--tls-server-name=192.168.0.84", args)
            self.assertNotIn("synthetic-private-value", str(args))
            self.assertEqual(json.loads(kwargs["input"]), payload)

    def test_private_key_creation_never_overwrites_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key.bin"
            capture.exclusive_private_file(path, b"synthetic-key")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                capture.exclusive_private_file(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"synthetic-key")

    def test_existing_secret_mismatch_refuses_without_rotation(self):
        existing = {"immutable": True, "data": {"key.bin": base64.b64encode(b"old-key").decode()},
                    "metadata": {"labels": {"app.kubernetes.io/part-of": capture.NAMESPACE}}}
        client = types.SimpleNamespace(call=lambda *args: json.dumps(existing),
                                       create=lambda value: self.fail("Secret must not rotate"))
        with self.assertRaises(RuntimeError):
            capture.scoped_secret(client, "synthetic", {"key.bin": b"new-key"})

    def held_resources(self, consumer=None):
        resources = {
            "deployment": {"spec": {"replicas": 0, "template": {"spec": {"schedulingGates": [
                {"name": "home-kube/manual-owner-release"}]}}}},
            "pods": {"items": []},
            "node": {"metadata": {}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}},
        }
        if consumer:
            resources["pods"]["items"].append({"metadata": {"uid": consumer}, "spec": {"volumes": [
                {"persistentVolumeClaim": {"claimName": "cortex-state"}}]}, "status": {"phase": "Running"}})
        return resources

    def held_client(self, resources):
        return types.SimpleNamespace(get=lambda *args: resources[args[args.index("get") + 1]])

    def test_only_exact_capture_candidate_may_consume_sources(self):
        client = self.held_client(self.held_resources("approved-candidate"))
        capture.application_held(client, "approved-candidate")
        with self.assertRaises(RuntimeError):
            capture.application_held(client, "other-uid")

    def test_application_or_unhealthy_worker_blocks_capture(self):
        resources = self.held_resources()
        resources["deployment"]["spec"]["replicas"] = 1
        with self.assertRaises(RuntimeError):
            capture.application_held(self.held_client(resources))
        resources = self.held_resources()
        resources["node"]["status"]["conditions"][0]["status"] = "False"
        with self.assertRaises(RuntimeError):
            capture.application_held(self.held_client(resources))

    def test_uid_precondition_is_sent_for_resource_deletion(self):
        calls = []
        client = capture.Client()
        client.call = lambda *args, **kwargs: calls.append((args, kwargs))
        client.delete_uid("/synthetic/resource", "only-this-uid")
        self.assertEqual(calls[0][1]["value"]["preconditions"], {"uid": "only-this-uid"})

    def test_missing_explicit_approval_refuses_before_api_access(self):
        with patch.object(capture.sys, "argv", ["script"]), patch.object(capture, "Client") as client:
            with self.assertRaises(RuntimeError):
                capture.main()
            client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
