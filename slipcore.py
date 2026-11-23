# SHARED FILE - kslipper is the source (github.com/loudalley/kslipper, local C:\Projects\clientdatachk\kslipper).
# Koenekt Reporter keeps an identical copy in app/. Change it in kslipper, then run Reporter's
# tools/sync_kslipper.py. Tests in both repos fail while the copies differ. See SHARED.md.
"""kslipper core: reproduce Vector POS till slips from the till's own slip store (PosDocs.dat, table DocData).

Vector keeps, for every slip it prints, the exact printed lines with its printer codes inline:
  ^S start   ^E end (feed + cut)   ^1 normal   ^2 bold   ^3 double height   ^4 reverse (white on black)
  ^5 double + reverse   ^B1 bold on (reset by ^1)   @{C:text}; centred text   @{L:=}; a line of "="
  ^HB1, ^B2 bold on (seen on the quantity of item lines and on table names; printed bold here)
(meanings from Vector's printer files, e.g. TM-T20II.prt: NORMAL / BOLD / DOUBLE / NORMAL RED / DOUBLE RED.)

Two outputs from the same parsed slip:
  * render_pdf(): receipt-width pages (80 mm paper, 40 columns) for any printer or for keeping on file;
  * escpos(): the original printer bytes for an ESC/POS receipt printer (prints exactly like Vector).
Every reproduced slip ends with a "*** REPRINT ... ***" line: these are reprints, and must read as such.

Slips can be searched (search(), Slip.text): the printed words with the codes taken out, so a debtor's name or
account number, an item (airtime, cement), an amount or a cashier finds the slip.
"""
import datetime as dt
import os
import re
import shutil
import tempfile

COLS = 40
# style flags
NORMAL, BOLD, DOUBLE, REVERSE = 0, 1, 2, 4
CODE = re.compile(r"\^(H?B\d|[0-9SE])|@\{C:|\};")
FILL = re.compile(r"@\{L:(.)\};")           # @{L:=}; = the line filled with that character
KINDS = {1: "SALE", 2: "REFUND", 3: "VOID", 5: "ACCOUNT", 6: "PAID OUT"}


class Slip:
    till = ""   # which till it came from, when several are loaded together

    def __init__(self, rcpt, doc, kind, value, when, user, lines):
        self.rcpt, self.doc, self.kind, self.value, self.when, self.user, self.lines = (
            rcpt, doc, kind, value, when, user, lines)
        self._text = None

    @property
    def kind_name(self):
        """SALE, ACCOUNT, ... ; another kind is named by the slip's own white-on-black banner
        ("A M O U N T   P A I D   O U T" -> "AMOUNT PAID OUT"), else "TYPE n"."""
        if self.kind in KINDS:
            return KINDS[self.kind]
        for raw in self.lines:
            for t, st in parse_line(FILL.sub("", raw), NORMAL)[0]:
                if st & REVERSE and "PRICE LEVEL" not in t.upper():
                    words = [w.replace(" ", "") for w in re.split(r"\s{2,}", t.strip())]
                    name = " ".join(w for w in words if w).strip("[]* ")
                    if name:
                        return name.upper()
        return "TYPE %s" % self.kind

    @property
    def text(self):
        """The slip as printed, codes taken out, one string per line."""
        if self._text is None:
            self._text = ["".join(t for t, _ in segs) for segs, _ in layout(self, None)]
        return self._text

    def matches(self, terms):
        """True when every term (lower case) is somewhere on the slip, its type, receipt number or till."""
        hay = "\n".join(self.text + [self.kind_name, str(self.rcpt), self.till or ""]).lower()
        return all(t in hay for t in terms)

    def found_line(self, terms):
        """The first printed line holding a search term, for the slip list."""
        for line in self.text:
            low = line.lower()
            if any(t in low for t in terms):
                return " ".join(line.split())
        return ""

    def customer(self):
        """The account holder on a debtor slip (Vector prints the name just above ACCOUNT NO), else ''."""
        lines = self.text
        for i, line in enumerate(lines):
            if line.strip().upper().startswith("ACCOUNT NO") and i:
                return " ".join(lines[i - 1].split())
        return ""

    def first_item(self):
        lines = self.text
        for i, line in enumerate(lines):
            if line.strip().upper().startswith("ITEM DESCRIPTION"):
                for nxt in lines[i + 1:i + 4]:
                    if nxt.strip() and set(nxt.strip()) - set("-="):
                        return " ".join(nxt.split())
        return ""

    def receiver(self):
        """Who a paid out went to (the line under RECEIVER:), else ''."""
        lines = self.text
        for i, line in enumerate(lines[:-1]):
            if line.strip().upper() == "RECEIVER:":
                return " ".join(lines[i + 1].split())
        return ""

    def detail(self):
        return self.customer() or self.first_item() or self.receiver()


def search_terms(query):
    """'cement  D0010' -> ['cement', 'd0010']: every word must be on the slip. "Quotes" keep words together."""
    return [t.lower() for t in re.findall(r'"([^"]+)"|(\S+)', query or "") for t in t if t]


def search(slips, query):
    terms = search_terms(query)
    return [s for s in slips if s.matches(terms)] if terms else list(slips)


def _shared_copy(src, dst):
    """Copy even while the live POS holds the file open (full share mode); plain copy elsewhere."""
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        h = k.CreateFileW(src, 0x80000000, 0x7, None, 3, 0x80, None)
        if h in (None, wintypes.HANDLE(-1).value):
            raise OSError("open failed")
        try:
            buf = ctypes.create_string_buffer(1 << 20)
            n = wintypes.DWORD()
            with open(dst, "wb") as out:
                while k.ReadFile(h, buf, len(buf), ctypes.byref(n), None) and n.value:
                    out.write(buf.raw[:n.value])
        finally:
            k.CloseHandle(h)
    except Exception:
        shutil.copy2(src, dst)


def access_driver():
    try:
        import pyodbc
    except ImportError:
        return None
    for d in ("Microsoft Access Driver (*.mdb, *.accdb)", "Microsoft Access Driver (*.mdb)"):
        if d in pyodbc.drivers():
            return d
    return None


def _rows_odbc(db, start, end, drv):
    import pyodbc
    cn = pyodbc.connect("DRIVER={%s};DBQ=%s;ReadOnly=1" % (drv, db), autocommit=True)
    try:
        sql = ("select RcptNo,TblUnique,Seq,Data,TransactionType,Value,[Date],UserUnique,IsSlipPrinter "
               "from DocData where [Date]>=? and [Date]<? order by RcptNo,[Date],TblUnique,Seq")
        return [tuple(r) for r in cn.cursor().execute(sql, start, end).fetchall()]
    finally:
        cn.close()


def _rows_pure(db, start, end):
    """No Access driver: inside Koenekt Reporter its built-in Jet reader (fast, falls back by itself);
    standalone the pure-Python access_parser (slow on big files, but needs nothing installed)."""
    cols = ("RcptNo", "TblUnique", "Seq", "Data", "TransactionType", "Value", "Date", "UserUnique", "IsSlipPrinter")
    t = None
    try:
        from . import dbreader  # Koenekt Reporter
        t = dbreader._tbl_pure(db, "DocData", columns=list(cols), key="Date", lo=start, hi=end)
    except ImportError:
        pass
    if t is None:
        from access_parser import AccessParser
        t = AccessParser(db).parse_table("DocData")
    get = {c: t.get(c) or t.get(c.lower()) or [] for c in cols}
    out = []
    for i, d in enumerate(get["Date"]):
        if d and start <= d < end:
            out.append(tuple(get[c][i] if i < len(get[c]) else None for c in cols))
    return out


def load_slips(posdocs, start, end, receipts=None, slip_printer_only=True):
    """Slips printed between start and end (datetimes); optionally only these receipt numbers.
    posdocs: path to PosDocs.dat (or a till folder containing it). The file is copied first, never opened live."""
    if os.path.isdir(posdocs):
        posdocs = os.path.join(posdocs, "PosDocs.dat")
    tmp = tempfile.mkdtemp(prefix="kslipper_")
    db = os.path.join(tmp, "PosDocs.mdb")
    try:
        _shared_copy(posdocs, db)
        drv = access_driver()
        raw = _rows_odbc(db, start, end, drv) if drv else _rows_pure(db, start, end)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    from collections import namedtuple
    R = namedtuple("R", "RcptNo TblUnique Seq Data TransactionType Value Date UserUnique IsSlipPrinter")
    rows = sorted((R(*x) for x in raw), key=lambda r: (r.RcptNo, r.Date, str(r.TblUnique), r.Seq))
    docs = {}
    for r in rows:
        if receipts and r.RcptNo not in receipts:
            continue
        docs.setdefault((r.RcptNo, r.TblUnique), []).append(r)
    out = []
    for (rc, tb), rs in docs.items():
        if slip_printer_only and any(x.IsSlipPrinter for x in rs):
            rs = [x for x in rs if x.IsSlipPrinter]   # a slip printed on the slip printer as well: that copy
        rs.sort(key=lambda x: x.Seq)
        out.append(Slip(rc, tb, rs[0].TransactionType, rs[0].Value, min(x.Date for x in rs), rs[0].UserUnique,
                        [x.Data or "" for x in rs]))
    out.sort(key=lambda s: (s.when, s.rcpt))
    return out


def parse_line(raw, style):
    """-> (segments [(text, style)], style after line, centred, is_start, is_end)"""
    raw = FILL.sub(lambda m: m.group(1) * COLS, raw)
    segs, pos, centred, start, end = [], 0, False, False, False
    buf, cur = "", style
    for m in CODE.finditer(raw):
        buf += raw[pos:m.start()]
        tok = m.group(0)
        if buf:
            segs.append((buf, cur))
            buf = ""
        if tok == "^1":
            cur = NORMAL
        elif tok == "^2" or tok[1:].lstrip("H").startswith("B"):
            cur |= BOLD
        elif tok == "^3":
            cur = (cur & BOLD) | DOUBLE
        elif tok == "^4":
            cur = REVERSE
        elif tok == "^5":
            cur = DOUBLE | REVERSE
        elif tok == "^S":
            start, cur = True, NORMAL
        elif tok == "^E":
            end = True
        elif tok == "@{C:":
            centred = True
        pos = m.end()
    buf += raw[pos:]
    if buf:
        segs.append((buf, cur))
    return segs, cur, centred, start, end


def layout(slip, reprint_stamp):
    """-> list of lines; each line = (segments, centred). Style carries over lines like on the printer."""
    style, lines = NORMAL, []
    for raw in slip.lines:
        segs, style, centred, start, end = parse_line(raw, style)
        if start or (end and not segs):
            continue
        lines.append((segs, centred))
    if reprint_stamp is not None:
        lines.append(([("", NORMAL)], False))
        lines.append(([(reprint_stamp.center(COLS), BOLD)], False))
    return lines


def reprint_stamp(when=None):
    when = when or dt.datetime.now()
    return "*** REPRINT %s ***" % when.strftime("%d-%m-%Y %H:%M")


# ------------------------------------------------------------------ PDF
def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    fdir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for name, f in (("SlipMono", "consola.ttf"), ("SlipMonoBold", "consolab.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, os.path.join(fdir, f)))


def render_pdf(slips, path, stamp=None, paper_mm=80.0, double_height=False):
    """One receipt-width page per slip, 40 columns centred on the paper, Vector's styles applied.
    double_height: print ^3 lines twice as tall (as an Epson .prt with GS ! 16 does). Off by default because
    many tills print ^3 lines at normal height in bold; take it from the shop's own .prt when known."""
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    _fonts()
    stamp = stamp or reprint_stamp()
    char_w = 1.5 * mm                      # 40 columns = 60 mm, like Font A at 40 columns on 80 mm paper
    adv = pdfmetrics.stringWidth("M", "SlipMono", 10) / 10.0
    size = char_w / adv
    lh = 3.55 * mm                         # line pitch
    top, bottom = 6 * mm, 12 * mm
    W = paper_mm * mm
    x0 = (W - COLS * char_w) / 2
    c = canvas.Canvas(path)
    c.setTitle("Vector till slips (reprint)")
    c.setAuthor("kslipper")
    for slip in slips:
        lines = layout(slip, stamp)
        if not double_height:
            lines = [([(t, (st & ~DOUBLE) | (BOLD if st & DOUBLE else 0)) for t, st in segs], cen)
                     for segs, cen in lines]
        heights = [2 * lh if any(st & DOUBLE for _, st in segs) else lh for segs, _ in lines]
        H = top + sum(heights) + bottom
        c.setPageSize((W, H))
        y = H - top
        for (segs, centred), h in zip(lines, heights):
            y -= h
            text_len = sum(len(t) for t, _ in segs)
            col = (COLS - text_len) // 2 if centred and text_len < COLS else 0
            for t, st in segs:
                if not t:
                    continue
                x = x0 + col * char_w
                if st & REVERSE:
                    c.setFillGray(0)
                    c.rect(x, y - 0.6 * mm, len(t) * char_w, h, stroke=0, fill=1)
                    c.setFillGray(1)
                else:
                    c.setFillGray(0)
                font = "SlipMonoBold" if st & (BOLD | DOUBLE | REVERSE) else "SlipMono"
                c.saveState()
                c.translate(x, y + 0.35 * mm)
                if st & DOUBLE:
                    c.scale(1, 2)
                t_obj = c.beginText(0, 0)
                t_obj.setFont(font, size)
                t_obj.setCharSpace(char_w - adv * size)
                t_obj.textOut(t)
                c.drawText(t_obj)
                c.restoreState()
                col += len(t)
        c.setFillGray(0.55)
        c.setFont("SlipMono", 5.5)
        c.drawCentredString(W / 2, 4 * mm, "%s  rcpt %s  %s" % (slip.kind_name, slip.rcpt,
                                                                 slip.when.strftime("%d-%m-%Y %H:%M:%S")))
        c.showPage()
    c.save()
    return path


# ------------------------------------------------------------------ ESC/POS
def read_prt(path):
    """Vector .prt printer file -> dict of byte strings (START, NORMAL, BOLD, DOUBLE, REV, DREV, END)."""
    lines = [l.rstrip("\r\n") for l in open(path, encoding="latin-1")]
    i = next(n for n, l in enumerate(lines) if l.strip().upper() == "START:")
    vals = lines[i + 1:i + 12]

    def b(s):
        s = s.strip()
        return bytes(int(s[k:k + 3]) for k in range(0, len(s) - len(s) % 3, 3))

    keys = ("NAME", "COLS", "PAGE", "ID", "START", "NORMAL", "BOLD", "DOUBLE", "REV", "DREV", "END")
    out = {k: v.strip() for k, v in zip(keys, vals)}
    for k in ("START", "NORMAL", "BOLD", "DOUBLE", "REV", "DREV", "END"):
        out[k] = b(out[k])
    return out


EPSON_DEFAULT = {"START": b"\x1d!\x00\x1bE\x00\x1dB\x00", "NORMAL": b"\x1d!\x00\x1bE\x00\x1dB\x00",
                 "BOLD": b"\x1bE\x01", "DOUBLE": b"\x1d!\x10", "REV": b"\x1dB\x01", "DREV": b"\x1dB\x01\x1d!\x10",
                 "END": b"\x1bd\x05\x1bm"}


def escpos(slips, prt=None, stamp=None, codepage="cp437", double_height=None):
    """The bytes a receipt printer needs to print these slips like Vector does.
    With the shop's own .prt, ^3 does whatever that file says; without one, ^3 prints bold at normal height
    unless double_height=True."""
    p = prt or EPSON_DEFAULT
    if double_height is None:
        double_height = prt is not None
    stamp = stamp or reprint_stamp()
    out = bytearray()
    for slip in slips:
        out += p["START"]
        for segs, centred in layout(slip, stamp):
            if not double_height:
                segs = [(t, (st & ~DOUBLE) | (BOLD if st & DOUBLE else 0)) for t, st in segs]
            text_len = sum(len(t) for t, _ in segs)
            if centred and text_len < COLS:
                out += b" " * ((COLS - text_len) // 2)
            for t, st in segs:
                out += p["NORMAL"]
                if st & REVERSE:
                    out += p["DREV"] if st & DOUBLE else p["REV"]
                elif st & DOUBLE:
                    out += p["DOUBLE"]
                if st & BOLD:
                    out += p["BOLD"]
                out += t.encode(codepage, "replace")
            out += p["NORMAL"] + b"\n"
        out += p["END"]
    return bytes(out)


def printers():
    """Names of the Windows printers (local and connected), default first."""
    import ctypes
    from ctypes import wintypes
    ws = ctypes.WinDLL("winspool.drv")
    need, count = wintypes.DWORD(), wintypes.DWORD()
    flags = 0x2 | 0x4  # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    ws.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(need), ctypes.byref(count))
    buf = ctypes.create_string_buffer(need.value or 1)
    if not ws.EnumPrintersW(flags, None, 4, buf, need, ctypes.byref(need), ctypes.byref(count)):
        return []

    class PI4(ctypes.Structure):
        _fields_ = [("pPrinterName", wintypes.LPWSTR), ("pServerName", wintypes.LPWSTR),
                    ("Attributes", wintypes.DWORD)]
    arr = ctypes.cast(buf, ctypes.POINTER(PI4))
    names = [arr[i].pPrinterName for i in range(count.value)]
    size = wintypes.DWORD(0)
    ws.GetDefaultPrinterW(None, ctypes.byref(size))
    dflt = ctypes.create_unicode_buffer(size.value or 1)
    if ws.GetDefaultPrinterW(dflt, ctypes.byref(size)) and dflt.value in names:
        names.remove(dflt.value)
        names.insert(0, dflt.value)
    return names


def print_raw(data, printer_name, job="kslipper reprint"):
    """Send raw bytes (ESC/POS) to a Windows printer, e.g. the till's receipt printer."""
    import ctypes
    from ctypes import wintypes
    ws = ctypes.WinDLL("winspool.drv")

    class DOCINFO(ctypes.Structure):
        _fields_ = [("pDocName", wintypes.LPWSTR), ("pOutputFile", wintypes.LPWSTR),
                    ("pDatatype", wintypes.LPWSTR)]
    h = wintypes.HANDLE()
    if not ws.OpenPrinterW(printer_name, ctypes.byref(h), None):
        raise OSError("cannot open printer %r" % printer_name)
    try:
        di = DOCINFO(job, None, "RAW")
        if not ws.StartDocPrinterW(h, 1, ctypes.byref(di)):
            raise OSError("StartDocPrinter failed")
        ws.StartPagePrinter(h)
        written = wintypes.DWORD()
        ok = ws.WritePrinter(h, data, len(data), ctypes.byref(written))
        ws.EndPagePrinter(h)
        ws.EndDocPrinter(h)
        if not ok or written.value != len(data):
            raise OSError("printer accepted %d of %d bytes" % (written.value, len(data)))
    finally:
        ws.ClosePrinter(h)
