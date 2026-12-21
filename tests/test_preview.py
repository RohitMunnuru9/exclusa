"""Exercise the Python package the browser runs, including edits that change a verdict."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from exclusa import Error
from exclusa.preview import preview
from tools.build import build


class Preview(unittest.TestCase):
    def test_one_character_edit(self):
        paths = ["config/.env.example", "config/.env", "README.md"]
        before = preview("config/\n!config/.env.example", paths)
        after = preview("config/*\n!config/.env.example", paths)
        self.assertEqual(before[0]["blocked"], [2])
        self.assertEqual(before[0]["parent"], "config")
        self.assertEqual([d["ignored"] for d in before], [True, True, False])
        self.assertEqual([d["ignored"] for d in after], [False, True, False])
        self.assertEqual(after[0]["line"], 2)

    def test_examples(self):
        for rule, path, ignored in [("*.log\n!important.log\n*.log", "important.log", True),
                                    ("src/**/test.py", "src/test.py", True), ("caf?", "café", False),
                                    ("caf??", "café", True), ("out/", "out", False), ("out/", "out/", True)]:
            self.assertEqual(preview(rule, [path])[0]["ignored"], ignored)
        self.assertTrue(preview("*.LOG", ["debug.log"], ignorecase=True)[0]["ignored"])

    def test_invalid_path(self):
        for path in ("../outside", "/absolute", "a\\b", ""):
            with self.assertRaises(Error):
                preview("*", [path])

    def test_offline_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            target = build(Path(folder))
            (Path(folder) / ".gitignore").write_bytes(b"config/\n!config/.env.example\n")
            result = subprocess.run([sys.executable, "-I", str(target), "explain", "config/.env.example"],
                                    cwd=folder, text=True, capture_output=True, check=True)
            self.assertIn(".gitignore:2", result.stdout)
