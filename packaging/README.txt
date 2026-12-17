DTF Studio RIP 1.0.0 - setup guide
==================================

RIP software for DTF-converted Epson L1390 / L1800 / L805 printers.
Colour prints on C, M, Y, K. The white underbase prints on LC + LM
(the two tanks you filled with white ink). Output is mirrored for film.

1. PRINTER SETUP
   - Keep the normal Epson L1390 driver installed. Windows needs its
     print queue, but this program sends RAW data and ignores the
     driver's own settings.
   - Open DTF Studio RIP. On the Print tab choose:
       Printer queue   = your Epson printer
       Printer model   = Epson L1390 (DTF)
       White channels  = LC + LM (both white tanks)
   - Printer menu > Nozzle check. All six channels should print;
     the two light channels now print white.

2. EVERYDAY USE
   - Import PNG artwork with a transparent background
     (300 dpi at the final size is ideal).
   - Drag to place it, drag the blue corner to resize, or type exact
     sizes on the Image tab. Auto arrange builds gang sheets.
   - White tab: density 80-100 %, choke 0.1-0.3 mm.
     For black shirts try "Remove white under black".
   - Press F5 to preview the colour layer, white layer and a
     dark-garment simulation.
   - Press PRINT.

3. FIRST TEST PRINT (please do this before real jobs)
   - Place a small image (about 2 x 2 in) and use "RIP to file".
   - Printer menu > "Send existing .prn file to printer".
   - If the printer feeds but prints nothing or prints garbage, try in turn:
       a) untick "Printer microweave"
       b) Droplet size = Large only
       c) Resolution = 720 x 720
   - If white lands on the wrong channel, change "White channels".

4. FILES
   - Layouts save as .dtfjob (double-click to open them).
   - Settings presets save as .dtfpreset.
   - Your last-used settings are remembered automatically.

A sample image (sample_logo.png) is in the install folder.
Uninstall from Windows Settings > Apps, or from the Start menu.
