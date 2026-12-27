#!/usr/bin/env python3
"""Explicit exceptional crash capture. Never repairs, restarts or counts weekly success.

Requires fresh human approval. Failures leave the application held and source PV
read-only for investigation. Never steal the transaction lease or retry a Job.
"""
import base64
import datetime
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shlex
import stat
import subprocess
import sys
import time
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]
FOLDER = Path(__file__).resolve().parent
NAMESPACE = "obsidian-pilot"
HOLD_OPTIONS = ["ro", "noload", "nosuid", "nodev", "noexec"]
NORMAL_OPTIONS = ["nosuid", "nodev", "noexec"]
DESTINATION = "recovery-captures"
IMAGE = "ghcr.io/vrtmrz/livesync-cli@sha256:18bd63c1f7fe7a84121166a4c6f173871f8266b3bcec4bf5a2e4ada64f4b6de5"


def demand(value):
    if not value:
        raise RuntimeError("RECOVERY_CAPTURE_REFUSED")


class Client:
    def __init__(self, tunnel=False):
        self.args = ["kubectl", "--context=kubernetes-admin@kubernetes", "--request-timeout=20s"]
        if tunnel:
            self.args += ["--server=https://127.0.0.1:16443", "--tls-server-name=192.168.0.84"]

    def call(self, *args, value=None, optional=False):
        result = subprocess.run(self.args + list(args), input=json.dumps(value) if value is not None else None,
                                capture_output=True, text=True, timeout=30)
        demand(result.returncode == 0)
        return result.stdout

    def get(self, *args):
        return json.loads(self.call(*args, "-o", "json"))

    def create(self, value):
        self.call("create", "--dry-run=server", "-f", "-", value=value)
        return json.loads(self.call("create", "-f", "-", "-o", "json", value=value))

    def patch(self, kind, name, changes, namespace=None):
        prefix = ["-n", namespace] if namespace else []
        return json.loads(self.call(*prefix, "patch", kind, name, "--type=json", "--patch-file=/dev/stdin",
                                    "-o", "json", value=changes))

    def delete_uid(self, api_path, uid):
        self.call("delete", "--raw", api_path, "-f", "-", value={"apiVersion": "v1", "kind": "DeleteOptions",
                  "preconditions": {"uid": uid}, "propagationPolicy": "Foreground"})


def wait_for(operation, test, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = operation()
        if test(value):
            return value
        time.sleep(2)
    raise RuntimeError("RECOVERY_CAPTURE_REFUSED")


def private_file(path):
    info = path.stat()
    demand(not path.is_symlink() and stat.S_IMODE(info.st_mode) == 0o600 and info.st_uid == os.getuid())
    return path.read_bytes()


def source_pv_unarmed(volume):
    # The API omits default-false fields; absence is not an unknown/writable
    # override. Actual capture mounts still require the separately armed policy.
    demand(volume["spec"]["mountOptions"] == NORMAL_OPTIONS and
           volume["spec"]["iscsi"].get("readOnly", False) is False)


def preparation_resumable(lease, transaction, expected_uid):
    demand(lease["metadata"]["uid"] == expected_uid and lease["spec"]["holderIdentity"] == transaction and
           lease["metadata"].get("annotations", {}).get("home-kube/recovery-phase") == "preparation")


def exclusive_private_file(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def scoped_secret(client, name, data):
    encoded = {key: base64.b64encode(value).decode() for key, value in data.items()}
    current = client.call("-n", NAMESPACE, "get", "secret", name, "--ignore-not-found", "-o", "json")
    if current.strip():
        resource = json.loads(current)
        demand(resource.get("immutable") is True and resource.get("data") == encoded and
               resource["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") == NAMESPACE)
    else:
        resource = client.create({"apiVersion": "v1", "kind": "Secret", "type": "Opaque", "immutable": True,
            "metadata": {"name": name, "namespace": NAMESPACE, "labels": {"app.kubernetes.io/part-of": NAMESPACE}}, "data": encoded})
    demand(client.get("-n", NAMESPACE, "get", "secret", name)["data"] == encoded)
    return resource


def application_held(client, candidate=None):
    deployment = client.get("-n", NAMESPACE, "get", "deployment", NAMESPACE)
    demand(deployment["spec"]["replicas"] == 0 and
           deployment["spec"]["template"]["spec"]["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}])
    for pod in client.get("-n", NAMESPACE, "get", "pods")["items"]:
        consumes = any(v.get("persistentVolumeClaim", {}).get("claimName") in ["vault", "livesync-state", "cortex-state"]
                       for v in pod["spec"].get("volumes", []))
        if consumes and pod["status"]["phase"] not in ["Succeeded", "Failed"]:
            demand(candidate and pod["metadata"]["uid"] == candidate)
    node = client.get("get", "node", "bletchley002")
    demand(not node["metadata"].get("deletionTimestamp") and any(
        c["type"] == "Ready" and c["status"] == "True" for c in node["status"]["conditions"]))


def mounted_identity_proof(runner, source, pod_uid):
    owner = """import json,pathlib,os,subprocess
device=pathlib.Path('/dev/disk/by-path/ip-192.168.0.43:3260-iscsi-iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex-lun-1')
disk,=json.loads(subprocess.check_output(['lsblk','-J','-b','-o','TYPE,SIZE,SERIAL,FSTYPE,UUID',str(device)]))['blockdevices']
assert disk['type']=='disk' and disk['size']==5368709120 and not disk.get('children')
assert disk['serial']=='9a583351-01a2-45f5-abed-b38a476594dd' and disk['uuid']=='256f8624-4e9c-45eb-95de-9103c3c955fe' and disk['fstype']=='ext4'
number=str(os.major(device.stat().st_rdev))+':'+str(os.minor(device.stat().st_rdev))
mounts=[]
for line in pathlib.Path('/proc/1/mountinfo').read_text().splitlines():
 left,right=line.split(' - ');fields=left.split();details=right.split()
 if fields[2]==number:
  assert 'ro' in fields[5].split(',') and details[0]=='ext4' and 'ro' in details[2].split(',')
  assert set(details[2].split(',')) & {'noload','norecovery'}
  mounts.append(fields[4])
assert mounts and any(POD_UID in mount for mount in mounts)
roots=[pathlib.Path(mount) for mount in mounts if POD_UID in mount and '/volumes/kubernetes.io~iscsi/' in mount]
assert len(roots)==1
lost=roots[0]/'lost+found';proofs=[]
if lost.exists():
 assert lost.is_dir() and not lost.is_symlink() and not any(lost.iterdir())
 st=lost.stat();assert st.st_uid==0 and st.st_nlink==2
 proofs=[{'path':'/sources/cortex/lost+found','empty':True,'ownerUID':st.st_uid,'stamp':[str(v) for v in
  [st.st_dev,st.st_ino,st.st_mode,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns]]}]
r=subprocess.run(['iscsiadm','-m','session'],capture_output=True,text=True)
assert r.returncode==0 and len(r.stdout.splitlines())==1 and 'iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex' in r.stdout
print(json.dumps({'exactMountedIdentity':True,'readOnlyNoRecovery':True,'emptyDirectoryProofs':proofs}))
"""
    owner = "import sys\nif sys.flags.optimize:raise RuntimeError('REFUSED')\nPOD_UID=" + repr(pod_uid) + "\n" + owner
    result = runner.ssh(runner.WORKERS["bletchley002"], owner)
    report = json.loads(result.stdout)
    demand(result.returncode == 0 and report["exactMountedIdentity"] is True and report["readOnlyNoRecovery"] is True)
    other = "import sys\nif sys.flags.optimize:raise RuntimeError('REFUSED')\nns={'__name__':'probe'}\nexec(" + repr(source) + ",ns)\n" + \
        "assert ns['run'](['iscsiadm','-m','session'],allowed=(21,)).returncode==21\nns['no_mounts']()\nprint('CHECKED')\n"
    for name, address in runner.WORKERS.items():
        if name == "bletchley002":
            continue
        result = runner.ssh(address, other)
        demand(result.returncode == 0 and result.stdout.strip() == "CHECKED")
    return report["emptyDirectoryProofs"]


def job_manifest(name, plan_name):
    security = {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}}
    common = {"image": IMAGE, "resources": {"requests": {"cpu": "100m", "memory": "256Mi"},
        "limits": {"cpu": "1", "memory": "1Gi"}}, "securityContext": security}
    mounts = [{"name": "vault", "mountPath": "/sources/vault", "subPath": "vault", "readOnly": True},
              {"name": "sync", "mountPath": "/sources/livesync", "subPath": "state", "readOnly": True},
              {"name": "cortex", "mountPath": "/sources/cortex", "readOnly": True},
              {"name": "destination", "mountPath": "/backups"}, {"name": "plan", "mountPath": "/plan", "readOnly": True}]
    env = [{"name": "POD_UID", "valueFrom": {"fieldRef": {"fieldPath": "metadata.uid"}}},
           {"name": "NODE_NAME", "valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}}]
    initialize = {**common, "name": "initialize", "command": ["node", "/plan/recovery-capture.mjs", "initialize"],
                  "env": env, "volumeMounts": mounts}
    capture = {**common, "name": "capture", "command": ["node", "/plan/recovery-capture.mjs", "capture"],
        "env": env, "securityContext": security,
        "volumeMounts": mounts + [{"name": "key", "mountPath": "/key", "readOnly": True},
          {"name": "material", "mountPath": "/material", "readOnly": True}, {"name": "workspace", "mountPath": "/workspace"}]}
    volumes = [{"name": name, "persistentVolumeClaim": {"claimName": claim, "readOnly": True}}
               for name, claim in [("vault", "vault"), ("sync", "livesync-state"), ("cortex", "cortex-state")]]
    volumes += [{"name": "destination", "persistentVolumeClaim": {"claimName": DESTINATION}},
        {"name": "plan", "configMap": {"name": plan_name}},
        {"name": "key", "secret": {"secretName": "recovery-capture-key", "defaultMode": 0o440}},
        {"name": "material", "secret": {"secretName": "recovery-capture-material", "defaultMode": 0o440}},
        {"name": "workspace", "emptyDir": {"medium": "Memory", "sizeLimit": "256Mi"}}]
    return {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "namespace": NAMESPACE},
        "spec": {"backoffLimit": 0, "activeDeadlineSeconds": 600, "template": {"metadata": {"labels": {
            "app.kubernetes.io/part-of": NAMESPACE, "app.kubernetes.io/component": "exceptional-recovery-capture"}},
        "spec": {"automountServiceAccountToken": False, "restartPolicy": "Never",
            "schedulingGates": [{"name": "home-kube/manual-owner-release"}],
            "nodeSelector": {"kubernetes.io/arch": "arm64", "kubernetes.io/hostname": "bletchley002"},
            "terminationGracePeriodSeconds": 30,
            "securityContext": {"runAsUser": 1000, "runAsGroup": 1000, "supplementalGroups": [0], "runAsNonRoot": True,
                                "seccompProfile": {"type": "RuntimeDefault"}},
            "initContainers": [initialize], "containers": [capture], "volumes": volumes}}}}


def main():
    args = sys.argv[1:]
    resume = [arg.split("=", 1)[1] for arg in args if arg.startswith("--resume-preparation=")]
    base_args = [arg for arg in args if not arg.startswith("--resume-preparation=")]
    demand(not sys.flags.optimize and base_args in (["--authorized-crash-recovery-capture"],
        ["--authorized-crash-recovery-capture", "--via-worker-api-tunnel"]) and len(resume) <= 1)
    client = Client("--via-worker-api-tunnel" in sys.argv)
    spec = importlib.util.spec_from_file_location("offline_runner", FOLDER / "check-offline-cortex.py")
    runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
    runner.api = client.get
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    runner.cluster_idle(); runner.worker_checks(source)
    transaction = "crash-recovery-" + str(uuid.uuid4())
    expected_lease_uid = None
    if resume:
        transaction, expected_lease_uid = resume[0].split(",")
        demand(transaction.startswith("crash-recovery-") and str(uuid.UUID(transaction[15:])) == transaction[15:])
        demand(str(uuid.UUID(expected_lease_uid)) == expected_lease_uid)
    name = "obsidian-recovery-" + transaction[-8:]
    print(json.dumps({"transactionID": transaction, "job": name, "phase": "prepare-explicit-recovery-capture"}), flush=True)
    if resume:
        # Explicit operator continuation ONLY before any source mount/Job/plan.
        # Never resume an active/failed Job or steal another transaction's lease.
        lease = client.get("-n", NAMESPACE, "get", "lease", "obsidian-pilot-recovery-capture")
        preparation_resumable(lease, transaction, expected_lease_uid)
        for kind in ["job", "configmap"]:
            demand(not client.call("-n", NAMESPACE, "get", kind, name, "--ignore-not-found", "-o", "json").strip())
        source_pv_unarmed(client.get("get", "pv", "obsidian-pilot-cortex"))
        lease = client.patch("lease", "obsidian-pilot-recovery-capture", [
            {"op": "test", "path": "/metadata/resourceVersion", "value": lease["metadata"]["resourceVersion"]},
            {"op": "test", "path": "/spec/holderIdentity", "value": transaction},
            {"op": "add", "path": "/spec/renewTime", "value": datetime.datetime.now(datetime.timezone.utc).isoformat()}], NAMESPACE)
    else:
        lease = client.create({"apiVersion": "coordination.k8s.io/v1", "kind": "Lease", "metadata": {
            "name": "obsidian-pilot-recovery-capture", "namespace": NAMESPACE,
            "annotations": {"home-kube/recovery-phase": "preparation"}}, "spec": {
            "holderIdentity": transaction, "leaseDurationSeconds": 900,
            "acquireTime": datetime.datetime.now(datetime.timezone.utc).isoformat()}})
    # Never automatically steal/release a failed transaction's lease.
    directory = ROOT / "sensitive/obsidian-pilot"
    demand(not directory.is_symlink() and stat.S_IMODE(directory.stat().st_mode) == 0o700 and directory.stat().st_uid == os.getuid())
    application_raw, chap_raw = private_file(directory / "application.json"), private_file(directory / "chap.json")
    application, chap = json.loads(application_raw), json.loads(chap_raw)
    demand(base64.b64decode(client.get("-n", NAMESPACE, "get", "secret", "cortex-auth")["data"]["token"]).decode() == application["mcpToken"])
    actual_chap = client.get("-n", NAMESPACE, "get", "secret", "cortex-iscsi-chap")["data"]
    demand(all(base64.b64decode(actual_chap["node.session.auth." + key]).decode() == chap[key] for key in ["username", "password"]))
    key_path = directory / "recovery-key.bin"
    if not key_path.exists():
        exclusive_private_file(key_path, secrets.token_bytes(32))
    key = private_file(key_path); demand(len(key) == 32)
    scoped_secret(client, "recovery-capture-key", {"key.bin": key})
    material = scoped_secret(client, "recovery-capture-material", {"application.json": application_raw, "chap.json": chap_raw})
    existing = client.call("-n", NAMESPACE, "get", "pvc", DESTINATION, "--ignore-not-found", "-o", "json")
    if not existing.strip():
        client.create({"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": {"name": DESTINATION,
            "namespace": NAMESPACE, "labels": {"app.kubernetes.io/part-of": NAMESPACE}}, "spec": {
            "accessModes": ["ReadWriteOnce"], "storageClassName": "obsidian-pilot-nfs-retain", "resources": {"requests": {"storage": "1Gi"}}}})
    destination_claim = wait_for(lambda: client.get("-n", NAMESPACE, "get", "pvc", DESTINATION),
                                 lambda p: p["status"]["phase"] == "Bound", 90)
    demand(destination_claim["spec"]["storageClassName"] == "obsidian-pilot-nfs-retain")
    destination_pv = client.get("get", "pv", destination_claim["spec"]["volumeName"])
    demand(destination_pv["spec"]["persistentVolumeReclaimPolicy"] == "Retain" and destination_pv["spec"]["nfs"]["server"] == "lynott")
    values = yaml.safe_load((FOLDER / "pilot-values.yaml").read_text())
    defaults = yaml.safe_load((FOLDER / "chart/values.yaml").read_text())
    cortex = {**defaults["cortex"], **values["cortex"]}
    pv = client.get("get", "pv", "obsidian-pilot-cortex")
    source_pv_unarmed(pv)
    nfs_destination = destination_pv["spec"]["nfs"]
    destination_source = nfs_destination["server"] + ":" + nfs_destination["path"]
    demand(all(not mount.startswith(destination_source) and not destination_source.startswith(mount)
               for mount in [values["mountSources"]["vault"].rsplit("/", 1)[0], values["mountSources"]["livesync"].rsplit("/", 1)[0]]))
    mounts = [
        {"path": "/sources/vault", "types": ["nfs", "nfs4"], "source": values["mountSources"]["vault"],
         "marker": ".pilot-vault.json", "identity": {"vault": NAMESPACE, "purpose": "working-vault"}},
        {"path": "/sources/livesync", "types": ["nfs", "nfs4"], "source": values["mountSources"]["livesync"],
         "marker": ".pilot-sync-state.json", "identity": {"vault": NAMESPACE, "purpose": "livesync-state"},
         "required": values["livesync"]["requiredState"]},
        {"path": "/sources/cortex", "types": ["ext4"], "source": values["mountSources"]["cortex"],
         "marker": ".pilot-storage.json", "identity": {"vault": NAMESPACE, "lun_uuid": cortex["lunUUID"],
         "filesystem_uuid": cortex["filesystemUUID"]}, "required": cortex["requiredState"]}]
    plan = {"transactionID": transaction, "captureKind": "crash-recovery", "restartAuthorized": False,
        "node": "bletchley002", "lunUUID": cortex["lunUUID"], "filesystemUUID": cortex["filesystemUUID"],
        "sourceGuard": {"vault": NAMESPACE, "releaseFile": "/plan/release.json", "mounts": mounts},
        "destinationGuard": {"path": "/backups", "types": ["nfs", "nfs4"], "source": destination_source,
            "marker": ".pilot-recovery-destination.json", "identity": {"vault": NAMESPACE,
            "purpose": "crash-recovery-destination", "claimUID": destination_claim["metadata"]["uid"]}},
        "resources": {"applicationDeployment": client.get("-n", NAMESPACE, "get", "deployment", NAMESPACE),
                      "cortexPV": pv, "destinationPV": destination_pv, "pilotValues": values},
        "recoveryWarning": "Never reapply old owner grants or activate stale sync/auth state; no restart authorized."}
    data = {"plan.json": json.dumps(plan), "release.json": "{}", "mount-proof.json": "{}",
            "backup-archive.mjs": (FOLDER / "backup-archive.mjs").read_text(),
            "recovery-capture.mjs": (FOLDER / "recovery-capture.mjs").read_text(),
            "guard.mjs": (FOLDER / "chart/files/guard.mjs").read_text()}
    cm = client.create({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NAMESPACE}, "data": data})
    exclusive_private_file(directory / (transaction + ".json"), json.dumps({"transactionID": transaction,
        "job": name, "planConfigMapUID": cm["metadata"]["uid"], "leaseUID": lease["metadata"]["uid"],
        "originalPV": pv, "destinationPVC": destination_claim}).encode())
    client.patch("lease", "obsidian-pilot-recovery-capture", [
        {"op": "test", "path": "/metadata/resourceVersion", "value": lease["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/holderIdentity", "value": transaction},
        {"op": "test", "path": "/metadata/annotations/home-kube~1recovery-phase", "value": "preparation"},
        {"op": "replace", "path": "/metadata/annotations/home-kube~1recovery-phase", "value": "source-mount-armed"}], NAMESPACE)
    runner.cluster_idle(); runner.worker_checks(source)
    client.patch("pv", "obsidian-pilot-cortex", [{"op": "test", "path": "/metadata/resourceVersion", "value": pv["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/mountOptions", "value": NORMAL_OPTIONS}, {"op": "replace", "path": "/spec/mountOptions", "value": HOLD_OPTIONS}])
    job = client.create(job_manifest(name, name))
    print(json.dumps({"job": name, "phase": "source-pv-ro-noload-and-capture-pod-gated"}), flush=True)
    def candidate():
        pods = client.get("-n", NAMESPACE, "get", "pods", "-l", "job-name=" + name)["items"]
        demand(len(pods) <= 1)
        return pods[0] if pods else None
    pod = wait_for(candidate, lambda p: p is not None, 60)
    uid = pod["metadata"]["uid"]
    demand(pod["spec"].get("schedulingGates") == [{"name": "home-kube/manual-owner-release"}] and not pod["spec"].get("nodeName"))
    application_held(client, uid); runner.worker_checks(source)
    release = json.dumps({"vault": NAMESPACE, "podUID": uid, "node": "bletchley002", "transactionID": transaction,
                          "scope": "explicit-exceptional-crash-recovery-capture-only"})
    client.patch("configmap", name, [{"op": "test", "path": "/data/release.json", "value": "{}"},
        {"op": "replace", "path": "/data/release.json", "value": release}], NAMESPACE)
    client.patch("pod", name=pod["metadata"]["name"], namespace=NAMESPACE, changes=[
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {"op": "test", "path": "/spec/schedulingGates", "value": [{"name": "home-kube/manual-owner-release"}]},
        {"op": "remove", "path": "/spec/schedulingGates"}])
    pod = wait_for(candidate, lambda p: p and any("running" in c["state"] for c in p.get("status", {}).get("initContainerStatuses", [])), 180)
    demand(pod["metadata"]["uid"] == uid and pod["spec"].get("nodeName") == "bletchley002")
    application_held(client, uid)
    empty_directory_proofs = mounted_identity_proof(runner, source, uid)
    print(json.dumps({"job": name, "podUID": uid, "phase": "independent-mounted-identity-ro-noload-verified"}), flush=True)
    proof = json.dumps({"approved": True, "transactionID": transaction, "podUID": uid, "node": "bletchley002",
        "filesystemUUID": cortex["filesystemUUID"], "lunUUID": cortex["lunUUID"], "readOnlyNoRecovery": True,
        "emptyDirectoryProofs": empty_directory_proofs,
        "observedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    client.patch("configmap", name, [{"op": "test", "path": "/data/mount-proof.json", "value": "{}"},
        {"op": "replace", "path": "/data/mount-proof.json", "value": proof}], NAMESPACE)
    pod = wait_for(candidate, lambda p: p and p.get("status", {}).get("phase") in ["Succeeded", "Failed"], 360)
    demand(pod["metadata"]["uid"] == uid and pod["status"]["phase"] == "Succeeded")
    for statuses in [pod["status"]["initContainerStatuses"], pod["status"]["containerStatuses"]]:
        demand(all(c["state"].get("terminated", {}).get("exitCode") == 0 for c in statuses))
    raw = client.call("-n", NAMESPACE, "logs", pod["metadata"]["name"], "-c", "capture")
    report = json.loads(raw.strip())
    demand(report["transactionID"] == transaction and report["captureKind"] == "crash-recovery" and
           report["authenticatedDecryptionVerified"] is True and report["extractedFilesExactlyMatchedSources"] is True and
           report["sourceFilesUnchanged"] is True and report["cleanWeeklyBackup"] is False and report["applicationStarted"] is False)
    exclusive_private_file(directory / (transaction + "-result.json"), json.dumps(report).encode())
    # Stop only the completed capture's objects, using UID preconditions.
    client.delete_uid("/apis/batch/v1/namespaces/" + NAMESPACE + "/jobs/" + name, job["metadata"]["uid"])
    wait_for(lambda: client.get("-n", NAMESPACE, "get", "pods", "-l", "job-name=" + name), lambda p: not p["items"], 120)
    runner.cluster_idle(); runner.worker_checks(source)
    current = client.get("get", "pv", "obsidian-pilot-cortex")
    demand(current["metadata"]["uid"] == pv["metadata"]["uid"] and current["spec"]["iscsi"] == pv["spec"]["iscsi"])
    client.patch("pv", "obsidian-pilot-cortex", [{"op": "test", "path": "/metadata/resourceVersion", "value": current["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/mountOptions", "value": HOLD_OPTIONS}, {"op": "replace", "path": "/spec/mountOptions", "value": NORMAL_OPTIONS}])
    client.delete_uid("/api/v1/namespaces/" + NAMESPACE + "/secrets/recovery-capture-material", material["metadata"]["uid"])
    client.delete_uid("/api/v1/namespaces/" + NAMESPACE + "/configmaps/" + name, cm["metadata"]["uid"])
    client.delete_uid("/apis/coordination.k8s.io/v1/namespaces/" + NAMESPACE + "/leases/obsidian-pilot-recovery-capture", lease["metadata"]["uid"])
    print(json.dumps({**report, "destinationPVC": DESTINATION, "destinationSource": destination_source,
        "capturePodRemoved": True, "allWorkerSessionsReleased": True, "sourcePVOptionsRestored": True,
        "independentLocalKeyFile": "sensitive/obsidian-pilot/recovery-key.bin", "pilotRemainsOffline": True}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("RECOVERY_CAPTURE_REFUSED; keep pilot offline; inspect transaction/Pod/PV before any retry. Raw errors withheld.")
