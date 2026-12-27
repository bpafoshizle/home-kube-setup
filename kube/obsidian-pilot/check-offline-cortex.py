#!/usr/bin/env python3
"""Explicitly approved read-only diagnostic; all-worker/cluster preflight required.

Default fsck mode never mounts. Separately authorized state mode mounts read-only
without journal replay and checks RAM-only SQLite copies. Neither mode repairs,
bootstraps, restarts apps or releases ownership. Fresh confirmation is required.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WORKERS = {"bletchley002": "192.168.0.83", "bletchley003": "192.168.0.82",
           "bletchley004": "192.168.0.81", "bletchley005": "192.168.0.80"}


def api(*args):
    result = subprocess.run(["kubectl", "--context=kubernetes-admin@kubernetes", "--request-timeout=15s",
                             *args, "-o", "json"], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0
    return json.loads(result.stdout)


def cluster_idle():
    deployment = api("-n", "obsidian-pilot", "get", "deployment", "obsidian-pilot")
    assert deployment["spec"]["replicas"] == 0
    template = deployment["spec"]["template"]["spec"]
    assert template["nodeSelector"]["kubernetes.io/hostname"] == "bletchley002"
    assert template["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}]
    for pod in api("-n", "obsidian-pilot", "get", "pods")["items"]:
        if any(v.get("persistentVolumeClaim", {}).get("claimName") in ["vault", "livesync-state", "cortex-state"]
               for v in pod["spec"].get("volumes", [])):
            assert pod["status"]["phase"] in ["Succeeded", "Failed"]
            assert not any("running" in c["state"] for c in pod["status"].get("containerStatuses", []))
    claim = api("-n", "obsidian-pilot", "get", "pvc", "cortex-state")
    assert claim["status"]["phase"] == "Bound" and claim["spec"]["volumeName"] == "obsidian-pilot-cortex"
    volume = api("get", "pv", "obsidian-pilot-cortex")
    iscsi = volume["spec"]["iscsi"]
    assert iscsi["targetPortal"] == "192.168.0.43:3260" and iscsi["lun"] == 1 and iscsi["fsType"] == "ext4"
    assert iscsi["iqn"] == "iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex"
    assert volume["spec"]["persistentVolumeReclaimPolicy"] == "Retain"
    node = api("get", "node", "bletchley002")
    assert not node["metadata"].get("deletionTimestamp")
    assert any(c["type"] == "Ready" and c["status"] == "True" for c in node["status"]["conditions"])


def ssh(address, source, args=(), payload=None, timeout=30):
    command = "sudo -n python3 -c " + shlex.quote(source) + "".join(" " + shlex.quote(a) for a in args)
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "ubuntu@" + address, command],
                          input=payload, capture_output=True, text=True, timeout=timeout)


def worker_checks(source):
    # Import the same tested no-mount scanner WITHOUT invoking its login main.
    probe = "import json,pathlib,subprocess,os,sys\nif sys.flags.optimize:raise RuntimeError('REFUSED')\nns={'__name__':'offline_check_probe'}\nexec(" + repr(source) + ",ns)\n" + """
name=os.uname().nodename
assert pathlib.Path('/etc/iscsi/initiatorname.iscsi').read_text().strip()=='InitiatorName=iqn.2026-10.local.home-kube:'+name
assert subprocess.run(['iscsiadm','-m','session'],capture_output=True).returncode==21
ns['no_mounts']()
for p in pathlib.Path('/proc').glob('[0-9]*/mountinfo'):
 try:text=p.read_text()
 except FileNotFoundError:continue
 except OSError as error:
  try:status=(p.parent/'status').read_text()
  except FileNotFoundError:continue
  assert ns['exited_namespace'](error.errno,status);continue
 assert '47322d58-1906-41d6-a7a1-1e23afa39909' not in text
print(json.dumps({'worker':name,'noSessions':True,'noPilotMounts':True,'identityMatches':True}))
"""
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        checks = list(pool.map(lambda item: (item[0], ssh(item[1], probe)), WORKERS.items()))
    for name, result in checks:
        assert result.returncode == 0
        evidence = json.loads(result.stdout)
        assert evidence == {"worker": name, "noSessions": True, "noPilotMounts": True, "identityMatches": True}
        print(json.dumps(evidence), flush=True)


def main():
    modes = (["--authorized-read-only-check"], ["--authorized-state-inspection"])
    if sys.argv[1:] not in modes or sys.flags.optimize:
        raise RuntimeError("OFFLINE_DIAGNOSTIC_REFUSED")
    cluster_idle()
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    worker_checks(source)
    cluster_idle()
    directory = ROOT / "sensitive/obsidian-pilot"
    assert not directory.is_symlink() and stat.S_IMODE(directory.stat().st_mode) == 0o700
    path = directory / "chap.json"
    assert not path.is_symlink() and stat.S_IMODE(path.stat().st_mode) == 0o600 and path.stat().st_uid == os.getuid()
    credentials = json.loads(path.read_text())
    assert set(credentials) == {"username", "password"}
    remote_source, remote_args = source, ["--authorized-offline-check"]
    inspecting = sys.argv[1:] == ["--authorized-state-inspection"]
    if inspecting:
        inspector = (ROOT / "ansible/files/inspect-obsidian-pilot-cortex-state.py").read_text()
        remote_source = "base={'__name__':'pilot_offline'}\nexec(" + repr(source) + ",base)\n" + \
            "inspector={'__name__':'pilot_inspector'}\nexec(" + repr(inspector) + ",inspector)\n" + \
            "base['main'](inspection=lambda device: inspector['inspect_state'](device,base))\n"
        remote_args = ["--authorized-state-inspection"]
    result = ssh(WORKERS["bletchley002"], remote_source, remote_args, json.dumps(credentials), 390)
    evidence = json.loads(result.stdout)
    assert evidence.get("worker") == "bletchley002" and evidence.get("readOnlyCheck") is True
    print(json.dumps(evidence), flush=True)
    assert result.returncode == 0 and evidence.get("completed") is True
    assert evidence.get("temporarySessionAndCredentialRecordRemoved") is True
    assert evidence.get("preExistingOtherPortalRecordsPreserved") is True
    if inspecting:
        assert evidence["stateInspection"]["temporaryMountAndRamCopiesRemoved"] is True
        assert evidence["stateInspection"]["sourceFilesUnchanged"] is True
    cluster_idle()
    worker_checks(source)
    print("Read-only diagnostic completed; findings require review. Pilot remains offline, with no owner released.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("OFFLINE_DIAGNOSTIC_REFUSED; keep offline and investigate; no automatic release or retry")
