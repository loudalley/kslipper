# SHARED FILE - kslipper is the source (github.com/loudalley/kslipper, local C:\Projects\clientdatachk\kslipper).
# Koenekt Reporter keeps an identical copy in app/. Change it in kslipper, then run Reporter's
# tools/sync_kslipper.py. Tests in both repos fail while the copies differ. See SHARED.md.
"""kslipper - reprint Vector POS till slips from the till's own slip store (PosDocs.dat).

Portable: one exe, nothing to install. On opening it finds every Vector back office on this PC's drives
(and, when asked, on another PC) and lists ALL the terminals each one has in VectorTerminals.ini, with where
each keeps its slips. Pick one or more tills (or a whole shop) and a date range, load, then search the slips:
a debtor's name or account number, a debtor payment, airtime or any item, an amount, a cashier, a receipt.
Save them as receipt-width PDF pages or batch-print them to a receipt printer.
Every slip is marked "*** REPRINT dd-mm-yyyy hh:mm ***".

Command line (no window):
  kslipper.exe --posdocs <PosDocs.dat|till folder> --from "2026-01-04 10:00" --to "2026-01-04 13:00"
               [--receipts 31219-31248] [--search "D0010"] [--pdf out.pdf] [--printer "EPSON TM-T20II"]
               [--prt TM-T20II.prt]
  kslipper.exe --list-tills          every back office on this PC and its tills

Inside Koenekt Reporter the same controls are built into Reporter's own "Reprint till slips" window
(app/slipgui.py): build_ui(win, skin=<Reporter's colours and fonts>, header=False, choices=<its shops' tills>,
scan=False): there it lists only the shops added in Reporter, never every back office it could find.
"""
import argparse
import datetime as dt
import os
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, simpledialog, ttk

try:
    from . import slipcore as sc  # inside Koenekt Reporter
    from . import vectorfind as vf
except ImportError:
    import slipcore as sc
    import vectorfind as vf

APP = "kslipper"
VERSION = "1.1.1"
TITLE = "KSLIPPER  by Koenekt"
TAGLINE = "Vector till slips: find them, search them, reprint them"

# Koenekt colours and type, the same as Vector-Up (techtool/gui.py) and the other Koenekt apps.
GREEN = "#73C509"
DARK = "#17251F"
GREY = "#596A60"
LIGHT = "#F1F5F2"
WHITE = "#FFFFFF"
BORDER = "#D8E2DB"
HOVER = "#E5EDE7"
SELECT = "#EAF5DF"
DISABLED = "#A0AAA2"
ACCENT_HOVER = "#86D51C"
HEADER_PATTERN = "#263A2E"
HIT = "#D9F2B4"
FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_STRONG = ("Segoe UI Semibold", 10)
FONT_SECTION = ("Segoe UI Semibold", 12)
FONT_TITLE = ("Segoe UI Semibold", 19)
SLIP_FONT = ("Consolas", 10)

# The look by role. kslipper on its own uses these; a host (Koenekt Reporter) passes its own to build_ui(skin=).
SKIN = {"accent": GREEN, "accent_hover": ACCENT_HOVER, "on_accent": DARK, "text": DARK, "text_dim": GREY,
        "page": LIGHT, "card": WHITE, "border": BORDER, "hover": HOVER, "select": SELECT, "disabled": DISABLED,
        "hit": HIT, "font": FONT, "font_small": FONT_SMALL, "font_strong": FONT_STRONG,
        "font_section": FONT_SECTION, "choices_title": "Koenekt Reporter shops"}
# The slip preview is paper in every theme: colours no host theme maps to its own (not "white" / "black").
PAPER, INK = "#FFFFFE", "#010101"


def _names(S):
    return (S["accent"], S["text"], S["text_dim"], S["page"], S["card"], S["border"], S["hover"], S["select"],
            S["disabled"], S["accent_hover"], S["hit"], S["font"], S["font_small"], S["font_strong"],
            S["font_section"], S["on_accent"])


def parse_dt(s):
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y",
              "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s.strip(), f)
        except ValueError:
            pass
    raise ValueError("date/time not understood: %r (use 2026-01-04 10:00)" % s)


def parse_receipts(s):
    if not s:
        return None
    out = set()
    for part in s.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def _resource(name):
    """A packaged file: next to the exe (one-file unpacks to _MEIPASS), beside this module, or in Reporter."""
    here = os.path.dirname(os.path.abspath(__file__))
    bases = [getattr(sys, "_MEIPASS", None), here, os.path.dirname(here),
             os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None]
    for base in filter(None, bases):
        for sub in ("", "assets", "kslipper_assets"):
            p = os.path.join(base, sub, name)
            if os.path.isfile(p):
                return p
    return None


# ------------------------------------------------------------------ command line
def list_tills():
    found, notes = vf.scan_this_pc()
    r = vf.shops_from(found)
    for shop in r["shops"]:
        print("%s  (%s)" % (shop["name"], ", ".join(shop["back_offices"]) or shop["data"]))
        if shop["note"]:
            print("    ", shop["note"])
        for t in shop["tills"]:
            print("    %2s %-20s %-4s %s" % (t["number"], t["name"], "on" if t["enabled"] else "off",
                                         t["posdocs"] or t["note"]))
    for x in r["loose"]:
        print("Till folder: %s" % x["posdocs"])
    for n in notes:
        print(n)
    return 0


def run_cli(a):
    slips = sc.load_slips(a.posdocs, parse_dt(a.date_from), parse_dt(a.date_to), parse_receipts(a.receipts))
    if a.search:
        slips = sc.search(slips, a.search)
    print("%d slips" % len(slips))
    for s in slips:
        print("  %s  %-8s %8s  %12.2f  %s" % (s.when.strftime("%d-%m-%Y %H:%M:%S"), s.kind_name, s.rcpt,
                                            s.value or 0, s.detail()))
    stamp = sc.reprint_stamp()
    if a.pdf:
        sc.render_pdf(slips, a.pdf, stamp)
        print("PDF:", a.pdf)
    if a.printer:
        prt = sc.read_prt(a.prt) if a.prt else None
        sc.print_raw(sc.escpos(slips, prt, stamp), a.printer)
        print("sent to", a.printer)
    return 0


# ------------------------------------------------------------------ look
def _styles(win, S):
    """ttk styles under their own names (Ks.*), so a host's own styles are left alone."""
    (GREEN, DARK, GREY, LIGHT, WHITE, BORDER, HOVER, SELECT, DISABLED, ACCENT_HOVER, HIT, FONT, FONT_SMALL,
     FONT_STRONG, FONT_SECTION, ON_ACCENT) = _names(S)
    st = ttk.Style(win)
    st.configure("Ks.TButton", padding=(10, 5), font=FONT, background=WHITE, foreground=DARK, bordercolor=BORDER,
                 lightcolor=WHITE, darkcolor=BORDER, relief="solid", focuscolor=GREY)
    st.map("Ks.TButton", background=[("active", HOVER)], foreground=[("disabled", DISABLED)])
    st.configure("KsPrimary.TButton", padding=(16, 7), font=FONT_STRONG, background=GREEN,
                 foreground=DARK, bordercolor=GREEN, relief="flat")
    st.map("KsPrimary.TButton", background=[("disabled", LIGHT), ("active", ACCENT_HOVER)],
           foreground=[("disabled", DISABLED), ("!disabled", DARK)])
    st.configure("KsSmall.TButton", padding=(9, 3), font=FONT_SMALL, background=LIGHT, foreground=DARK,
                 bordercolor=BORDER, lightcolor=LIGHT, darkcolor=BORDER, relief="solid")
    st.map("KsSmall.TButton", background=[("active", HOVER)])
    st.configure("Ks.TEntry", padding=5, fieldbackground=WHITE, foreground=DARK, insertcolor=DARK,
                 bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    st.configure("KsSearch.TEntry", padding=7, fieldbackground=WHITE, foreground=DARK, insertcolor=DARK,
                 bordercolor=GREEN, lightcolor=GREEN, darkcolor=GREEN)
    st.configure("Ks.TCombobox", padding=4)
    rh = max(22, round(win.winfo_fpixels("0.30i")))
    st.configure("Ks.Treeview", background=WHITE, fieldbackground=WHITE, foreground=DARK, font=FONT,
                 rowheight=rh, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    st.map("Ks.Treeview", background=[("selected", SELECT)], foreground=[("selected", DARK)])
    st.configure("Ks.Treeview.Heading", font=FONT_STRONG, background=LIGHT, foreground=GREY,
                 padding=(8, 6), relief="flat")
    st.map("Ks.Treeview.Heading", background=[("active", HOVER)])
    return st


def _geometry_art(canvas, width, height, color):
    """Quiet hexagons and a triangle, as in the Vector-Up header."""
    canvas.delete("pattern")
    for col in range(5):
        for row in range(3):
            x = width - 25 - col * 44
            y = 12 + row * 49 + (24 if col % 2 else 0)
            canvas.create_polygon(x - 26, y, x - 13, y - 22, x + 13, y - 22, x + 26, y, x + 13, y + 22,
                                  x - 13, y + 22, fill="", outline=color, width=1, tags="pattern")
    canvas.create_polygon(width - 235, height, width - 210, height - 44, width - 185, height,
                          fill=color, outline="", tags="pattern")


def _header(win):
    head = tk.Frame(win, bg=DARK)
    head.pack(fill="x")
    title = tk.Frame(head, bg=DARK)
    title.pack(side="left", padx=22, pady=10)
    tk.Label(title, text=TITLE, bg=DARK, fg=WHITE, font=FONT_TITLE).pack(anchor="w")
    tk.Label(title, text=TAGLINE, bg=DARK, fg=GREEN, font=FONT_SMALL).pack(anchor="w", pady=(2, 0))
    brand = tk.Canvas(head, bg=DARK, width=280, height=72, highlightthickness=0)
    brand.pack(side="right", padx=(0, 22))
    _geometry_art(brand, 280, 80, HEADER_PATTERN)
    logo = None
    path = _resource("koenekt-header.png")
    if path:
        try:
            logo = tk.PhotoImage(master=win, file=path).subsample(2)   # supplied at 2x
        except tk.TclError:
            logo = None
    if logo:
        brand.create_rectangle(82, 11, 280, 65, fill=WHITE, outline="")
        brand.create_image(181, 38, image=logo)
    else:
        brand.create_text(185, 36, text="koenekt", fill=WHITE, font=FONT_TITLE)
    win._ks_logo = logo
    tk.Frame(win, bg=GREEN, height=3).pack(fill="x")


def _icon(win):
    ico = _resource("kslipper.ico")
    if ico:
        try:
            win.iconbitmap(ico)
        except tk.TclError:
            pass


def _primary(parent, text, command, S):
    """The lime Koenekt button. A plain Tk button, so it stays lime under any ttk theme (Reporter's too)."""
    return tk.Button(parent, text=text, command=command, bg=S["accent"], fg=S["on_accent"],
                     activebackground=S["accent_hover"], activeforeground=S["on_accent"],
                     disabledforeground=S["disabled"], relief="flat", bd=0, font=S["font_strong"],
                     padx=16, pady=6, cursor="hand2", highlightthickness=0)


def _card(parent, S, **kw):
    return tk.Frame(parent, bg=S["card"], highlightthickness=1, highlightbackground=S["border"], **kw)


def _background(win, fn, then, every=250):
    """Run fn() on a worker thread (disk and network reads), then then(result, error) on the window's thread.
    The worker never touches Tk: the window polls for the answer."""
    box = []

    def work():
        try:
            box.append((fn(), None))
        except Exception as e:  # handed to then()
            box.append((None, e))

    def wait():
        if box:
            then(*box[0])
        else:
            try:
                win.after(every, wait)
            except tk.TclError:
                pass
    threading.Thread(target=work, daemon=True).start()
    win.after(every, wait)


# ------------------------------------------------------------------ window
def build_ui(win, start_path="", choices=None, skin=None, header=True, scan=True):
    """Put the kslipper controls into win (a Tk root or a Toplevel).
    choices: optional [(label, PosDocs path)] or [(shop, label, PosDocs path)], or a function returning them
    (run off the window's thread). Pairs are listed under skin["choices_title"]; triples get one group per
    shop, so picking a shop picks all its tills (Koenekt Reporter: its shops' tills from VectorTerminals.ini).
    A PosDocs path of "" lists the till as having no folder.
    scan: True finds every back office on this PC's drives and lists it as well (the portable exe);
    False lists the choices only (Reporter: only the shops added in it, William 7 Dec 2026), with no
    "Look again" or "Another PC"; Browse still opens any PosDocs.dat by hand.
    skin: colours and fonts by role (see SKIN) so the controls look like the host; header=False leaves the
    header to the host."""
    S = dict(SKIN)
    S.update(skin or {})
    (GREEN, DARK, GREY, LIGHT, WHITE, BORDER, HOVER, SELECT, DISABLED, ACCENT_HOVER, HIT, FONT, FONT_SMALL,
     FONT_STRONG, FONT_SECTION, ON_ACCENT) = _names(S)
    _styles(win, S)
    win.configure(bg=LIGHT)
    if header:
        _header(win)
    state = {"all": [], "slips": [], "prt": None, "found": {}, "notes": [], "manual": [],
             "items": {}, "ok": {}, "pending": {}, "pool": ThreadPoolExecutor(max_workers=8),
             "searching": None, "auto": True, "view": {"shops": [], "loose": []}, "listed": not callable(choices),
             "choices": [] if callable(choices) else list(choices or [])}
    body = tk.Frame(win, bg=LIGHT)
    body.pack(fill="both", expand=True, padx=16, pady=(10, 0))
    pw = ttk.Panedwindow(body, orient="horizontal")
    pw.pack(fill="both", expand=True)

    # ---- left: back offices and tills
    left = _card(pw, S)
    pw.add(left, weight=0)
    tk.Label(left, text="Tills", bg=WHITE, fg=DARK, font=FONT_SECTION).pack(anchor="w", padx=12, pady=(10, 0))
    tk.Label(left, text=("Every back office found and all the terminals it lists. " if scan else
                         "The tills of each shop added here, as its back office lists them. ") +
                        "Select a till, several (Ctrl / Shift), or a shop for all its tills.", bg=WHITE, fg=GREY,
             font=FONT_SMALL,
             wraplength=300, justify="left").pack(anchor="w", padx=12, pady=(2, 6))
    lb = tk.Frame(left, bg=WHITE)
    lb.pack(fill="x", padx=12)
    tf = tk.Frame(left, bg=WHITE)
    tf.pack(fill="both", expand=True, padx=12, pady=6)
    tills = ttk.Treeview(tf, columns=("state",), show="tree headings", selectmode="extended",
                         style="Ks.Treeview")
    tills.heading("#0", text="Back office / till", anchor="w")
    tills.heading("state", text="Slips", anchor="w")
    tills.column("#0", width=225, stretch=True)
    tills.column("state", width=92, stretch=False)
    tills.tag_configure("shop", font=FONT_STRONG, background=LIGHT)
    tills.tag_configure("off", foreground=DISABLED)
    tills.tag_configure("bad", foreground="#B0502E")
    tsb = ttk.Scrollbar(tf, orient="vertical", command=tills.yview)
    tills.configure(yscrollcommand=tsb.set)
    tills.pack(side="left", fill="both", expand=True)
    tsb.pack(side="right", fill="y")
    find_status = tk.StringVar(value="Looking for back offices ..." if scan else "Reading the shops' till lists ...")
    tk.Label(left, textvariable=find_status, bg=WHITE, fg=GREY, font=FONT_SMALL, wraplength=300,
             justify="left").pack(anchor="w", padx=12, pady=(0, 10))

    # ---- right
    right = tk.Frame(pw, bg=LIGHT)
    pw.add(right, weight=1)
    rng = _card(right, S)
    rng.pack(fill="x", padx=(10, 0))
    today = dt.date.today()
    f_from = tk.StringVar(value=today.strftime("%Y-%m-%d") + " 00:00")
    f_to = tk.StringVar(value=today.strftime("%Y-%m-%d") + " 23:59")
    f_rc = tk.StringVar()
    r1 = tk.Frame(rng, bg=WHITE)
    r1.pack(fill="x", padx=12, pady=(10, 4))
    for text, var, w in (("From", f_from, 17), ("To", f_to, 17)):
        tk.Label(r1, text=text, bg=WHITE, fg=DARK, font=FONT).pack(side="left", padx=(0, 4))
        ttk.Entry(r1, textvariable=var, width=w, style="Ks.TEntry").pack(side="left", padx=(0, 10))

    def quick(days_back, length=1):
        a = today - dt.timedelta(days=days_back)
        b = a + dt.timedelta(days=length - 1)
        f_from.set(a.strftime("%Y-%m-%d") + " 00:00")
        f_to.set(b.strftime("%Y-%m-%d") + " 23:59")
    for text, args in (("Today", (0,)), ("Yesterday", (1,)), ("7 days", (6, 7)), ("30 days", (29, 30)),
                       ("90 days", (89, 90))):
        ttk.Button(r1, text=text, style="KsSmall.TButton", command=lambda a=args: quick(*a)).pack(
            side="left", padx=2)
    r2 = tk.Frame(rng, bg=WHITE)
    r2.pack(fill="x", padx=12, pady=(2, 10))
    tk.Label(r2, text="Receipt numbers (optional, e.g. 31219-31248)", bg=WHITE, fg=GREY,
             font=FONT_SMALL).pack(side="left")
    ttk.Entry(r2, textvariable=f_rc, width=18, style="Ks.TEntry").pack(side="left", padx=6)
    load_btn = _primary(r2, "Load slips", None, S)
    load_btn.pack(side="right")

    srch = _card(right, S)
    srch.pack(fill="x", padx=(10, 0), pady=(8, 0))
    s1 = tk.Frame(srch, bg=WHITE)
    s1.pack(fill="x", padx=12, pady=(10, 2))
    tk.Label(s1, text="Search", bg=WHITE, fg=DARK, font=FONT_SECTION).pack(side="left", padx=(0, 8))
    query = tk.StringVar()
    q_entry = ttk.Entry(s1, textvariable=query, style="KsSearch.TEntry", font=FONT)
    q_entry.pack(side="left", fill="x", expand=True)
    ttk.Button(s1, text="Clear", style="KsSmall.TButton", command=lambda: query.set("")).pack(side="left", padx=4)
    kind = tk.StringVar(value="All types")
    kind_cb = ttk.Combobox(s1, textvariable=kind, values=["All types"], width=18, state="readonly",
                           style="Ks.TCombobox")
    kind_cb.pack(side="left", padx=(6, 0))
    tk.Label(srch, text="A debtor's name or account number, a debtor payment, airtime or any item, an amount, "
                        "a cashier, a receipt number. Every word must be on the slip; \"quotes\" keep words "
                        "together. Ctrl+F jumps here.", bg=WHITE, fg=GREY, font=FONT_SMALL, justify="left",
             wraplength=760).pack(anchor="w", padx=12, pady=(0, 10))

    mid = ttk.Panedwindow(right, orient="horizontal")
    mid.pack(fill="both", expand=True, padx=(10, 0), pady=8)
    lf = _card(mid, S)
    cols = (("time", 126, "Date / time"), ("till", 100, "Till"), ("type", 72, "Type"),
            ("rcpt", 66, "Receipt"), ("value", 78, "Value"), ("detail", 260, "Customer / item / found"))
    tree = ttk.Treeview(lf, columns=[c[0] for c in cols], show="headings", selectmode="extended",
                        style="Ks.Treeview")
    for c, w, t in cols:
        tree.heading(c, text=t, anchor="e" if c in ("rcpt", "value") else "w")
        tree.column(c, width=w, anchor="e" if c in ("rcpt", "value") else "w", stretch=(c == "detail"))
    sb = ttk.Scrollbar(lf, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    mid.add(lf, weight=1)
    rf = _card(mid, S)
    prev = tk.Text(rf, width=42, font=SLIP_FONT, wrap="none", background=PAPER, foreground=INK, relief="flat",
                   padx=10, pady=8, borderwidth=0)
    prev.tag_configure("b", font=(SLIP_FONT[0], SLIP_FONT[1], "bold"))
    prev.tag_configure("r", background=INK, foreground=PAPER, font=(SLIP_FONT[0], SLIP_FONT[1], "bold"))
    prev.tag_configure("hit", background=HIT)
    psb = ttk.Scrollbar(rf, orient="vertical", command=prev.yview)
    prev.configure(yscrollcommand=psb.set)
    prev.pack(side="left", fill="both", expand=True)
    psb.pack(side="right", fill="y")
    mid.add(rf, weight=0)

    bot = tk.Frame(win, bg=LIGHT)
    bot.pack(fill="x", padx=16, pady=(0, 12))
    status = tk.StringVar(value="Pick a till (or a shop) on the left and a date range, then Load slips.")
    pr_names = [""]
    try:
        pr_names = sc.printers() or [""]
    except Exception:
        pass
    printer = tk.StringVar(value=pr_names[0])
    prt_label = tk.StringVar(value="codes: standard Epson")

    # ---------------------------------------------------------------- tills list
    def add_till(parent, label, posdocs, note="", enabled=True, short=None):
        iid = tills.insert(parent, "end", text=label, values=("",))
        state["items"][iid] = {"posdocs": posdocs, "label": short or label, "enabled": enabled, "note": note}
        show_state(iid)
        if posdocs and vf.norm(posdocs) not in state["ok"] and vf.norm(posdocs) not in state["pending"]:
            state["pending"][vf.norm(posdocs)] = state["pool"].submit(vf.reachable, posdocs)
        return iid

    def show_state(iid):
        it = state["items"].get(iid)
        if not it:
            return
        key = vf.norm(it["posdocs"]) if it["posdocs"] else None
        ok = state["ok"].get(key) if key else None
        if not it["posdocs"]:
            text, tag = ("off, no folder" if not it["enabled"] else "no folder"), "off"
        elif ok is None:
            text, tag = "checking ...", ""
        elif ok:
            text, tag = ("ready" if it["enabled"] else "ready (off)"), ""
        else:
            text, tag = ("not reachable" if it["enabled"] else "off"), ("bad" if it["enabled"] else "off")
        tills.item(iid, values=(text,), tags=(tag,) if tag else ())

    def refill_tills():
        keep = {vf.norm(state["items"][i]["posdocs"]) for i in tills.selection()
                if i in state["items"] and state["items"][i]["posdocs"]}
        tills.delete(*tills.get_children())
        state["items"].clear()
        r = state["view"]
        groups = {}
        several = len({c[0] for c in state["choices"] if len(c) == 3}) > 1
        for c in state["choices"]:
            shop, label, p = c if len(c) == 3 else (S["choices_title"], c[0], c[1])
            if shop not in groups:
                groups[shop] = tills.insert("", "end", text=shop, values=("",), open=True, tags=("shop",))
            add_till(groups[shop], label, p, short=("%s %s" % (shop, label)) if len(c) == 3 and several else None)
        for shop in r["shops"]:
            where = ", ".join(shop["back_offices"]) or shop["data"] or ""
            g = tills.insert("", "end", text=shop["name"], values=("",), open=True, tags=("shop",))
            if where:
                tills.insert(g, "end", text=where, tags=("off",))
            if shop["note"]:
                tills.insert(g, "end", text=shop["note"], tags=("bad",))
            for t in shop["tills"]:
                add_till(g, "%s  (terminal %s)" % (t["name"], t["number"]), t["posdocs"], t["note"],
                         t["enabled"], short="%s %s" % (shop["name"], t["name"]) if len(r["shops"]) > 1 and
                         sum(1 for x in r["shops"] if x["tills"]) > 1 else t["name"])
        if r["loose"] or state["manual"]:
            g = tills.insert("", "end", text="Till folders and copies", open=True, tags=("shop",))
            for x in state["manual"] + r["loose"]:
                folder = os.path.dirname(x["posdocs"]) if x["posdocs"].lower().endswith(".dat") else x["posdocs"]
                add_till(g, x["name"], x["posdocs"], short=os.path.basename(folder.rstrip("\\/")) or folder)
        again = [i for i, it in state["items"].items() if it["posdocs"] and vf.norm(it["posdocs"]) in keep]
        if again:
            tills.selection_set(again)
        n = sum(1 for it in state["items"].values() if it["posdocs"])
        notes = ("\n" + "\n".join(state["notes"])) if state["notes"] else ""
        if scan:
            find_status.set("%d back office(s), %d till(s) with a slip folder.%s" % (len(r["shops"]), n, notes))
        elif state["listed"]:
            find_status.set(("%d shop(s), %d till(s) with a slip folder.%s" % (len(groups), n, notes)) if groups
                            else "No shops with tills yet: add the shop in Setup, or Browse to a till's "
                                 "PosDocs.dat." + notes)

    def poll_checks():
        done = [k for k, f in state["pending"].items() if f.done()]
        for k in done:
            try:
                state["ok"][k] = bool(state["pending"].pop(k).result())
            except Exception:
                state["ok"][k] = False
        if done:
            for iid in state["items"]:
                show_state(iid)
            if state["auto"] and not tills.selection():
                for iid, it in state["items"].items():   # first ready till that is switched on
                    if it["posdocs"] and it["enabled"] and state["ok"].get(vf.norm(it["posdocs"])):
                        tills.selection_set(iid)
                        tills.see(iid)
                        break
        try:
            win.after(300, poll_checks)
        except tk.TclError:
            pass

    def scan_with(fn, *args):
        base = dict(state["found"])

        def work():   # folders and VectorTerminals.ini can sit on a slow or switched-off PC: never on Tk's thread
            found, notes = fn(*args, emit=lambda m: None)
            merged = dict(base)
            merged.update(found)
            return merged, notes, vf.shops_from(merged)

        def then(res, err):
            if err:
                state["notes"] = list(dict.fromkeys(state["notes"] + ["Could not look: %s" % err]))
            else:
                state["found"], notes, state["view"] = res
                state["notes"] = list(dict.fromkeys(state["notes"] + notes))
            refill_tills()
        _background(win, work, then)

    def look_again():
        find_status.set("Looking on this PC's drives ...")
        scan_with(vf.scan_this_pc)

    def another_pc():
        host = simpledialog.askstring(APP, "Another PC on the network: its name or address\n"
                                           "(for example SERVER or 192.168.1.10)", parent=win)
        if host and host.strip():
            find_status.set("Looking at \\\\%s ..." % host.strip().lstrip("\\"))
            scan_with(vf.scan_pc, host.strip())

    def browse():
        p = filedialog.askopenfilename(parent=win, title="The till's PosDocs.dat",
                                       filetypes=[("Vector slip store", "PosDocs*.dat"), ("All files", "*.*")])
        if p:
            p = os.path.normpath(p)
            state["manual"].insert(0, {"name": p, "posdocs": p})
            state["auto"] = False
            refill_tills()
            for iid, it in state["items"].items():
                if it["posdocs"] and vf.norm(it["posdocs"]) == vf.norm(p):
                    tills.selection_set(iid)
                    tills.see(iid)

    for text, cmd in ((("Look again", look_again), ("Another PC ...", another_pc)) if scan else ()) + \
            (("Browse ...", browse),):
        ttk.Button(lb, text=text, style="KsSmall.TButton", command=cmd).pack(side="left", padx=(0, 4))
    tills.bind("<<TreeviewSelect>>", lambda e: state.update(auto=False) if e else None, add="+")

    def picked():
        """[(label, posdocs)] for the selected tills; a shop means all its tills that can be reached."""
        out, seen = [], set()

        def take(iid, direct):
            it = state["items"].get(iid)
            if it:
                if not it["posdocs"]:
                    return
                ok = state["ok"].get(vf.norm(it["posdocs"]))
                if direct or ok:
                    k = vf.norm(it["posdocs"])
                    if k not in seen:
                        seen.add(k)
                        out.append((it["label"], it["posdocs"]))
            else:
                for c in tills.get_children(iid):
                    take(c, False)
        for iid in tills.selection():
            take(iid, True)
        return out

    # ---------------------------------------------------------------- slips
    def terms():
        return sc.search_terms(query.get())

    def show(_=None):
        sel = tree.selection()
        prev.delete("1.0", "end")
        if not sel:
            return
        slip = state["slips"][int(sel[0])]
        paper()
        for segs, centred in sc.layout(slip, sc.reprint_stamp()):
            n = sum(len(t) for t, _ in segs)
            if centred and n < sc.COLS:
                prev.insert("end", " " * ((sc.COLS - n) // 2))
            for t, st in segs:
                tag = "r" if st & sc.REVERSE else ("b" if st & (sc.BOLD | sc.DOUBLE) else "")
                prev.insert("end", t, tag)
            prev.insert("end", "\n")
        first = None
        for t in terms():
            start = "1.0"
            while True:
                pos = prev.search(t, start, stopindex="end", nocase=True)
                if not pos:
                    break
                end = "%s+%dc" % (pos, len(t))
                prev.tag_add("hit", pos, end)
                first = first or pos
                start = end
        if first:
            prev.see(first)
    tree.bind("<<TreeviewSelect>>", show)

    def describe(s, ts):
        """Customer (debtor slips), else first item or paid-out receiver; plus the line a search found."""
        d = s.detail()
        f = s.found_line(ts) if ts else ""
        if f and f.lower() not in d.lower():
            return "%s  |  %s" % (d, f) if d else f
        return d

    def refilter(*_):
        state["searching"] = None
        ts = terms()
        k = kind.get()
        shown = [s for s in state["all"] if (k == "All types" or s.kind_name == k) and (not ts or s.matches(ts))]
        state["slips"] = shown
        tree.delete(*tree.get_children())
        many = len({s.till for s in state["all"]}) > 1
        for i, s in enumerate(shown):
            tree.insert("", "end", iid=str(i), values=(
                s.when.strftime("%d-%m-%Y %H:%M:%S"), s.till if many else (s.till or ""), s.kind_name, s.rcpt,
                "%.2f" % (s.value or 0), describe(s, ts)))
        if state["all"]:
            what = "%d of %d slips" % (len(shown), len(state["all"])) if (ts or k != "All types") else \
                "%d slips" % len(shown)
            status.set("%s. Select some (Ctrl+A for all shown) or none for all shown, then Save PDF or Print."
                       % what)
        if shown:
            tree.selection_set("0")
            tree.see("0")
        else:
            prev.delete("1.0", "end")

    def soon(*_):
        if state["searching"]:
            win.after_cancel(state["searching"])
        state["searching"] = win.after(250, refilter)
    query.trace_add("write", soon)
    kind_cb.bind("<<ComboboxSelected>>", refilter)

    def load():
        try:
            a, b, rc = parse_dt(f_from.get()), parse_dt(f_to.get()), parse_receipts(f_rc.get())
        except ValueError as e:
            messagebox.showerror(APP, str(e), parent=win)
            return
        b = b + dt.timedelta(minutes=1) if b.second == 0 and b.minute == 59 else b
        src = picked()
        if not src:
            messagebox.showerror(APP, "Select a till on the left first (one that says ready), or Browse to the "
                                      "till's PosDocs.dat.", parent=win)
            return
        status.set("Reading the slips of %s ... (a big till can take a minute)" % (
            src[0][0] if len(src) == 1 else "%d tills" % len(src)))
        win.config(cursor="watch")
        load_btn.configure(state="disabled", bg=LIGHT)
        result = []

        def work():  # no tkinter calls in here: the window polls for the result
            slips, errs = [], []
            for label, p in src:
                try:
                    for s in sc.load_slips(p, a, b, rc):
                        s.till = label
                        slips.append(s)
                except Exception as e:  # shown to the user
                    errs.append("%s: %s" % (label, e))
            slips.sort(key=lambda s: (s.when, s.till, s.rcpt))
            result.append((slips, errs))

        def poll():
            if result:
                done(*result[0])
            else:
                win.after(200, poll)
        threading.Thread(target=work, daemon=True).start()
        win.after(200, poll)

    def done(slips, errs):
        win.config(cursor="")
        load_btn.configure(state="normal", bg=GREEN)
        state["all"] = slips
        kinds = sorted({s.kind_name for s in slips})
        kind_cb.configure(values=["All types"] + kinds)
        if kind.get() not in kinds:
            kind.set("All types")
        refilter()
        if not slips:
            status.set("No slips in that range." if not errs else "Could not read the slips.")
        if errs:
            messagebox.showerror(APP, "Could not read the slips of:\n\n" + "\n".join(errs), parent=win)
    load_btn.configure(command=load)

    def chosen():
        sel = tree.selection()
        return [state["slips"][int(i)] for i in sel] if sel else list(state["slips"])

    def save_pdf():
        sl = chosen()
        if not sl:
            return
        p = filedialog.asksaveasfilename(parent=win, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                         initialfile="Slips_%s.pdf" % sl[0].when.strftime("%Y-%m-%d_%H%M"))
        if p:
            sc.render_pdf(sl, p, sc.reprint_stamp())
            status.set("Saved %d slips to %s" % (len(sl), p))
            try:
                os.startfile(p)
            except Exception:
                pass

    def choose_prt():
        p = filedialog.askopenfilename(parent=win, title="Vector printer file (.prt) from the till's RPOS25 folder",
                                       filetypes=[("Vector printer file", "*.prt"), ("All files", "*.*")])
        if p:
            try:
                state["prt"] = sc.read_prt(p)
                prt_label.set("codes: %s" % os.path.basename(p))
            except Exception as e:
                messagebox.showerror(APP, "Not a Vector printer file:\n%s" % e, parent=win)

    def do_print():
        sl = chosen()
        if not sl or not printer.get():
            return
        if not messagebox.askyesno(APP, "Print %d slip(s) to %s?\n\nUse a receipt printer: this sends the "
                                        "printer's own codes." % (len(sl), printer.get()), parent=win):
            return
        try:
            sc.print_raw(sc.escpos(sl, state["prt"], sc.reprint_stamp()), printer.get())
            status.set("Sent %d slips to %s" % (len(sl), printer.get()))
        except Exception as e:
            messagebox.showerror(APP, "Printing failed:\n%s" % e, parent=win)

    ttk.Button(bot, text="Print to receipt printer", style="Ks.TButton", command=do_print).pack(side="right")
    ttk.Combobox(bot, textvariable=printer, values=pr_names, width=28, state="readonly",
                 style="Ks.TCombobox").pack(side="right", padx=4)
    ttk.Button(bot, text="Printer codes (.prt) ...", style="Ks.TButton", command=choose_prt).pack(side="right",
                                                                                                padx=4)
    tk.Label(bot, textvariable=prt_label, bg=LIGHT, fg=GREY, font=FONT_SMALL).pack(side="right", padx=4)
    _primary(bot, "Save PDF", save_pdf, S).pack(side="right", padx=8)
    tk.Label(bot, textvariable=status, bg=LIGHT, fg=GREY, font=FONT, anchor="w").pack(side="left", fill="x",
                                                                                      expand=True)
    tree.bind("<Control-a>", lambda e: tree.selection_set(tree.get_children()) or "break")
    win.bind("<Control-f>", lambda e: (q_entry.focus_set(), q_entry.select_range(0, "end")))
    q_entry.bind("<Return>", lambda e: (refilter(), tree.focus_set()))

    def paper(_=None):  # a slip previews on white paper, even under a dark theme that recolours widgets
        prev.configure(background=PAPER, foreground=INK, insertbackground=INK, highlightthickness=0)
        prev.tag_configure("r", background=INK, foreground=PAPER)
        prev.tag_configure("hit", background=HIT)
    prev.bind("<Map>", paper, add="+")
    prev.bind("<FocusIn>", paper, add="+")
    for ms in (50, 400, 1500):
        win.after(ms, paper)
    state["paper"] = paper

    if start_path:
        state["manual"].append({"name": start_path, "posdocs": start_path})
    refill_tills()
    if scan:
        look_again()
    if callable(choices):
        def got(res, err):
            state["choices"] = list(res or [])
            state["listed"] = True
            if err:
                state["notes"].append("Could not list the shops' tills: %s" % err)
            refill_tills()
        _background(win, choices, got)
    win.after(300, poll_checks)
    win.bind("<Destroy>", lambda e: state["pool"].shutdown(wait=False, cancel_futures=True)
             if e.widget is win else None, add="+")
    return state


class SlipWindow(tk.Toplevel):
    """kslipper as a child window (Koenekt Reporter's 'Reprint till slips' tool)."""

    def __init__(self, master=None, start_path="", choices=None):
        super().__init__(master)
        self.title("Koenekt - Reprint till slips (kslipper %s)" % VERSION)
        self.geometry("1320x800")
        self.minsize(1100, 640)
        _icon(self)
        build_ui(self, start_path, choices)


def run_gui():
    root = tk.Tk()
    root.title("kslipper %s by Koenekt - Vector till slip reprints" % VERSION)
    root.geometry("1320x800")
    root.minsize(1100, 640)
    ttk.Style(root).theme_use("clam")
    _icon(root)
    build_ui(root)
    root.mainloop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog=APP, description="Reprint Vector POS till slips from PosDocs.dat")
    ap.add_argument("--posdocs")
    ap.add_argument("--from", dest="date_from")
    ap.add_argument("--to", dest="date_to")
    ap.add_argument("--receipts")
    ap.add_argument("--search")
    ap.add_argument("--pdf")
    ap.add_argument("--printer")
    ap.add_argument("--prt")
    ap.add_argument("--list-tills", action="store_true")
    ap.add_argument("--version", action="version", version="%s %s" % (APP, VERSION))
    a = ap.parse_args(argv)
    if a.list_tills:
        return list_tills()
    if a.posdocs and a.date_from and a.date_to:
        return run_cli(a)
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
