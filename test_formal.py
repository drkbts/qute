"""Unittest integration verifying Qute's Lean 4 formal proofs in `formal/`."""

import glob
import os
import re
import shutil
import subprocess
import unittest

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
FORMAL_DIR = os.path.join(REPO_ROOT, "formal")


def _find_lake() -> str | None:
    lake = shutil.which("lake")
    if lake:
        return lake
    elan_lake = os.path.expanduser("~/.elan/bin/lake")
    if os.path.isfile(elan_lake) and os.access(elan_lake, os.X_OK):
        return elan_lake
    return None


class TestFormalVerification(unittest.TestCase):
    """Checks that Lean 4 proofs have no sorry/axiom placeholders and compile cleanly."""

    def test_no_sorry_or_axiom_in_lean_proofs(self):
        lean_files = sorted(glob.glob(os.path.join(FORMAL_DIR, "**", "*.lean"), recursive=True))
        self.assertGreaterEqual(len(lean_files), 5, "Expected Lean 4 proof files in formal/")

        forbidden = re.compile(r"\b(sorry|axiom|admit)\b")
        for path in lean_files:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            # Strip line comments and block comments before checking
            content = re.sub(r"/-.*?-/", "", content, flags=re.DOTALL)
            content = re.sub(r"--.*", "", content)
            match = forbidden.search(content)
            self.assertIsNone(
                match,
                f"Forbidden placeholder '{match.group(0) if match else ''}' found in {path}",
            )

    def test_lake_build_passes(self):
        lake = _find_lake()
        if lake is None:
            self.skipTest("Lean 4 `lake` binary not installed on PATH or ~/.elan/bin")

        env = os.environ.copy()
        elan_bin = os.path.expanduser("~/.elan/bin")
        if os.path.isdir(elan_bin):
            env["PATH"] = f"{elan_bin}:{env.get('PATH', '')}"

        proc = subprocess.run(
            [lake, "build"],
            cwd=FORMAL_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"`lake build` failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
