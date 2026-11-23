"""Shared code checks (see SHARED.md).

* Vector-Up: terminals.py is Vector-Up's techtool/terminals.py and the VECTOR-UP block of vectorfind.py is code
  from its techtool/discovery.py, both unchanged.
* Koenekt Reporter: its app/ copies of the kslipper files are identical to these (Reporter's
  tools/sync_kslipper.py copies them).

Each check runs when that project's source sits beside this repo (or VECTORUP_SRC / REPORTER_SRC point at it);
otherwise it skips.

Run: python tests/test_shared.py
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _find(env, names, marker):
    cands = [os.environ.get(env)] + [os.path.join(ROOT, *up, n) for n in names for up in (("..",), ("..", ".."))]
    return next((os.path.abspath(c) for c in cands if c and os.path.isfile(os.path.join(c, marker))), None)


VECTORUP = _find("VECTORUP_SRC", ("koenekt-upgrade-tool", "vector-up"), os.path.join("techtool", "discovery.py"))
REPORTER = _find("REPORTER_SRC", ("koenekt-daily-report",), os.path.join("app", "slipgui.py"))
SHARED = ["EXE", "DATA", "LOCAL_INI", "SKIP_DIRS", "parse_unc", "unc", "list_disk_shares", "_listing",
          "_is_dir", "read_admin_data_dir"]
# kslipper file -> Reporter copy (the same list as Reporter's tools/sync_kslipper.py)
TO_REPORTER = {"slipcore.py": "app/slipcore.py", "vectorfind.py": "app/vectorfind.py",
               "kslipper.py": "app/kslipper.py", "terminals.py": "app/terminals.py",
               "assets/koenekt-header.png": "kslipper_assets/koenekt-header.png",
               "kslipper.ico": "kslipper_assets/kslipper.ico"}
TAGGED = ("slipcore.py", "vectorfind.py", "kslipper.py")


def _read(path):
    with open(path, "rb") as f:
        return f.read()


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


class Tagged(unittest.TestCase):
    def test_shared_files_say_so(self):
        for name in TAGGED:
            self.assertTrue(_read(os.path.join(ROOT, name)).startswith(b"# SHARED FILE"), name)


@unittest.skipUnless(VECTORUP, "Vector-Up source not found beside kslipper")
class SharedWithVectorUp(unittest.TestCase):
    def test_terminals_is_vector_ups(self):
        self.assertEqual(_read(os.path.join(VECTORUP, "techtool", "terminals.py")),
                         _read(os.path.join(ROOT, "terminals.py")))

    def test_finder_block_is_vector_ups(self):
        theirs = defs(os.path.join(VECTORUP, "techtool", "discovery.py"))
        ours = defs(os.path.join(ROOT, "vectorfind.py"))
        for name in SHARED:
            self.assertIsNotNone(theirs.get(name), name)
            self.assertEqual(ours.get(name), theirs.get(name), name)


@unittest.skipUnless(REPORTER, "Koenekt Reporter source not found beside kslipper")
class SharedWithReporter(unittest.TestCase):
    def test_reporter_copies_are_these(self):
        stale = [ours for ours, theirs in TO_REPORTER.items()
                 if not os.path.isfile(os.path.join(REPORTER, theirs))
                 or _read(os.path.join(ROOT, ours)) != _read(os.path.join(REPORTER, theirs))]
        self.assertEqual(stale, [], "Reporter's copies differ: run `py -3.14 tools/sync_kslipper.py` in Reporter")


if __name__ == "__main__":
    unittest.main(verbosity=1)
