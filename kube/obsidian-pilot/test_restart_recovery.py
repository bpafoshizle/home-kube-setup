import json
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


class ScopedLiveSyncChartTests(unittest.TestCase):
    image = ("ghcr.io/vrtmrz/livesync-cli@sha256:"
             "cf9c28ca544e5e84e8825185a81032559c5503ad812c6cd66be4a714bca78a4f")

    def render(self, *overrides, release="synthetic", **livesync):
        values = {
            "enabled": True, "maintenanceHold": True, "vaultId": "synthetic",
            "ownerNode": "test-worker", "ownerReleaseConfigMap": "synthetic-owner",
            "publicOrigin": "https://synthetic.invalid.ts.net",
            "claims": {"vault": "synthetic-vault", "livesync": "synthetic-state", "cortex": "synthetic-cortex"},
            "mountSources": {"vault": "nas:/synthetic/vault", "livesync": "nas:/synthetic/state",
                             "cortex": "/dev/test"},
            "cortex": {"lunUUID": "test-lun", "filesystemUUID": "test-fs", "authSecret": "synthetic-cortex"},
            "livesync": {"image": self.image, "database": "synthetic-db",
                         "user": "synthetic-user", "uri": "http://synthetic-db:5984", **livesync},
        }
        return subprocess.run(["helm", "template", release, str(FOLDER / "chart"),
                               "-f", "-", *overrides], input=yaml.safe_dump(values),
                              capture_output=True, text=True)

    def test_scoped_image_mounts_and_command_match_guard_policy(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        resources = {value["kind"]: value for value in yaml.safe_load_all(result.stdout)}
        policy = json.loads(resources["ConfigMap"]["data"]["livesync.json"])
        self.assertEqual(policy["scopedLiveSync"], {
            "layout": "1.0.52", "database": "synthetic-db",
            "uri": "http://synthetic-db:5984", "user": "synthetic-user"})
        self.assertNotIn("observedFiles", policy)
        self.assertTrue(all("required" not in mount for mount in policy["mounts"]))
        spec = resources["Deployment"]["spec"]
        self.assertEqual(spec["replicas"], 0)
        pod = spec["template"]["spec"]
        app = next(c for c in pod["containers"] if c["name"] == "livesync")
        self.assertEqual(app["image"], self.image)
        self.assertEqual(pod["nodeSelector"]["kubernetes.io/arch"], "arm64")
        self.assertEqual(app["command"][-4:], ["livesync-cli", "--vault", "/vault", "daemon"])
        self.assertIn({"name": "LIVESYNC_DB_PATH", "value": "/data"}, app["env"])

    def test_scoped_image_refuses_historical_proof_or_state_override(self):
        for result in [
            self.render("--set", "recoveryProofConfigMap=old-proof,accessHold=true"),
            self.render(requiredState=[{"path": ".livesync/runtime/keyvalue-db.json"}]),
        ]:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("cannot use historical recovery proof or requiredState paths", result.stderr)

    def test_unknown_image_or_missing_scoped_remote_identity_refuses(self):
        self.assertNotEqual(self.render(image=self.image[:-64] + "a" * 64).returncode, 0)
        for key in ["uri", "database", "user"]:
            self.assertNotEqual(self.render(**{key: ""}).returncode, 0)

    def test_weekly_opt_in_requires_separate_exact_target_and_preserves_the_gates(self):
        target = "obsidian-weekly-fixture"
        options = ["--set", "weeklyBackupOptIn=true,accessHold=true,vaultId=" + target, "-n", target]
        self.assertNotEqual(self.render(*options).returncode, 0)
        result = self.render(*options, release=target)
        self.assertEqual(result.returncode, 0, result.stderr)
        resources = {value["kind"]: value for value in yaml.safe_load_all(result.stdout)}
        deployment = resources["Deployment"]["spec"]
        self.assertEqual(deployment["replicas"], 0)
        self.assertEqual(deployment["template"]["metadata"]["annotations"]["home-kube/weekly-backup"], "synthetic")
        self.assertEqual(deployment["template"]["spec"]["schedulingGates"], [{"name": "home-kube/manual-owner-release"}])
        self.assertEqual(resources["Service"]["spec"]["selector"]["home-kube/access-approved"], "true")
        self.assertNotEqual(self.render(*options, "--set", "cortex.readOnly=false", release=target).returncode, 0)
        self.assertNotEqual(self.render(*options, "--set", "weeklyBackupScope=live", release=target).returncode, 0)

    def test_latest_live_sync_renders_with_separate_ext4_identity_only(self):
        image = ("ghcr.io/vrtmrz/livesync-cli@sha256:"
                 "485ebd05685a37084059cd4105e074fb5d9391fadc9f41ed99fe12bfb2e993cb")
        target = "obsidian-weekly-fixture"
        options = ["--set", "weeklyBackupOptIn=true,accessHold=true,vaultId=" + target, "-n", target]
        self.assertNotEqual(self.render(*options, release=target, image=image).returncode, 0)
        values = {"image": image, "lunUUID": "sync-lun", "filesystemUUID": "sync-fs"}
        self.assertNotEqual(self.render(**values).returncode, 0)
        for invalid in ("claims.livesync=synthetic-cortex", "cortex.filesystemUUID=sync-fs", "subPaths.livesync=other"):
            self.assertNotEqual(self.render(*options, "--set", invalid, release=target, **values).returncode, 0)
        result = self.render(*options, release=target, **values)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = next(r for r in yaml.safe_load_all(result.stdout) if r["kind"] == "ConfigMap")
        policy = json.loads(config["data"]["livesync.json"])
        self.assertEqual(policy["scopedLiveSync"]["layout"], "1.0.58")
        self.assertEqual(policy["mounts"][1]["types"], ["ext4"])
        self.assertEqual(policy["mounts"][1]["identity"]["filesystem_uuid"], "sync-fs")
        self.assertEqual(policy["mounts"][1]["blockRole"], "sync")
        self.assertEqual(json.loads(config["data"]["cortex.json"])["mounts"][1]["blockRole"], "cortex")
        self.assertNotIn("source", policy["mounts"][1])
        live = self.render(*options, "--set", "weeklyBackupScope=live", release=target, **values)
        self.assertEqual(live.returncode, 0, live.stderr)
        deployment = next(r for r in yaml.safe_load_all(live.stdout) if r["kind"] == "Deployment")["spec"]
        self.assertEqual(deployment["replicas"], 0)
        self.assertEqual(deployment["template"]["metadata"]["annotations"]["home-kube/weekly-backup"], "live")
        live_pod = deployment["template"]["spec"]
        scratch = {"name": "cortex-scratch", "emptyDir": {"medium": "Memory", "sizeLimit": "128Mi"}}
        self.assertIn(scratch, live_pod["volumes"])
        apps = {container["name"]: container for container in live_pod["containers"]}
        mount = {"name": "cortex-scratch", "mountPath": "/tmp"}
        self.assertIn(mount, apps["cortex"]["volumeMounts"])
        self.assertNotIn(mount, apps["livesync"]["volumeMounts"])
        self.assertTrue(apps["cortex"]["securityContext"]["readOnlyRootFilesystem"])
        write = self.render(*options, "--set", "weeklyBackupScope=live,cortex.readOnly=false",
                            release=target, **values)
        self.assertEqual(write.returncode, 0, write.stderr)
        deployment = next(r for r in yaml.safe_load_all(write.stdout) if r["kind"] == "Deployment")["spec"]
        cortex = next(c for c in deployment["template"]["spec"]["containers"] if c["name"] == "cortex")
        self.assertIn({"name": "READONLY_MODE", "value": "false"}, cortex["env"])
        self.assertFalse(next(m for m in cortex["volumeMounts"] if m["name"] == "vault")["readOnly"])
        self.assertTrue(cortex["securityContext"]["readOnlyRootFilesystem"])

    def test_live_name_can_preserve_its_existing_archive_identity(self):
        target = "obsidian-llm-wiki"
        options = ["-n", target, "--set", "weeklyBackupOptIn=true,weeklyBackupScope=live,accessHold=true",
                   "--set", "vaultId=obsidian-weekly-llm-wiki"]
        values = {"image": ("ghcr.io/vrtmrz/livesync-cli@sha256:"
                            "485ebd05685a37084059cd4105e074fb5d9391fadc9f41ed99fe12bfb2e993cb"),
                  "lunUUID": "sync-lun", "filesystemUUID": "sync-fs"}
        result = self.render(*options, release=target, **values)
        self.assertEqual(result.returncode, 0, result.stderr)
        configs = next(r for r in yaml.safe_load_all(result.stdout) if r["kind"] == "ConfigMap")["data"]
        self.assertEqual(json.loads(configs["livesync.json"])["vault"], "obsidian-weekly-llm-wiki")
        self.assertEqual(json.loads(configs["cortex.json"])["vault"], "obsidian-weekly-llm-wiki")
        invalid = self.render(*options, "--set", "vaultId=obsidian-weekly-other", release=target, **values)
        self.assertNotEqual(invalid.returncode, 0)
        held = self.render(*options, "-n", "obsidian-pilot", "--set", "vaultId=obsidian-pilot",
                           release="obsidian-pilot", **values)
        self.assertNotEqual(held.returncode, 0)


if __name__ == "__main__":
    unittest.main()
