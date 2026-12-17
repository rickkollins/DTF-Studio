#!/usr/bin/env bash
# Builds the Windows installer on Linux:
#   Windows Python 3.12 + Tk (conda packages) under Wine -> PyInstaller exe -> NSIS installer.
# Needs: wine64, nsis, zstd, curl, unzip, and a Linux python3 with pip.
# Usage: packaging/build_windows.sh [workdir]     (output: packaging/DTFStudioRIP-Setup-1.0.0.exe)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
WORK="${1:-$ROOT/.winbuild}"
PY="${PYTHON:-python3}"
WINE=/usr/lib/wine/wine64; [ -x "$WINE" ] || WINE=wine64
export WINEPREFIX="$WORK/prefix" WINEDEBUG=-all
export WINEDLLOVERRIDES="ucrtbase=n,b;vcruntime140=n,b;vcruntime140_1=n,b;msvcp140=n,b"
mkdir -p "$WORK/pkgs" "$WORK/py" "$WORK/wheels"
mkdir -p "/run/user/$(id -u)" 2>/dev/null && chmod 700 "/run/user/$(id -u)" || true

# 1. Windows Python with Tk from the Anaconda "main" channel
CH=https://repo.anaconda.com/pkgs/main/win-64
[ -f "$WORK/repodata.json" ] || curl -sSfL -o "$WORK/repodata.json" "$CH/repodata.json"
"$PY" - "$WORK" <<'PYEOF'
import json, sys
work = sys.argv[1]
d = json.load(open(f"{work}/repodata.json"))
pk = {**d.get("packages", {}), **d.get("packages.conda", {})}
ver = lambda v: [int(p) if p.isdigit() else 0 for p in v.replace('-', '.').split('.')]
want = {"python": "3.12.", "tk": "8.6.", "openssl": "3.", "sqlite": "3.", "libexpat": "2.",
        "libffi": "3.4.", "libzlib": "1.3", "zlib": "1.3", "bzip2": "1.0", "xz": "5.",
        "ucrt": "10.", "vc14_runtime": "14.4"}
sel = []
for n, pre in want.items():
    c = [(k, v) for k, v in pk.items() if v["name"] == n and v["version"].startswith(pre)]
    c.sort(key=lambda x: (ver(x[1]["version"]), x[1].get("build_number", 0), x[0].endswith(".conda")))
    sel.append(c[-1][0])
open(f"{work}/sel.txt", "w").write("\n".join(sel))
PYEOF
if [ ! -f "$WORK/py/python.exe" ]; then
  for f in $(cat "$WORK/sel.txt"); do
    [ -f "$WORK/pkgs/$f" ] || curl -sSfL -o "$WORK/pkgs/$f" "$CH/$f"
    t=$(mktemp -d); unzip -q -o "$WORK/pkgs/$f" -d "$t"; tar --zstd -xf "$t"/pkg-*.tar.zst -C "$WORK/py"; rm -rf "$t"
  done
fi
PYW="$WORK/py/python.exe"

# 2. Windows wheels, installed offline
"$PY" -m pip download -q --dest "$WORK/wheels" --platform win_amd64 --python-version 3.12 \
      --implementation cp --only-binary=:all: pyinstaller pillow numpy pywin32 pip setuptools
"$PY" -m pip download -q --no-deps --dest "$WORK/wheels" pefile pywin32-ctypes
"$WINE" "$PYW" -m ensurepip 2>&1 | cat
"$WINE" "$PYW" -m pip install -q --no-index --find-links "$WORK/wheels" pyinstaller pillow numpy pywin32 2>&1 | cat

# 3. App assets, then the exe (Library\bin on the path so Tcl/Tk/SSL DLLs are bundled)
"$PY" "$HERE/make_icon.py"
cp "$HERE/app_icon.png" "$ROOT/dtfrip/app_icon.png"
export WINEPATH="Z:$(echo "$WORK/py/Library/bin" | sed 's#/#\\#g')"
rm -rf "$WORK/dist" "$WORK/work"
"$WINE" "$PYW" -m PyInstaller --noconfirm --clean --distpath "Z:$WORK/dist" \
      --workpath "Z:$WORK/work" "Z:$HERE/DTFStudioRIP.spec" 2>&1 | cat
unset WINEPATH
[ -f "$WORK/dist/DTFStudioRIP/DTFStudioRIP.exe" ] || { echo "PyInstaller failed"; exit 1; }

# 4. Installer
cd "$HERE"
makensis -V2 -DSRCDIR="$WORK/dist/DTFStudioRIP" installer.nsi
ls -la "$HERE"/DTFStudioRIP-Setup-*.exe
