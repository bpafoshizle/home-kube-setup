"""Read-only host probe, supplied on stdin by the weekly controller."""
import json
import errno
import os
from pathlib import Path
import stat
import subprocess
import sys


def demand(condition):
    if not condition:
        raise RuntimeError("WEEKLY_HOST_PROBE_REFUSED")


def device_number(block, sessions, owner):
    iscsi = block["iscsi"]
    device = Path("/dev/disk/by-path") / (
        f"ip-{iscsi['targetPortal']}-iscsi-{iscsi['iqn']}-lun-{iscsi['lun']}")
    matching = [line for line in sessions if iscsi["iqn"] in line]
    demand(len(matching) == int(bool(owner)))
    if owner:
        demand(matching[0][2].split(",")[0] == iscsi["targetPortal"])
        disk, = json.loads(subprocess.check_output(
            ["lsblk", "-Jbd", "-o", "TYPE,SERIAL,FSTYPE,UUID", str(device)], timeout=8))["blockdevices"]
        demand(disk == {"type": "disk", "serial": block["serial"], "fstype": "ext4", "uuid": block["fsUUID"]})
        rdev = device.stat().st_rdev
        return f"{os.major(rdev)}:{os.minor(rdev)}"
    demand(not device.exists() and not device.is_symlink())


def check(plan):
    demand(os.getuid() == 0 and os.uname().nodename == plan["node"])
    owner = plan.get("owner")
    session = subprocess.run(["iscsiadm", "-m", "session"], capture_output=True, text=True, timeout=8)
    demand(session.returncode in (0, 21))
    sessions = [line.split() for line in session.stdout.splitlines()]
    devices = {role: device_number(block, sessions, owner) for role, block in plan["block"].items()}
    if owner:
        demand(len(set(devices.values())) == len(devices))

    # Check each live mount namespace. /proc/1 is also read explicitly for the
    # kubelet volume path used to bind the lost+found attestation to the device.
    mounts = Path("/proc/1/mountinfo").read_text()
    seen = {Path("/proc/1/ns/mnt").stat().st_ino}
    inventories = [mounts]
    for process in Path("/proc").glob("[0-9]*"):
        try:
            inode = (process / "ns/mnt").stat().st_ino
            if inode not in seen:
                inventories.append((process / "mountinfo").read_text())
                seen.add(inode)
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as error:
            # A task that exited between reads has no remaining namespace.
            try:
                state = next(line for line in (process / "status").read_text().splitlines()
                             if line.startswith("State:")).split()[1]
            except FileNotFoundError:
                continue
            demand(error.errno in (errno.EACCES, errno.EPERM, errno.EINVAL) and state in ("Z", "X"))
    old = plan.get("absentOwner")
    for inventory in inventories:
        for line in inventory.splitlines():
            left, right = (part.split() for part in line.split(" - "))
            demand(not old or old not in left[4])
            if owner and left[2] in devices.values():
                if "/pods/" in left[4]:
                    demand(owner in left[4].split("/"))
                if plan["readOnly"]:
                    demand("ro" in left[5].split(",") and "ro" in right[2].split(",") and
                           {"noload", "norecovery"} & set(right[2].split(",")))
            if not owner:
                demand(right[1] not in plan["nfs"] and
                       not any(pv in left[4].split("/") for pv in plan["sourcePVs"]))
    if not owner:
        return {"node": plan["node"], "idle": True}

    roots = {role: [] for role in devices}
    roles = {number: role for role, number in devices.items()}
    for line in mounts.splitlines():
        left, right = (part.split() for part in line.split(" - "))
        if left[2] in roles and "/volumes/kubernetes.io~iscsi/" in left[4]:
            role = roles[left[2]]
            demand(owner in left[4].split("/") and right[0] == "ext4" and
                   Path(left[4]).name == plan["block"][role]["pv"])
            if plan["readOnly"]:
                demand("ro" in left[5].split(",") and "ro" in right[2].split(",") and
                       {"noload", "norecovery"} & set(right[2].split(",")))
            roots[role].append(Path(left[4]))
    demand(all(len(paths) == 1 for paths in roots.values()))
    proofs = []
    lost = roots["cortex"][0] / "lost+found"
    if plan["readOnly"] and (lost.exists() or lost.is_symlink()):
        info = lost.lstat()
        demand(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and info.st_nlink == 2 and not any(lost.iterdir()))
        stamp = [info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        proofs = [{"path": "/cortex/lost+found", "empty": True, "ownerUID": 0, "stamp": list(map(str, stamp))}]
    return {"node": plan["node"], "owner": owner, "mountedDeviceVerified": True,
            "blockDevices": devices, "emptyDirectoryProofs": proofs}


if __name__ == "__main__":
    demand(not sys.flags.optimize and len(sys.argv) == 2)
    print(json.dumps(check(json.loads(sys.argv[1]))))
