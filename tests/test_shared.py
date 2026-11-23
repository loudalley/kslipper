"""kslipper shares Vector-Up's back-office finder: terminals.py is Vector-Up's techtool/terminals.py and the
VECTOR-UP block of vectorfind.py is code from its techtool/discovery.py, both unchanged. When Vector-Up's
source sits beside this repo (or VECTORUP_SRC points at it) this checks the copies still match; otherwise it
skips.

Run: python tests/test_shared.py
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = [os.environ.get("VECTORUP_SRC"), os.path.join(ROOT, "..", "..", "koenekt-upgrade-tool"),
              os.path.join(ROOT, "..", "koenekt-upgrade-tool"), os.path.join(ROOT, "..", "vector-up")]
SRC = next((os.path.join(c, "techtool") for c in CANDIDATES
            if c and os.path.isfile(os.path.join(c, "techtool", "discovery.py"))), None)
SHARED = ["EXE", "DATA", "LOCAL_INI", "SKIP_DIRS", "parse_unc", "unc", "list_disk_shares", "_listing",
          "_is_dir", "read_admin_data_dir"]


def defs(path):
    with open(path, encoding="utf-8") as f:
        src = f.read()
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out[n.name] = ast.get_source_segment(src, n)
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = ast.get_source_segment(src, n)
    return out


@unittest.skipUnless(SRC, "Vector-Up source not found beside kslipper")
class SharedWithVectorUp(unittest.TestCase):
    def test_terminals_is_vector_ups(self):
        with open(os.path.join(SRC, "terminals.py"), "rb") as a, open(os.path.join(ROOT, "terminals.py"), "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_finder_block_is_vector_ups(self):
        theirs, ours = defs(os.path.join(SRC, "discovery.py")), defs(os.path.join(ROOT, "vectorfind.py"))
        for name in SHARED:
            self.assertIsNotNone(theirs.get(name), name)
            self.assertEqual(ours.get(name), theirs.get(name), name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
