# DTF Studio RIP

Desktop RIP software for **DTF-converted Epson L1390** printers (also L1800 and L805/L800).
It works the way commercial DTF RIPs do: colour prints on the C/M/Y/K channels, the white
underbase prints on the LC + LM channels (the tanks you filled with white), the output is
mirrored for film, and the job goes straight to the printer as raw ESC/P2, bypassing the Epson driver.

## Features

| Area | What you get |
|---|---|
| **Print modes** | Colour + White (DTF), Colour only, White only. Mirror output on/off |
| **White underbase** | White density %, **white choke** (mm), solid white under semi-transparent pixels, alpha cut-off to drop soft haze |
| **Dark garments** | Black knockout: remove white under black, or make black fully transparent so the shirt shows through |
| **JPG artwork** | "Remove white background" with tolerance, for files without transparency |
| **Colour** | Colour density, total ink limit, black generation (GCR), brightness, contrast, saturation, gamma, optional **CMYK ICC profile** with rendering intent |
| **Quality** | 1440×720, 1440×1440, 720×720 dpi · uni- or bidirectional · variable droplet (S/M/L) or large dots only · printer microweave · blue-noise screening |
| **Layout / gang sheets** | A3+, A3, A4, Letter sheets, or roll film with auto length · drag to move, drag the corner to resize · rotate, flip, duplicate · "Add copies + arrange" · auto-arrange (shelf nesting) · fill sheet with copies · align · arrow-key nudge |
| **Checks** | Low-DPI warning (orange in the list), red outline for images past the sheet edge |
| **Preview (F5)** | Film composite (mirrored), colour channels, white channel, simulated dark-garment result, ink estimate in ml |
| **Printer tools** | Nozzle check, head cleaning, send an existing `.prn`, white-ink care reminder |
| **Files** | Save/open layouts (`.dtfjob`), save/load settings presets (`.dtfpreset`), RIP to `.prn` file. Last-used settings are remembered |
| **Job log** | Per-job time, file size and actual ink used (colour / white ml) |

## Install (Windows)

Run **`DTFStudioRIP-Setup-1.0.0.exe`** and follow the wizard (Windows 10/11, 64-bit).
It installs to `C:\Program Files\DTF Studio RIP` and adds Start Menu and Desktop shortcuts. It also
makes double-clicking a saved `.dtfjob` layout open it in the app. Python is bundled, so nothing else
needs installing. Uninstall it from **Settings → Apps** like any other program.

The installer isn't code-signed, so Windows SmartScreen may say "Windows protected your PC".
Click **More info → Run anyway**. Signing it requires buying a code-signing certificate.

### Running from source instead
Install Python 3.10+, then `pip install -r requirements.txt` and `python run_dtf_rip.py`.
On macOS/Linux, printing goes through CUPS (`lp -o raw`).

### Rebuilding the installer
`packaging/build_windows.sh` rebuilds the installer on Linux. It assembles a Windows Python with Tk,
runs PyInstaller under Wine, then packages the result with NSIS. It needs `wine64`, `nsis`, `zstd`,
`curl` and `unzip`. On Windows you can instead run `pyinstaller packaging/DTFStudioRIP.spec`
followed by `makensis packaging/installer.nsi`.

## Printer setup

1. Install the normal Epson L1390 driver so Windows has a print queue for the printer.
   The RIP sends its data **RAW** to that queue, so the driver's own settings are ignored.
2. In the app, **Print tab → Printer queue**: choose the Epson queue.
   **Printer model**: Epson L1390 (DTF). **White channels**: LC + LM (the usual conversion).
3. Run **Printer → Nozzle check** and confirm all six channels fire. The two light channels should now print white.

## Everyday workflow

1. **Import** PNG artwork with a transparent background (300 dpi at final size is ideal).
2. Place it: drag, resize from the blue corner, or set exact inches on the **Image** tab. Use **Auto arrange** for gang sheets.
3. **White** tab: density 80–100 %, choke 0.1–0.3 mm. For black shirts, try *Remove white under black*.
4. Press **F5** to preview the separations.
5. Press **PRINT**, then powder, cure and press as usual.

## Testing on your printer first ⚠️

The ESC/P2 output follows Epson's published command set and was checked by decoding the
generated jobs back into images. It has **not yet been verified on a physical L1390**,
so before printing a real job:

1. Print a small test (a 2×2 in square) with **RIP to file**, then **Printer → Send existing .prn file**.
2. If the printer feeds but prints nothing, or prints garbage, try in turn:
   - turn **Printer microweave** off,
   - switch **Droplet size** to *Large only*,
   - change the resolution to 720 × 720.
3. If white comes out on the wrong channel, change **White channels**.

`dtfrip/escp2.py` contains every printer command in one place, so it is easy to adjust if your
firmware needs something different.

## Project layout

```
run_dtf_rip.py            launcher
Start DTF Studio RIP.bat  Windows launcher (installs requirements)
dtfrip/app.py             GUI
dtfrip/imaging.py         layout rendering, CMYK + white separation, choke, knockout, screening
dtfrip/rip.py             strip-based RIP → ESC/P2 job
dtfrip/escp2.py           ESC/P2 commands, PackBits, maintenance commands, job decoder
dtfrip/printer_io.py      raw spooling (Windows: pywin32, macOS/Linux: CUPS)
dtfrip/profiles.py        printer models, media sizes, channel mapping
tests/test_core.py        PackBits, separation and end-to-end decode tests
packaging/                icon, PyInstaller spec, NSIS installer script, build script
```

Run the tests with `python tests/test_core.py`.
