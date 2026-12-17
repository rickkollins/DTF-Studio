# PyInstaller spec for the new app: dist/DTFStudio/DTFStudio.exe (one-folder, windowed)
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "run_dtf_studio.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "dtfrip", "_bn64.npy"), "dtfrip"),
           (os.path.join(ROOT, "dtfrip", "app_icon.png"), "dtfrip")],
    hiddenimports=["win32print", "win32timezone"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest", "setuptools"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="DTFStudio",
          console=False, icon=os.path.join(SPECPATH, "app.ico"),
          version=os.path.join(SPECPATH, "studio_version_info.txt"), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="DTFStudio", upx=False)