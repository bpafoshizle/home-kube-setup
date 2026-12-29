#!/usr/bin/env python3
"""Guarded one-shot ext4 initializer for the homelab-postgresql iSCSI LUN on bletchley005."""
import argparse
import json
import os
from pathlib import Path
import subprocess

MOUNT = Path("/run/homelab-postgresql-init")


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lun-uuid", required=True)
    parser.add_argument("--fs-uuid", required=True)
    parser.add_argument("--scsi-lun", type=int, required=True)
    parser.add_argument("--expected-bytes", type=int, default=21474836480)
    parser.add_argument("--initialize-blank-lun", action="store_true")
    args = parser.parse_args()

    device_path = Path(
        f"/dev/disk/by-path/ip-192.168.0.43:3260-iscsi-"
        f"iqn.2000-01.com.synology:lynott.homelab-postgresql-lun-{args.scsi_lun}"
    )

    require(os.geteuid() == 0, "Root is required")
    require(os.uname().nodename == "bletchley005", "Not the authorized owner (bletchley005)")
    require(device_path.is_block_device(), f"Expected device path is absent: {device_path}")
    device = device_path.resolve()

    tree = json.loads(
        run(
            "lsblk", "--json", "--bytes", "--output",
            "NAME,TYPE,SIZE,SERIAL,FSTYPE,MOUNTPOINTS",
            str(device),
        )
    )
    (disk,) = tree["blockdevices"]
    require(
        disk["type"] == "disk" and disk["size"] == args.expected_bytes,
        f"Unexpected device type/capacity: got {disk['type']} / {disk['size']}, expected {args.expected_bytes}",
    )
    require(
        disk["serial"] == args.lun_uuid,
        f"NAS LUN UUID mismatch: got {disk['serial']}, expected {args.lun_uuid}",
    )
    require(
        not disk.get("children") and not disk.get("fstype") and not any(disk.get("mountpoints") or []),
        "Device already has partitions, filesystem, or mounts; refusing to format",
    )
    require(
        not list((Path("/sys/class/block") / device.name / "holders").iterdir()),
        "Device has holders",
    )
    require(
        not run("wipefs", "--no-act", "--noheadings", str(device)),
        "Unexpected disk signature found; refusing to format",
    )
    probe = subprocess.run(["blkid", "-p", str(device)], capture_output=True)
    require(probe.returncode == 2 and not probe.stdout, "Device is not blank per blkid")

    # Verify first 64 MiB and last 64 MiB are all-zero (fast safety guard on 20 GiB LUN;
    # wipefs + blkid already checked all known filesystem/partition signatures).
    chunk_size = 8 * 1024 * 1024
    zero_chunk = bytes(chunk_size)
    with device.open("rb", buffering=0) as src:
        for _ in range(8):
            data = src.read(chunk_size)
            require(data == zero_chunk, "Nonzero data found at start of device; refusing to format")
        src.seek(args.expected_bytes - 8 * chunk_size)
        for _ in range(8):
            data = src.read(chunk_size)
            require(data == zero_chunk, "Nonzero data found at end of device; refusing to format")

    print(
        f"Verified path={device_path}, LUN={args.scsi_lun}, serial={args.lun_uuid}, "
        f"bytes={args.expected_bytes}, blank check passed",
        flush=True,
    )

    if not args.initialize_blank_lun:
        print("Check only: no format or mount performed")
        return

    require(not MOUNT.exists(), "Initialization mountpoint already exists")
    # -m 1 reserves 1% for root (instead of 5%) on a dedicated DB volume
    subprocess.run(
        ["mkfs.ext4", "-m", "1", "-L", "homelab-pg", "-U", args.fs_uuid, str(device_path)],
        check=True,
    )
    require(
        run("blkid", "-s", "UUID", "-o", "value", str(device_path)) == args.fs_uuid,
        "Filesystem UUID readback failed",
    )

    MOUNT.mkdir(mode=0o700)
    mounted = False
    try:
        subprocess.run(
            ["mount", "-t", "ext4", "-o", "noatime,nodiratime,nosuid,nodev,noexec,errors=remount-ro",
             str(device_path), str(MOUNT)],
            check=True,
        )
        mounted = True
        marker = MOUNT / ".homelab-pg-storage.json"
        with marker.open("x") as output:
            json.dump(
                {
                    "workload": "postgresql",
                    "lun_uuid": args.lun_uuid,
                    "filesystem_uuid": args.fs_uuid,
                    "scsi_lun": args.scsi_lun,
                    "expected_bytes": args.expected_bytes,
                },
                output,
                indent=2,
            )
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        dir_fd = os.open(MOUNT, os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        subprocess.run(["sync", "-f", str(MOUNT)], check=True)
        print("Single-owner ext4 format, identity sentinel, and sync completed")
    finally:
        if mounted:
            subprocess.run(["umount", str(MOUNT)], check=True)
        MOUNT.rmdir()

    subprocess.run(["e2fsck", "-f", "-n", str(device_path)], check=True)
    print("Unmounted; e2fsck -f -n passed.")


if __name__ == "__main__":
    main()
