# kslipper

**Free.** Find, search and reprint Vector POS till slips exactly as the till printed them, from the till's own
slip store.

Vector POS keeps a copy of every slip it prints in `PosDocs.dat` on the till (table `DocData`), line for line,
with its printer codes. The back office cannot reprint these, and screenshots of the till's "Reviewing Historic
Receipts" window are no use on paper. kslipper reads that store and reproduces the slips: the same header, the
white-on-black bars, bold totals, tenders and footer.

Made by [Koenekt](https://www.koenekt.co.za). Open source under the MIT licence.

## Download

Latest release: [kslipper for Windows](https://github.com/loudalley/kslipper/releases/latest). One portable exe,
nothing to install. Not code-signed: Windows may warn on first run (More info → Run anyway).

## Use

1. Run `kslipper.exe` on any PC that can see the tills, best the back-office PC.
2. **Tills** (left): kslipper finds every Vector back office on this PC's drives (C: and any other hard drive),
   and lists **all** the terminals each one has in `VectorTerminals.ini`, switched on or off, with whether their
   slips can be reached. Till folders found on their own (a till PC's `RPOS25`, copies) are listed too.
   **Another PC ...** looks in another PC's shared folders; **Browse ...** picks a `PosDocs.dat` by hand.
   Select a till, several (Ctrl / Shift), or a whole shop for all its tills.
3. Pick a From / To date and time (or Today, Yesterday, 7, 30 or 90 days), optionally receipt numbers
   (`31219-31248`), and click **Load slips**.
4. **Search**: type anything printed on the slip: a debtor's name or account number, a debtor payment, airtime or
   any item, an amount, a cashier, a receipt number. Every word must be on the slip; `"quotes"` keep words
   together. Filter by type (sale, account, void, paid out, ...). Matches are highlighted on the slip.
5. Select slips (or none for all shown). Click **Save PDF**, or pick a receipt printer and
   **Print to receipt printer**.

Command line, no window:

```
kslipper.exe --posdocs "\\TILL1\RPOS25\PosDocs.dat" --from "2026-01-04 10:00" --to "2026-01-04 13:00" --pdf slips.pdf
kslipper.exe --posdocs ... --from ... --to ... --search "D0042" --pdf account.pdf
kslipper.exe --posdocs ... --from ... --to ... --printer "EPSON TM-T20II Receipt" --prt TM-T20II.prt
kslipper.exe --list-tills
```

## Output

- **PDF**: one 80 mm receipt page per slip, 40 columns, with Vector's styles. Print it anywhere or keep it on file.
- **Receipt printer**: the same ESC/POS bytes Vector sends. Give it the till's own `.prt` printer file (from the
  `RPOS25` folder) so every code means what it does at that shop; without one it uses Vector's standard Epson codes.
- Every slip ends with `*** REPRINT dd-mm-yyyy hh:mm ***`. These are reprints and must read as such.

## Safe by design

- The slip store is copied first, even while the till has it open. The till's own file is never written or locked.
- Looking for back offices only lists folders and reads `VectorTerminals.ini` / `VectorAdminLocal.ini`.
- Reads through Windows' built-in Jet "Microsoft Access Driver (*.mdb)" (the exe is 32-bit so it is always there);
  falls back to a pure-Python reader if the driver is missing (slower on big files).
- Nothing is sent anywhere.

## Vector printer codes

| Code | Meaning (from Vector's `.prt` files) |
| --- | --- |
| `^S` / `^E` | start / end (feed and cut) |
| `^1` | normal |
| `^2`, `^B1` | bold |
| `^HB1`, `^B2` | bold (the quantity on item lines, table names) |
| `^3` | double print (many tills print this as bold at normal height; the PDF does too) |
| `^4` | reverse, white on black |
| `^5` | double + reverse |
| `@{C:text};` | centred |
| `@{L:=};` | a full line of that character |

## Shared code

kslipper is also built into Koenekt Reporter as "Reprint till slips": Reporter keeps identical copies of
`slipcore.py`, `vectorfind.py`, `kslipper.py` and `terminals.py` and shows the same controls in its own window
and theme. kslipper is the source; every shared file starts with a `# SHARED FILE` line, and
[SHARED.md](SHARED.md) lists them and how to sync. Tests on both sides fail while the copies differ.

kslipper finds back offices the way [Vector-Up](https://github.com/loudalley/vector-up) does, with its code:
`terminals.py` is Vector-Up's `techtool/terminals.py` and the marked block in `vectorfind.py` is from its
`techtool/discovery.py`, both unchanged (`tests/test_shared.py` checks this when Vector-Up's source is beside
this repo). The colours and header are the Koenekt ones the other apps use.

## Build

```
pip install pyodbc reportlab access-parser pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name kslipper --icon kslipper.ico ^
  --add-data "assets;assets" --add-data "kslipper.ico;." ^
  --hidden-import pyodbc --hidden-import access_parser kslipper.py
python tests/test_kslipper.py
python tests/test_shared.py
```

Use a 32-bit Python so the exe can use Windows' built-in Access driver. `slipcore.py` is the engine (read, lay
out, search, PDF, ESC/POS, raw printing); `vectorfind.py` finds back offices and tills; `kslipper.py` is the
window and command line. `tools/make_icon.py` draws the icon. kslipper is also built into Koenekt Reporter as
"Reprint till slips".

## Licence

MIT. See [LICENSE](LICENSE).
