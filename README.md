# kslipper

**Free.** Reprint Vector POS till slips exactly as the till printed them, from the till's own slip store.

Vector POS keeps a copy of every slip it prints in `PosDocs.dat` on the till (table `DocData`), line for line,
with its printer codes. The back office cannot reprint these, and screenshots of the till's "Reviewing Historic
Receipts" window are no use on paper. kslipper reads that store and reproduces the slips: the same header, the
white-on-black bars, bold totals, tenders and footer.

Made by [Koenekt](https://www.koenekt.co.za). Open source under the MIT licence.

## Download

Latest release: [kslipper for Windows](https://github.com/loudalley/kslipper/releases/latest). One portable exe,
nothing to install. Not code-signed: Windows may warn on first run (More info → Run anyway).

## Use

1. Run `kslipper.exe` on any PC that can see the till.
2. Pick the till's `PosDocs.dat` (or its `RPOS25` folder), a From / To date and time, and optionally receipt
   numbers (`31219-31248`). Click **Load**.
3. Select slips (Ctrl+A for all). Click **Save PDF**, or pick a receipt printer and **Print to receipt printer**.

Command line, no window:

```
kslipper.exe --posdocs "\\TILL1\RPOS25\PosDocs.dat" --from "2026-01-04 10:00" --to "2026-01-04 13:00" --pdf slips.pdf
kslipper.exe --posdocs ... --from ... --to ... --printer "EPSON TM-T20II Receipt" --prt TM-T20II.prt
```

## Output

- **PDF**: one 80 mm receipt page per slip, 40 columns, with Vector's styles. Print it anywhere or keep it on file.
- **Receipt printer**: the same ESC/POS bytes Vector sends. Give it the till's own `.prt` printer file (from the
  `RPOS25` folder) so every code means what it does at that shop; without one it uses Vector's standard Epson codes.
- Every slip ends with `*** REPRINT dd-mm-yyyy hh:mm ***`. These are reprints and must read as such.

## Safe by design

- The slip store is copied first, even while the till has it open. The till's own file is never written or locked.
- Reads through Windows' built-in Jet "Microsoft Access Driver (*.mdb)" (the exe is 32-bit so it is always there);
  falls back to a pure-Python reader if the driver is missing (slower on big files).
- Nothing is sent anywhere.

## Vector printer codes

| Code | Meaning (from Vector's `.prt` files) |
| --- | --- |
| `^S` / `^E` | start / end (feed and cut) |
| `^1` | normal |
| `^2`, `^B1` | bold |
| `^3` | double print (many tills print this as bold at normal height; the PDF does too) |
| `^4` | reverse, white on black |
| `^5` | double + reverse |
| `@{C:text};` | centred |

## Build

```
pip install pyodbc reportlab access-parser pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name kslipper --icon kslipper.ico ^
  --hidden-import pyodbc --hidden-import access_parser kslipper.py
```

Use a 32-bit Python so the exe can use Windows' built-in Access driver. `slipcore.py` is the engine (read, lay
out, PDF, ESC/POS, raw printing); `kslipper.py` is the window and command line. kslipper is also built into
Koenekt Reporter as the "Slip reprints" tool.

## Licence

MIT. See [LICENSE](LICENSE).
