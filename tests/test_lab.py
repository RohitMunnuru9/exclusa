"""The repair, search, and report contracts shared by the CLI and playground."""
import json
from pathlib import Path
import random
import shutil
import unittest

from exclusa import Error
from exclusa.lab import analyze, verify
from exclusa.preview import preview

A = "config/\n!config/.env.example"
B = "config/*\n!config/.env.example"
PATHS = ["config/.env.example", "config/.env", "config/local.json", "README.md"]
GOALS = [False, True, True, False]


class Lab(unittest.TestCase):
    def test_generated_witness(self):
        report = analyze(A, PATHS, b=B)
        self.assertEqual(report["changed"][0]["path"], "a/config/a")
        lengths = [len(row["path"].encode()) for row in report["changed"]]
        self.assertEqual(lengths, sorted(lengths))

    def test_repair_preserves_nested_config(self):
        report = analyze(A, PATHS, goals=GOALS)
        self.assertEqual(report["rounds"][0]["witness"], "a/config/a")
        self.assertTrue(report["rounds"][0]["refined"])
        self.assertEqual(report["rulesB"], "**/config/*\n!config/.env.example")
        self.assertEqual([r["path"] for r in report["changed"]], PATHS[:1])

    def test_protect_counterexample(self):
        result = analyze(A, PATHS + ["a/config/a"], goals=GOALS + [True])
        self.assertTrue(preview(result["rulesB"], ["a/config/a"])[0]["ignored"])

    def test_impossible(self):
        with self.assertRaises(Error):
            analyze("*.txt", ["x", "x"], goals=[True, False])

    def test_no_change(self):
        self.assertEqual(analyze(A, PATHS, b=A)["changed"], [])
        self.assertEqual(analyze("", ["x"], goals=[False])["rulesB"], "")

    def test_anchored_literal(self):
        for path in ("space here", "a[0]", "file*", "a?", "!a", "#b", "café", "weird "):
            result = analyze("", [path, "other"], goals=[True, False])
            self.assertEqual([row["path"] for row in result["changed"] if row["path"] == path], [path])

    def test_limits(self):
        for paths in ([], ["x"]*41, ["../file"], [".git/a"], ["/a"], ["a\0b"], ["a"*513]):
            with self.assertRaises(Error):
                analyze("", paths, b="")
        with self.assertRaises(Error):
            analyze("a"*4097, ["x"], b="")

    def test_folder_only(self):
        report = analyze("", ["out/", "out"], b="out/")
        self.assertEqual([r["path"] for r in report["changed"]], ["out/"])

    def test_case_mode(self):
        report = analyze("*.LOG", ["x.log"], b="*.log", fold=True)
        self.assertEqual(report["changed"], [])

    def test_reject_modified_report(self):
        report = analyze(A, PATHS, b=B)
        report["changed"] = []
        with self.assertRaisesRegex(Error, "fresh analysis"):
            verify(report)

    def test_generated_targets(self):
        rng = random.Random(2126)
        paths = [f"folder/file{i}.log" for i in range(8)]
        for _ in range(64):
            goals = [bool(rng.randrange(2)) for p in paths]
            report = analyze("*.log", paths, goals=goals)
            self.assertEqual([row["ignored"] for row in preview(report["rulesB"], paths)], goals)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_actual_git_replay(self):
        examples = json.loads((Path(__file__).resolve().parents[1] / "web/examples.json").read_text(encoding="utf-8"))
        for _, rules, text, edited in examples:
            paths = text.splitlines()
            goals = [d["ignored"] for d in preview(edited or rules, paths, ignorecase=edited is None)]
            for options in ({"goals": goals}, {"b": edited or "*.LOG\n*.log"}):
                report = analyze(rules, paths, **options)
                self.assertIn("git version", verify(json.loads(json.dumps(report))))
