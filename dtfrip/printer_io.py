"""Send raw ESC/P2 data to a printer queue (bypassing the Epson driver)."""

import os
import shutil
import subprocess
import sys

FILE_TARGET = "Save to .prn file only"


def list_printers():
    names = []
    if sys.platform.startswith("win"):
        try:
            import win32print  # pywin32
            flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
            names = [p[2] for p in win32print.EnumPrinters(flags)]
        except Exception:
            names = []
    elif shutil.which("lpstat"):
        try:
            out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=5).stdout
            names = [l.strip() for l in out.splitlines() if l.strip()]
        except Exception:
            names = []
    # Put Epson queues first
    names.sort(key=lambda n: (0 if "epson" in n.lower() or "l1390" in n.lower() else 1, n))
    return names


def send_raw(printer, path, job_name="DTF Studio RIP job", chunk=1 << 20, progress=None):
    """Spool a file to the printer as RAW data."""
    total = os.path.getsize(path)
    if sys.platform.startswith("win"):
        import win32print
        h = win32print.OpenPrinter(printer)
        try:
            win32print.StartDocPrinter(h, 1, (job_name, None, "RAW"))
            try:
                win32print.StartPagePrinter(h)
                sent = 0
                with open(path, "rb") as f:
                    while True:
                        buf = f.read(chunk)
                        if not buf:
                            break
                        win32print.WritePrinter(h, buf)
                        sent += len(buf)
                        if progress:
                            progress(sent / total, f"Sending to printer {sent >> 20} / {total >> 20} MB")
                win32print.EndPagePrinter(h)
            finally:
                win32print.EndDocPrinter(h)
        finally:
            win32print.ClosePrinter(h)
    else:
        if not shutil.which("lp"):
            raise RuntimeError("The 'lp' command (CUPS) was not found.")
        subprocess.run(["lp", "-d", printer, "-o", "raw", "-t", job_name, path], check=True)
        if progress:
            progress(1.0, "Sent to CUPS queue")


def send_bytes(printer, data, job_name="DTF Studio RIP maintenance"):
    import tempfile
    fd, p = tempfile.mkstemp(suffix=".prn")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    try:
        send_raw(printer, p, job_name)
    finally:
        try:
            os.remove(p)
        except OSError:
            pass
