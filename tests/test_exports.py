"""The files in exports/ are Teltaq export files (format version 1) and carry no secrets.

Standard library only:  python -m unittest -v
"""
import glob
import hashlib
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = sorted(glob.glob(os.path.join(ROOT, "exports", "*.teltaq.json")))
KINDS = {"tool", "agent", "workflow", "app", "suite", "data"}
# Shapes of real credentials: none may appear in a file meant to be shared.
SECRET_SHAPES = [r"sk-[A-Za-z0-9]{20,}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"tq_(sk|mcp)_[A-Za-z0-9]{12,}",
                 r"AKIA[0-9A-Z]{16}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class ExportFiles(unittest.TestCase):
    def test_there_are_files(self):
        self.assertTrue(FILES)

    def test_envelope(self):
        for path in FILES:
            with self.subTest(file=os.path.basename(path)):
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                env = json.loads(text)
                self.assertEqual(env["format"], "teltaq.export")
                self.assertEqual(env["format_version"], 1)
                self.assertIn(env["kind"], KINDS)
                self.assertEqual(env["title"], env["blueprint"]["title"])
                self.assertEqual(env["sha256"], hashlib.sha256(canonical(env["blueprint"]).encode()).hexdigest())
                self.assertEqual(text, canonical(env) + "\n", "not in canonical form: rebuild with scripts/build_exports.py")
                slug = re.sub(r"[^a-z0-9]+", "-", env["title"].lower()).strip("-")[:60]
                if env["kind"] != "tool":
                    self.assertEqual(os.path.basename(path), f"{env['kind']}-{slug}.teltaq.json")
                self.assertLess(len(text.encode()), 5 * 1024 * 1024)

    def test_no_secrets(self):
        for path in FILES:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for shape in SECRET_SHAPES:
                with self.subTest(file=os.path.basename(path), shape=shape):
                    self.assertIsNone(re.search(shape, text))


if __name__ == "__main__":
    unittest.main()
