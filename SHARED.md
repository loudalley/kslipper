# Shared code

kslipper is one program with two homes: this repo (the free portable exe on koenekt.co.za) and **Koenekt
Reporter** ("Reprint till slips"), which keeps identical copies of the files below. kslipper is the source:
**change these files here, never in Reporter**, then copy them over with Reporter's sync tool. Every shared file
starts with a `# SHARED FILE` line saying so.

| kslipper (source) | Koenekt Reporter copy | Notes |
| --- | --- | --- |
| `slipcore.py` | `app/slipcore.py` | engine: read, lay out, search, PDF, ESC/POS |
| `vectorfind.py` | `app/vectorfind.py` | finds back offices and tills |
| `kslipper.py` | `app/kslipper.py` | the window; Reporter hosts it with its own look (`build_ui(skin=..., header=False)`) |
| `terminals.py` | `app/terminals.py` | itself Vector-Up's `techtool/terminals.py`, unchanged (no tag line, so it stays byte-identical there) |
| `assets/koenekt-header.png` | `kslipper_assets/koenekt-header.png` | standalone header logo |
| `kslipper.ico` | `kslipper_assets/kslipper.ico` | |

Reporter-only glue is `app/slipgui.py` (its window, its shops' tills, its theme) and is not shared.

From Vector-Up (`github.com/loudalley/vector-up`): `terminals.py` and the marked VECTOR-UP block of
`vectorfind.py` (from its `techtool/discovery.py`). Change those in Vector-Up first, then copy here.

## After changing a shared file

1. Here: `python tests/test_kslipper.py` and `python tests/test_shared.py`.
2. Reporter: `py -3.14 tools/sync_kslipper.py` copies the files above into Reporter and says what changed
   (`--check` only reports). Then run Reporter's tests.
3. Bump `VERSION` in `kslipper.py` when releasing the exe; release Reporter as usual (pilot first).

## What keeps the two sides together

- `tests/test_shared.py` here fails when Reporter's copies differ from these files (when Reporter's source is
  beside this repo, or `REPORTER_SRC` points at it) and when the Vector-Up copies drift.
- Reporter's `tests/test_kslipper_sync.py` fails the same way, and Reporter's release script runs every test,
  so a Reporter release cannot ship an old kslipper.
