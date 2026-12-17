"""DTF Studio RIP - desktop GUI (Tkinter)."""

import json
import os
import queue
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import escp2, imaging, printer_io, rip
from .profiles import (APP_NAME, APP_VERSION, MEDIA, PRINTERS,
                       WHITE_CHANNEL_OPTIONS)

IMG_TYPES = [("Images", "*.png *.tif *.tiff *.jpg *.jpeg *.bmp *.webp *.gif"),
             ("PNG", "*.png"), ("TIFF", "*.tif *.tiff"), ("All files", "*.*")]
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".dtf_studio_rip.json")

BG = "#1f2329"
PANEL = "#2a2f37"
FIELD = "#353b45"
FG = "#e6e9ef"
ACCENT = "#2f8cff"
MUTED = "#9aa3b2"
SHEET = "#f4f4f4"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION}")
        self.geometry("1440x880")
        self.minsize(1100, 700)
        self.configure(bg=BG)
        try:
            self._icon = ImageTk.PhotoImage(Image.open(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_icon.png")))
            self.iconphoto(True, self._icon)
        except Exception:
            pass
        self.items = []
        self.selected = set()
        self.zoom = 40.0                 # screen pixels per inch
        self._thumbs = {}
        self._drag = None
        self._job_thread = None
        self._cancel = False
        self._msgq = queue.Queue()
        self.project_path = None

        self._style()
        self._vars()
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        self._bind_keys()
        self._load_config()
        self.refresh_printers()
        self.on_media_change()
        self.after(100, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ UI
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=PANEL, foreground=FG, fieldbackground=FIELD,
                     bordercolor="#3c434e", lightcolor=PANEL, darkcolor=PANEL,
                     troughcolor=BG, selectbackground=ACCENT, selectforeground="white",
                     font=("Segoe UI", 9))
        st.configure("TFrame", background=PANEL)
        st.configure("Bg.TFrame", background=BG)
        st.configure("TLabel", background=PANEL, foreground=FG)
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
        st.configure("Head.TLabel", background=PANEL, foreground=FG, font=("Segoe UI", 10, "bold"))
        st.configure("Status.TLabel", background=BG, foreground=MUTED)
        st.configure("TButton", background=FIELD, foreground=FG, padding=(8, 4))
        st.map("TButton", background=[("active", "#46505d")])
        st.configure("Accent.TButton", background=ACCENT, foreground="white",
                     font=("Segoe UI", 10, "bold"), padding=(14, 6))
        st.map("Accent.TButton", background=[("active", "#4b9dff"), ("disabled", "#3c434e")])
        st.configure("Tool.TButton", background=PANEL, padding=(8, 6))
        st.configure("TCheckbutton", background=PANEL, foreground=FG)
        st.map("TCheckbutton", background=[("active", PANEL)])
        st.configure("TRadiobutton", background=PANEL, foreground=FG)
        st.map("TRadiobutton", background=[("active", PANEL)])
        st.configure("TLabelframe", background=PANEL, foreground=FG)
        st.configure("TLabelframe.Label", background=PANEL, foreground=ACCENT,
                     font=("Segoe UI", 9, "bold"))
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=FIELD, foreground=FG, padding=(12, 5))
        st.map("TNotebook.Tab", background=[("selected", PANEL)],
               foreground=[("selected", ACCENT)])
        st.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG,
                     rowheight=24)
        st.configure("Treeview.Heading", background=PANEL, foreground=MUTED)
        st.configure("TCombobox", fieldbackground=FIELD, foreground=FG, arrowcolor=FG)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)],
               foreground=[("readonly", FG)])
        st.configure("TSpinbox", fieldbackground=FIELD, foreground=FG, arrowcolor=FG)
        st.configure("TEntry", fieldbackground=FIELD, foreground=FG)
        st.configure("Horizontal.TProgressbar", background=ACCENT)
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)

    def _vars(self):
        d = imaging.RipSettings()
        V = tk.StringVar
        self.v_printer = V(value=printer_io.FILE_TARGET)
        self.v_model = V(value=list(PRINTERS)[0])
        self.v_media = V(value=list(MEDIA)[0])
        self.v_length = tk.DoubleVar(value=19.0)
        self.v_res = V(value="1440 x 720")
        self.v_dir = V(value="Unidirectional (quality)")
        self.v_dot = V(value="Variable (S/M/L)")
        self.v_mode = V(value=d.print_mode)
        self.v_mirror = tk.BooleanVar(value=d.mirror)
        self.v_weave = tk.BooleanVar(value=d.microweave)
        self.v_wchan = V(value=list(WHITE_CHANNEL_OPTIONS)[0])
        self.v_wdens = tk.DoubleVar(value=d.white_density * 100)
        self.v_choke = tk.DoubleVar(value=d.white_choke_mm)
        self.v_hard = tk.BooleanVar(value=d.white_hard_edge)
        self.v_athr = tk.DoubleVar(value=d.alpha_threshold * 100)
        self.v_ko = V(value="None")
        self.v_kothr = tk.DoubleVar(value=d.knockout_threshold * 100)
        self.v_rmbg = tk.BooleanVar(value=d.remove_white_bg)
        self.v_bgtol = tk.DoubleVar(value=d.white_bg_tolerance * 100)
        self.v_cdens = tk.DoubleVar(value=d.color_density * 100)
        self.v_inklim = tk.DoubleVar(value=d.ink_limit * 100)
        self.v_gcr = tk.DoubleVar(value=d.gcr * 100)
        self.v_bright = tk.DoubleVar(value=0)
        self.v_contrast = tk.DoubleVar(value=0)
        self.v_sat = tk.DoubleVar(value=100)
        self.v_gamma = tk.DoubleVar(value=1.0)
        self.v_icc = V(value="")
        self.v_intent = V(value="Perceptual")
        # selected item fields
        self.v_iw = tk.DoubleVar()
        self.v_ih = tk.DoubleVar()
        self.v_ix = tk.DoubleVar()
        self.v_iy = tk.DoubleVar()
        self.v_lock = tk.BooleanVar(value=True)
        self.v_copies = tk.IntVar(value=1)
        self.v_info = V(value="No image selected")
        self.v_status = V(value="Ready")
        self.v_sheetinfo = V(value="")

    KO = {"None": "none", "Remove white under black": "white",
          "Black becomes transparent (garment shows)": "transparent"}
    INTENTS = {"Perceptual": 0, "Relative colorimetric": 1, "Saturation": 2,
               "Absolute colorimetric": 3}

    def _build_menu(self):
        m = tk.Menu(self)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="New layout", command=self.new_layout, accelerator="Ctrl+N")
        f.add_command(label="Open layout...", command=self.open_layout, accelerator="Ctrl+O")
        f.add_command(label="Save layout", command=self.save_layout, accelerator="Ctrl+S")
        f.add_command(label="Save layout as...", command=lambda: self.save_layout(True))
        f.add_separator()
        f.add_command(label="Import images...", command=self.add_images, accelerator="Ctrl+I")
        f.add_separator()
        f.add_command(label="Save settings preset...", command=self.save_preset)
        f.add_command(label="Load settings preset...", command=self.load_preset)
        f.add_separator()
        f.add_command(label="RIP to .prn file...", command=lambda: self.start_print(file_only=True))
        f.add_separator()
        f.add_command(label="Exit", command=self.on_close)
        m.add_cascade(label="File", menu=f)
        e = tk.Menu(m, tearoff=0)
        e.add_command(label="Select all", command=self.select_all, accelerator="Ctrl+A")
        e.add_command(label="Duplicate", command=self.duplicate, accelerator="Ctrl+D")
        e.add_command(label="Delete", command=self.delete_selected, accelerator="Del")
        e.add_separator()
        e.add_command(label="Rotate 90°", command=self.rotate_selected, accelerator="R")
        e.add_command(label="Flip horizontally", command=self.flip_selected)
        m.add_cascade(label="Edit", menu=e)
        a = tk.Menu(m, tearoff=0)
        a.add_command(label="Auto arrange (gang sheet)", command=self.auto_arrange)
        a.add_command(label="Fill sheet with copies of selection", command=self.fill_sheet)
        a.add_command(label="Align left", command=lambda: self.align("left"))
        a.add_command(label="Align top", command=lambda: self.align("top"))
        a.add_command(label="Center horizontally on sheet", command=lambda: self.align("hcenter"))
        m.add_cascade(label="Layout", menu=a)
        v = tk.Menu(m, tearoff=0)
        v.add_command(label="Zoom in", command=lambda: self.set_zoom(self.zoom * 1.25), accelerator="Ctrl++")
        v.add_command(label="Zoom out", command=lambda: self.set_zoom(self.zoom / 1.25), accelerator="Ctrl+-")
        v.add_command(label="Fit sheet", command=self.zoom_fit, accelerator="Ctrl+0")
        v.add_separator()
        v.add_command(label="Separation preview...", command=self.show_preview, accelerator="F5")
        m.add_cascade(label="View", menu=v)
        p = tk.Menu(m, tearoff=0)
        p.add_command(label="Print", command=self.start_print, accelerator="Ctrl+P")
        p.add_command(label="Send existing .prn file to printer...", command=self.send_prn)
        p.add_separator()
        p.add_command(label="Nozzle check", command=lambda: self.maintenance("nozzle"))
        p.add_command(label="Head cleaning", command=lambda: self.maintenance("clean"))
        p.add_command(label="White ink circulation reminder...", command=self.white_reminder)
        p.add_separator()
        p.add_command(label="Refresh printer list", command=self.refresh_printers)
        m.add_cascade(label="Printer", menu=p)
        h = tk.Menu(m, tearoff=0)
        h.add_command(label="Quick guide", command=self.quick_guide)
        h.add_command(label="About", command=self.about)
        m.add_cascade(label="Help", menu=h)
        self.config(menu=m)

    def _build_toolbar(self):
        tb = ttk.Frame(self, style="TFrame", padding=(6, 4))
        tb.pack(side="top", fill="x")
        buttons = [
            ("＋ Import", self.add_images), ("⧉ Duplicate", self.duplicate),
            ("✕ Delete", self.delete_selected), ("⟳ Rotate", self.rotate_selected),
            ("⇋ Flip", self.flip_selected), ("▦ Auto arrange", self.auto_arrange),
            ("Zoom +", lambda: self.set_zoom(self.zoom * 1.25)),
            ("Zoom −", lambda: self.set_zoom(self.zoom / 1.25)), ("Fit", self.zoom_fit),
            ("◉ Preview", self.show_preview),
        ]
        for txt, cmd in buttons:
            ttk.Button(tb, text=txt, style="Tool.TButton", command=cmd).pack(side="left", padx=2)
        self.btn_print = ttk.Button(tb, text="▶  PRINT", style="Accent.TButton",
                                    command=self.start_print)
        self.btn_print.pack(side="right", padx=4)
        ttk.Button(tb, text="RIP to file", command=lambda: self.start_print(file_only=True)
                   ).pack(side="right", padx=4)

    def _build_body(self):
        body = ttk.Frame(self, style="Bg.TFrame")
        body.pack(side="top", fill="both", expand=True)

        # Left: image list + job log
        left = ttk.Frame(body, padding=6, width=250)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="Images in layout", style="Head.TLabel").pack(anchor="w")
        self.tree = ttk.Treeview(left, columns=("size", "dpi"), show="tree headings",
                                 selectmode="extended", height=14)
        self.tree.heading("#0", text="File")
        self.tree.heading("size", text="Size (in)")
        self.tree.heading("dpi", text="DPI")
        self.tree.column("#0", width=110)
        self.tree.column("size", width=75, anchor="center")
        self.tree.column("dpi", width=40, anchor="center")
        self.tree.pack(fill="both", expand=True, pady=(4, 6))
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        ttk.Label(left, text="Job log", style="Head.TLabel").pack(anchor="w")
        self.log = tk.Listbox(left, height=9, bg=FIELD, fg=MUTED, borderwidth=0,
                              highlightthickness=0, font=("Consolas", 8))
        self.log.pack(fill="x", pady=(4, 0))

        # Right: settings notebook
        right = ttk.Frame(body, padding=(4, 6), width=330)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        nb = ttk.Notebook(right)
        nb.pack(fill="both", expand=True)
        self._tab_print(nb)
        self._tab_white(nb)
        self._tab_color(nb)
        self._tab_image(nb)
        self.nb = nb

        # Center: canvas
        mid = ttk.Frame(body, style="Bg.TFrame")
        mid.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(mid, bg="#15181c", highlightthickness=0)
        hs = ttk.Scrollbar(mid, orient="horizontal", command=self.canvas.xview)
        vs = ttk.Scrollbar(mid, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hs.set, yscrollcommand=vs.set)
        hs.pack(side="bottom", fill="x")
        vs.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)
        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Control-MouseWheel>", self.on_wheel_zoom)
        c.bind("<MouseWheel>", lambda e: c.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        c.bind("<Button-4>", lambda e: c.yview_scroll(-3, "units"))
        c.bind("<Button-5>", lambda e: c.yview_scroll(3, "units"))
        c.bind("<Configure>", lambda e: self.redraw())

    # --- helpers for settings widgets
    def _row(self, parent, label, widget_factory, unit=None):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=2)
        ttk.Label(f, text=label, width=17).pack(side="left")
        w = widget_factory(f)
        w.pack(side="left", fill="x", expand=True)
        if unit:
            ttk.Label(f, text=unit, style="Muted.TLabel", width=4).pack(side="left")
        return w

    def _slider(self, parent, label, var, lo, hi, fmt="{:.0f}", unit="%", res=1.0):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=1)
        ttk.Label(f, text=label, width=17).pack(side="left")
        val = ttk.Label(f, width=6, anchor="e")
        val.pack(side="right")
        ttk.Label(f, text=unit, style="Muted.TLabel", width=0).pack(side="right")

        def upd(*_):
            v = round(var.get() / res) * res
            val.configure(text=fmt.format(v))
        s = ttk.Scale(f, from_=lo, to=hi, variable=var, command=lambda *_: upd())
        s.pack(side="left", fill="x", expand=True, padx=4)
        upd()
        var.trace_add("write", lambda *_: upd())
        return s

    def _combo(self, var, values, cmd=None, width=18):
        def make(p):
            cb = ttk.Combobox(p, textvariable=var, values=values, state="readonly", width=width)
            if cmd:
                cb.bind("<<ComboboxSelected>>", lambda e: cmd())
            return cb
        return make

    def _tab_print(self, nb):
        t = ttk.Frame(nb, padding=8)
        nb.add(t, text="Print")
        g = ttk.LabelFrame(t, text="Printer", padding=6)
        g.pack(fill="x")
        self.cb_printer = self._row(g, "Printer queue", self._combo(self.v_printer, []))
        self._row(g, "Printer model", self._combo(self.v_model, list(PRINTERS), self.on_model_change))
        self._row(g, "White channels", self._combo(self.v_wchan, list(WHITE_CHANNEL_OPTIONS)))

        g = ttk.LabelFrame(t, text="Media", padding=6)
        g.pack(fill="x", pady=6)
        self._row(g, "Film / media", self._combo(self.v_media, list(MEDIA), self.on_media_change))
        self.ent_len = self._row(g, "Sheet length", lambda p: ttk.Spinbox(
            p, from_=1, to=600, increment=0.5, textvariable=self.v_length, width=8,
            command=self.redraw), "in")
        self.ent_len.bind("<Return>", lambda e: self.redraw())
        self.ent_len.bind("<FocusOut>", lambda e: self.redraw())
        ttk.Label(g, textvariable=self.v_sheetinfo, style="Muted.TLabel").pack(anchor="w")

        g = ttk.LabelFrame(t, text="Print mode", padding=6)
        g.pack(fill="x")
        for txt, val in (("Colour + White (DTF)", "color_white"), ("Colour only", "color"),
                         ("White only", "white")):
            ttk.Radiobutton(g, text=txt, value=val, variable=self.v_mode).pack(anchor="w")
        ttk.Checkbutton(g, text="Mirror output (print reversed onto film)",
                        variable=self.v_mirror).pack(anchor="w", pady=(4, 0))

        g = ttk.LabelFrame(t, text="Quality", padding=6)
        g.pack(fill="x", pady=6)
        self.cb_res = self._row(g, "Resolution (dpi)", self._combo(self.v_res, []))
        self._row(g, "Print direction", self._combo(
            self.v_dir, ["Unidirectional (quality)", "Bidirectional (fast)"]))
        self._row(g, "Droplet size", self._combo(self.v_dot, ["Variable (S/M/L)", "Large only"]))
        ttk.Checkbutton(g, text="Printer microweave (reduces banding)",
                        variable=self.v_weave).pack(anchor="w")

    def _tab_white(self, nb):
        t = ttk.Frame(nb, padding=8)
        nb.add(t, text="White")
        g = ttk.LabelFrame(t, text="White underbase", padding=6)
        g.pack(fill="x")
        self._slider(g, "White ink density", self.v_wdens, 0, 100)
        self._slider(g, "White choke", self.v_choke, 0, 1.0, "{:.2f}", "mm", 0.01)
        ttk.Label(g, text="Choke pulls the white inside the colour edge so\nno white halo shows around the design.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
        ttk.Checkbutton(g, text="Solid white under semi-transparent pixels",
                        variable=self.v_hard).pack(anchor="w")
        g = ttk.LabelFrame(t, text="Transparency", padding=6)
        g.pack(fill="x", pady=6)
        self._slider(g, "Alpha cut-off", self.v_athr, 0, 60)
        ttk.Label(g, text="Pixels more transparent than this get no ink\n(removes soft haze that won't transfer cleanly).",
                  style="Muted.TLabel").pack(anchor="w")
        ttk.Checkbutton(g, text="Remove white background (JPG / no alpha)",
                        variable=self.v_rmbg).pack(anchor="w", pady=(6, 0))
        self._slider(g, "Background tolerance", self.v_bgtol, 0, 30)
        g = ttk.LabelFrame(t, text="Black knockout (dark garments)", padding=6)
        g.pack(fill="x")
        self._row(g, "Mode", self._combo(self.v_ko, list(self.KO), width=26))
        self._slider(g, "Black threshold", self.v_kothr, 0, 50)

    def _tab_color(self, nb):
        t = ttk.Frame(nb, padding=8)
        nb.add(t, text="Colour")
        g = ttk.LabelFrame(t, text="Ink", padding=6)
        g.pack(fill="x")
        self._slider(g, "Colour density", self.v_cdens, 30, 130)
        self._slider(g, "Total ink limit", self.v_inklim, 100, 400)
        self._slider(g, "Black generation", self.v_gcr, 0, 100)
        g = ttk.LabelFrame(t, text="Adjustments", padding=6)
        g.pack(fill="x", pady=6)
        self._slider(g, "Brightness", self.v_bright, -50, 50, "{:+.0f}")
        self._slider(g, "Contrast", self.v_contrast, -50, 100, "{:+.0f}")
        self._slider(g, "Saturation", self.v_sat, 0, 200)
        self._slider(g, "Gamma", self.v_gamma, 0.4, 2.5, "{:.2f}", "", 0.01)
        ttk.Button(g, text="Reset adjustments", command=self.reset_color).pack(anchor="e", pady=4)
        g = ttk.LabelFrame(t, text="Colour management (optional)", padding=6)
        g.pack(fill="x")
        f = ttk.Frame(g)
        f.pack(fill="x")
        ttk.Entry(f, textvariable=self.v_icc).pack(side="left", fill="x", expand=True)
        ttk.Button(f, text="ICC...", command=self.pick_icc).pack(side="left", padx=2)
        ttk.Button(f, text="✕", width=2, command=lambda: self.v_icc.set("")).pack(side="left")
        self._row(g, "Rendering intent", self._combo(self.v_intent, list(self.INTENTS)))
        ttk.Label(g, text="Use a CMYK output profile made for your ink + film.\nLeave empty for the built-in conversion.",
                  style="Muted.TLabel").pack(anchor="w")

    def _tab_image(self, nb):
        t = ttk.Frame(nb, padding=8)
        nb.add(t, text="Image")
        ttk.Label(t, textvariable=self.v_info, style="Muted.TLabel", wraplength=290,
                  justify="left").pack(anchor="w", pady=(0, 6))
        g = ttk.LabelFrame(t, text="Size & position (inches)", padding=6)
        g.pack(fill="x")
        for lbl, var in (("Width", self.v_iw), ("Height", self.v_ih), ("X (from left)", self.v_ix),
                         ("Y (from top)", self.v_iy)):
            e = self._row(g, lbl, lambda p, v=var: ttk.Spinbox(
                p, from_=0, to=600, increment=0.1, textvariable=v, width=8,
                command=self.apply_item_fields), "in")
            e.bind("<Return>", lambda ev: self.apply_item_fields())
        ttk.Checkbutton(g, text="Lock aspect ratio", variable=self.v_lock).pack(anchor="w")
        f = ttk.Frame(g)
        f.pack(fill="x", pady=4)
        ttk.Button(f, text="Apply", command=self.apply_item_fields).pack(side="left")
        ttk.Button(f, text="Original size", command=self.original_size).pack(side="left", padx=4)
        ttk.Button(f, text="Fit sheet width", command=self.fit_width).pack(side="left")
        g = ttk.LabelFrame(t, text="Transform", padding=6)
        g.pack(fill="x", pady=6)
        f = ttk.Frame(g)
        f.pack(fill="x")
        ttk.Button(f, text="Rotate 90°", command=self.rotate_selected).pack(side="left")
        ttk.Button(f, text="Flip H", command=self.flip_selected).pack(side="left", padx=4)
        g = ttk.LabelFrame(t, text="Copies", padding=6)
        g.pack(fill="x")
        f = ttk.Frame(g)
        f.pack(fill="x")
        ttk.Spinbox(f, from_=1, to=500, textvariable=self.v_copies, width=6).pack(side="left")
        ttk.Button(f, text="Add copies + arrange", command=self.add_copies).pack(side="left", padx=4)

    def _build_status(self):
        sb = ttk.Frame(self, style="Bg.TFrame", padding=(8, 3))
        sb.pack(side="bottom", fill="x")
        ttk.Label(sb, textvariable=self.v_status, style="Status.TLabel").pack(side="left")
        self.btn_cancel = ttk.Button(sb, text="Cancel", command=self.cancel_job, state="disabled")
        self.btn_cancel.pack(side="right")
        self.pbar = ttk.Progressbar(sb, length=260, mode="determinate", maximum=1.0)
        self.pbar.pack(side="right", padx=6)

    def _bind_keys(self):
        b = self.bind_all
        b("<Control-n>", lambda e: self.new_layout())
        b("<Control-o>", lambda e: self.open_layout())
        b("<Control-s>", lambda e: self.save_layout())
        b("<Control-i>", lambda e: self.add_images())
        b("<Control-a>", lambda e: self._canvas_key(self.select_all))
        b("<Control-d>", lambda e: self._canvas_key(self.duplicate))
        b("<Control-p>", lambda e: self.start_print())
        b("<Control-plus>", lambda e: self.set_zoom(self.zoom * 1.25))
        b("<Control-equal>", lambda e: self.set_zoom(self.zoom * 1.25))
        b("<Control-minus>", lambda e: self.set_zoom(self.zoom / 1.25))
        b("<Control-0>", lambda e: self.zoom_fit())
        b("<F5>", lambda e: self.show_preview())
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda e, dx=dx, dy=dy: self.nudge(dx, dy, e))
        self.canvas.bind("<Delete>", lambda e: self.delete_selected())
        self.canvas.bind("r", lambda e: self.rotate_selected())

    def _canvas_key(self, fn):
        if isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox)):
            return
        fn()
        return "break"

    # ------------------------------------------------------------ settings
    def profile(self):
        return PRINTERS[self.v_model.get()]

    def sheet_size(self):
        w, l = MEDIA[self.v_media.get()]
        w = min(w, self.profile()["max_width_in"])
        if l is None:
            try:
                l = max(1.0, float(self.v_length.get()))
            except (tk.TclError, ValueError):
                l = imaging.content_length(self.items)
        return w, l

    def is_roll(self):
        return MEDIA[self.v_media.get()][1] is None

    def collect_settings(self):
        xd, yd = (int(v) for v in self.v_res.get().split(" x "))
        return imaging.RipSettings(
            print_mode=self.v_mode.get(), mirror=self.v_mirror.get(),
            xdpi=xd, ydpi=yd,
            unidirectional=self.v_dir.get().startswith("Uni"),
            microweave=self.v_weave.get(),
            dot_mode="large" if self.v_dot.get().startswith("Large") else "variable",
            white_channels=WHITE_CHANNEL_OPTIONS[self.v_wchan.get()],
            white_density=self.v_wdens.get() / 100, white_choke_mm=round(self.v_choke.get(), 2),
            white_hard_edge=self.v_hard.get(), alpha_threshold=self.v_athr.get() / 100,
            knockout=self.KO[self.v_ko.get()], knockout_threshold=self.v_kothr.get() / 100,
            remove_white_bg=self.v_rmbg.get(), white_bg_tolerance=self.v_bgtol.get() / 100,
            color_density=self.v_cdens.get() / 100, ink_limit=self.v_inklim.get() / 100,
            gcr=self.v_gcr.get() / 100, brightness=self.v_bright.get() / 100,
            contrast=self.v_contrast.get() / 100, saturation=self.v_sat.get() / 100,
            gamma=self.v_gamma.get(), icc_profile=self.v_icc.get(),
            rendering_intent=self.INTENTS.get(self.v_intent.get(), 0))

    def apply_settings(self, s):
        self.v_mode.set(s.print_mode)
        self.v_mirror.set(s.mirror)
        res = f"{s.xdpi} x {s.ydpi}"
        if res in self.cb_res["values"]:
            self.v_res.set(res)
        self.v_dir.set("Unidirectional (quality)" if s.unidirectional else "Bidirectional (fast)")
        self.v_weave.set(s.microweave)
        self.v_dot.set("Large only" if s.dot_mode == "large" else "Variable (S/M/L)")
        for k, v in WHITE_CHANNEL_OPTIONS.items():
            if v == list(s.white_channels):
                self.v_wchan.set(k)
        self.v_wdens.set(s.white_density * 100)
        self.v_choke.set(s.white_choke_mm)
        self.v_hard.set(s.white_hard_edge)
        self.v_athr.set(s.alpha_threshold * 100)
        self.v_ko.set({v: k for k, v in self.KO.items()}.get(s.knockout, "None"))
        self.v_kothr.set(s.knockout_threshold * 100)
        self.v_rmbg.set(s.remove_white_bg)
        self.v_bgtol.set(s.white_bg_tolerance * 100)
        self.v_cdens.set(s.color_density * 100)
        self.v_inklim.set(s.ink_limit * 100)
        self.v_gcr.set(s.gcr * 100)
        self.v_bright.set(s.brightness * 100)
        self.v_contrast.set(s.contrast * 100)
        self.v_sat.set(s.saturation * 100)
        self.v_gamma.set(s.gamma)
        self.v_icc.set(s.icc_profile)
        self.v_intent.set({v: k for k, v in self.INTENTS.items()}.get(s.rendering_intent, "Perceptual"))

    def reset_color(self):
        for v, d in ((self.v_bright, 0), (self.v_contrast, 0), (self.v_sat, 100), (self.v_gamma, 1.0),
                     (self.v_cdens, 100), (self.v_inklim, 280), (self.v_gcr, 70)):
            v.set(d)

    def pick_icc(self):
        p = filedialog.askopenfilename(title="Choose CMYK output ICC profile",
                                       filetypes=[("ICC profiles", "*.icc *.icm"), ("All", "*.*")])
        if p:
            self.v_icc.set(p)

    def on_model_change(self):
        prof = self.profile()
        vals = [f"{x} x {y}" for x, y in prof["resolutions"]]
        self.cb_res["values"] = vals
        if self.v_res.get() not in vals:
            self.v_res.set("{} x {}".format(*prof["default_resolution"]))
        self.on_media_change()

    def on_media_change(self):
        if not self.cb_res["values"]:
            self.on_model_change()
            return
        w, l = MEDIA[self.v_media.get()]
        if l is not None:
            self.v_length.set(round(l, 2))
            self.ent_len.state(["disabled"])
        else:
            self.ent_len.state(["!disabled"])
            self.update_roll_length()
        self.redraw()

    def update_roll_length(self):
        if self.is_roll():
            self.v_length.set(round(max(2.0, imaging.content_length(self.items)), 2))

    def refresh_printers(self):
        names = printer_io.list_printers() + [printer_io.FILE_TARGET]
        self.cb_printer["values"] = names
        if self.v_printer.get() not in names:
            self.v_printer.set(names[0])

    # --------------------------------------------------------------- items
    def add_images(self, paths=None):
        paths = paths or filedialog.askopenfilenames(title="Import artwork", filetypes=IMG_TYPES)
        if not paths:
            return
        sw, _ = self.sheet_size()
        added = []
        for p in paths:
            try:
                it = imaging.LayoutItem(p)
            except Exception as ex:
                messagebox.showerror(APP_NAME, f"Could not open {p}:\n{ex}")
                continue
            if it.w > sw - 0.5:
                f = (sw - 0.5) / it.w
                it.w, it.h = it.w * f, it.h * f
            it.y = imaging.content_length(self.items) if self.items else 0.25
            self.items.append(it)
            added.append(it)
            self.logmsg(f"Imported {it.name} ({it.source.size[0]}x{it.source.size[1]} px)")
        if added:
            self.selected = {it.id for it in added}
            self.after_change()

    def sel_items(self):
        return [i for i in self.items if i.id in self.selected]

    def select_all(self):
        self.selected = {i.id for i in self.items}
        self.after_change(layout=False)

    def delete_selected(self):
        if not self.selected:
            return
        self.items = [i for i in self.items if i.id not in self.selected]
        self.selected = set()
        self.after_change()

    def duplicate(self):
        new = [i.clone() for i in self.sel_items()]
        self.items += new
        self.selected = {i.id for i in new}
        self.after_change()

    def add_copies(self):
        sel = self.sel_items()
        if not sel:
            return
        n = max(1, int(self.v_copies.get()))
        for it in sel:
            for _ in range(n - 1):
                self.items.append(it.clone())
        self.auto_arrange()

    def rotate_selected(self):
        for it in self.sel_items():
            cx, cy = it.x + it.w / 2, it.y + it.h / 2
            it.rotate_cw()
            it.x, it.y = max(0, cx - it.w / 2), max(0, cy - it.h / 2)
        self.after_change()

    def flip_selected(self):
        for it in self.sel_items():
            it.flip_h = not it.flip_h
        self.after_change()

    def auto_arrange(self):
        if not self.items:
            return
        sw, _ = self.sheet_size()
        length = imaging.auto_arrange(self.items, sw)
        if not self.is_roll() and length > self.sheet_size()[1] + 1e-6:
            messagebox.showwarning(APP_NAME, f"The arranged layout is {length:.2f} in long and does "
                                   "not fit on this sheet. Choose a roll or remove some images.")
        self.after_change()

    def fill_sheet(self):
        sel = self.sel_items()
        if len(sel) != 1:
            messagebox.showinfo(APP_NAME, "Select exactly one image to fill the sheet with.")
            return
        it = sel[0]
        sw, sl = self.sheet_size()
        if self.is_roll():
            sl = 19.0
        gap, m = 0.2, 0.25
        cols = int((sw - 2 * m + gap) // (it.w + gap))
        rows = int((sl - 2 * m + gap) // (it.h + gap))
        if cols < 1 or rows < 1:
            messagebox.showinfo(APP_NAME, "The image is larger than the sheet.")
            return
        self.items = [i for i in self.items if i.id != it.id]
        for r in range(rows):
            for c in range(cols):
                n = it.clone()
                n.x, n.y = m + c * (it.w + gap), m + r * (it.h + gap)
                self.items.append(n)
        self.selected = set()
        self.logmsg(f"Filled sheet with {rows * cols} copies of {it.name}")
        self.after_change()

    def align(self, how):
        sel = self.sel_items()
        if not sel:
            return
        sw, _ = self.sheet_size()
        if how == "left":
            x = min(i.x for i in sel)
            for i in sel:
                i.x = x
        elif how == "top":
            y = min(i.y for i in sel)
            for i in sel:
                i.y = y
        elif how == "hcenter":
            x0, x1 = min(i.x for i in sel), max(i.x + i.w for i in sel)
            dx = (sw - (x1 - x0)) / 2 - x0
            for i in sel:
                i.x += dx
        self.after_change()

    def nudge(self, dx, dy, e):
        step = 0.01 if e.state & 0x1 else 0.1
        for it in self.sel_items():
            it.x = max(0, it.x + dx * step)
            it.y = max(0, it.y + dy * step)
        self.after_change()

    def original_size(self):
        for it in self.sel_items():
            im = it.transformed()
            it.w, it.h = im.size[0] / it.native_dpi, im.size[1] / it.native_dpi
        self.after_change()

    def fit_width(self):
        sw, _ = self.sheet_size()
        for it in self.sel_items():
            f = (sw - 0.5) / it.w
            it.w, it.h, it.x = it.w * f, it.h * f, 0.25
        self.after_change()

    def apply_item_fields(self):
        sel = self.sel_items()
        if len(sel) != 1:
            return
        it = sel[0]
        try:
            w, h = float(self.v_iw.get()), float(self.v_ih.get())
            x, y = float(self.v_ix.get()), float(self.v_iy.get())
        except (tk.TclError, ValueError):
            return
        if self.v_lock.get():
            if abs(w - it.w) > 1e-4:
                h = it.h * w / it.w
            elif abs(h - it.h) > 1e-4:
                w = it.w * h / it.h
        it.w, it.h, it.x, it.y = max(0.05, w), max(0.05, h), max(0, x), max(0, y)
        self.after_change()

    def after_change(self, layout=True):
        if layout:
            self.update_roll_length()
        self.refresh_tree()
        self.refresh_item_panel()
        self.redraw()

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for it in self.items:
            dpi = it.effective_dpi()
            tag = "low" if dpi < 150 else ""
            self.tree.insert("", "end", iid=str(it.id), text=it.name,
                             values=(f"{it.w:.2f}×{it.h:.2f}", f"{dpi:.0f}"), tags=(tag,))
        self.tree.tag_configure("low", foreground="#ff8a65")
        sel = [str(i) for i in self.selected]
        self._tree_lock = True
        self.tree.selection_set(sel)
        self._tree_lock = False

    def on_tree_select(self, e):
        if getattr(self, "_tree_lock", False):
            return
        self.selected = {int(i) for i in self.tree.selection()}
        self.refresh_item_panel()
        self.redraw()

    def refresh_item_panel(self):
        sel = self.sel_items()
        if len(sel) == 1:
            it = sel[0]
            self.v_iw.set(round(it.w, 3))
            self.v_ih.set(round(it.h, 3))
            self.v_ix.set(round(it.x, 3))
            self.v_iy.set(round(it.y, 3))
            dpi = it.effective_dpi()
            warn = "  ⚠ low resolution, may print soft" if dpi < 150 else ""
            self.v_info.set(f"{it.name}\n{it.source.size[0]} × {it.source.size[1]} px  ·  "
                            f"{it.w * 2.54:.1f} × {it.h * 2.54:.1f} cm  ·  {dpi:.0f} dpi{warn}")
        elif sel:
            self.v_info.set(f"{len(sel)} images selected")
        else:
            self.v_info.set("No image selected")

    # -------------------------------------------------------------- canvas
    ORIGIN = 40

    def set_zoom(self, z):
        self.zoom = max(5.0, min(400.0, z))
        self.redraw()

    def zoom_fit(self):
        sw, sl = self.sheet_size()
        cw = max(200, self.canvas.winfo_width() - 2 * self.ORIGIN)
        ch = max(200, self.canvas.winfo_height() - 2 * self.ORIGIN)
        self.set_zoom(min(cw / sw, ch / sl))

    def on_wheel_zoom(self, e):
        self.set_zoom(self.zoom * (1.1 if e.delta > 0 else 1 / 1.1))

    def to_screen(self, x, y):
        return self.ORIGIN + x * self.zoom, self.ORIGIN + y * self.zoom

    def to_sheet(self, sx, sy):
        cx, cy = self.canvas.canvasx(sx), self.canvas.canvasy(sy)
        return (cx - self.ORIGIN) / self.zoom, (cy - self.ORIGIN) / self.zoom

    def thumb(self, it):
        w = max(1, int(it.w * self.zoom))
        h = max(1, int(it.h * self.zoom))
        key = (it.id, it.rotation, it.flip_h, w, h)
        if key not in self._thumbs:
            im = it.transformed()
            # Build from a cached small version for speed
            small = getattr(it, "_small", None)
            if small is None or small[0] != (it.rotation, it.flip_h):
                s = im.copy()
                s.thumbnail((1600, 1600))
                it._small = ((it.rotation, it.flip_h), s)
            src = it._small[1]
            disp = src.resize((w, h), Image.Resampling.BILINEAR)
            # checkerboard behind transparency
            bg = Image.new("RGBA", (w, h), (255, 255, 255, 255))
            bg.alpha_composite(disp)
            self._thumbs[key] = ImageTk.PhotoImage(bg)
            if len(self._thumbs) > 300:
                self._thumbs.clear()
                self._thumbs[key] = ImageTk.PhotoImage(bg)
        return self._thumbs[key]

    def redraw(self):
        c = self.canvas
        c.delete("all")
        sw, sl = self.sheet_size()
        x0, y0 = self.to_screen(0, 0)
        x1, y1 = self.to_screen(sw, sl)
        c.create_rectangle(x0 + 4, y0 + 4, x1 + 4, y1 + 4, fill="#0b0d10", outline="")
        c.create_rectangle(x0, y0, x1, y1, fill=SHEET, outline="#666")
        # grid and rulers
        step = 1 if self.zoom >= 18 else 2 if self.zoom >= 9 else 5
        for i in range(0, int(sw) + 1, step):
            x = self.to_screen(i, 0)[0]
            c.create_line(x, y0, x, y1, fill="#e2e2e2")
            c.create_text(x, y0 - 10, text=str(i), fill=MUTED, font=("Segoe UI", 8))
        for j in range(0, int(sl) + 1, step):
            y = self.to_screen(0, j)[1]
            c.create_line(x0, y, x1, y, fill="#e2e2e2")
            c.create_text(x0 - 14, y, text=str(j), fill=MUTED, font=("Segoe UI", 8))
        c.create_text(x1 + 6, y0 - 10, text="in", fill=MUTED, anchor="w", font=("Segoe UI", 8))
        # printable border margin hint
        for it in self.items:
            sx, sy = self.to_screen(it.x, it.y)
            c.create_image(sx, sy, image=self.thumb(it), anchor="nw", tags=("item", f"i{it.id}"))
            outside = it.x + it.w > sw + 1e-6 or it.y + it.h > sl + 1e-6
            if it.id in self.selected:
                ex, ey = self.to_screen(it.x + it.w, it.y + it.h)
                c.create_rectangle(sx, sy, ex, ey, outline=ACCENT, width=2, dash=(4, 2))
                c.create_rectangle(ex - 5, ey - 5, ex + 5, ey + 5, fill=ACCENT, outline="white",
                                   tags=("handle",))
                c.create_text(sx, sy - 9, anchor="w", fill=ACCENT, font=("Segoe UI", 8, "bold"),
                              text=f"{it.w:.2f} × {it.h:.2f} in")
            if outside:
                ex, ey = self.to_screen(it.x + it.w, it.y + it.h)
                c.create_rectangle(sx, sy, ex, ey, outline="#ff5252", width=2)
        c.configure(scrollregion=(0, 0, x1 + self.ORIGIN, y1 + self.ORIGIN))
        n = len(self.items)
        self.v_sheetinfo.set(f"{sw:.2f} × {sl:.2f} in  ({sw * 2.54:.1f} × {sl * 2.54:.1f} cm)  ·  "
                             f"{sl * 0.0254:.2f} m film")
        self.v_status.set(f"{n} image{'s' if n != 1 else ''} · sheet {sw:.2f} × {sl:.2f} in · "
                          f"{self.v_model.get()} · {self.v_res.get()} dpi · zoom {self.zoom / 40 * 100:.0f}%")

    def hit(self, x, y):
        for it in reversed(self.items):
            if it.x <= x <= it.x + it.w and it.y <= y <= it.y + it.h:
                return it
        return None

    def on_press(self, e):
        self.canvas.focus_set()
        x, y = self.to_sheet(e.x, e.y)
        for it in self.sel_items():
            if abs(x - (it.x + it.w)) * self.zoom < 8 and abs(y - (it.y + it.h)) * self.zoom < 8:
                self._drag = ("resize", it, x, y, it.w, it.h)
                return
        it = self.hit(x, y)
        if it is None:
            self.selected = set()
            self._drag = None
        else:
            if e.state & 0x4 or e.state & 0x1:
                self.selected ^= {it.id}
            elif it.id not in self.selected:
                self.selected = {it.id}
            self._drag = ("move", x, y, {i.id: (i.x, i.y) for i in self.sel_items()})
        self.refresh_tree()
        self.refresh_item_panel()
        self.redraw()

    def on_drag(self, e):
        if not self._drag:
            return
        x, y = self.to_sheet(e.x, e.y)
        if self._drag[0] == "move":
            _, x0, y0, orig = self._drag
            for it in self.sel_items():
                ox, oy = orig[it.id]
                it.x, it.y = max(0, ox + x - x0), max(0, oy + y - y0)
        else:
            _, it, x0, y0, w0, h0 = self._drag
            nw = max(0.1, w0 + (x - x0))
            it.w, it.h = nw, h0 * nw / w0
        self.redraw()

    def on_release(self, e):
        if self._drag:
            self._drag = None
            self.after_change()

    # ------------------------------------------------------------- preview
    def show_preview(self):
        if not self.items:
            messagebox.showinfo(APP_NAME, "Import some artwork first.")
            return
        s = self.collect_settings()
        sw, sl = self.sheet_size()
        top = tk.Toplevel(self)
        top.title("Separation preview")
        top.configure(bg=BG)
        top.geometry("900x820")
        bar = ttk.Frame(top, padding=6)
        bar.pack(fill="x")
        dpi = max(20, min(100, int(1400 / max(sw, sl))))
        self.config(cursor="watch")
        self.update()
        try:
            layers = imaging.preview_layers(self.items, s, sw, sl, dpi=dpi)
            ink = imaging.estimate_ink_ml(self.items, s, sw, sl, self.profile()["drop_pl"])
        finally:
            self.config(cursor="")
        v = tk.StringVar(value=list(layers)[0])
        ttk.Label(bar, text="Show:").pack(side="left")
        cb = ttk.Combobox(bar, textvariable=v, values=list(layers), state="readonly", width=32)
        cb.pack(side="left", padx=6)
        ttk.Label(bar, text=f"Estimated ink: colour {ink['colour']:.2f} ml · white {ink['white']:.2f} ml",
                  style="Muted.TLabel").pack(side="right")
        lbl = tk.Label(top, bg=BG)
        lbl.pack(fill="both", expand=True)

        def show(*_):
            im = layers[v.get()].copy()
            im.thumbnail((max(100, top.winfo_width() - 20), max(100, top.winfo_height() - 60)))
            lbl.img = ImageTk.PhotoImage(im)
            lbl.configure(image=lbl.img)
        cb.bind("<<ComboboxSelected>>", show)
        top.bind("<Configure>", lambda e: show() if e.widget is top else None)
        top.after(50, show)

    # --------------------------------------------------------------- print
    def logmsg(self, msg):
        self.log.insert("end", time.strftime("%H:%M ") + msg)
        self.log.see("end")

    def start_print(self, file_only=False):
        if self._job_thread and self._job_thread.is_alive():
            messagebox.showinfo(APP_NAME, "A job is already running.")
            return
        if not self.items:
            messagebox.showinfo(APP_NAME, "Import some artwork first.")
            return
        sw, sl = self.sheet_size()
        if any(i.x + i.w > sw + 1e-6 or i.y + i.h > sl + 1e-6 for i in self.items):
            if not messagebox.askyesno(APP_NAME, "Some images extend past the sheet (red outline) "
                                       "and will be cropped. Continue?"):
                return
        printer = self.v_printer.get()
        if file_only or printer == printer_io.FILE_TARGET:
            out = filedialog.asksaveasfilename(title="Save print job", defaultextension=".prn",
                                               filetypes=[("Print job", "*.prn")])
            if not out:
                return
            printer = None
        else:
            fd, out = tempfile.mkstemp(suffix=".prn", prefix="dtfrip_")
            os.close(fd)
        s = self.collect_settings()
        prof = self.profile()
        items = list(self.items)
        self._cancel = False
        self.btn_print.state(["disabled"])
        self.btn_cancel.state(["!disabled"])
        self.logmsg(f"Job started: {len(items)} images, {sw:.2f}×{sl:.2f} in, {s.xdpi}x{s.ydpi}")

        def prog(f, msg):
            self._msgq.put(("progress", f, msg))

        def work():
            t0 = time.time()
            try:
                st = rip.rip_to_file(items, s, sw, sl, out, dot_size_code=prof["dot_size_code"],
                                     drop_pl=prof["drop_pl"], progress=prog,
                                     cancel=lambda: self._cancel)
                if printer:
                    printer_io.send_raw(printer, out, progress=prog)
                    try:
                        os.remove(out)
                    except OSError:
                        pass
                ml = st["ml"]
                colour = sum(ml[k] for k in "CMYK")
                msg = (f"Done in {time.time() - t0:.0f}s · {st['bytes'] / 1e6:.1f} MB · ink: "
                       f"colour {colour:.2f} ml, white {ml['W']:.2f} ml")
                if not printer:
                    msg += f" · saved {os.path.basename(out)}"
                self._msgq.put(("done", msg))
            except rip.Cancelled:
                self._msgq.put(("done", "Job cancelled"))
            except Exception as ex:
                self._msgq.put(("error", str(ex)))

        self._job_thread = threading.Thread(target=work, daemon=True)
        self._job_thread.start()

    def cancel_job(self):
        self._cancel = True

    def _poll_queue(self):
        try:
            while True:
                m = self._msgq.get_nowait()
                if m[0] == "progress":
                    self.pbar["value"] = m[1]
                    self.v_status.set(m[2])
                else:
                    self.btn_print.state(["!disabled"])
                    self.btn_cancel.state(["disabled"])
                    self.pbar["value"] = 0
                    self.v_status.set(m[1])
                    self.logmsg(m[1] if m[0] == "done" else "ERROR: " + m[1])
                    if m[0] == "error":
                        messagebox.showerror(APP_NAME, m[1])
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _need_printer(self):
        p = self.v_printer.get()
        if p == printer_io.FILE_TARGET:
            messagebox.showinfo(APP_NAME, "Choose a printer queue on the Print tab first.")
            return None
        return p

    def maintenance(self, what):
        p = self._need_printer()
        if not p:
            return
        data = escp2.nozzle_check_job() if what == "nozzle" else escp2.head_clean_job()
        label = "Nozzle check" if what == "nozzle" else "Head cleaning"
        if what == "clean" and not messagebox.askyesno(
                APP_NAME, "Run a head cleaning cycle? This uses ink from every channel, white included."):
            return
        try:
            printer_io.send_bytes(p, data, label)
            self.logmsg(f"{label} sent to {p}")
        except Exception as ex:
            messagebox.showerror(APP_NAME, f"{label} failed:\n{ex}")

    def send_prn(self):
        p = self._need_printer()
        if not p:
            return
        f = filedialog.askopenfilename(title="Send print job", filetypes=[("Print job", "*.prn"), ("All", "*.*")])
        if not f:
            return

        def work():
            try:
                printer_io.send_raw(p, f, progress=lambda a, b: self._msgq.put(("progress", a, b)))
                self._msgq.put(("done", f"Sent {os.path.basename(f)} to {p}"))
            except Exception as ex:
                self._msgq.put(("error", str(ex)))
        self.btn_print.state(["disabled"])
        threading.Thread(target=work, daemon=True).start()

    def white_reminder(self):
        messagebox.showinfo(APP_NAME, "White ink settles quickly.\n\n• Shake / stir white daily, or run the "
                            "circulation system.\n• Print a nozzle check before each session.\n• If the "
                            "printer sat idle > 2 days, run a head cleaning before printing.")

    # ------------------------------------------------------- files/presets
    def new_layout(self):
        if self.items and not messagebox.askyesno(APP_NAME, "Clear the current layout?"):
            return
        self.items, self.selected, self.project_path = [], set(), None
        self.after_change()

    def save_layout(self, ask=False):
        if ask or not self.project_path:
            p = filedialog.asksaveasfilename(title="Save layout", defaultextension=".dtfjob",
                                             filetypes=[("DTF layout", "*.dtfjob")])
            if not p:
                return
            self.project_path = p
        data = {"app": APP_NAME, "version": APP_VERSION, "model": self.v_model.get(),
                "media": self.v_media.get(), "length": self.v_length.get(),
                "settings": self.collect_settings().to_dict(),
                "items": [i.to_dict() for i in self.items]}
        with open(self.project_path, "w") as f:
            json.dump(data, f, indent=2)
        self.logmsg(f"Saved layout {os.path.basename(self.project_path)}")

    def open_layout(self, p=None):
        p = p or filedialog.askopenfilename(title="Open layout", filetypes=[("DTF layout", "*.dtfjob")])
        if not p:
            return
        with open(p) as f:
            data = json.load(f)
        items, missing = [], []
        for d in data.get("items", []):
            try:
                items.append(imaging.LayoutItem.from_dict(d))
            except Exception:
                missing.append(d.get("path"))
        if data.get("model") in PRINTERS:
            self.v_model.set(data["model"])
            self.on_model_change()
        if data.get("media") in MEDIA:
            self.v_media.set(data["media"])
        self.apply_settings(imaging.RipSettings.from_dict(data.get("settings", {})))
        self.items, self.selected, self.project_path = items, set(), p
        self.on_media_change()
        if MEDIA[self.v_media.get()][1] is None and data.get("length"):
            self.v_length.set(data["length"])
        self.after_change(layout=False)
        if missing:
            messagebox.showwarning(APP_NAME, "These images could not be found:\n" + "\n".join(missing))

    def save_preset(self):
        p = filedialog.asksaveasfilename(title="Save settings preset", defaultextension=".dtfpreset",
                                         filetypes=[("Settings preset", "*.dtfpreset")])
        if p:
            with open(p, "w") as f:
                json.dump(self.collect_settings().to_dict(), f, indent=2)

    def load_preset(self):
        p = filedialog.askopenfilename(title="Load settings preset",
                                       filetypes=[("Settings preset", "*.dtfpreset")])
        if p:
            with open(p) as f:
                self.apply_settings(imaging.RipSettings.from_dict(json.load(f)))

    def _load_config(self):
        self.on_model_change()
        try:
            with open(CONFIG_PATH) as f:
                cfg = json.load(f)
        except Exception:
            return
        if cfg.get("model") in PRINTERS:
            self.v_model.set(cfg["model"])
            self.on_model_change()
        if cfg.get("media") in MEDIA:
            self.v_media.set(cfg["media"])
        if cfg.get("printer"):
            self.v_printer.set(cfg["printer"])
        if cfg.get("settings"):
            self.apply_settings(imaging.RipSettings.from_dict(cfg["settings"]))

    def on_close(self):
        try:
            with open(CONFIG_PATH, "w") as f:
                json.dump({"model": self.v_model.get(), "media": self.v_media.get(),
                           "printer": self.v_printer.get(),
                           "settings": self.collect_settings().to_dict()}, f, indent=2)
        except Exception:
            pass
        self.destroy()

    def quick_guide(self):
        messagebox.showinfo("Quick guide", (
            "1. Print tab: pick your Epson queue, the printer model and film size.\n"
            "2. Import PNG artwork with a transparent background (300 dpi ideal).\n"
            "3. Drag to place, drag the blue corner to resize, or use Auto arrange.\n"
            "4. White tab: set white density and choke (0.1–0.3 mm is typical).\n"
            "5. Preview (F5) shows the colour layer, white layer and a garment simulation.\n"
            "6. PRINT. Output is mirrored, colour on CMYK and white on LC/LM.\n\n"
            "Tip: first RIP to a .prn file and send it with Printer > Send existing .prn,\n"
            "then compare a nozzle check before and after."))

    def about(self):
        messagebox.showinfo("About", f"{APP_NAME} {APP_VERSION}\n\nA RIP for DTF-converted Epson "
                            "6-colour printers (L1390, L1800, L805).\nCMYK + white underbase, choke, "
                            "knockout, gang-sheet layout and direct ESC/P2 output.")


def selftest(outdir):
    """Headless check used by the build: RIP a generated image, write a report."""
    import traceback
    import numpy as np
    report = os.path.join(outdir, "selftest.txt")
    try:
        yy, xx = np.mgrid[0:600, 0:900]
        rgba = np.zeros((600, 900, 4), np.uint8)
        rgba[..., 0] = xx * 255 // 900
        rgba[..., 1] = yy * 255 // 600
        rgba[..., 2] = 128
        rgba[..., 3] = (((xx - 450) ** 2 + (yy - 300) ** 2) < 280 ** 2) * 255
        src = os.path.join(outdir, "selftest.png")
        Image.fromarray(rgba, "RGBA").save(src, dpi=(300, 300))
        it = imaging.LayoutItem(src)
        prn = os.path.join(outdir, "selftest.prn")
        st = rip.rip_to_file([it], imaging.RipSettings(), 13.0, 3.0, prn)
        job = escp2.parse_job(open(prn, "rb").read())
        chans = sorted({l[1] for l in job["lines"]})
        msg = f"OK bytes={st['bytes']} lines={len(job['lines'])} channels={','.join(chans)}"
    except Exception:
        msg = "FAIL\n" + traceback.format_exc()
    with open(report, "w") as f:
        f.write(msg)


def main():
    import sys
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2])
        return
    app = App()
    args = [p for p in sys.argv[1:] if os.path.exists(p)]
    jobs = [p for p in args if p.lower().endswith(".dtfjob")]
    images = [p for p in args if not p.lower().endswith(".dtfjob")]
    if jobs:
        app.after(200, lambda: app.open_layout(jobs[0]))
    elif images:
        app.after(200, lambda: app.add_images(images))
    app.mainloop()


if __name__ == "__main__":
    main()
