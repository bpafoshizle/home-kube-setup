#!/usr/bin/env python3
"""Explicit exceptional diagnostic: temporary same-worker login, fsck -n, logout.

Caller MUST first check all workers and Kubernetes for no owners/mounts/sessions.
Reads dedicated CHAP JSON from stdin; default mode never mounts or repairs.
A separately confirmed inspection callback may mount read-only/no-journal-replay.
Not a boot hook, bootstrap, backup controller or automatic recovery procedure.
"""
import hashlib
import errno
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

TARGET = "iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex"
PORTAL = "192.168.0.43:3260"
LUN_UUID = "9a583351-01a2-45f5-abed-b38a476594dd"
FS_UUID = "256f8624-4e9c-45eb-95de-9103c3c955fe"
DEVICE = Path("/dev/disk/by-path/ip-" + PORTAL + "-iscsi-" + TARGET + "-lun-1")
RECORDS = Path("/etc/iscsi/nodes") / TARGET
IPV4_RECORD_BASE = "192.168.0.43,3260"


def demand(value):
    if not value:
        raise RuntimeError("OFFLINE_CHECK_REFUSED")


def run(args, allowed=(0,), timeout=30):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    demand(result.returncode in allowed)
    return result


def no_mounts(device=None):
    numbers = None
    if device is not None:
        info = device.stat()
        demand(stat.S_ISBLK(info.st_mode))
        numbers = f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"
    # Check every observable mount namespace, not just this command's namespace.
    for mountinfo in Path("/proc").glob("[0-9]*/mountinfo"):
        try:
            lines = mountinfo.read_text().splitlines()
        except FileNotFoundError:
            continue  # Process exited; any surviving namespace is still scanned.
        except OSError as error:
            try:
                status = (mountinfo.parent / "status").read_text()
            except FileNotFoundError:
                continue
            demand(exited_namespace(error.errno, status))
            continue
        for line in lines:
            demand(TARGET not in line)
            if numbers is not None:
                demand(line.split()[2] != numbers)


def exited_namespace(error_number, status):
    # Linux can return EINVAL for /proc/<zombie>/mountinfo after its namespace
    # reference is gone. Prove the terminal process state; never ignore EINVAL
    # (or unreadable mountinfo) for a live process.
    return error_number == errno.EINVAL and bool(re.search(r"^State:\s+[ZX]", status, re.M))


def validate_disk(disk):
    demand(disk.get("type") == "disk" and disk.get("size") == 5368709120)
    demand(disk.get("serial") == LUN_UUID and disk.get("fstype") == "ext4" and disk.get("uuid") == FS_UUID)
    demand(not disk.get("children") and not any(disk.get("mountpoints") or []))


def summarize_check(result):
    text = result.stdout + "\n" + result.stderr
    return {
        "exitCode": result.returncode,
        "uncorrectedErrorsFlag": bool(result.returncode & 4),
        "operationalErrorFlag": bool(result.returncode & 8),
        "journalReplaySkipped": "skipping journal recovery" in text.lower(),
        "journalChecksumErrorMentioned": "journal checksum" in text.lower(),
        "ioErrorMentioned": "input/output error" in text.lower() or "i/o error" in text.lower(),
        "passesObserved": [number for number in range(1, 6) if re.search(rf"^Pass {number}:", text, re.M)],
        "diagnosticSHA256": hashlib.sha256(text.encode()).hexdigest(),
        "rawOutputWithheld": True,
    }


def record_fingerprints():
    demand(not RECORDS.is_symlink())
    result = {}
    for entry in RECORDS.rglob("*"):
        demand(not entry.is_symlink())
        if entry.is_file():
            info = entry.stat()
            demand(info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o600)
            result[str(entry.relative_to(RECORDS))] = hashlib.sha256(entry.read_bytes()).hexdigest()
    return result


def is_ipv4_record(relative):
    portal = relative.split("/", 1)[0]
    # Static --op new records can omit the TPGT component; discovery records
    # include it. Both belong to the same exact address/port cleanup scope.
    return portal == IPV4_RECORD_BASE or portal.startswith(IPV4_RECORD_BASE + ",")


def main(inspection=None):
    expected = "--authorized-state-inspection" if inspection is not None else "--authorized-offline-check"
    demand(sys.argv[1:] == [expected])
    demand(os.geteuid() == 0 and os.uname().nodename == "bletchley002")
    credentials = json.load(sys.stdin)
    demand(set(credentials) == {"username", "password"})
    demand(all(isinstance(v, str) and v and not any(c in v for c in "\r\n\0") for v in credentials.values()))
    demand(Path("/etc/iscsi/initiatorname.iscsi").read_text().strip() ==
           "InitiatorName=iqn.2026-10.local.home-kube:bletchley002")
    demand(run(["iscsiadm", "-m", "session"], allowed=(21,)).returncode == 21)
    no_mounts()
    baseline = record_fingerprints()
    # Kubelet discovery can leave unrelated IPv6 records. Preserve them byte for
    # byte; require no pre-existing record for our exact IPv4 portal.
    demand(not any(is_ipv4_record(name) for name in baseline) and not DEVICE.exists())
    result = {"worker": "bletchley002", "readOnlyCheck": True, "mounted": False, "repairAttempted": False}
    if inspection is not None:
        del result["mounted"]
        result["diagnosticMode"] = "read-only-state-inspection"
    owns_record = False
    stage = "create-temporary-manual-record"
    try:
        run(["iscsiadm", "-m", "node", "-T", TARGET, "-p", PORTAL, "--op", "new"])
        owns_record = True
        records = [p for p in RECORDS.rglob("*") if p.is_file() and
                   is_ipv4_record(str(p.relative_to(RECORDS)))]
        demand(len(records) == 1 and not records[0].is_symlink())
        record = records[0]
        info = record.stat()
        demand(info.st_uid == 0)
        settings = {"node.startup": "manual", "node.session.auth.authmethod": "CHAP",
                    "node.session.auth.username": credentials["username"],
                    "node.session.auth.password": credentials["password"]}
        text = record.read_text()
        for key, value in settings.items():
            pattern = r"^" + re.escape(key) + r" = .*?$"
            text = re.sub(pattern, lambda _: key + " = " + value, text, flags=re.M) if re.search(pattern, text, re.M) else text + key + " = " + value + "\n"
        # Exact temporary record only, created by this invocation. Set private
        # mode BEFORE writing any credential. No secret-valued iscsiadm argv.
        fd = os.open(record, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
        with os.fdopen(fd, "w") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(text)
            output.flush()
            os.fsync(output.fileno())
        stage = "temporary-login"
        run(["iscsiadm", "-m", "node", "-T", TARGET, "-p", PORTAL, "--login"])
        run(["udevadm", "settle"])
        stage = "verify-device-identity-and-no-mounts"
        demand(DEVICE.exists() and DEVICE.resolve().is_block_device())
        disk, = json.loads(run(["lsblk", "-J", "-b", "-o", "TYPE,SIZE,SERIAL,FSTYPE,UUID,MOUNTPOINTS", str(DEVICE)]).stdout)["blockdevices"]
        validate_disk(disk)
        demand(not list((Path("/sys/class/block") / DEVICE.resolve().name / "holders").iterdir()))
        no_mounts(DEVICE)
        sessions = run(["iscsiadm", "-m", "session"]).stdout.splitlines()
        demand(len(sessions) == 1 and TARGET in sessions[0])
        result["exactIdentityVerified"] = True
        if inspection is None:
            stage = "read-only-unmounted-filesystem-check"
            # -n opens read-only and skips journal replay. Do not replace with -p/-y.
            check = run(["e2fsck", "-f", "-n", str(DEVICE)], allowed=(0, 4, 8, 12, 16, 32, 128), timeout=300)
            result["filesystemCheck"] = summarize_check(check)
        else:
            stage = "read-only-state-inspection"
            result["stateInspection"] = inspection(DEVICE)
        no_mounts(DEVICE)
        result["completed"] = True
    except Exception:
        result.update({"completed": False, "refusedStage": stage, "rawErrorsWithheld": True})
    finally:
        if owns_record:
            try:
                # Never log out if an unexpected consumer has mounted it.
                no_mounts(DEVICE if DEVICE.exists() else None)
                current = run(["iscsiadm", "-m", "session"], allowed=(0, 21))
                if current.returncode == 0:
                    lines = current.stdout.splitlines()
                    demand(len(lines) == 1 and TARGET in lines[0])
                    run(["iscsiadm", "-m", "node", "-T", TARGET, "-p", PORTAL, "--logout"])
                run(["iscsiadm", "-m", "session"], allowed=(21,))
                run(["iscsiadm", "-m", "node", "-T", TARGET, "-p", PORTAL, "--op", "delete"])
                demand(record_fingerprints() == baseline)
                result["temporarySessionAndCredentialRecordRemoved"] = True
                result["preExistingOtherPortalRecordsPreserved"] = True
            except Exception:
                result["temporarySessionAndCredentialRecordRemoved"] = False
                result["cleanupRequiresInvestigation"] = True
    print(json.dumps(result))
    if not result.get("completed") or not result.get("temporarySessionAndCredentialRecordRemoved"):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("OFFLINE_CHECK_REFUSED; raw errors withheld")
