"""kslipper - reprint Vector POS till slips from the till's own slip store (PosDocs.dat).

Portable: one exe, nothing to install. Pick the till's PosDocs.dat (or its RPOS25 folder), a date/time range,
then save the slips as receipt-width PDF pages or batch-print them straight to a receipt printer.
Every slip is marked "*** REPRINT dd-mm-yyyy hh:mm ***".

Command line (no window):
  kslipper.exe --posdocs <PosDocs.dat|till folder> --from "2026-01-04 10:00" --to "2026-01-04 13:00"
               [--receipts 31219-31248] [--pdf out.pdf] [--printer "EPSON TM-T20II"] [--prt TM-T20II.prt]

Inside Koenekt Reporter the same window opens as a tool (SlipWindow).
"""
import argparse
import datetime as dt
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from . import slipcore as sc  # inside Koenekt Reporter
except ImportError:
    import slipcore as sc

APP = "kslipper"
VERSION = "1.0.1"


def parse_dt(s):
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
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


def run_cli(a):
    slips = sc.load_slips(a.posdocs, parse_dt(a.date_from), parse_dt(a.date_to), parse_receipts(a.receipts))
    print("%d slips" % len(slips))
    for s in slips:
        print("  %s  %-7s %6s  %12.2f" % (s.when.strftime("%d-%m-%Y %H:%M:%S"), s.kind_name, s.rcpt, s.value or 0))
    stamp = sc.reprint_stamp()
    if a.pdf:
        sc.render_pdf(slips, a.pdf, stamp)
        print("PDF:", a.pdf)
    if a.printer:
        prt = sc.read_prt(a.prt) if a.prt else None
        sc.print_raw(sc.escpos(slips, prt, stamp), a.printer)
        print("sent to", a.printer)
    return 0


def build_ui(win, start_path="", choices=None):
    """Put the kslipper controls into win (a Tk root or a Toplevel).
    choices: optional [(label, PosDocs path)] shown as a "Till" list (Koenekt Reporter fills it from the
    shops' VectorTerminals.ini)."""
    state = {"slips": [], "prt": None}
    top = ttk.Frame(win, padding=8)
    top.pack(fill="x")
    path = tk.StringVar(value=start_path or (choices[0][1] if choices else ""))
    if choices:
        till = tk.StringVar(value=choices[0][0])
        ttk.Label(top, text="Till:").grid(row=2, column=0, sticky="w")
        cb = ttk.Combobox(top, textvariable=till, values=[c[0] for c in choices], width=60, state="readonly")
        cb.grid(row=2, column=1, columnspan=4, sticky="w", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: path.set(dict(choices).get(till.get(), path.get())))
    ttk.Label(top, text="Till slips (PosDocs.dat or till folder):").grid(row=0, column=0, sticky="w")
    ttk.Entry(top, textvariable=path, width=70).grid(row=0, column=1, columnspan=4, sticky="we", padx=4)

    def browse():
        p = filedialog.askopenfilename(parent=win, title="PosDocs.dat",
                                       filetypes=[("Vector slip store", "PosDocs*.dat"), ("All files", "*.*")])
        if p:
            path.set(p)
    ttk.Button(top, text="Browse...", command=browse).grid(row=0, column=5)
    today = dt.date.today().strftime("%Y-%m-%d")
    f_from, f_to, f_rc = tk.StringVar(value=today + " 00:00"), tk.StringVar(value=today + " 23:59"), tk.StringVar()
    ttk.Label(top, text="From:").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(top, textvariable=f_from, width=18).grid(row=1, column=1, sticky="w")
    ttk.Label(top, text="To:").grid(row=1, column=2, sticky="e")
    ttk.Entry(top, textvariable=f_to, width=18).grid(row=1, column=3, sticky="w")
    ttk.Label(top, text="Receipts (optional, e.g. 31219-31248):").grid(row=1, column=4, sticky="e")
    ttk.Entry(top, textvariable=f_rc, width=16).grid(row=1, column=5, sticky="w")

    mid = ttk.Panedwindow(win, orient="horizontal")
    mid.pack(fill="both", expand=True, padx=8)
    lf = ttk.Frame(mid)
    tree = ttk.Treeview(lf, columns=("time", "type", "rcpt", "value"), show="headings", selectmode="extended")
    for c, w, t in (("time", 140, "Date / time"), ("type", 70, "Type"), ("rcpt", 70, "Receipt"),
                    ("value", 90, "Value")):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="e" if c in ("rcpt", "value") else "w")
    sb = ttk.Scrollbar(lf, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    mid.add(lf, weight=1)
    rf = ttk.Frame(mid)
    prev = tk.Text(rf, width=44, font=("Consolas", 10), wrap="none", background="white")
    prev.tag_configure("b", font=("Consolas", 10, "bold"))
    prev.tag_configure("r", background="black", foreground="white", font=("Consolas", 10, "bold"))
    prev.pack(fill="both", expand=True)
    mid.add(rf, weight=1)

    status = tk.StringVar(value="Pick the till's PosDocs.dat and a time range, then Load.")
    ttk.Label(win, textvariable=status, padding=(8, 6, 8, 0)).pack(fill="x")
    bot = ttk.Frame(win, padding=8)
    bot.pack(fill="x")
    state["preview"] = prev
    pr_names = [""]
    try:
        pr_names = sc.printers() or [""]
    except Exception:
        pass
    printer = tk.StringVar(value=pr_names[0])
    prt_label = tk.StringVar(value="printer codes: standard Epson")

    def show(_=None):
        sel = tree.selection()
        prev.delete("1.0", "end")
        if not sel:
            return
        slip = state["slips"][int(sel[0])]
        if state.get("paper"):
            state["paper"]()
        for segs, centred in sc.layout(slip, sc.reprint_stamp()):
            n = sum(len(t) for t, _ in segs)
            if centred and n < sc.COLS:
                prev.insert("end", " " * ((sc.COLS - n) // 2))
            for t, st in segs:
                tag = "r" if st & sc.REVERSE else ("b" if st & (sc.BOLD | sc.DOUBLE) else "")
                prev.insert("end", t, tag)
            prev.insert("end", "\n")
    tree.bind("<<TreeviewSelect>>", show)

    def load():
        try:
            a, b, rc = parse_dt(f_from.get()), parse_dt(f_to.get()), parse_receipts(f_rc.get())
        except ValueError as e:
            messagebox.showerror(APP, str(e), parent=win)
            return
        if not os.path.exists(path.get()):
            messagebox.showerror(APP, "Choose the till's PosDocs.dat first.", parent=win)
            return
        status.set("Reading the till's slips ... (a big file can take a minute)")
        win.config(cursor="watch")
        result, p = [], path.get()

        def work():  # no tkinter calls in here: the window polls for the result
            try:
                result.append((sc.load_slips(p, a, b, rc), None))
            except Exception as e:  # shown to the user
                result.append(([], e))

        def poll():
            if result:
                done(*result[0])
            else:
                win.after(200, poll)
        threading.Thread(target=work, daemon=True).start()
        win.after(200, poll)

    def done(slips, err):
        win.config(cursor="")
        if err:
            status.set("Could not read the slips.")
            messagebox.showerror(APP, "Could not read the slips:\n%s" % err, parent=win)
            return
        state["slips"] = slips
        tree.delete(*tree.get_children())
        for i, s in enumerate(slips):
            tree.insert("", "end", iid=str(i), values=(s.when.strftime("%d-%m-%Y %H:%M:%S"), s.kind_name, s.rcpt,
                                                       "%.2f" % (s.value or 0)))
        status.set("%d slips. Select some (Ctrl+A for all) or use all, then Save PDF or Print." % len(slips))
        if slips:
            tree.selection_set("0")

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
                prt_label.set("printer codes: %s" % os.path.basename(p))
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

    ttk.Button(top, text="Load", command=load).grid(row=0, column=6, rowspan=2, padx=6, sticky="ns")
    ttk.Button(bot, text="Print to receipt printer", command=do_print).pack(side="right")
    ttk.Combobox(bot, textvariable=printer, values=pr_names, width=30, state="readonly").pack(side="right", padx=4)
    ttk.Button(bot, text="Printer codes (.prt)...", command=choose_prt).pack(side="right", padx=4)
    ttk.Label(bot, textvariable=prt_label).pack(side="right", padx=4)
    ttk.Button(bot, text="Save PDF", command=save_pdf).pack(side="right", padx=8)
    win.bind("<Control-a>", lambda e: tree.selection_set(tree.get_children()))

    def paper(_=None):  # a slip previews on white paper, even under a dark theme that recolours widgets
        prev.configure(background="white", foreground="black", insertbackground="black")
        prev.tag_configure("r", background="black", foreground="white")
    prev.bind("<Map>", paper, add="+")
    prev.bind("<FocusIn>", paper, add="+")
    for ms in (50, 400, 1500):
        win.after(ms, paper)
    state["paper"] = paper
    return state


class SlipWindow(tk.Toplevel):
    """kslipper as a child window (Koenekt Reporter's 'Slip reprints' tool)."""

    def __init__(self, master=None, start_path="", choices=None):
        super().__init__(master)
        self.title("Koenekt - Slip reprints (kslipper %s)" % VERSION)
        self.geometry("1060x700")
        build_ui(self, start_path, choices)


def run_gui():
    root = tk.Tk()
    root.title("%s %s - Vector slip reprints" % (APP, VERSION))
    root.geometry("1060x680")
    build_ui(root)
    root.mainloop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog=APP, description="Reprint Vector POS till slips from PosDocs.dat")
    ap.add_argument("--posdocs")
    ap.add_argument("--from", dest="date_from")
    ap.add_argument("--to", dest="date_to")
    ap.add_argument("--receipts")
    ap.add_argument("--pdf")
    ap.add_argument("--printer")
    ap.add_argument("--prt")
    ap.add_argument("--version", action="version", version="%s %s" % (APP, VERSION))
    a = ap.parse_args(argv)
    if a.posdocs and a.date_from and a.date_to:
        return run_cli(a)
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
