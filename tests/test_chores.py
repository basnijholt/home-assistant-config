"""Regression tests for serialized config writes."""

import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class ChoresTest(unittest.TestCase):
    """Exercise the maintenance scripts in an isolated configuration directory."""

    def setUp(self):
        config = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, config)
        self.config = Path(config)

    def run_script(self, *args, **kwargs):
        """Run a script in the temporary directory and capture its result."""
        return subprocess.run(
            args, cwd=self.config, capture_output=True, timeout=5, check=False, **kwargs
        )

    def write_stub(self, name, content):
        """Write a CLI stub, or skip if the fixture mount is not executable."""
        stub = self.config / name
        stub.write_text(content, encoding="utf-8")
        stub.chmod(0o700)
        if not os.access(stub, os.X_OK):
            self.skipTest("Test stubs are not executable; set TMPDIR on an exec mount")

    def stub_env(self):
        """Use only fixture commands and no inherited shell startup hooks."""
        stub_path = str(self.config.absolute())
        if os.pathsep in stub_path:
            self.skipTest("Set TMPDIR to a path without a PATH separator")
        return {"PATH": stub_path}

    def ascii_art(self):
        """Refresh the ASCII art headers in the test configuration."""
        return self.run_script(sys.executable, "-B", REPO / "utils/ascii_art.py")

    def export(self):
        """Export the test dashboard from JSON to YAML."""
        return self.run_script(
            sys.executable,
            "-B",
            REPO / "utils/json2yaml.py",
            "input.json",
            "lovelace-ui.yaml",
        )

    def test_shared_lock_prevents_any_chores_or_export_writes(self):
        """Verify that neither writer can proceed while the lock is held."""
        bash, flock = shutil.which("bash"), shutil.which("flock")
        if not bash or not flock:
            self.skipTest("This test requires bash and flock")
        bash = Path(bash).absolute()
        (self.config / "flock").symlink_to(Path(flock).absolute())

        (self.config / "input.json").write_text(
            '{"data":{"config":{"title":"Example"}}}'
        )
        dashboard = self.config / "lovelace-ui.yaml"
        dashboard.write_text("---\ntitle: Old\n")
        (self.config / "utils").mkdir()
        for name in ("python3", "pip3", "utils/commit-readme.sh"):
            self.write_stub(name, '#!/bin/sh\necho "$0" >> tasks\n')

        env = self.stub_env()
        lock = os.open(self.config, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.run_script(bash, REPO / "chores", env=env)
            self.assertFalse((self.config / "tasks").exists())
            self.assertNotEqual(self.export().returncode, 0)
            self.assertEqual(dashboard.read_text(), "---\ntitle: Old\n")
        finally:
            os.close(lock)

        chores = self.run_script(bash, REPO / "chores", env=env)
        self.assertEqual(chores.returncode, 0, chores.stderr)
        self.assertEqual(len((self.config / "tasks").read_text().splitlines()), 5)
        export = self.export()
        self.assertEqual(export.returncode, 0, export.stderr)
        self.assertEqual(dashboard.read_text(), "---\ntitle: Example\n")

    def test_yaml_replacement_preserves_metadata_and_skips_noops(self):
        """Verify that changed files retain metadata and no-op files stay untouched."""
        dashboard = self.config / "lovelace-ui.yaml"
        body = "---\ntitle: Example\n"
        dashboard.write_text(body)
        dashboard.chmod(0o640)
        if os.geteuid() == 0:
            os.chown(dashboard, 12345, 12346)
        original = dashboard.stat()
        with dashboard.open() as old:
            updated = self.ascii_art()
            self.assertEqual(updated.returncode, 0, updated.stderr)
            self.assertEqual(old.read(), body)
        current = dashboard.stat()
        self.assertNotEqual(current.st_ino, original.st_ino)
        for field in ("st_mode", "st_uid", "st_gid"):
            self.assertEqual(getattr(current, field), getattr(original, field))
        before = dashboard.read_bytes()
        self.assertTrue(before.endswith(b"title: Example\n"))
        source = self.config / "input.json"
        source.write_text('{"data":{"config":{"title":"Example"}}}')
        for run in (self.ascii_art, self.export):
            updated = run()
            self.assertEqual(updated.returncode, 0, updated.stderr)
            self.assertEqual(dashboard.read_bytes(), before)
            self.assertEqual(dashboard.stat().st_ino, current.st_ino)
            self.assertEqual(dashboard.stat().st_mtime_ns, current.st_mtime_ns)

        source.write_text('{"data":{"config":{"title":"Edited"}}}')
        with dashboard.open("rb") as old:
            updated = self.export()
            self.assertEqual(updated.returncode, 0, updated.stderr)
            self.assertEqual(old.read(), before)
        self.assertEqual(
            dashboard.read_bytes(), before.replace(b"title: Example", b"title: Edited")
        )
        for field in ("st_mode", "st_uid", "st_gid"):
            self.assertEqual(getattr(dashboard.stat(), field), getattr(original, field))
        self.assertEqual(
            sorted(p.name for p in self.config.iterdir()),
            ["input.json", "lovelace-ui.yaml"],
        )

    def test_readme_updates_generated_sections_and_skips_noop(self):
        """Run the README entry point twice with fixture files and no real CLI tools."""
        readme = self.config / "README.md"
        readme.write_text(
            "[![HA Version](old)](old)\n"
            "<!-- start-automations -->\nOld automations\n<!-- end-automations -->\n"
            "<!-- start-table -->\nOld table\n<!-- end-table -->\n"
            "<!-- start-addons -->\nKeep this list\n<!-- end-addons -->\n",
            encoding="utf-8",
        )
        (self.config / ".HA_VERSION").write_text("1.2.3", encoding="utf-8")
        automations = self.config / "automations"
        automations.mkdir()
        (automations / "example.yaml").write_text(
            '---\n- alias: "Test: refresh café"\n', encoding="utf-8"
        )
        commit = "a" * 40
        self.write_stub("git", f"#!/bin/sh\nprintf '%s\\n' {commit}\n")
        env = self.stub_env()
        command = (sys.executable, "-B", REPO / "utils/update-readme.py")

        result = self.run_script(*command, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        updated = readme.read_text(encoding="utf-8")
        self.assertIn("core/releases/tag/1.2.3", updated)
        self.assertIn("[Refresh café]", updated)
        self.assertIn(f"/blob/{commit}/automations/example.yaml#L2", updated)
        self.assertIn("<table>", updated)
        self.assertNotIn("\nOld ", updated)
        self.assertIn(
            "<!-- start-addons -->\nKeep this list\n<!-- end-addons -->", updated
        )

        before = readme.stat()
        result = self.run_script(*command, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(readme.read_text(encoding="utf-8"), updated)
        after = readme.stat()
        self.assertEqual(after.st_ino, before.st_ino)
        self.assertEqual(after.st_mtime_ns, before.st_mtime_ns)

    def test_unmatched_header_and_symlink_are_not_rewritten(self):
        """Verify that neither symlinks nor malformed headers are rewritten."""
        target = self.config / "body.txt"
        body = "---\n#-\n# interrupted header\ntitle: Example\n"
        target.write_text(body)
        dashboard = self.config / "lovelace-ui.yaml"
        dashboard.symlink_to(target)
        self.ascii_art()
        self.assertTrue(dashboard.is_symlink())
        self.assertEqual(target.read_text(), body)
        (self.config / "input.json").write_text(
            '{"data":{"config":{"title":"Exported"}}}'
        )
        self.assertNotEqual(self.export().returncode, 0)
        self.assertEqual(target.read_text(), body)
        broken = self.config / "broken.yaml"
        broken.write_text(body)
        self.assertNotEqual(self.ascii_art().returncode, 0)
        self.assertEqual(broken.read_text(), body)


if __name__ == "__main__":
    unittest.main()
