# SHARED FILE - kslipper is the source (github.com/loudalley/kslipper, local C:\Projects\clientdatachk\kslipper).
# Koenekt Reporter keeps an identical copy in app/. Change it in kslipper, then run Reporter's
# tools/sync_kslipper.py. Tests in both repos fail while the copies differ. See SHARED.md.
"""Find Vector back offices and every till they list, for kslipper. Read-only, no Tk.

The same way Vector-Up (github.com/loudalley/vector-up) finds them, with the same code:
  * the block marked VECTOR-UP below is copied unchanged from Vector-Up's techtool/discovery.py
    (RP_BACK.exe marks a back-office folder; Ramset.dat beside it = its own shop; otherwise
    VectorAdminLocal.ini AdminDataDirectory says whose data it uses; network shares via NetShareEnum);
  * terminals.py is Vector-Up's techtool/terminals.py, unchanged (reads VectorTerminals.ini).
tests/test_shared.py checks both copies still match Vector-Up when its source sits beside this one.

kslipper adds: every fixed drive of this PC (C: and the rest) is walked for back offices and for till
folders (PosDocs.dat); each back office's VectorTerminals.ini gives ALL its terminals, switched on or off,
each with the PosDocs.dat it keeps its slips in. Nothing is ever written.
"""
import configparser
import ctypes
import os
import sys
import time

try:
    from . import terminals  # inside Koenekt Reporter
except ImportError:
    import terminals

POSDOCS = "posdocs.dat"

# ---------------------------------------------------------------- VECTOR-UP (techtool/discovery.py)
EXE = "rp_back.exe"


DATA = "ramset.dat"


LOCAL_INI = "vectoradminlocal.ini"


SKIP_DIRS = {"logs", "log", "backup", "backups", "pos_data_preparation",
             "$recycle.bin", "system volume information", "windows",
             "program files", "program files (x86)", "programdata", "users",
             "node_modules", "temp", "tmp"}


def parse_unc(path):
    """(host, share, rest) for \\\\host\\share[\\rest], else None."""
    s = (path or "").strip().replace("/", "\\")
    if not s.startswith("\\\\"):
        return None
    parts = [p for p in s[2:].split("\\") if p]
    if len(parts) < 2:
        return None
    return parts[0], parts[1], "\\".join(parts[2:])


def unc(host, share, rest=""):
    return "\\\\" + "\\".join(p for p in (host, share, rest) if p)


def list_disk_shares(host):
    """Names of the disk shares a Windows machine offers (NetShareEnum).

    Level 1 needs no admin rights, only a session the user already has (they
    reach the shop's server, so they have one). Administrative shares (C$ ...)
    are left out. Raises OSError with a readable message.
    """
    if sys.platform != "win32":
        raise OSError("Listing network shares needs Windows.")

    class SHARE_INFO_1(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar_p), ("type", ctypes.c_uint32),
                    ("remark", ctypes.c_wchar_p)]

    netapi = ctypes.WinDLL("netapi32")
    netapi.NetShareEnum.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
    netapi.NetShareEnum.restype = ctypes.c_uint32
    netapi.NetApiBufferFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.c_void_p()
    read, total, resume = (ctypes.c_uint32(), ctypes.c_uint32(),
                           ctypes.c_uint32())
    rc = netapi.NetShareEnum("\\\\" + host.lstrip("\\"), 1, ctypes.byref(buf),
                             0xFFFFFFFF, ctypes.byref(read),
                             ctypes.byref(total), ctypes.byref(resume))
    if rc not in (0, 234):  # 234 = more data; we asked for all, take what came
        raise OSError({5: "access denied", 53: "network path not found",
                       1219: "conflicting credentials",
                       1231: "network unreachable"}.get(
                           rc, f"error {rc}") + f" listing shares on {host}")
    names = []
    try:
        base = buf.value
        size = ctypes.sizeof(SHARE_INFO_1)
        for i in range(read.value):
            info = SHARE_INFO_1.from_address(base + i * size)
            kind = info.type & 0xFF
            special = bool(info.type & 0x80000000)
            if kind == 0 and not special and info.name:  # STYPE_DISKTREE
                names.append(info.name)
    finally:
        if buf.value:
            netapi.NetApiBufferFree(buf)
    return sorted(names, key=str.lower)


def _listing(folder):
    """{lowercase name: (real name, is_dir)} or None if unreadable."""
    try:
        with os.scandir(folder) as it:
            return {e.name.lower(): (e.name, _is_dir(e)) for e in it}
    except OSError:
        return None


def _is_dir(entry):
    try:
        return entry.is_dir()
    except OSError:
        return False


def read_admin_data_dir(folder):
    """AdminDataDirectory from the folder's VectorAdminLocal.ini, or ''."""
    entries = _listing(folder) or {}
    if LOCAL_INI not in entries:
        return ""
    path = os.path.join(folder, entries[LOCAL_INI][0])
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str.lower
    for enc in ("utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                cp.read_file(f)
            break
        except UnicodeDecodeError:
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            cp.optionxform = str.lower
        except (OSError, configparser.Error):
            return ""
    for section in cp.sections():
        if cp.has_option(section, "admindatadirectory"):
            return cp.get(section, "admindatadirectory").strip().strip('"')
    return ""


# ---------------------------------------------------------------- end of VECTOR-UP block


# Also not worth walking on a local drive (the share walk above never reaches these).
LOCAL_SKIP = SKIP_DIRS | {".git", "__pycache__", "$windows.~bt", "$windows.~ws", "recovery",
                          "perflogs", "appdata", "onedrivetemp", "documents and settings", "intel",
                          "amd", "nvidia", "inetpub", "xboxgames", "python27", "site-packages"}
MARKERS = (EXE, DATA, POSDOCS)


def norm(p):
    return os.path.normcase(os.path.normpath((p or "").strip().strip('"'))).rstrip("\\/")


def fixed_drives():
    """['C:\\\\', 'D:\\\\', ...]: this PC's own hard drives (not network, CD or USB sticks)."""
    if sys.platform != "win32":
        return ["/"]
    k = ctypes.windll.kernel32
    mask = k.GetLogicalDrives()
    out = []
    for i in range(26):
        if mask & (1 << i):
            root = "%s:\\" % chr(65 + i)
            if k.GetDriveTypeW(root) == 3:   # DRIVE_FIXED
                out.append(root)
    return out


def walk(root, max_depth, deadline=None, cancel=None, skip=LOCAL_SKIP, listing=_listing):
    """{folder: {markers}} for folders at or under root holding RP_BACK.exe, Ramset.dat or PosDocs.dat.
    Returns (found, complete); complete is False when the deadline or cancel stopped it."""
    found, stack = {}, [(root, 0)]
    while stack:
        if (cancel and cancel()) or (deadline is not None and time.monotonic() > deadline):
            return found, False
        folder, depth = stack.pop()
        entries = listing(folder)
        if entries is None:
            continue
        hit = {m for m in MARKERS if m in entries and not entries[m][1]}
        if hit:
            found[folder] = hit
        if depth >= max_depth:
            continue
        for low, (real, is_dir) in sorted(entries.items(), reverse=True):
            if is_dir and low not in skip and not low.endswith("$"):
                stack.append((os.path.join(folder, real), depth + 1))
    return found, True


def scan_this_pc(seconds=40, cancel=None, emit=None, drives=None, depth=3):
    """Walk every fixed drive (and its Program Files folders) -> (found, notes)."""
    emit = emit or (lambda *a: None)
    found, notes = {}, []
    deadline = time.monotonic() + seconds
    for root in (drives if drives is not None else fixed_drives()):
        emit("Looking on %s ..." % root.rstrip("\\"))
        part, complete = walk(root, depth, deadline, cancel)
        found.update(part)
        for pf in ("Program Files", "Program Files (x86)"):
            if os.path.isdir(os.path.join(root, pf)):
                more, ok = walk(os.path.join(root, pf), 2, deadline, cancel, skip=LOCAL_SKIP - {pf.lower()})
                found.update(more)
                complete = complete and ok
        if not complete:
            notes.append("%s: stopped early (too slow or cancelled), some folders were not looked at."
                         % root.rstrip("\\"))
    return found, notes


def scan_pc(host, seconds=30, cancel=None, emit=None, shares=list_disk_shares):
    """Another PC on the network: its shared folders, two levels down -> (found, notes)."""
    emit = emit or (lambda *a: None)
    host = host.strip().lstrip("\\").split("\\")[0]
    emit("Looking at \\\\%s ..." % host)
    try:
        names = shares(host)
    except OSError as e:
        return {}, ["%s: %s" % (host, e)]
    found, notes = {}, []
    deadline = time.monotonic() + seconds
    for share in names:
        part, complete = walk(unc(host, share), 2, deadline, cancel, skip=SKIP_DIRS)
        found.update(part)
        if not complete:
            notes.append("\\\\%s: stopped early, some shared folders were not looked at." % host)
            break
    if not names:
        notes.append("\\\\%s shares no folders with this PC." % host)
    return found, notes


def _display_name(ini_path):
    """[Display Info] ScreenDisplayName from VectorTerminals.ini (what the till's screen shows), else ''."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str.lower
    for enc in ("utf-8-sig", "latin-1"):
        try:
            with open(ini_path, "r", encoding=enc) as f:
                cp.read_file(f)
            break
        except UnicodeDecodeError:
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            cp.optionxform = str.lower
        except (OSError, configparser.Error):
            return ""
    for section in cp.sections():
        if section.strip().lower() == "display info":
            return cp.get(section, "screendisplayname", fallback="").strip()
    return ""


def till_posdocs(location, data_path):
    """Where a terminal keeps its slips: <its folder>\\PosDocs.dat, or None with the reason."""
    loc = (location or "").strip().strip('"')
    if not loc:
        return None, "no till folder set in VectorTerminals.ini"
    if loc.startswith("@"):
        return None, "till folder given as %s (older Vector), browse to it" % loc
    folder = terminals.copy_location(loc, data_path)
    if not folder:
        return None, "%s is a drive on the back-office PC, browse to it there" % loc
    return os.path.join(folder, "PosDocs.dat"), ""


def shops_from(found):
    """Back offices grouped into shops (one per data folder: a main back office and the secondaries that
    use its data), each with every terminal its VectorTerminals.ini lists; plus till folders on their own.

    -> {"shops": [{name, data, back_offices: [folder], tills: [till], note}],
        "loose": [{name, posdocs}]}   till = {name, number, enabled, location, posdocs, note}"""
    shops, order = {}, []
    for folder in sorted(found, key=str.lower):
        if EXE not in found[folder]:
            continue
        data = folder if DATA in found[folder] else read_admin_data_dir(folder)
        key = norm(data or folder)
        if key not in shops:
            shops[key] = {"name": "", "data": data, "back_offices": [], "tills": [], "note": ""}
            order.append(key)
        shops[key]["back_offices"].append(folder)
    # a data folder found without a back office in it (e.g. RP_BACK.exe elsewhere) still lists its tills
    for folder in sorted(found, key=str.lower):
        if DATA in found[folder] and EXE not in found[folder] and norm(folder) not in shops:
            if terminals.find_ini(folder):
                shops[norm(folder)] = {"name": "", "data": folder, "back_offices": [], "tills": [], "note": ""}
                order.append(norm(folder))
    used = set()
    for key in order:
        shop = shops[key]
        data = shop["data"]
        info = terminals.read_terminals(data) if data and os.path.isdir(data) else None
        shop["name"] = ((_display_name(info["path"]) if info and info.get("path") else "")
                        or os.path.basename((data or shop["back_offices"][0]).rstrip("\\/")) or "Back office")
        if not data:
            shop["note"] = "no Ramset.dat and no VectorAdminLocal.ini: cannot tell whose data it uses"
        elif not info:
            shop["note"] = "its data folder %s cannot be reached from here" % data
        elif not info.get("available"):
            shop["note"] = info.get("error") or "no VectorTerminals.ini"
        for t in terminals.configured_tills(info) if info else []:
            posdocs, why = till_posdocs(t.get("location"), data)
            if posdocs:
                used.add(norm(posdocs))
            shop["tills"].append({"name": t.get("name") or "Terminal %s" % t.get("number"),
                                  "number": t.get("number"), "enabled": bool(t.get("enabled")),
                                  "location": t.get("location") or "", "posdocs": posdocs,
                                  "note": why if posdocs is None else ("" if t.get("enabled")
                                                                       else "switched off in Vector")})
    loose = []
    for folder in sorted(found, key=str.lower):
        if POSDOCS in found[folder]:
            p = os.path.join(folder, "PosDocs.dat")
            if norm(p) not in used:
                loose.append({"name": folder, "posdocs": p})
    return {"shops": [shops[k] for k in order], "loose": loose}


def reachable(posdocs):
    """True when the till's PosDocs.dat can be seen from here (may take a while for a PC that is off)."""
    try:
        return bool(posdocs) and os.path.isfile(posdocs)
    except OSError:
        return False
