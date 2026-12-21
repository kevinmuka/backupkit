"""Check the suite version and versioned documentation."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SuiteVersionTests(unittest.TestCase):
    def test_documented_version_matches_suite(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

        label = f"**Documented BackupKit version: `{version}`.**"
        documents = set(ROOT.glob("*.md"))
        required = {"README.md", "AGENTS.md", "CHANGELOG.md", "TODO.md"}
        self.assertTrue(required <= {document.name for document in documents})
        for document in sorted(documents):
            with self.subTest(document=document.name):
                self.assertIn(label, document.read_text(encoding="utf-8").splitlines())

        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(changelog, r"(?m)^## \d{4}-\d{2}-\d{2} — .+ \("
                         + re.escape(version) + r"\)$")
