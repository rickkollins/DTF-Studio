"""Windows print queue access: status, jobs, driver dialogs and raw output."""

import subprocess

import win32print

from dtfrip.escp2 import remote
from dtfrip.printer_io import list_printers, send_bytes, send_raw  # noqa: F401

from .engine import wake

_STATUS = [
    (win32print.PRINTER_STATUS_PAPER_OUT, "Out of film or paper"),
    (win32print.PRINTER_STATUS_PAPER_JAM, "Paper jam"),
    (win32print.PRINTER_STATUS_DOOR_OPEN, "Cover open"),
    (win32print.PRINTER_STATUS_NO_TONER, "Out of ink"),
    (win32print.PRINTER_STATUS_USER_INTERVENTION, "Needs attention"),
    (win32print.PRINTER_STATUS_OFFLINE, "Offline"),
    (win32print.PRINTER_STATUS_NOT_AVAILABLE, "Not available"),
    (win32print.PRINTER_STATUS_ERROR, "Error"),
    (win32print.PRINTER_STATUS_PAUSED, "Paused"),
    (win32print.PRINTER_STATUS_PRINTING, "Printing"),
    (win32print.PRINTER_STATUS_BUSY, "Busy"),
]
_JOB = [
    (win32print.JOB_STATUS_ERROR, "Error"),
    (win32print.JOB_STATUS_OFFLINE, "Printer offline"),
    (win32print.JOB_STATUS_PAPEROUT, "Out of film"),
    (win32print.JOB_STATUS_DELETING, "Cancelling"),
    (win32print.JOB_STATUS_PAUSED, "Paused"),
    (win32print.JOB_STATUS_PRINTING, "Printing"),
    (win32print.JOB_STATUS_SPOOLING, "Spooling"),
]
GOOD = {"Ready", "Printing", "Busy"}


def _open(name, access=None):
    if access is None:
        return win32print.OpenPrinter(name)
    return win32print.OpenPrinter(name, {"DesiredAccess": access})


def status(name):
    """(short status, driver name, port)"""
    try:
        h = _open(name)
    except Exception:
        return "Not found", "", ""
    try:
        info = win32print.GetPrinter(h, 2)
    finally:
        win32print.ClosePrinter(h)
    text = next((t for bit, t in _STATUS if info["Status"] & bit), "Ready")
    if info["Attributes"] & win32print.PRINTER_ATTRIBUTE_WORK_OFFLINE:
        text = "Offline"
    return text, info["pDriverName"], info["pPortName"]


def jobs(name):
    try:
        h = _open(name)
    except Exception:
        return []
    try:
        found = win32print.EnumJobs(h, 0, 99, 1)
    finally:
        win32print.ClosePrinter(h)
    return [{"id": j["JobId"], "name": j["pDocument"] or "Untitled",
             "status": next((t for bit, t in _JOB if j["Status"] & bit), "Waiting")}
            for j in found]


def job_command(name, job_id, what):
    code = {"pause": win32print.JOB_CONTROL_PAUSE, "resume": win32print.JOB_CONTROL_RESUME,
            "cancel": win32print.JOB_CONTROL_DELETE}[what]
    h = _open(name)
    try:
        win32print.SetJob(h, job_id, 0, None, code)
    finally:
        win32print.ClosePrinter(h)


def driver_dialog(name, which):
    """Open the Windows driver UI: 'preferences', 'properties' or 'queue'."""
    flag = {"preferences": "/e", "properties": "/p", "queue": "/o"}[which]
    subprocess.Popen(["rundll32.exe", "printui.dll,PrintUIEntry", flag, "/n", name])


def nozzle_check():
    return (wake() + remote(("VI", b"\0\0"), ("NC", b"\0\0")) + b"\x1b@")


def head_clean():
    return wake() + remote(("CH", b"\0\0")) + b"\x1b@"
