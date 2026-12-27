import importlib.util
from pathlib import Path
import unittest

FOLDER = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OriginalRecoveryManifestTests(unittest.TestCase):
    def setUp(self):
        self.module = load("original_recovery", FOLDER / "recover-original-state.py")
        capture = load("capture", FOLDER / "capture-recovery.py")
        self.job = self.module.manifest(capture, "synthetic-original-recovery")
        self.spec = self.job["spec"]["template"]["spec"]
        self.container, = self.spec["containers"]

    def test_never_starts_apps_or_retries(self):
        self.assertEqual(self.job["spec"]["backoffLimit"], 0)
        self.assertEqual(self.spec["restartPolicy"], "Never")
        self.assertNotIn("initContainers", self.spec)
        self.assertEqual(self.container["command"], ["node", "/plan/recover-original-state.mjs"])

    def test_exact_same_worker_pre_mount_gate(self):
        self.assertEqual(self.spec["nodeSelector"]["kubernetes.io/hostname"], "bletchley002")
        self.assertEqual(self.spec["schedulingGates"], [{"name": "home-kube/manual-owner-release"}])
        self.assertNotIn("nodeName", self.spec)

    def test_only_original_cortex_writable(self):
        claims = {v["name"]: v["persistentVolumeClaim"] for v in self.spec["volumes"] if "persistentVolumeClaim" in v}
        self.assertEqual(set(claims), {"vault", "sync", "cortex", "destination"})
        for name, claim in claims.items():
            self.assertEqual(claim["readOnly"], name != "cortex")
        for mount in self.container["volumeMounts"]:
            if mount["name"] in claims:
                self.assertEqual(mount["readOnly"], mount["name"] != "cortex")

    def test_no_shared_credentials_or_release_authority(self):
        self.assertFalse(self.spec["automountServiceAccountToken"])
        names = {v.get("secret", {}).get("secretName") for v in self.spec["volumes"] if "secret" in v}
        self.assertEqual(names, {"recovery-capture-key"})
        self.assertNotIn("material", {v["name"] for v in self.spec["volumes"]})
        self.assertNotIn("app.kubernetes.io/instance", self.job["spec"]["template"]["metadata"]["labels"])

    def test_private_ram_nonroot_no_capabilities(self):
        self.assertEqual(self.spec["securityContext"]["runAsUser"], 1000)
        self.assertEqual(self.container["securityContext"]["capabilities"], {"drop": ["ALL"]})
        self.assertTrue(self.container["securityContext"]["readOnlyRootFilesystem"])
        self.assertEqual(next(v["emptyDir"]["medium"] for v in self.spec["volumes"] if v["name"] == "workspace"), "Memory")


if __name__ == "__main__":
    unittest.main()
