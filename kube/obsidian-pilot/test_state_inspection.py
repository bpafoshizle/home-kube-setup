"""Synthetic source/copy tests. No SSH, sessions, real mounts or real state."""
import ast
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2] / "ansible/files/inspect-obsidian-pilot-cortex-state.py"
spec = importlib.util.spec_from_file_location("state_inspector", SOURCE)
inspector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspector)


class StateInspectionTests(unittest.TestCase):
    def markers(self, root):
        expected = {"lun": "synthetic-lun", "filesystem": "synthetic-fs"}
        (root / ".pilot-storage.json").write_text(json.dumps({"vault": "obsidian-pilot", "lun_uuid": expected["lun"],
                                                            "filesystem_uuid": expected["filesystem"]}))
        (root / ".pilot-cortex-state.json").write_text(json.dumps({"vault": "obsidian-pilot", "initialized": True,
            "image": "sha256:2ad32d433956fa96764ca6afffee9470ec4f1cd51dcb734615f52b121be8b0e5"}))
        return expected

    def test_matching_markers_pass_without_printing_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = self.markers(root)
            inspector.validate_markers(root, expected)

    def test_wrong_identity_or_image_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = self.markers(root)
            with self.assertRaises(RuntimeError):
                inspector.validate_markers(root, {**expected, "lun": "other-lun"})
            (root / ".pilot-cortex-state.json").write_text('{"vault":"obsidian-pilot","initialized":true,"image":"wrong"}')
            with self.assertRaises(RuntimeError):
                inspector.validate_markers(root, expected)

    def test_marker_symlink_and_overlarge_file_refuse(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "private").write_bytes(b"synthetic-private")
            (root / "link").symlink_to(root / "private")
            with self.assertRaises(OSError):
                inspector.read_regular(root / "link", 100)
            with self.assertRaises(RuntimeError):
                inspector.read_regular(root / "private", 2)

    def test_sqlite_checks_use_complete_wal_copies_and_leave_original_bytes_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root, copies = Path(directory) / "source", Path(directory) / "copies"
            root.mkdir(); copies.mkdir()
            connections = []
            try:
                for name in inspector.DATABASES:
                    connection = sqlite3.connect(root / name)
                    connections.append(connection)
                    connection.execute("PRAGMA journal_mode=WAL")
                    connection.execute("PRAGMA wal_autocheckpoint=0")
                    connection.execute("CREATE TABLE fixture(value TEXT)")
                    connection.execute("INSERT INTO fixture VALUES ('synthetic-private')")
                    connection.commit()
                before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
                inventory = {p.name: inspector.metadata(p.stat()) for p in root.iterdir()}
                hashes = inspector.copy_databases(root, copies, inventory)
                self.assertTrue({"index.db-wal", "oauth.db-wal"} <= hashes.keys())
                for name in inspector.DATABASES:
                    value = inspector.check_sqlite_copy(copies / name)
                    self.assertTrue(value["integrityOK"] and value["foreignKeyOK"] and value["integrityCheckCompleted"])
                    with sqlite3.connect(copies / name) as connection:
                        self.assertEqual(connection.execute("SELECT COUNT(*) FROM fixture").fetchone(), (1,))
                self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()})
            finally:
                for connection in connections:
                    connection.close()

    def test_corrupt_copy_is_not_declared_healthy_or_printed(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "index.db"
            database.write_bytes(b"private synthetic corruption")
            value = inspector.check_sqlite_copy(database)
            self.assertFalse(value["integrityOK"])
            self.assertFalse(value["integrityCheckCompleted"])
            self.assertEqual(value["failureCategory"], "SQLITE_CORRUPT_OR_NOT_DATABASE")
            self.assertNotIn("private synthetic", str(value))

    def test_missing_sqlite_feature_is_not_mislabeled_corruption(self):
        with patch.object(inspector.sqlite3, "connect", side_effect=sqlite3.OperationalError("no such module: private-extension")):
            value = inspector.check_sqlite_copy(Path("/synthetic-copy/index.db"))
        self.assertEqual(value["failureCategory"], "UNSUPPORTED_SQLITE_FEATURE")
        self.assertFalse(value["integrityOK"])
        self.assertNotIn("private-extension", str(value))

    def test_unknown_original_state_refuses_instead_of_silent_omission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "unexpected-state").write_text("synthetic")
            with self.assertRaises(RuntimeError):
                inspector.file_inventory(root)

    def test_source_code_never_requests_writable_mount_or_journal_replay(self):
        calls = []
        for call in ast.walk(ast.parse(SOURCE.read_text())):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "run" and call.args and isinstance(call.args[0], ast.List):
                calls.append([arg.value for arg in call.args[0].elts if isinstance(arg, ast.Constant)])
        self.assertIn(["mount", "-t", "ext4", "-o", "ro,noload,nodev,nosuid,noexec"], calls)
        self.assertIn(["blockdev", "--setro"], calls)
        self.assertNotIn(["blockdev", "--setrw"], calls)
        self.assertEqual([cmd for cmd in calls if cmd[0] == "umount"], [["umount"]])
        self.assertTrue(all(cmd[0] not in ["e2fsck", "mkfs", "mkfs.ext4", "reboot"] for cmd in calls))

    def mocked_scope(self, directory, *, fail=False):
        temporary = Path(directory) / "private-ram-scope"
        temporary.mkdir(mode=0o700)
        commands = []
        def run(args):
            commands.append(args)
            return subprocess.CompletedProcess(args, 0, "tmpfs\n" if args[0] == "findmnt" else "1\n", "")
        original_read = Path.read_text
        def read(path, *args, **kwargs):
            if str(path) == "/proc/swaps":
                return "Filename\tType\tSize\tUsed\tPriority\n"
            return original_read(path, *args, **kwargs)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(inspector.tempfile, "mkdtemp", return_value=str(temporary)))
        stack.enter_context(patch.object(Path, "read_text", read))
        stack.enter_context(patch.object(inspector, "validate_markers"))
        stack.enter_context(patch.object(inspector, "file_inventory", return_value={}))
        stack.enter_context(patch.object(inspector, "copy_databases", return_value={}))
        stack.enter_context(patch.object(inspector.os, "statvfs", return_value=types.SimpleNamespace(f_bavail=100000, f_frsize=4096)))
        stack.enter_context(patch.object(inspector, "own_mount", side_effect=[True, True, False] if fail else [True, True, True, False]))
        stack.enter_context(patch.object(inspector, "check_sqlite_copy", side_effect=RuntimeError("synthetic-failure") if fail else None,
                                        return_value={"integrityOK": True, "foreignKeyOK": True}))
        return temporary, commands, {"run": run, "LUN_UUID": "synthetic", "FS_UUID": "synthetic"}

    def test_mocked_scope_cleans_mount_and_ram_copies_without_source_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary, commands, support = self.mocked_scope(directory)
            value = inspector.inspect_state(Path("/synthetic-device"), support)
            self.assertTrue(value["sourceFilesUnchanged"] and value["temporaryMountAndRamCopiesRemoved"])
            self.assertFalse(temporary.exists())
            self.assertEqual(len([c for c in commands if c[0] == "umount"]), 1)

    def test_mocked_sqlite_failure_still_unmounts_and_removes_private_ram_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary, commands, support = self.mocked_scope(directory, fail=True)
            with self.assertRaises(RuntimeError):
                inspector.inspect_state(Path("/synthetic-device"), support)
            self.assertFalse(temporary.exists())
            self.assertEqual(len([c for c in commands if c[0] == "umount"]), 1)


if __name__ == "__main__":
    unittest.main()
