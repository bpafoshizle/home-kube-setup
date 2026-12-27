#!/usr/bin/env python3
"""Exceptional original-state recovery, not ordinary maintenance or app release.

Normal ext4 mounting may replay the journal. Native pinned SQLite may recover and
checkpoint ORIGINAL WALs. No fsck repair, restore, reset, daemon, auth activation
or application owner grant. Any refusal retains its lease/objects for inspection.
"""
import base64
import datetime
import importlib.util
import json
from pathlib import Path
import sys
import uuid

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[1]
NS = "obsidian-pilot"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest(capture, name):
    value = capture.job_manifest(name, name)
    spec = value["spec"]["template"]["spec"]
    spec.pop("initContainers")
    container = spec["containers"][0]
    container["name"] = "recover"
    container["image"] = "ghcr.io/aliasunder/vault-cortex@sha256:2ad32d433956fa96764ca6afffee9470ec4f1cd51dcb734615f52b121be8b0e5"
    container["command"] = ["node", "/plan/recover-original-state.mjs"]
    container["volumeMounts"] = [m for m in container["volumeMounts"] if m["name"] != "material"]
    for mount in container["volumeMounts"]:
        if mount["name"] in ["cortex", "destination"]:
            mount["readOnly"] = mount["name"] == "destination"
    spec["volumes"] = [v for v in spec["volumes"] if v["name"] != "material"]
    for volume in spec["volumes"]:
        if volume["name"] in ["cortex", "destination"]:
            volume["persistentVolumeClaim"]["readOnly"] = volume["name"] == "destination"
    value["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/component"] = "exceptional-original-recovery"
    return value


def independent_proof(runner, source, pod_uid):
    probe = "import sys\nif sys.flags.optimize:raise RuntimeError('REFUSED')\nPOD_UID=" + repr(pod_uid) + "\n" + """
import json,pathlib,os,subprocess
device=pathlib.Path('/dev/disk/by-path/ip-192.168.0.43:3260-iscsi-iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex-lun-1')
disk,=json.loads(subprocess.check_output(['lsblk','-J','-b','-o','TYPE,SIZE,SERIAL,FSTYPE,UUID',str(device)]))['blockdevices']
assert disk['type']=='disk' and disk['size']==5368709120 and not disk.get('children')
assert disk['serial']=='9a583351-01a2-45f5-abed-b38a476594dd' and disk['uuid']=='256f8624-4e9c-45eb-95de-9103c3c955fe' and disk['fstype']=='ext4'
number=str(os.major(device.stat().st_rdev))+':'+str(os.minor(device.stat().st_rdev))
roots=[]
for line in pathlib.Path('/proc/1/mountinfo').read_text().splitlines():
 left,right=line.split(' - ');fields=left.split();details=right.split()
 if fields[2]==number:
  assert details[0]=='ext4' and 'rw' in fields[5].split(',') and 'rw' in details[2].split(',')
  assert not set(details[2].split(',')) & {'noload','norecovery'}
  if '/pods/' in fields[4]:assert POD_UID in fields[4]
  if POD_UID in fields[4] and '/volumes/kubernetes.io~iscsi/' in fields[4]:roots.append(pathlib.Path(fields[4]))
assert len(roots)==1
lost=roots[0]/'lost+found';assert lost.is_dir() and not lost.is_symlink() and not any(lost.iterdir())
r=subprocess.run(['iscsiadm','-m','session'],capture_output=True,text=True)
assert r.returncode==0 and len(r.stdout.splitlines())==1 and 'iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex' in r.stdout
print(json.dumps({'exactMountedIdentity':True,'emptyLostFound':True,'device':str(device.resolve())}))
"""
    result = runner.ssh(runner.WORKERS["bletchley002"], probe)
    assert result.returncode == 0
    proof = json.loads(result.stdout)
    other = "import sys\nif sys.flags.optimize:raise RuntimeError('REFUSED')\nns={'__name__':'probe'}\nexec(" + repr(source) + ",ns)\n" + \
        "assert ns['run'](['iscsiadm','-m','session'],allowed=(21,)).returncode==21\nns['no_mounts']()\nprint('CHECKED')\n"
    for name, address in runner.WORKERS.items():
        if name != "bletchley002":
            result = runner.ssh(address, other)
            assert result.returncode == 0 and result.stdout.strip() == "CHECKED"
    proof["otherWorkersIdle"] = True
    return proof


def main():
    if sys.flags.optimize or sys.argv[1:] != ["--approved-original-state-recovery"]:
        raise RuntimeError("ORIGINAL_RECOVERY_REFUSED")
    capture = load("capture", FOLDER / "capture-recovery.py")
    runner = load("runner", FOLDER / "check-offline-cortex.py")
    client = capture.Client()
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    runner.cluster_idle(); runner.worker_checks(source)
    assert not client.get("-n", NS, "get", "leases")["items"]
    pv = client.get("get", "pv", "obsidian-pilot-cortex")
    capture.source_pv_unarmed(pv)
    # Independently protected key and current static bearer are not restored from an archive.
    private = ROOT / "sensitive/obsidian-pilot"
    assert not private.is_symlink() and private.stat().st_mode & 0o777 == 0o700
    key = capture.private_file(private / "recovery-key.bin")
    secret = client.get("-n", NS, "get", "secret", "recovery-capture-key")
    assert secret.get("immutable") is True and base64.b64decode(secret["data"]["key.bin"]) == key
    app = json.loads(capture.private_file(private / "application.json"))
    token = client.get("-n", NS, "get", "secret", "cortex-auth")
    assert base64.b64decode(token["data"]["token"]).decode() == app["mcpToken"]
    for name in ["vault", "livesync-state", "cortex-state", "recovery-captures"]:
        claim = client.get("-n", NS, "get", "pvc", name)
        assert claim["status"]["phase"] == "Bound"
        volume = client.get("get", "pv", claim["spec"]["volumeName"])
        assert volume["spec"]["persistentVolumeReclaimPolicy"] == "Retain"
        assert volume["spec"]["claimRef"]["uid"] == claim["metadata"]["uid"]
    transaction = "original-recovery-" + str(uuid.uuid4())
    name = "original-recovery-" + uuid.uuid4().hex[:12]
    lease = client.create({"apiVersion": "coordination.k8s.io/v1", "kind": "Lease", "metadata": {
        "name": "obsidian-pilot-recovery-capture", "namespace": NS,
        "annotations": {"home-kube/recovery-phase": "original-state-recovery"}},
        "spec": {"holderIdentity": transaction, "leaseDurationSeconds": 900,
            "acquireTime": datetime.datetime.now(datetime.timezone.utc).isoformat()}})
    # Never steal an existing/expired transaction or turn this into normal clean-stop evidence.
    values = capture.yaml.safe_load((FOLDER / "pilot-values.yaml").read_text())
    assert values["maintenanceHold"] is True
    plan = {"transactionID": transaction, "node": "bletchley002", "podUID": None,
        "originalStateRecovery": True, "applicationRestart": False,
        "generation": "backup-1794071361726-974ddee9-2495-4e99-97f0-2d7603df928d",
        "captureTransactionID": "crash-recovery-55282197-7765-4269-906f-c34124d350f7",
        "inventorySHA256": "75a10e47166df98f38e8070b2af21ca0cdffe9b4c6fea2af054d443f1f360f9c",
        "vaultSource": values["mountSources"]["vault"], "syncSource": values["mountSources"]["livesync"],
        "backupSource": "lynott:/volume1/kubedata1/obsidian-pilot-recovery-captures-pvc-3d064d65-9769-4344-b5f7-52d84bb865e0"}
    cm = client.create({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NS},
        "data": {"plan.json": json.dumps(plan), "mount-proof.json": "{}",
            **{file: (FOLDER / file).read_text() for file in ["recover-original-state.mjs", "backup-archive.mjs"]}}})
    job = client.create(manifest(capture, name))
    pods = capture.wait_for(lambda: client.get("-n", NS, "get", "pods", "-l", "job-name=" + name),
        lambda value: len(value["items"]) == 1, 30)
    pod = pods["items"][0]; uid = pod["metadata"]["uid"]
    assert pod["metadata"]["ownerReferences"][0]["uid"] == job["metadata"]["uid"]
    assert not pod["spec"].get("nodeName") and pod["spec"]["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}]
    plan["podUID"] = uid
    client.patch("configmap", name, [{"op": "test", "path": "/metadata/uid", "value": cm["metadata"]["uid"]},
        {"op": "replace", "path": "/data/plan.json", "value": json.dumps(plan)}], NS)
    # The only new source consumer must still be unscheduled, exact-UID gated.
    capture.application_held(client, uid); runner.worker_checks(source)
    capture.source_pv_unarmed(client.get("get", "pv", "obsidian-pilot-cortex"))
    client.patch("pod", pod["metadata"]["name"], [
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {"op": "test", "path": "/metadata/resourceVersion", "value": pod["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/schedulingGates", "value": pod["spec"]["schedulingGates"]},
        {"op": "remove", "path": "/spec/schedulingGates"}], NS)
    print(json.dumps({"transactionID": transaction, "job": name, "podUID": uid,
        "applicationRestart": False, "normalExt4JournalRecoveryMountRequested": True}), flush=True)
    capture.wait_for(lambda: client.get("-n", NS, "get", "pod", pod["metadata"]["name"]),
        lambda value: value["spec"].get("nodeName") == "bletchley002" and any(
            "running" in c["state"] for c in value["status"].get("containerStatuses", [])), 180)
    proof = independent_proof(runner, source, uid)
    proof.update({"approved": True, "podUID": uid, "node": "bletchley002", "transactionID": transaction,
        "lunUUID": "9a583351-01a2-45f5-abed-b38a476594dd", "filesystemUUID": "256f8624-4e9c-45eb-95de-9103c3c955fe",
        "observedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    client.patch("configmap", name, [{"op": "test", "path": "/metadata/uid", "value": cm["metadata"]["uid"]},
        {"op": "test", "path": "/data/mount-proof.json", "value": "{}"},
        {"op": "replace", "path": "/data/mount-proof.json", "value": json.dumps(proof)}], NS)
    finished = capture.wait_for(lambda: client.get("-n", NS, "get", "pod", pod["metadata"]["name"]),
        lambda value: value["status"]["phase"] in ["Succeeded", "Failed"], 360)
    assert finished["metadata"]["uid"] == uid and finished["status"]["phase"] == "Succeeded"
    statuses = finished["status"]["containerStatuses"]
    assert len(statuses) == 1 and statuses[0]["state"]["terminated"]["exitCode"] == 0
    report = json.loads(client.call("-n", NS, "logs", pod["metadata"]["name"]))
    assert report["persistedAuthorizationEmpty"] is True and report["vaultAndSyncUnchanged"] is True
    print(json.dumps(report), flush=True)
    client.delete_uid("/apis/batch/v1/namespaces/" + NS + "/jobs/" + name, job["metadata"]["uid"])
    capture.wait_for(lambda: client.get("-n", NS, "get", "pods", "-l", "job-name=" + name),
        lambda value: not value["items"], 60)
    runner.worker_checks(source); runner.cluster_idle()
    client.delete_uid("/api/v1/namespaces/" + NS + "/configmaps/" + name, cm["metadata"]["uid"])
    client.delete_uid("/apis/coordination.k8s.io/v1/namespaces/" + NS + "/leases/obsidian-pilot-recovery-capture", lease["metadata"]["uid"])
    print("ORIGINAL_STATE_RECOVERY_COMPLETE; application offline; exact helper/grants/lease removed; no sessions/mounts")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("ORIGINAL_RECOVERY_REFUSED; keep application offline and preserve exact transaction objects")
