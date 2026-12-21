import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import organize


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, name, data="original"):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(data, encoding="utf-8")
        return path

    def run_cli(self, *args, status=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = organize.main([str(self.root), *args])
        self.assertEqual(result, status, output.getvalue())
        return output.getvalue()

    def journal(self):
        log, = self.root.glob(".organizer-*.jsonl")
        return log.name

    def test_preview_is_read_only(self):
        source = self.put("photo.JPG")
        self.assertIn("Images", self.run_cli())
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_collision_compound_extension_restore_and_repeat(self):
        old = self.put("Archives/x.tar.gz", "keep")
        source = self.put("x.tar.gz")
        self.run_cli("--apply")
        moved = self.root / "Archives/x (1).tar.gz"
        self.assertEqual(moved.read_text(), "original")
        self.run_cli("--undo", self.journal())
        self.assertFalse(source.exists())
        for _ in range(2):
            self.run_cli("--undo", self.journal(), "--apply")
        self.assertEqual(source.read_text(), "original")
        self.assertEqual(old.read_text(), "keep")

    def test_ignore_hidden_unknown_and_nested(self):
        for name in [".hidden.jpg", "nested/a.txt", "x.unknown"]:
            self.put(name)
        self.assertIn("0 file(s)", self.run_cli("--apply"))

    def test_config_is_excluded(self):
        rules = self.put("rules.json", '{"Data": [".json"]}')
        self.put("sample.JSON")
        self.run_cli("--config", str(rules), "--apply")
        self.assertTrue(rules.exists())
        self.assertTrue((self.root / "Data/sample.JSON").is_file())

    def test_invalid_config(self):
        for bad in [{"../x": [".md"]}, {"One": [".a", ".A"]}, {"A": "txt"}, {}]:
            with self.assertRaises(ValueError):
                organize.rules(bad)

    def test_late_collision(self):
        source = self.put("x.txt")
        pairs = list(organize.plan(self.root, organize.DEFAULT))
        other = self.put("Documents/x.txt", "keep")
        with self.assertRaises(FileExistsError):
            organize.move(*pairs[0])
        self.assertEqual(other.read_text(), "keep")
        self.assertTrue(source.exists())

    def test_changed_and_replaced_files(self):
        self.put("a.txt")
        self.put("b.txt")
        self.run_cli("--apply")
        edited = self.put("Documents/a.txt", "edit")
        occupied = self.put("b.txt", "new")
        self.run_cli("--undo", self.journal(), "--apply", status=1)
        self.assertEqual(edited.read_text(), "edit")
        self.assertEqual(occupied.read_text(), "new")
        self.assertTrue((self.root / "Documents/b.txt").is_file())

    def test_failed_move_keeps_source(self):
        original = self.put("x.pdf")
        operation = "rename" if organize.os.name == "nt" else "link"
        with patch.object(organize.os, operation, side_effect=OSError("unavailable")):
            self.run_cli("--apply", status=2)
        self.assertTrue(original.is_file())
        self.assertIn("Already in place", self.run_cli("--undo", self.journal()))

    def test_reject_unsafe_journal(self):
        name = ".organizer-20251201-000000-12345678.jsonl"
        for part in ["..", "A/B", "C:escape", "A\\B"]:
            self.put(name, json.dumps(["test.txt", part, "test.txt", "abc"]))
            self.run_cli("--undo", name, "--apply", status=2)

    def test_block_directory_redirect(self):
        self.put("x.pdf")
        with patch.object(Path, "is_junction", return_value=True):
            self.run_cli("--apply", status=2)
        self.assertTrue((self.root / "x.pdf").exists())
