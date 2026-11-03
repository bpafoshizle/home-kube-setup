"""Separately approved diagnostic; called only inside the guarded offline session.

Original filesystem: block-read-only + ext4 ro,noload,nodev,nosuid,noexec.
SQLite runs against private, bounded, unswapped tmpfs copies ONLY. No app/server,
credential/session activation, repair, source WAL checkpoint or durable fallback.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import time

MAX_COPY_BYTES = 128 * 1024 * 1024
DATABASES = ("index.db", "oauth.db")
DB_FILES = tuple(name + suffix for name in DATABASES for suffix in ("", "-wal", "-shm"))
MARKERS = (".pilot-storage.json", ".pilot-cortex-state.json")


def demand(value):
    if not value:
        raise RuntimeError("STATE_INSPECTION_REFUSED")


def metadata(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mode, info.st_mtime_ns, info.st_ctime_ns)


def read_regular(path, maximum):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
        before = os.fstat(source.fileno())
        demand(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= maximum)
        value = source.read(maximum + 1)
        demand(len(value) == before.st_size and metadata(os.fstat(source.fileno())) == metadata(before))
        return value


def validate_markers(root, expected):
    storage = json.loads(read_regular(root / MARKERS[0], 16384))
    state = json.loads(read_regular(root / MARKERS[1], 16384))
    demand(storage.get("vault") == "obsidian-pilot" and storage.get("lun_uuid") == expected["lun"] and
           storage.get("filesystem_uuid") == expected["filesystem"])
    demand(state.get("vault") == "obsidian-pilot" and state.get("initialized") is True and
           state.get("image") == "sha256:2ad32d433956fa96764ca6afffee9470ec4f1cd51dcb734615f52b121be8b0e5")


def file_inventory(root):
    names = sorted(entry.name for entry in root.iterdir())
    demand(set(names) <= set(DB_FILES + MARKERS + ("lost+found",)))
    demand(set(DATABASES + MARKERS) <= set(names))
    lost = root / "lost+found"
    if "lost+found" in names:
        demand(not lost.is_symlink() and lost.is_dir() and not any(lost.iterdir()))
    files = {}
    total = 0
    for name in names:
        if name == "lost+found":
            continue
        info = (root / name).lstat()
        allowed_owners = (0, 1000) if name == ".pilot-storage.json" else (1000,)
        demand(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid in allowed_owners and info.st_size >= 0)
        if name in DATABASES:
            demand(info.st_size > 0)
        if name in DB_FILES:
            demand(stat.S_IMODE(info.st_mode) == 0o600)
            total += info.st_size
        if name == ".pilot-cortex-state.json":
            demand(stat.S_IMODE(info.st_mode) == 0o600)
        files[name] = metadata(info)
    demand(total <= MAX_COPY_BYTES)
    return files


def copy_databases(root, copies, inventory):
    hashes = {}
    for name in DB_FILES:
        if name not in inventory:
            continue
        with os.fdopen(os.open(root / name, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source, \
                os.fdopen(os.open(copies / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as target:
            demand(metadata(os.fstat(source.fileno())) == inventory[name])
            hash_value = hashlib.sha256()
            count = 0
            while chunk := source.read(65536):
                count += len(chunk)
                demand(count <= inventory[name][2])
                target.write(chunk)
                hash_value.update(chunk)
            target.flush()
            demand(count == inventory[name][2] and metadata(os.fstat(source.fileno())) == inventory[name])
            hashes[name] = hash_value.hexdigest()
    return hashes


def check_sqlite_copy(database):
    started = time.monotonic()
    connection = None
    try:
        connection = sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=5)
        connection.set_progress_handler(lambda: int(time.monotonic() - started > 30), 10000)
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute("PRAGMA integrity_check(100)").fetchmany(101)
        integrity_ok = rows == [("ok",)]
        foreign = connection.execute("PRAGMA foreign_key_check").fetchmany(101)
        return {"integrityCheckCompleted": True, "integrityOK": integrity_ok,
                "integrityProblemCountCapped": 0 if integrity_ok else len(rows),
                "foreignKeyOK": len(foreign) == 0, "foreignKeyProblemCountCapped": len(foreign),
                "rawResultsWithheld": True}
    except sqlite3.DatabaseError as error:
        message = str(error).lower()
        if "no such module" in message or "no such tokenizer" in message:
            category = "UNSUPPORTED_SQLITE_FEATURE"
        elif (getattr(error, "sqlite_errorcode", 0) & 0xff) in (11, 26) or \
                "file is not a database" in message or "database disk image is malformed" in message:
            category = "SQLITE_CORRUPT_OR_NOT_DATABASE"
        elif "interrupted" in message:
            category = "SQLITE_CHECK_DEADLINE"
        else:
            category = "SQLITE_CHECK_REFUSED"
        return {"integrityCheckCompleted": False, "integrityOK": False,
                "failureCategory": category, "rawResultsWithheld": True}
    finally:
        if connection is not None:
            connection.close()


def own_mount(mountpoint, device):
    number = f"{os.major(device.stat().st_rdev)}:{os.minor(device.stat().st_rdev)}"
    matches = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ")
        fields = left.split()
        if fields[4] == str(mountpoint):
            matches.append((fields, right.split()))
    if not matches:
        return False
    demand(len(matches) == 1)
    left, right = matches[0]
    demand(left[2] == number and right[0] == "ext4" and "ro" in left[5].split(","))
    demand("ro" in right[2].split(",") and set(right[2].split(",")) & {"noload", "norecovery"})
    return True


def inspect_state(device, support):
    run = support["run"]
    demand(run(["findmnt", "-n", "-T", "/run", "-o", "FSTYPE"]).stdout.strip() == "tmpfs")
    demand(len(Path("/proc/swaps").read_text().splitlines()) == 1)
    temporary = Path(tempfile.mkdtemp(prefix="obsidian-pilot-inspect-", dir="/run"))
    mountpoint, copies = temporary / "source", temporary / "copies"
    mountpoint.mkdir(mode=0o700)
    copies.mkdir(mode=0o700)
    inspection = {"sourceMountReadOnly": True, "sourceJournalReplay": False,
                  "sqliteChecksOnRamCopiesOnly": True, "sqliteVersion": sqlite3.sqlite_version,
                  "noActiveSwap": True, "rawStateWithheld": True}
    try:
        # Read-only device bit is additional protection, local to this temporary
        # session's device. Never set it back writable; logout removes the device.
        run(["blockdev", "--setro", str(device)])
        demand(run(["blockdev", "--getro", str(device)]).stdout.strip() == "1")
        run(["mount", "-t", "ext4", "-o", "ro,noload,nodev,nosuid,noexec", str(device), str(mountpoint)])
        demand(own_mount(mountpoint, device))
        validate_markers(mountpoint, {"lun": support["LUN_UUID"], "filesystem": support["FS_UUID"]})
        before = file_inventory(mountpoint)
        free = os.statvfs(copies)
        demand(free.f_bavail * free.f_frsize > 2 * sum(item[2] for item in before.values()) + 16 * 1024 * 1024)
        hashes = copy_databases(mountpoint, copies, before)
        inspection["markersVerified"] = True
        inspection["databaseFilesCopied"] = len(hashes)
        inspection["sqlite"] = {name: check_sqlite_copy(copies / name) for name in DATABASES}
        # Re-read ALL original database/companion bytes after opening the copies.
        # Never use immutable=1 on originals: it could silently ignore pending WAL.
        demand(file_inventory(mountpoint) == before)
        for name, expected in hashes.items():
            hash_value = hashlib.sha256()
            with os.fdopen(os.open(mountpoint / name, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
                while chunk := source.read(65536):
                    hash_value.update(chunk)
            demand(hash_value.hexdigest() == expected)
        validate_markers(mountpoint, {"lun": support["LUN_UUID"], "filesystem": support["FS_UUID"]})
        demand(own_mount(mountpoint, device) and run(["blockdev", "--getro", str(device)]).stdout.strip() == "1")
        inspection["sourceFilesUnchanged"] = True
        inspection["blockDeviceReadOnly"] = True
    finally:
        # Only unmount the verified exact temporary mount. No force/lazy unmount.
        if own_mount(mountpoint, device):
            run(["umount", str(mountpoint)])
        demand(not own_mount(mountpoint, device))
        # Exact known RAM files only; no broad recursive deletion and no source
        # writes. SQLite may create a journal in the private copy directory.
        allowed = set(DB_FILES) | {name + "-journal" for name in DATABASES}
        for entry in copies.iterdir():
            demand(entry.name in allowed and entry.is_file() and not entry.is_symlink())
            entry.unlink()
        copies.rmdir()
        mountpoint.rmdir()
        temporary.rmdir()
        inspection["temporaryMountAndRamCopiesRemoved"] = True
    return inspection
