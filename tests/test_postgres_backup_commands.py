#!/usr/bin/env python3
"""Synthetic integration tests via the three public Make targets."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
DUMP = (
    b"--\n-- PostgreSQL database dump\n--\n"
    b"\\restrict FakeKey\nCOPY public.test (t) FROM stdin;\n\\N\n\\\\example\n\\.\n"
    b"--\n-- PostgreSQL database dump complete\n--\n\\unrestrict FakeKey\n"
)
NAME = "test_db-20200101_000000.sql.gz"
FAKE = r"""#!/usr/bin/env python3
import hashlib, json, os, pathlib, sys
args, name = sys.argv[1:], pathlib.Path(sys.argv[0]).name
fixture = pathlib.Path(os.environ['FIXTURE'])
if name == 'ssh':
    if os.environ.get('TEST_SSH_FAIL'):
        sys.exit(1)
    remote = (fixture / 'remote.gz').read_bytes()
    digest = hashlib.sha256(remote).hexdigest()
    if os.environ.get('TEST_BAD_DIGEST'):
        digest = '0' * 64
    print(json.dumps([os.environ['REMOTE_NAME'], digest]), flush=True)
    sys.stdout.buffer.write(remote)
elif args[0] == 'compose':
    print('f' * 64)
elif args[0] == 'inspect':
    print('f' * 64 + ' /test_db_dev')
elif 'pg_dump' in args:
    sys.stdout.buffer.write((fixture / 'dump.sql').read_bytes())
    sys.exit(int(os.environ.get('TEST_DUMP_FAIL', '0')))
elif 'psql' in args:
    assert '-1' in args and '-X' in args and 'ON_ERROR_STOP=1' in args
    (fixture / 'restored.sql').write_bytes(sys.stdin.buffer.read())
    sys.exit(int(os.environ.get('TEST_RESTORE_FAIL', '0')))
else:
    sys.exit(2)
"""


class MakeBackupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / "app"
        self.repo.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for executable in ["ssh", "docker"]:
            path = self.bin / executable
            path.write_text(FAKE)
            path.chmod(0o700)
        for path in ["Makefile", "scripts/backup-db.sh", "scripts/restore-db.sh", "tools/postgres_backup.py"]:
            dest = self.repo / path
            dest.parent.mkdir(exist_ok=True)
            shutil.copy2(SOURCE / path, dest)
        check = self.repo / "scripts/check-invariants.sh"
        check.write_text("#!/bin/sh\nexit 0\n")
        check.chmod(0o700)
        for mode in ("dev", "prod"):
            (self.repo / (".env." + mode)).write_text(
                f"APP_ENV={mode}\nAPP_SLUG=test\nPOSTGRES_USER=test_pg_user\nPOSTGRES_DB=test_pg_db\n"
            )
        (self.repo / ".env").symlink_to(".env.dev")
        (self.repo / ".env.local").touch()
        parent = self.base / ".local/state/postgres-backup"
        parent.mkdir(mode=0o700, parents=True)
        self.backup = parent / "test"
        self.backup.mkdir(mode=0o700)
        (self.repo / "backup").symlink_to(self.backup, target_is_directory=True)
        (self.base / "dump.sql").write_bytes(DUMP)
        (self.base / "remote.gz").write_bytes(gzip.compress(DUMP))
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        HOME=str(self.base), FIXTURE=str(self.base), REMOTE_NAME=NAME)

    def make(self, *args, answer="", **env):
        return subprocess.run(
            ["make", *args], cwd=self.repo, input=answer, text=True,
            capture_output=True, env=self.env | env,
        )

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_round_trip_and_pull_precedes_newer_local_archive(self):
        self.assert_ok(self.make("backup"))
        self.assertEqual(len(list(self.backup.glob("*.sql.gz"))), 1)
        self.assert_ok(self.make("pull-prod-db"))
        restored = self.make("restore", answer="y\n")
        self.assert_ok(restored)
        self.assertIn(NAME, restored.stdout)
        self.assertTrue((self.base / "restored.sql").read_bytes().endswith(DUMP))

    def test_failed_dump_is_not_published(self):
        self.assertNotEqual(self.make("backup", TEST_DUMP_FAIL="1").returncode, 0)
        self.assertEqual(list(self.backup.glob("*.sql.gz")), [])

    def test_wrong_digest_missing_and_empty_are_rejected(self):
        self.assertNotEqual(self.make("pull-prod-db", TEST_BAD_DIGEST="1").returncode, 0)
        self.assertNotEqual(self.make("pull-prod-db", TEST_SSH_FAIL="1").returncode, 0)
        (self.base / "remote.gz").write_bytes(gzip.compress(b""))
        self.assertNotEqual(self.make("pull-prod-db").returncode, 0)
        self.assertFalse((self.backup / NAME).exists())

    def test_conflict_preserved_and_identical_reusable(self):
        destination = self.backup / NAME
        destination.write_bytes(b"ancienne copie")
        destination.chmod(0o600)
        self.assertNotEqual(self.make("pull-prod-db").returncode, 0)
        self.assertEqual(destination.read_bytes(), b"ancienne copie")
        destination.unlink()
        self.assert_ok(self.make("pull-prod-db"))
        self.assert_ok(self.make("pull-prod-db"))
        self.assertEqual(destination.stat().st_mode & 0o777, 0o600)

    def test_guards_and_cancel(self):
        link = self.repo / ".env"
        link.unlink()
        link.symlink_to(".env.prod")
        for target in ("pull-prod-db", "restore"):
            self.assertNotEqual(self.make(target, answer="y\n").returncode, 0)
        link.unlink()
        link.symlink_to(".env.dev")
        self.assert_ok(self.make("pull-prod-db"))
        self.assert_ok(self.make("restore", answer="n\n"))
        self.assertFalse((self.base / "restored.sql").exists())
        (self.repo / "backup").unlink()
        (self.repo / "backup").mkdir(mode=0o700)
        self.assertNotEqual(self.make("pull-prod-db").returncode, 0)

    def test_restore_failure_returns_error_without_dump_content(self):
        self.assert_ok(self.make("pull-prod-db"))
        failed = self.make("restore", answer="y\n", TEST_RESTORE_FAIL="1")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("COPY public", failed.stdout + failed.stderr)


if __name__ == "__main__":
    unittest.main()
