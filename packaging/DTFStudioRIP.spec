# PyInstaller spec: builds dist/DTFStudioRIP/DTFStudioRIP.exe (one-folder, windowed)
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "run_dtf_rip.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "dtfrip", "_bn64.npy"), "dtfrip"),
           (os.path.join(ROOT, "dtfrip", "app_icon.png"), "dtfrip")],
    hiddenimports=["win32print", "win32timezone"],
    excludes=["matplotlib", "scipy", "pandas", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="DTFStudioRIP",
          console=False, icon=os.path.join(SPECPATH, "app.ico"),
          version=os.path.join(SPECPATH, "version_info.txt"), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="DTFStudioRIP", upx=False)
