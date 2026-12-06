"""The pin bundle holds the pinned commit, verifies, and clones back."""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import pinbundle


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    ).stdout.strip()


class PinBundleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.clone = base / "runtime"
        self.clone.mkdir()
        git(self.clone, "init", "-q")
        (self.clone / "a.txt").write_text("one", encoding="utf-8")
        git(self.clone, "add", "a.txt")
        git(self.clone, "commit", "-q", "-m", "one")
        self.pin = git(self.clone, "rev-parse", "HEAD")
        (self.clone / "a.txt").write_text("two", encoding="utf-8")
        git(self.clone, "commit", "-q", "-am", "two")  # past the pin
        self.patches = base / "patches"
        (self.patches / "rdna").mkdir(parents=True)
        (self.patches / "rdna" / "UPSTREAM.toml").write_text(
            f'repo = "https://example.invalid/gone"\ncommit = "{self.pin}"\n', encoding="utf-8")
        self.out = base / "backup"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_the_bundle_holds_the_pin_and_clones_back(self) -> None:
        path = pinbundle.bundle("rdna", self.clone, self.out, root=self.patches)
        self.assertEqual(path.name, f"rdna-{self.pin[:8]}.bundle")
        self.assertTrue(pinbundle.verify(path, self.pin))
        restored = Path(self.tmp.name) / "restored"
        subprocess.run(["git", "clone", "-q", "-b", "kalaga-pin-rdna", str(path), str(restored)], check=True, capture_output=True)
        self.assertEqual(git(restored, "rev-parse", "HEAD"), self.pin)
        self.assertEqual((restored / "a.txt").read_text(encoding="utf-8"), "one")
        # The clone is left as it was: no branch of ours behind.
        self.assertNotIn("kalaga-pin", git(self.clone, "branch", "--list"))

    def test_a_clone_without_the_pin_is_refused(self) -> None:
        (self.patches / "rdna" / "UPSTREAM.toml").write_text(
            'repo = "x"\ncommit = "0123456789012345678901234567890123456789"\n', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "does not hold"):
            pinbundle.bundle("rdna", self.clone, self.out, root=self.patches)
        self.assertFalse(self.out.exists())

    def test_verify_refuses_a_file_that_is_not_a_bundle(self) -> None:
        bogus = Path(self.tmp.name) / "bogus.bundle"
        bogus.write_text("not a bundle", encoding="utf-8")
        self.assertFalse(pinbundle.verify(bogus))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pinbundle.main(["--verify", str(bogus)]), 1)
        self.assertIn("NOT a whole bundle", out.getvalue())


if __name__ == "__main__":
    unittest.main()
