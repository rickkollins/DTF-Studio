# DTF Studio

Windows RIP software for an **Epson Stylus Photo 1390 / 1400 converted to DTF** (direct-to-film).
Color prints on the C, M, Y and K channels and the white underbase on the light cyan and light
magenta channels, the tanks the conversion fills with white ink. Jobs go straight to the printer
as raw ESC/P2, so the Epson driver's color handling is bypassed.

![DTF Studio main window](docs/dtf-studio.png)

## Features

| Area | What you get |
|---|---|
| **Layout and gang sheets** | A3+, A3, A4, Letter, 12 or 13 in roll film, or a custom size · drag, resize, rotate, flip, center · exact sizes in inches · add copies, auto arrange, fill the sheet · undo and redo · dpi shown for each image |
| **Previews** | Artwork, color layer, white layer, and how it looks on a dark shirt · ink estimate in ml |
| **White underbase** | Color + white, color only or white only · density · 1–3 coats · solid, from transparency, or less white under dark colors · choke (mm) · ignore soft haze · black knockout (no white, or let the shirt show through) · remove white backgrounds from JPGs |
| **Color** | Brightness, contrast, saturation, gamma, hue · color density and total ink limit · per-channel limits and midtone curves · CMYK ICC profile with rendering intent and black point compensation · black generation |
| **Printer** | Choose the Windows print queue and see its status · which channels hold white · 720 × 360, 720 × 720 or 1440 × 720 dpi · mixed, small, medium or large droplets · position offsets · opens the Epson driver's own preferences, properties and print queue |
| **Head and passes** | Color first then white (film), white first (direct) or both at once · 1–8 passes per layer · one-way printing · skip damaged nozzles at either end · feed correction |
| **Care** | Nozzle check, head cleaning, solid bars and 10–100 % steps per channel, film feed |
| **Jobs** | Pause, resume or cancel jobs in the Windows queue · session log with time, size and ink used · save a RIP file and send it later |
| **Presets** | Dark garment (production or heavy white), black shirt soft feel, fine detail, quick draft · save and open your own (`.dtfset`) · layouts save as `.dtflayout` |

## Install

Run **`DTFStudio-Setup-2.0.0.exe`** (64-bit Windows 10 or 11). It installs for your Windows
account only, so it doesn't need an administrator password. It adds a Start menu entry and an
optional desktop shortcut. Remove it from **Settings > Apps**.

The installer isn't code-signed, so Windows may show "Windows protected your PC".
Click **More info**, then **Run anyway**.

### Run from source

Install Python 3.10 or newer, then:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run_dtf_studio.py
```

After that, `Start DTF Studio.bat` starts it.

### Build the installer

Install PyInstaller in the virtual environment (`.venv\Scripts\pip install pyinstaller`) and
[NSIS 3](https://nsis.sourceforge.io/), then run:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_studio.ps1
```

This writes `packaging\DTFStudio-Setup-2.0.0.exe`. To check a build without printing, run
`DTFStudio.exe --selftest <folder> <image.png>`. It saves a screenshot, a RIP file and
`report.txt` to the folder, and blocks every print command.

## First-time setup

1. Keep the normal Epson driver installed. DTF Studio needs its print queue.
2. Choose your Epson beside the **Print** button.
3. On **Care**, run a nozzle check, then print solid bars on the light cyan and light magenta
   channels to see which ones hold white.
4. On **Printer**, set **White ink is in** to match.
5. Print a 2 × 2 in design using the **Dark garment, production** preset and **720 × 360** dpi,
   then adjust choke, white coats, ink and feed correction.

## Status

So far, the nozzle check and solid black bar have printed correctly on a real Stylus Photo 1390.
White channels, full color + white prints on film, the 720 × 720 and 1440 × 720 modes, film feed
and head cleaning haven't been confirmed on the printer yet.

The job setup commands match those captured from Epson's own driver for this printer.
`tests/test_engine.py` decodes generated jobs back into dots and checks that each dot lands once,
in the right place and layer order, for every resolution, pass count and layer order.

## Project layout

```
run_dtf_studio.py        starts DTF Studio (also has --selftest)
Start DTF Studio.bat     Windows launcher for a source install
dtfstudio/app.py         main window, menus, pages and presets
dtfstudio/canvas.py      film canvas, rulers, drag and resize, previews
dtfstudio/widgets.py     dark theme and controls
dtfstudio/engine.py      separation, pass planning and weaving, ESC/P2 jobs, charts
dtfstudio/spool.py       Windows queue status, job control, driver dialogs, maintenance
packaging/               icon, PyInstaller spec, NSIS script and build script
tests/test_engine.py     decodes generated jobs and checks every dot
dtfrip/                  the original Tk app (DTF Studio RIP 1.0); its imaging and
                         ESC/P2 helpers are reused by DTF Studio
```

Run the tests with `.venv\Scripts\python tests\test_engine.py` and
`.venv\Scripts\python tests\test_core.py`.
