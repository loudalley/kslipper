"""kslipper tests. No shop data: slips, back offices and VectorTerminals.ini are made up here.

Run: python tests/test_kslipper.py
"""
import datetime as dt
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import slipcore as sc  # noqa: E402
import vectorfind as vf  # noqa: E402

ACCOUNT = [
    "^S",
    "^1@{L:=};",
    "^2@{C:EXAMPLE STORE};",
    "^1Cashier THANDI",
    "^1TILL 01  RCPT# 000123   04-01-2026 11:04",
    "^4            [*PRICE LEVEL 1*]           ^1",
    "^3JOHN EXAMPLE^1",
    "^3ACCOUNT NO:   D0042                     ^1",
    "ITEM DESCRIPTION            QTY   PRICE",
    "----------------------------------------",
    "^1 AIRTIME VODACOM R29",
    "              ^1 @    29.00 ^HB1    2^1   58.00*",
    "^B1        TOTAL ON ACCOUNT:^1^B1         58.00^1",
    "^E",
]
PAIDOUT = ["^S", "^4      A M O U N T   P A I D   O U T     ^1", "RECEIVER:", " sasko", "^E"]


def slip(lines, kind=5, rc=123):
    return sc.Slip(rc, "doc", kind, 58.0, dt.datetime(2026, 1, 4, 11, 4), 3, list(lines))


class EngineTests(unittest.TestCase):
    def test_fill_and_bold_codes_leave_no_code_text(self):
        text = slip(ACCOUNT).text
        self.assertEqual(text[0], "=" * sc.COLS)
        self.assertFalse([line for line in text if "^" in line or "@{" in line], text)
        segs = sc.parse_line("              ^1 @    29.00 ^HB1    2^1   58.00*", sc.NORMAL)[0]
        self.assertEqual([st for t, st in segs if t.strip() == "2"], [sc.BOLD])

    def test_kinds(self):
        self.assertEqual(slip(ACCOUNT).kind_name, "ACCOUNT")
        self.assertEqual(slip(PAIDOUT, kind=6).kind_name, "PAID OUT")
        self.assertEqual(slip(PAIDOUT, kind=9).kind_name, "AMOUNT PAID OUT")   # unknown type: its banner
        self.assertEqual(slip(["^S", "hello", "^E"], kind=9).kind_name, "TYPE 9")

    def test_search(self):
        a, p = slip(ACCOUNT), slip(PAIDOUT, kind=6, rc=124)
        self.assertEqual(sc.search([a, p], "d0042"), [a])
        self.assertEqual(sc.search([a, p], "airtime vodacom"), [a])
        self.assertEqual(sc.search([a, p], '"vodacom airtime"'), [])          # quotes keep the order
        self.assertEqual(sc.search([a, p], "paid out"), [p])
        self.assertEqual(sc.search([a, p], "124"), [p])                       # receipt number
        self.assertEqual(sc.search([a, p], ""), [a, p])
        self.assertEqual(a.customer(), "JOHN EXAMPLE")
        self.assertEqual(p.detail(), "sasko")
        self.assertEqual(a.found_line(["airtime"]), "AIRTIME VODACOM R29")

    def test_reprint_line_still_last(self):
        lines = sc.layout(slip(ACCOUNT), sc.reprint_stamp(dt.datetime(2026, 1, 5, 9, 0)))
        self.assertIn("*** REPRINT 05-01-2026 09:00 ***", lines[-1][0][0][0])


class SlipPrinterRowsTests(unittest.TestCase):
    """Real tills store every row with IsSlipPrinter off; those slips must still load (1.0.1 showed none)."""

    def rows(self, flags):
        return [(1, "a", i, "line %d" % i, 1, 10.0, dt.datetime(2026, 1, 4, 10, 0), 1, f)
                for i, f in enumerate(flags)]

    def load(self, rows):
        real = sc._shared_copy, sc.access_driver, sc._rows_pure
        try:
            sc._shared_copy = lambda a, b: open(b, "wb").close()
            sc.access_driver = lambda: None
            sc._rows_pure = lambda db, s, e: rows
            with tempfile.TemporaryDirectory() as d:
                return sc.load_slips(os.path.join(d, "PosDocs.dat"), dt.datetime(2026, 1, 1),
                                     dt.datetime(2026, 2, 1))
        finally:
            sc._shared_copy, sc.access_driver, sc._rows_pure = real

    def test_all_rows_off(self):
        s = self.load(self.rows([False, False, False]))
        self.assertEqual(len(s), 1)
        self.assertEqual(len(s[0].lines), 3)

    def test_slip_printer_copy_preferred(self):
        s = self.load(self.rows([False, True, True]))
        self.assertEqual(s[0].lines, ["line 1", "line 2"])


INI = """[CENTRAL POS PATHS]
PosTablePath=C:\\RPOS25\\

[Display Info]
ScreenDisplayName=EXAMPLE LIQUOR

[TERMINAL 1]
Name=Till 1
TerminalLocation={till1}
Enabled=True

[TERMINAL 2]
Name=Till 2
TerminalLocation=\\\\TILL2\\RPOS25\\
Enabled=True

[TERMINAL 3]
Name=Spare
TerminalLocation=
Enabled=False

[TERMINAL 4]
Name=
TerminalLocation=
Enabled=False
"""


class FinderTests(unittest.TestCase):
    def test_back_offices_and_all_their_tills(self):
        with tempfile.TemporaryDirectory() as d:
            main = os.path.join(d, "Liquor")
            second = os.path.join(d, "Office2")
            till1 = os.path.join(d, "RPOS25")
            copy = os.path.join(d, "old", "rpos_copy")
            for f in (main, second, till1, copy):
                os.makedirs(f)
            for path in (os.path.join(main, "RP_BACK.exe"), os.path.join(main, "Ramset.dat"),
                         os.path.join(second, "RP_BACK.exe"), os.path.join(till1, "PosDocs.dat"),
                         os.path.join(copy, "PosDocs.dat")):
                open(path, "wb").close()
            with open(os.path.join(main, "VectorTerminals.ini"), "w") as f:
                f.write(INI.format(till1=till1 + "\\"))
            with open(os.path.join(second, "VectorAdminLocal.ini"), "w") as f:
                f.write("[Settings]\nAdminDataDirectory=%s\n" % main)
            found, notes = vf.scan_this_pc(drives=[d])
            self.assertEqual(notes, [])
            r = vf.shops_from(found)
            self.assertEqual(len(r["shops"]), 1, r)                    # the secondary joins its shop
            shop = r["shops"][0]
            self.assertEqual(shop["name"], "EXAMPLE LIQUOR")
            self.assertEqual(sorted(shop["back_offices"]), sorted([main, second]))
            self.assertEqual([t["name"] for t in shop["tills"]], ["Till 1", "Till 2", "Spare"])  # off ones too
            t1, t2, spare = shop["tills"]
            self.assertEqual(vf.norm(t1["posdocs"]), vf.norm(os.path.join(till1, "PosDocs.dat")))
            self.assertEqual(t2["posdocs"], "\\\\TILL2\\RPOS25\\PosDocs.dat")
            self.assertIsNone(spare["posdocs"])
            self.assertFalse(spare["enabled"])
            self.assertTrue(vf.reachable(t1["posdocs"]))
            self.assertEqual([x["posdocs"] for x in r["loose"]], [os.path.join(copy, "PosDocs.dat")])


class WindowTests(unittest.TestCase):
    """build_ui as Koenekt Reporter hosts it: its shops only, one group per shop, no drive scan."""

    def setUp(self):
        try:
            import tkinter as tk
            self.root = tk.Tk()
        except Exception as e:          # no display (CI without Xvfb): the finder tests still run
            self.skipTest("no Tk display: %s" % e)
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()

    def _rows(self, tree, parent=""):
        return [(tree.item(i, "text"), self._rows(tree, i)) for i in tree.get_children(parent)]

    def _tree(self):
        from tkinter import ttk
        found = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, ttk.Treeview) and c.heading("#0")["text"] == "Back office / till":
                    found.append(c)
                walk(c)
        walk(self.root)
        return found[0]

    def _buttons(self):
        from tkinter import ttk
        out = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, ttk.Button):
                    out.append(c.cget("text"))
                walk(c)
        walk(self.root)
        return out

    def test_reporter_mode_lists_only_its_shops(self):
        import kslipper
        calls = []
        orig = kslipper.vf.scan_this_pc
        kslipper.vf.scan_this_pc = lambda *a, **k: calls.append(1) or ({}, [])
        try:
            with tempfile.TemporaryDirectory() as d:
                till = os.path.join(d, "Till1", "PosDocs.dat")
                os.makedirs(os.path.dirname(till))
                open(till, "wb").close()
                state = kslipper.build_ui(self.root, header=False, scan=False, choices=[
                    ("Lumbrah", "Till 1", till), ("Lumbrah", "Till 2", ""), ("MEGAFRESH", "Front", till)])
                for _ in range(5):
                    self.root.update()
                self.assertEqual(calls, [])                   # never looks on the drives
                self.assertEqual(self._rows(self._tree()),
                                 [("Lumbrah", [("Till 1", []), ("Till 2", [])]), ("MEGAFRESH", [("Front", [])])])
                labels = sorted(it["label"] for it in state["items"].values())
                self.assertEqual(labels, ["Lumbrah Till 1", "Lumbrah Till 2", "MEGAFRESH Front"])
                buttons = self._buttons()
                self.assertIn("Browse ...", buttons)
                self.assertNotIn("Look again", buttons)
                self.assertNotIn("Another PC ...", buttons)
        finally:
            kslipper.vf.scan_this_pc = orig

    def test_pairs_still_share_one_group(self):
        import kslipper
        orig = kslipper.vf.scan_this_pc
        kslipper.vf.scan_this_pc = lambda *a, **k: ({}, [])
        try:
            kslipper.build_ui(self.root, header=False, scan=False, choices=[("Shop - Till 1", "")],
                              skin={"choices_title": "Shops in Reporter"})
            self.root.update()
            self.assertEqual(self._rows(self._tree()), [("Shops in Reporter", [("Shop - Till 1", [])])])
        finally:
            kslipper.vf.scan_this_pc = orig


if __name__ == "__main__":
    unittest.main(verbosity=1)
