# DTF Studio

Windows RIP software for an **Epson Stylus Photo 1390 / 1400 converted to DTF** (direct-to-film).
Color prints on the C, M, Y and K channels and the white underbase on the light cyan and light
magenta channels, the tanks the conversion fills with white ink. Jobs go straight to the printer
as raw ESC/P2, so the Epson driver's color handling is bypassed.

![DTF Studio main window](docs/dtf-studio.png)

## What's new in 2.2

- **Print time and time left.** The bottom bar shows how long the current layout should take
  to print, and so does the Print dialog. While a job is being prepared, the bar shows how long
  that has left. Once it reaches the printer, a **Printing · m:ss left** countdown runs until
  the job leaves the Windows queue. DTF Studio compares each finished print with its estimate
  and adjusts, so estimates get closer to your printer over time.
- **Ink levels.** Six small tank gauges sit at the right of the bottom bar. Click them, or open
  **Care**, to see each tank's level in percent and ml. Ink is counted for every print, test
  chart and head cleaning sent to the printer. The Print dialog warns you when a tank is low
  or the job needs more ink than is left.

## What's new in 2.1

- **New light blue look.** The dark gray and yellow theme is replaced by the sky-blue palette
  from the ESP32 relay timer: a soft blue background, navy text, white panels and buttons, and a
  blue gradient on **Print** and the selected tab. Selected artwork, switches, sliders and
  check boxes are blue too, and warnings are orange.
- Only the look changed. Settings, presets, layouts and RIP output are the same as 2.0, and
  files saved in 2.0 open as before.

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

Run **`DTFStudio-Setup-2.2.0.exe`** (64-bit Windows 10 or 11). It installs for your Windows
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

This writes `packaging\DTFStudio-Setup-2.2.0.exe`. To check a build without printing, run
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

## How to use DTF Studio

### The window

- **Left rail:** the seven pages, **Layout**, **White**, **Color**, **Printer**, **Head**,
  **Care** and **Jobs**. Ctrl+1 to Ctrl+7 jump to them.
- **Settings panel:** the controls for the page you picked.
- **Film canvas:** your sheet with inch rulers. The tabs above it switch the preview between
  **Artwork**, **Color layer**, **White layer** and **On dark shirt** (F2 to F5). The buttons on
  the right rotate, flip, duplicate, arrange, delete and fit the film to the window.
- **Top bar:** printer status, the printer to use, **Save RIP file** and **Print**.
- **Bottom bar:** film size, the estimated color and white ink in ml, the estimated print
  time and, on the right, the ink gauges. While printing, it shows the time left.

### Print a design, step by step

1. **Pick the film.** On **Layout**, choose the sheet or roll size. Leave **Mirror for film
   transfer** on for DTF film, so the design reads correctly once pressed onto the shirt.
2. **Add artwork.** Click **Import artwork** (Ctrl+I), or drag PNG, TIFF, JPG, BMP or WEBP files
   onto the canvas. PNGs with transparent backgrounds give the cleanest white edges.
3. **Size and place it.** Drag a design to move it and drag the blue corner square to resize it.
   For exact sizes, type **X**, **Y**, **Width** and **Height** in inches. The dpi under them
   should stay above 200; an orange note warns you when it doesn't. Artwork outlined in red
   runs past the film edge.
4. **Fill a gang sheet (optional).** Type a number and click **Add copies**, or click **Fill
   sheet** to cover the film, then **Auto arrange** (Ctrl+G) to pack everything.
5. **Choose a preset.** The **Presets** menu sets everything at once: **Dark garment,
   production** is a good start, **heavy white** for very dark shirts, **soft feel** for a
   lighter hand, **fine detail** for small text and **quick draft** for tests.
6. **Fine-tune the white (optional).** On **White**, set density and coats, the **choke** that
   pulls white in from the edges so it doesn't peek out, and how black in the artwork is
   handled. For JPGs, turn on white background removal.
7. **Fine-tune the color (optional).** On **Color**, adjust brightness, contrast, saturation,
   ink limits, curves per channel and an ICC profile.
8. **Check the previews.** Look at **White layer** to see exactly where white will print and
   **On dark shirt** to see the finished result.
9. **Print.** Pick your Epson beside **Print**, click **Print** (Ctrl+P), check the summary and
   confirm. To print later or on another PC, use **Save RIP file** (Ctrl+E) instead and send it
   with **Printer > Send saved RIP file**.
10. **Watch the job.** The bottom bar counts down the time left. On **Jobs**, pause, resume
    or cancel it in the Windows queue and see the session log with the ink each job used.

### Ink levels

Refillable DTF cartridges don't report real levels, so DTF Studio keeps count itself.

1. Open **Care** (or click the ink gauges at the bottom right).
2. Set **Tank size** to how much ink one full tank holds, in ml.
3. Fill your tanks, then click **All tanks refilled**.
4. Each time you top up one tank, click **Refilled** beside it.

Each print subtracts the ink it used from the right tanks, test charts and head cleanings
too. White is counted in the light cyan and light magenta slots, or whichever slots **Printer >
White ink is in** names. A tank turns orange below 15 %, and the Print dialog warns you before a
job that could run one dry. These are estimates: check the real tanks now and then, and click
**Refilled** to reset a tank.

### Print time

- The estimate is based on how many head sweeps the job needs and how wide the artwork is, so
  more passes, one-way printing and wider designs take longer.
- The countdown starts when the job reaches the Windows queue and ends when the queue empties.
- After each print, DTF Studio compares the real time with its estimate and adjusts future
  estimates, so the first few may be off.

### Keep the printer healthy

- On **Care**, run a **nozzle check** before a print session and **clean the head** if lines
  are missing. White ink settles, so shake or stir it and print a white test bar first.
- If a few nozzles at the end of the head are damaged, skip them under **Head > Nozzles in
  use**. If prints show banding, adjust **Head > Film feed**.

### Save your work

- **File > Save layout** (Ctrl+S) saves the sheet and its artwork as a `.dtflayout` file.
- **Presets > Save preset** saves all settings as a `.dtfset` file to reuse on later jobs.
- **Presets > Reset all settings** returns everything to the defaults.

### Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+N / Ctrl+O / Ctrl+S | New, open or save a layout |
| Ctrl+I | Import artwork |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Ctrl+A / Ctrl+D / Del | Select all, duplicate, delete |
| Ctrl+R | Rotate 90° |
| Ctrl+G | Auto arrange |
| Ctrl+E / Ctrl+P | Save RIP file / print |
| F2 to F5 | Artwork, color, white and dark-shirt previews |
| Ctrl+0 | Fit the film to the window |
| Ctrl + mouse wheel | Zoom the canvas |
| Ctrl+1 to Ctrl+7 | Switch pages |
| F1 | Getting started help |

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
dtfstudio/widgets.py     light blue theme (colors in one place) and controls
dtfstudio/engine.py      separation, pass planning and weaving, ESC/P2 jobs, charts
dtfstudio/spool.py       Windows queue status, job control, driver dialogs, maintenance
packaging/               icon, PyInstaller spec, NSIS script and build script
tests/test_engine.py     decodes generated jobs and checks every dot
dtfrip/                  the original Tk app (DTF Studio RIP 1.0); its imaging and
                         ESC/P2 helpers are reused by DTF Studio
```

Run the tests with `.venv\Scripts\python tests\test_engine.py` and
`.venv\Scripts\python tests\test_core.py`.
