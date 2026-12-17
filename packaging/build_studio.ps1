# Builds DTFStudio-Setup-2.0.0.exe. Needs pyinstaller in .venv and NSIS 3.
param([string]$MakeNsis = "${env:ProgramFiles(x86)}\NSIS\makensis.exe",
      [string]$Work = "$env:TEMP\dtfstudio_build",
      [string]$Out = "$PSScriptRoot\DTFStudio-Setup-2.0.0.exe")
$root = Split-Path $PSScriptRoot
& "$root\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --log-level WARN --distpath "$Work\dist" --workpath "$Work\work" "$PSScriptRoot\DTFStudio.spec"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
& $MakeNsis -V2 "-DSRCDIR=$Work\dist\DTFStudio" "-DOUTFILE=$Out" "$PSScriptRoot\studio_installer.nsi"
if ($LASTEXITCODE) { throw "NSIS failed" }
Get-Item $Out