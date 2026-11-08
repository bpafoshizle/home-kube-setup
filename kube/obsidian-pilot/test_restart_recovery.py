from pathlib import Path
import subprocess
import unittest
import yaml

FOLDER = Path(__file__).resolve().parent


def render(proof="synthetic-recovery-proof", hold=True):
    result = subprocess.run(["helm", "template", "obsidian-pilot", str(FOLDER / "chart"),
        "-n", "obsidian-pilot", "-f", str(FOLDER / "pilot-values.yaml"),
        "--set", "recoveryProofConfigMap=" + proof, "--set", "maintenanceHold=" + str(hold).lower()],
        capture_output=True, text=True, check=True)
    return {v["kind"]: v for v in yaml.safe_load_all(result.stdout)}


class RestartRecoveryChartTests(unittest.TestCase):
    def test_held_and_exact_uid_scheduling_gate(self):
        deployment = render()["Deployment"]
        self.assertEqual(deployment["spec"]["replicas"], 0)
        self.assertEqual(deployment["spec"]["template"]["spec"]["schedulingGates"],
            [{"name": "home-kube/manual-owner-release"}])

    def test_service_requires_separate_per_pod_access_approval(self):
        resources = render()
        self.assertEqual(resources["Service"]["spec"]["selector"]["home-kube/access-approved"], "true")
        self.assertNotIn("home-kube/access-approved", resources["Deployment"]["spec"]["template"]["metadata"]["labels"])

    def test_original_state_checked_before_apps_no_secret_or_capability_added(self):
        spec = render()["Deployment"]["spec"]["template"]["spec"]
        init, = spec["initContainers"]
        self.assertEqual(init["command"], ["node", "/recovery/restart-premount.mjs"])
        self.assertEqual(init["securityContext"]["capabilities"], {"drop": ["ALL"]})
        self.assertFalse(spec["automountServiceAccountToken"])
        mounts = {v["name"]: v for v in init["volumeMounts"]}
        self.assertTrue(mounts["vault"]["readOnly"])
        self.assertTrue(mounts["sync"]["readOnly"])
        self.assertFalse(mounts["cortex"].get("readOnly", False))

    def test_cortex_read_only_but_livesync_can_resume_original_state(self):
        containers = {v["name"]: v for v in render()["Deployment"]["spec"]["template"]["spec"]["containers"]}
        env = {v["name"]: v.get("value") for v in containers["cortex"]["env"]}
        self.assertEqual(env["READONLY_MODE"], "true")
        self.assertTrue(next(v["readOnly"] for v in containers["cortex"]["volumeMounts"] if v["name"] == "vault"))
        self.assertFalse(next(v.get("readOnly", False) for v in containers["livesync"]["volumeMounts"] if v["name"] == "sync"))

    def test_unholding_after_acceptance_does_not_replace_validated_pod(self):
        before, after = render()["Deployment"], render(hold=False)["Deployment"]
        self.assertEqual(before["spec"]["template"], after["spec"]["template"])
        self.assertEqual(after["spec"]["replicas"], 1)

    def test_recovery_init_is_opt_in(self):
        self.assertNotIn("initContainers", render(proof="")["Deployment"]["spec"]["template"]["spec"])

    def test_recovery_without_separate_access_hold_refuses(self):
        result = subprocess.run(["helm", "template", "obsidian-pilot", str(FOLDER / "chart"),
            "-f", str(FOLDER / "pilot-values.yaml"), "--set", "accessHold=false"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    def test_initial_recovery_with_write_enabled_cortex_refuses(self):
        result = subprocess.run(["helm", "template", "obsidian-pilot", str(FOLDER / "chart"),
            "-f", str(FOLDER / "pilot-values.yaml"), "--set", "cortex.readOnly=false"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
