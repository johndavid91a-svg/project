import tkinter as tk
from tkinter import ttk
import subprocess, threading, os, sys, glob, re, webbrowser, logging, traceback, math, random
from datetime import datetime

# ── Path constants ─────────────────────────────────────────────────────────────
BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAT_DIR   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Satellite_Tracker")
LAUNCH_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Rocket_Launches")
ORBIT_DIR  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pakistan-orbit-tracker-main", "pakistan-orbit-tracker-main")

# Crash logger
logging.basicConfig(
    filename=os.path.join(BASE_DIR, "space_tracker_crash.log"),
    level=logging.WARNING,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
def _log_exc(where):
    logging.error("%s\n%s", where, traceback.format_exc())

# ── Orbital telemetry palette — deep space + signal colors ────────────────────
BG        = "#03060f"   # deep space
BG2       = "#070d1e"
BG3       = "#0d1832"
PANEL     = "#0a1224"   # navy panel
PANEL2    = "#0f1a30"
BORDER    = "#1a2b4d"
CYAN      = "#00d4ff"   # telemetry cyan (primary)
GREEN     = "#00ff9d"   # signal-lock green
RED       = "#ff3a5e"   # anomaly red
YELLOW    = "#ffb938"   # orbital amber
AMBER     = "#ff8a1f"   # NASA orange
ACCENT    = "#3b82f6"   # orbital blue
ACCENT2   = "#7c3aed"   # violet trail
NEON      = "#5eead4"   # mint signal
MAGENTA   = "#e879f9"   # comms violet
TEXT      = "#e0f0ff"   # off-white with blue tint
TEXT_DIM  = "#7e9ab8"   # slate-blue
TEXT_MUTE = "#3d4f6e"   # deep slate
GLOW      = "#1e3a8a"   # accent glow

def dim(hex_color, factor=0.4):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = int(r * factor), int(g * factor), int(b * factor)
    return f"#{r:02x}{g:02x}{b:02x}"

FONT_HEAD = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)
FONT_BIG  = ("Segoe UI", 22, "bold")
FONT_SM   = ("Segoe UI", 8)
FONT_MED  = ("Segoe UI", 10)

ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


# ── Flat styled button (identical to main app.py) ──────────────────────────────
class FlatBtn(tk.Label):
    def __init__(self, parent, text, cmd, bg=PANEL, fg=TEXT_DIM,
                 hover_bg=None, hover_fg=CYAN, font=FONT_HEAD,
                 padx=14, pady=6, **kw):
        super().__init__(parent, text=text, bg=bg, fg=fg, font=font,
                         padx=padx, pady=pady, cursor="hand2", **kw)
        self._cmd = cmd
        self._bg = bg;  self._fg = fg
        self._hbg = hover_bg or BG3;  self._hfg = hover_fg
        self._disabled = False
        self.bind("<Enter>",    self._on_enter)
        self.bind("<Leave>",    self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_enter(self, _):
        if not self._disabled:
            self.config(bg=self._hbg, fg=self._hfg)

    def _on_leave(self, _):
        if not self._disabled:
            self.config(bg=self._bg, fg=self._fg)

    def _on_click(self, _):
        if not self._disabled and self._cmd:
            self._cmd()

    def set_disabled(self, v):
        self._disabled = v
        self.config(fg=TEXT_MUTE if v else self._fg,
                    cursor="arrow" if v else "hand2")


# ── Satellite Tracker Panel ────────────────────────────────────────────────────
class SatellitePanel(tk.Frame):
    """Runs Satellite_Tracker/satellite_tracker_v2.py and shows live output."""

    SUBTITLE = "Pakistan Border Surveillance · Anomaly Detection · 60+ Tracked Satellites"

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG, **kw)
        self._proc      = None
        self._running   = False
        self._seconds   = 0
        self._timer_id  = None
        self._lines     = 0
        self._crossings = 0
        self._sats      = 0
        self._anomalies = 0
        self._tracked   = 0
        self._row_alt   = False
        self._pulse_id  = None
        self._pulse_color = None
        self._pulse_on  = False
        self.docs_dir   = os.path.join(SAT_DIR, "documents")
        self.script     = os.path.join(SAT_DIR, "satellite_tracker_v2.py")
        self._build()

    # ── Build UI ───────────────────────────────────────────────────────────────
    def _build(self):
        # Header bar
        hdr = tk.Frame(self, bg=PANEL, pady=14)
        hdr.pack(fill="x", padx=0, pady=(0, 10))

        tk.Label(hdr, text="🛰️  Satellite Tracker",
                 font=("Segoe UI", 16, "bold"), bg=PANEL, fg=TEXT
                 ).pack(side="left", padx=20)

        right = tk.Frame(hdr, bg=PANEL)
        right.pack(side="right", padx=20)
        self._status_dot = tk.Label(right, text="●", font=("Segoe UI", 12),
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_dot.pack(side="left")
        self._status_lbl = tk.Label(right, text="IDLE", font=FONT_MONO,
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_lbl.pack(side="left", padx=(4, 16))
        self._timer_lbl = tk.Label(right, text="00:00",
                                   font=("Consolas", 18), bg=PANEL, fg=CYAN)
        self._timer_lbl.pack(side="left")

        # Subtitle
        tk.Label(self, text=self.SUBTITLE,
                 font=FONT_SM, bg=BG, fg=TEXT_DIM
                 ).pack(anchor="w", padx=20, pady=(0, 8))

        # Stats row
        stats_row = tk.Frame(self, bg=BG)
        stats_row.pack(fill="x", padx=20, pady=(0, 8))
        self._stat_crossings = self._stat_card(stats_row, "CROSSINGS",  CYAN)
        self._stat_sats      = self._stat_card(stats_row, "SATELLITES", GREEN)
        self._stat_anomalies = self._stat_card(stats_row, "ANOMALIES",  RED)
        self._stat_tracked   = self._stat_card(stats_row, "TRACKED",    YELLOW)

        # Progress bar
        prog_frame = tk.Frame(self, bg=BG, height=4)
        prog_frame.pack(fill="x", padx=20, pady=(0, 8))
        prog_frame.pack_propagate(False)
        self._prog_canvas = tk.Canvas(prog_frame, bg=BG3, height=4,
                                      highlightthickness=0, bd=0)
        self._prog_canvas.pack(fill="both", expand=True)
        self._prog_bar = self._prog_canvas.create_rectangle(
            0, 0, 0, 4, fill=CYAN, outline="")
        self._prog_canvas.bind("<Configure>",
                               lambda e: self._update_progress(0))

        # Action bar
        act = tk.Frame(self, bg=BG)
        act.pack(fill="x", padx=20, pady=(0, 8))

        self._btn_run = FlatBtn(act, "▶  SCAN YESTERDAY", self._run,
                                bg=BG3, fg=CYAN, hover_bg=CYAN, hover_fg=BG)
        self._btn_run.pack(side="left", padx=(0, 6))

        self._btn_stop = FlatBtn(act, "■  STOP", self._stop,
                                 bg=BG3, fg=RED, hover_bg=RED, hover_fg="#fff")
        self._btn_stop.set_disabled(True)
        self._btn_stop.pack(side="left", padx=(0, 6))

        FlatBtn(act, "[>] LATEST REPORT", self._open_report,
                bg=BG3, fg=TEXT, hover_fg=CYAN).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[F] DOCUMENTS", self._open_folder,
                bg=BG3, fg=TEXT_DIM, hover_fg=CYAN).pack(side="left", padx=(0, 6))

        FlatBtn(act, "🗺  LAUNCH LIVE MAP", self._open_live_map,
                bg="#1a0f35", fg=ACCENT2, hover_bg=ACCENT2, hover_fg=BG
                ).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[X] CLEAR", self._clear_log,
                bg=BG3, fg=TEXT_MUTE, hover_fg=RED).pack(side="right")

        # Log area
        log_frame = tk.Frame(self, bg=BG)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        log_hdr = tk.Frame(log_frame, bg=PANEL, pady=6)
        log_hdr.pack(fill="x")
        tk.Label(log_hdr, text=">> LIVE TELEMETRY", font=FONT_MONO,
                 bg=PANEL, fg=CYAN).pack(side="left", padx=12)
        self._log_count = tk.Label(log_hdr, text="0 lines", font=FONT_MONO,
                                   bg=PANEL, fg=TEXT_MUTE)
        self._log_count.pack(side="right", padx=12)

        txt_frame = tk.Frame(log_frame, bg=BG2)
        txt_frame.pack(fill="both", expand=True)

        self._log = tk.Text(txt_frame, bg=BG, fg=TEXT_DIM,
                            font=FONT_MONO, relief="flat", bd=0,
                            insertbackground=TEXT, state="disabled",
                            wrap="word", padx=12, pady=8)
        sb = tk.Scrollbar(txt_frame, command=self._log.yview,
                          bg=BG3, troughcolor=BG, width=6)
        self._log.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log.pack(fill="both", expand=True)

        # Text tags
        self._log.tag_config("match",   foreground=GREEN)
        self._log.tag_config("error",   foreground=RED)
        self._log.tag_config("info",    foreground=CYAN)
        self._log.tag_config("warn",    foreground=YELLOW)
        self._log.tag_config("done",    foreground=NEON)
        self._log.tag_config("default", foreground=TEXT_DIM)
        self._log.tag_config("row_a",   background="#03060f")
        self._log.tag_config("row_b",   background="#070d1e")
        self._log.tag_config("ts",      foreground=TEXT_MUTE)

    def _stat_card(self, parent, label, color):
        outer = tk.Frame(parent, bg=color)
        outer.pack(side="left", padx=(0, 8), fill="x", expand=True)
        tk.Frame(outer, bg=color, height=2).pack(fill="x")
        f = tk.Frame(outer, bg=PANEL, padx=16, pady=12)
        f.pack(fill="both", expand=True)
        val = tk.Label(f, text="0", font=("Segoe UI", 28, "bold"),
                       bg=PANEL, fg=color)
        val.pack(anchor="w")
        tk.Label(f, text=label, font=("Consolas", 8, "bold"),
                 bg=PANEL, fg=TEXT_DIM).pack(anchor="w", pady=(2, 0))
        bar_bg = tk.Frame(f, bg=BG3, height=3)
        bar_bg.pack(fill="x", pady=(8, 0))
        bar_fill = tk.Frame(bar_bg, bg=color, height=3, width=0)
        bar_fill.place(x=0, y=0, relheight=1)
        return val, bar_fill

    # ── Actions ────────────────────────────────────────────────────────────────
    def _run(self):
        if self._running:
            return
        self._running   = True
        self._seconds   = 0
        self._crossings = 0
        self._sats      = 0
        self._anomalies = 0
        self._tracked   = 0
        self._set_status("SCANNING", CYAN)
        self._start_pulse(CYAN)
        self._btn_run.set_disabled(True)
        self._btn_stop.set_disabled(False)
        self._update_stat(self._stat_crossings, 0)
        self._update_stat(self._stat_sats,      0)
        self._update_stat(self._stat_anomalies, 0)
        self._update_stat(self._stat_tracked,   0)
        self._update_progress(0)
        self._append(
            f"[{datetime.now().strftime('%H:%M:%S')}] Starting satellite scan...\n",
            "info"
        )
        self._tick()
        threading.Thread(target=self._worker, daemon=True).start()

    def _stop(self):
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
        self._finish("STOPPED", RED)

    def _worker(self):
        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-u", self.script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                cwd=SAT_DIR, bufsize=1, env=ENV
            )
            for line in self._proc.stdout:
                self._handle_line(line.rstrip("\n"))
            self._proc.wait()
            rc = self._proc.returncode
            if rc == 0:
                self.after(0, lambda: self._finish("COMPLETE", GREEN))
            else:
                self.after(0, lambda: self._finish(f"EXIT {rc}", RED))
        except Exception as e:
            self.after(0, lambda: self._finish(f"ERROR: {e}", RED))

    def _handle_line(self, line):
        if not line.strip():
            return
        tag = "default"

        if "Total crossings:" in line or "border crossings" in line.lower():
            tag = "match"
            m = re.search(r"(\d+)", line)
            if m:
                self._crossings = int(m.group(1))
                self.after(0, lambda v=self._crossings:
                           self._update_stat(self._stat_crossings, v))
        elif "Unique satellites:" in line:
            tag = "info"
            m = re.search(r"(\d+)", line)
            if m:
                self._sats = int(m.group(1))
                self.after(0, lambda v=self._sats:
                           self._update_stat(self._stat_sats, v))
        elif "Anomalies:" in line or "ANOMALIES DETECTED" in line:
            tag = "error"
            m = re.search(r"(\d+)", line)
            if m:
                self._anomalies = int(m.group(1))
                self.after(0, lambda v=self._anomalies:
                           self._update_stat(self._stat_anomalies, v))
        elif "Loaded" in line and "satellites" in line:
            m = re.search(r"(\d+)", line)
            if m:
                self._tracked = int(m.group(1))
                self.after(0, lambda v=self._tracked:
                           self._update_stat(self._stat_tracked, v))
        elif "[HIGH]" in line or "[MEDIUM]" in line:
            tag = "error"
        elif "[+]" in line:
            tag = "match"
        elif "[*]" in line:
            tag = "info"
        elif "[!]" in line:
            tag = "warn"
        elif "Report:" in line or "Report saved" in line:
            tag = "done"

        pct = re.search(r"\]\s+(\d+)%", line)
        if pct:
            self.after(0, lambda v=int(pct.group(1)):
                       self._update_progress(v))

        self.after(0, lambda l=line, t=tag: self._append(l + "\n", t))

    def _finish(self, msg, color):
        self._running = False
        if self._timer_id:
            self.after_cancel(self._timer_id)
            self._timer_id = None
        self._set_status(msg, color)
        self._btn_run.set_disabled(False)
        self._btn_stop.set_disabled(True)
        self._update_progress(100)
        self._append(f"\n-- {msg} --\n", "warn")

    def _tick(self):
        if not self._running:
            return
        self._seconds += 1
        m = self._seconds // 60
        s = self._seconds % 60
        self._timer_lbl.config(text=f"{m:02d}:{s:02d}")
        self._timer_id = self.after(1000, self._tick)

    def _set_status(self, text, color):
        self._stop_pulse()
        self._status_dot.config(fg=color)
        self._status_lbl.config(text=text, fg=color)

    def _start_pulse(self, color):
        self._pulse_color = color
        self._pulse_on    = True
        self._pulse_tick()

    def _stop_pulse(self):
        if self._pulse_id:
            try: self.after_cancel(self._pulse_id)
            except Exception: pass
            self._pulse_id = None
        self._pulse_color = None

    def _pulse_tick(self):
        if not self._pulse_color:
            return
        c = self._pulse_color if self._pulse_on else dim(self._pulse_color, 0.35)
        try:
            self._status_dot.config(fg=c)
        except Exception:
            return
        self._pulse_on = not self._pulse_on
        self._pulse_id = self.after(550, self._pulse_tick)

    def _update_stat(self, stat_tuple, value):
        val_lbl, bar_fill = stat_tuple
        val_lbl.config(text=str(value))
        parent_w = bar_fill.master.winfo_width()
        if parent_w > 1:
            pct = min(1.0, value / 50)
            bar_fill.place(x=0, y=0, relheight=1, width=int(parent_w * pct))

    def _update_progress(self, pct):
        w = self._prog_canvas.winfo_width()
        if w > 1:
            self._prog_canvas.coords(
                self._prog_bar, 0, 0, int(w * pct / 100), 4)

    def _append(self, text, tag="default"):
        self._log.config(state="normal")
        row_tag = "row_b" if self._row_alt else "row_a"
        self._row_alt = not self._row_alt
        ts = datetime.now().strftime("%H:%M:%S  ")
        self._log.insert("end", ts,   ("ts",  row_tag))
        self._log.insert("end", text, (tag,   row_tag))
        self._log.see("end")
        self._log.config(state="disabled")
        self._lines += 1
        self._log_count.config(text=f"{self._lines} lines")

    def _clear_log(self):
        self._log.config(state="normal")
        self._log.delete("1.0", "end")
        self._log.config(state="disabled")
        self._lines = 0
        self._log_count.config(text="0 lines")

    def _open_report(self):
        docs = sorted(
            glob.glob(os.path.join(self.docs_dir, "*.docx")), reverse=True)
        if docs:
            os.startfile(docs[0])
        else:
            self._append("[!] No reports found — run a scan first.\n", "warn")

    def _open_folder(self):
        os.makedirs(self.docs_dir, exist_ok=True)
        os.startfile(self.docs_dir)

    def _open_live_map(self):
        """Start the satellite API server (if needed) then open live_map.html."""
        api_script = os.path.join(SAT_DIR, "sat_live_api.py")
        map_html   = os.path.join(SAT_DIR, "live_map.html")

        if not os.path.exists(map_html):
            self._append("[MAP] live_map.html not found.\n", "error")
            return

        # Try to reach the API; start it if not running
        try:
            import urllib.request
            urllib.request.urlopen("http://127.0.0.1:5123/positions", timeout=1)
            self._append("[MAP] Satellite API already running.\n", "info")
        except Exception:
            if os.path.exists(api_script):
                subprocess.Popen(
                    [sys.executable, api_script],
                    cwd=SAT_DIR, env=ENV
                )
                self._append("[MAP] Starting satellite API server...\n", "info")
                import time; time.sleep(2)
            else:
                self._append("[MAP] sat_live_api.py not found — opening map anyway.\n", "warn")

        webbrowser.open(f"file:///{map_html.replace(os.sep, '/')}")
        self._append("[MAP] Live map opened in browser.\n", "done")

    def stop_process(self):
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass


# ── Rocket Launches Panel ──────────────────────────────────────────────────────
class RocketLaunchPanel(tk.Frame):
    """Runs Rocket_Launches/launch_tracker.py and shows live output."""

    SUBTITLE = ("Upcoming & recent launches worldwide · All countries · "
                "SpaceX · China · Russia · India · Europe")
    ORANGE   = "#f97316"

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG, **kw)
        self._proc     = None
        self._running  = False
        self._seconds  = 0
        self._timer_id = None
        self._lines    = 0
        self._upcoming = 0
        self._recent   = 0
        self._go       = 0
        self._errors   = 0
        self._row_alt  = False
        self._pulse_id = None
        self._pulse_color = None
        self._pulse_on = False
        self.docs_dir  = os.path.join(LAUNCH_DIR, "documents")
        self.script    = os.path.join(LAUNCH_DIR, "launch_tracker.py")
        self._build()

    # ── Build UI ───────────────────────────────────────────────────────────────
    def _build(self):
        # Header bar
        hdr = tk.Frame(self, bg=PANEL, pady=14)
        hdr.pack(fill="x", padx=0, pady=(0, 10))

        tk.Label(hdr, text="🚀  Global Rocket Launch Tracker",
                 font=("Segoe UI", 16, "bold"), bg=PANEL, fg=TEXT
                 ).pack(side="left", padx=20)

        right = tk.Frame(hdr, bg=PANEL)
        right.pack(side="right", padx=20)
        self._status_dot = tk.Label(right, text="●", font=("Segoe UI", 12),
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_dot.pack(side="left")
        self._status_lbl = tk.Label(right, text="IDLE", font=FONT_MONO,
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_lbl.pack(side="left", padx=(4, 16))
        self._timer_lbl = tk.Label(right, text="00:00",
                                   font=("Consolas", 18), bg=PANEL,
                                   fg=self.ORANGE)
        self._timer_lbl.pack(side="left")

        # Subtitle
        tk.Label(self, text=self.SUBTITLE,
                 font=FONT_SM, bg=BG, fg=TEXT_DIM
                 ).pack(anchor="w", padx=20, pady=(0, 8))

        # Stats row
        stats_row = tk.Frame(self, bg=BG)
        stats_row.pack(fill="x", padx=20, pady=(0, 8))
        self._stat_upcoming = self._stat_card(stats_row, "UPCOMING",   "#60a5fa")
        self._stat_recent   = self._stat_card(stats_row, "RECENT",     GREEN)
        self._stat_go       = self._stat_card(stats_row, "STATUS: GO", self.ORANGE)
        self._stat_errors   = self._stat_card(stats_row, "ERRORS",     RED)

        # Progress bar
        prog_frame = tk.Frame(self, bg=BG, height=4)
        prog_frame.pack(fill="x", padx=20, pady=(0, 8))
        prog_frame.pack_propagate(False)
        self._prog_canvas = tk.Canvas(prog_frame, bg=BG3, height=4,
                                      highlightthickness=0, bd=0)
        self._prog_canvas.pack(fill="both", expand=True)
        self._prog_bar = self._prog_canvas.create_rectangle(
            0, 0, 0, 4, fill=self.ORANGE, outline="")
        self._prog_canvas.bind("<Configure>",
                               lambda e: self._update_progress(0))

        # Action bar
        act = tk.Frame(self, bg=BG)
        act.pack(fill="x", padx=20, pady=(0, 8))

        self._btn_run = FlatBtn(
            act, "🚀  FETCH LAUNCHES", self._run,
            bg=BG3, fg=self.ORANGE,
            hover_bg="#ea580c", hover_fg="#fff")
        self._btn_run.pack(side="left", padx=(0, 6))

        self._btn_stop = FlatBtn(act, "■  STOP", self._stop,
                                 bg=BG3, fg=RED, hover_bg=RED, hover_fg="#fff")
        self._btn_stop.set_disabled(True)
        self._btn_stop.pack(side="left", padx=(0, 6))

        FlatBtn(act, "[>] LATEST REPORT", self._open_report,
                bg=BG3, fg=TEXT, hover_fg=self.ORANGE
                ).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[F] DOCUMENTS", self._open_folder,
                bg=BG3, fg=TEXT_DIM, hover_fg=self.ORANGE
                ).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[X] CLEAR", self._clear_log,
                bg=BG3, fg=TEXT_MUTE, hover_fg=RED).pack(side="right")

        # Log area
        log_frame = tk.Frame(self, bg=BG)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        log_hdr = tk.Frame(log_frame, bg=PANEL, pady=6)
        log_hdr.pack(fill="x")
        tk.Label(log_hdr, text=">> LIVE TELEMETRY", font=FONT_MONO,
                 bg=PANEL, fg=self.ORANGE).pack(side="left", padx=12)
        self._log_count = tk.Label(log_hdr, text="0 lines", font=FONT_MONO,
                                   bg=PANEL, fg=TEXT_MUTE)
        self._log_count.pack(side="right", padx=12)

        txt_frame = tk.Frame(log_frame, bg=BG2)
        txt_frame.pack(fill="both", expand=True)

        self._log = tk.Text(txt_frame, bg=BG, fg=TEXT_DIM,
                            font=FONT_MONO, relief="flat", bd=0,
                            insertbackground=TEXT, state="disabled",
                            wrap="word", padx=12, pady=8)
        sb = tk.Scrollbar(txt_frame, command=self._log.yview,
                          bg=BG3, troughcolor=BG, width=6)
        self._log.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log.pack(fill="both", expand=True)

        # Text tags
        self._log.tag_config("match",   foreground=AMBER)
        self._log.tag_config("error",   foreground=RED)
        self._log.tag_config("info",    foreground=CYAN)
        self._log.tag_config("warn",    foreground=YELLOW)
        self._log.tag_config("done",    foreground=NEON)
        self._log.tag_config("default", foreground=TEXT_DIM)
        self._log.tag_config("row_a",   background="#03060f")
        self._log.tag_config("row_b",   background="#070d1e")
        self._log.tag_config("ts",      foreground=TEXT_MUTE)

    def _stat_card(self, parent, label, color):
        outer = tk.Frame(parent, bg=color)
        outer.pack(side="left", padx=(0, 8), fill="x", expand=True)
        tk.Frame(outer, bg=color, height=2).pack(fill="x")
        f = tk.Frame(outer, bg=PANEL, padx=16, pady=12)
        f.pack(fill="both", expand=True)
        val = tk.Label(f, text="0", font=("Segoe UI", 28, "bold"),
                       bg=PANEL, fg=color)
        val.pack(anchor="w")
        tk.Label(f, text=label, font=("Consolas", 8, "bold"),
                 bg=PANEL, fg=TEXT_DIM).pack(anchor="w", pady=(2, 0))
        bar_bg = tk.Frame(f, bg=BG3, height=3)
        bar_bg.pack(fill="x", pady=(8, 0))
        bar_fill = tk.Frame(bar_bg, bg=color, height=3, width=0)
        bar_fill.place(x=0, y=0, relheight=1)
        return val, bar_fill

    # ── Actions ────────────────────────────────────────────────────────────────
    def _run(self):
        if self._running:
            return
        self._running  = True
        self._seconds  = 0
        self._upcoming = 0
        self._recent   = 0
        self._go       = 0
        self._errors   = 0
        self._set_status("FETCHING", CYAN)
        self._start_pulse(CYAN)
        self._btn_run.set_disabled(True)
        self._btn_stop.set_disabled(False)
        self._update_stat(self._stat_upcoming, 0)
        self._update_stat(self._stat_recent,   0)
        self._update_stat(self._stat_go,       0)
        self._update_stat(self._stat_errors,   0)
        self._update_progress(0)
        self._append(
            f"[{datetime.now().strftime('%H:%M:%S')}] Fetching rocket launches...\n",
            "info"
        )
        self._tick()
        threading.Thread(target=self._worker, daemon=True).start()

    def _stop(self):
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
        self._finish("STOPPED", RED)

    def _worker(self):
        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-u", self.script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                cwd=LAUNCH_DIR, bufsize=1, env=ENV
            )
            for line in self._proc.stdout:
                self._handle_line(line.rstrip("\n"))
            self._proc.wait()
            rc = self._proc.returncode
            if rc == 0:
                self.after(0, lambda: self._finish("COMPLETE", GREEN))
            else:
                self.after(0, lambda: self._finish(f"EXIT {rc}", RED))
        except Exception as e:
            self.after(0, lambda: self._finish(f"ERROR: {e}", RED))

    def _handle_line(self, line):
        if not line.strip():
            return
        tag = "default"
        if "[+]" in line:
            tag = "match"
        elif "[!]" in line:
            tag = "error"
            self._errors += 1
            self.after(0, lambda v=self._errors:
                       self._update_stat(self._stat_errors, v))
        elif "[*]" in line:
            tag = "info"
        elif "===" in line or "---" in line:
            tag = "warn"
        elif "Report saved" in line or "DONE" in line:
            tag = "done"

        # Parse counts from output
        m = re.search(r"Total upcoming\s*:\s*(\d+)", line, re.I)
        if m:
            self.after(0, lambda v=int(m.group(1)):
                       self._update_stat(self._stat_upcoming, v))

        m = re.search(r"Total recent\s*:\s*(\d+)", line, re.I)
        if m:
            self.after(0, lambda v=int(m.group(1)):
                       self._update_stat(self._stat_recent, v))

        m = re.search(r"UPCOMING LAUNCHES \((\d+)\)", line)
        if m:
            self.after(0, lambda v=int(m.group(1)):
                       self._update_stat(self._stat_upcoming, v))

        m = re.search(r"RECENT LAUNCHES \((\d+)\)", line)
        if m:
            self.after(0, lambda v=int(m.group(1)):
                       self._update_stat(self._stat_recent, v))

        m = re.search(r"Status: GO\s*:\s*(\d+)", line, re.I)
        if m:
            self.after(0, lambda v=int(m.group(1)):
                       self._update_stat(self._stat_go, v))

        # Progress milestones
        if "Upcoming Launches" in line:
            self.after(0, lambda: self._update_progress(40))
        if "Recent Launches" in line:
            self.after(0, lambda: self._update_progress(70))
        if "Generating report" in line:
            self.after(0, lambda: self._update_progress(90))
        if "Report saved" in line:
            self.after(0, lambda: self._update_progress(100))

        self.after(0, lambda l=line, t=tag: self._append(l + "\n", t))

    def _finish(self, msg, color):
        self._running = False
        if self._timer_id:
            self.after_cancel(self._timer_id)
            self._timer_id = None
        self._set_status(msg, color)
        self._btn_run.set_disabled(False)
        self._btn_stop.set_disabled(True)
        self._update_progress(100)
        self._append(f"\n-- {msg} --\n", "warn")

    def _tick(self):
        if not self._running:
            return
        self._seconds += 1
        m = self._seconds // 60
        s = self._seconds % 60
        self._timer_lbl.config(text=f"{m:02d}:{s:02d}")
        self._timer_id = self.after(1000, self._tick)

    def _set_status(self, text, color):
        self._stop_pulse()
        self._status_dot.config(fg=color)
        self._status_lbl.config(text=text, fg=color)

    def _start_pulse(self, color):
        self._pulse_color = color
        self._pulse_on    = True
        self._pulse_tick()

    def _stop_pulse(self):
        if self._pulse_id:
            try: self.after_cancel(self._pulse_id)
            except Exception: pass
            self._pulse_id = None
        self._pulse_color = None

    def _pulse_tick(self):
        if not self._pulse_color:
            return
        c = self._pulse_color if self._pulse_on else dim(self._pulse_color, 0.35)
        try:
            self._status_dot.config(fg=c)
        except Exception:
            return
        self._pulse_on = not self._pulse_on
        self._pulse_id = self.after(550, self._pulse_tick)

    def _update_stat(self, stat_tuple, value):
        val_lbl, bar_fill = stat_tuple
        val_lbl.config(text=str(value))
        parent_w = bar_fill.master.winfo_width()
        if parent_w > 1:
            pct = min(1.0, value / 50)
            bar_fill.place(x=0, y=0, relheight=1, width=int(parent_w * pct))

    def _update_progress(self, pct):
        w = self._prog_canvas.winfo_width()
        if w > 1:
            self._prog_canvas.coords(
                self._prog_bar, 0, 0, int(w * pct / 100), 4)

    def _append(self, text, tag="default"):
        self._log.config(state="normal")
        row_tag = "row_b" if self._row_alt else "row_a"
        self._row_alt = not self._row_alt
        ts = datetime.now().strftime("%H:%M:%S  ")
        self._log.insert("end", ts,   ("ts",  row_tag))
        self._log.insert("end", text, (tag,   row_tag))
        self._log.see("end")
        self._log.config(state="disabled")
        self._lines += 1
        self._log_count.config(text=f"{self._lines} lines")

    def _clear_log(self):
        self._log.config(state="normal")
        self._log.delete("1.0", "end")
        self._log.config(state="disabled")
        self._lines = 0
        self._log_count.config(text="0 lines")

    def _open_report(self):
        docs = sorted(
            glob.glob(os.path.join(self.docs_dir, "*.docx")), reverse=True)
        if docs:
            os.startfile(docs[0])
        else:
            self._append("[!] No reports found — run a fetch first.\n", "warn")

    def _open_folder(self):
        os.makedirs(self.docs_dir, exist_ok=True)
        os.startfile(self.docs_dir)

    def stop_process(self):
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass


# ── Pakistan Orbit Tracker Panel ──────────────────────────────────────────────
class OrbitTrackerPanel(tk.Frame):
    """
    Launches the Pakistan Orbit Tracker web app (React + FastAPI).
    Backend: FastAPI on port 8001
    Frontend: Vite on port 8080
    Opens in browser automatically.
    """

    TEAL = "#06b6d4"

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG, **kw)
        self._backend_proc  = None
        self._frontend_proc = None
        self._running       = False
        self._seconds       = 0
        self._timer_id      = None
        self._lines         = 0
        self._row_alt       = False
        self._pulse_id      = None
        self._pulse_color   = None
        self._pulse_on      = False
        self._build()

    def _build(self):
        # Header
        hdr = tk.Frame(self, bg=PANEL, pady=14)
        hdr.pack(fill="x", pady=(0, 10))
        tk.Label(hdr, text="🌍  Pakistan Orbit Tracker",
                 font=("Segoe UI", 16, "bold"), bg=PANEL, fg=TEXT
                 ).pack(side="left", padx=20)
        right = tk.Frame(hdr, bg=PANEL)
        right.pack(side="right", padx=20)
        self._status_dot = tk.Label(right, text="●", font=("Segoe UI", 12),
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_dot.pack(side="left")
        self._status_lbl = tk.Label(right, text="OFFLINE", font=FONT_MONO,
                                    bg=PANEL, fg=TEXT_MUTE)
        self._status_lbl.pack(side="left", padx=(4, 16))
        self._timer_lbl = tk.Label(right, text="00:00",
                                   font=("Consolas", 18), bg=PANEL, fg=self.TEAL)
        self._timer_lbl.pack(side="left")

        # Subtitle
        tk.Label(self,
                 text="Live satellite tracking over Pakistan · React + FastAPI · Opens in browser",
                 font=FONT_SM, bg=BG, fg=TEXT_DIM
                 ).pack(anchor="w", padx=20, pady=(0, 8))

        # Info cards
        info_row = tk.Frame(self, bg=BG)
        info_row.pack(fill="x", padx=20, pady=(0, 16))

        for label, value, color in [
            ("BACKEND",  "FastAPI · Port 8001", self.TEAL),
            ("FRONTEND", "Vite React · Port 8080", "#a78bfa"),
            ("MAP",      "Leaflet · satellite.js", "#f97316"),
            ("DATA",     "CelesTrak TLE", "#22c55e"),
        ]:
            f = tk.Frame(info_row, bg=PANEL, padx=16, pady=14)
            f.pack(side="left", padx=(0, 8), fill="x", expand=True)
            tk.Label(f, text=value, font=("Segoe UI", 10, "bold"),
                     bg=PANEL, fg=color).pack()
            tk.Label(f, text=label, font=("Consolas", 8),
                     bg=PANEL, fg=TEXT_MUTE).pack()

        # Action bar
        act = tk.Frame(self, bg=BG)
        act.pack(fill="x", padx=20, pady=(0, 16))

        self._btn_start = FlatBtn(
            act, "▶  LAUNCH ORBIT TRACKER", self._start,
            bg=BG3, fg=self.TEAL,
            hover_bg=self.TEAL, hover_fg=BG)
        self._btn_start.pack(side="left", padx=(0, 6))

        self._btn_stop = FlatBtn(act, "■  STOP", self._stop,
                                 bg=BG3, fg=RED, hover_bg=RED, hover_fg="#fff")
        self._btn_stop.set_disabled(True)
        self._btn_stop.pack(side="left", padx=(0, 6))

        FlatBtn(act, "🌐  OPEN IN BROWSER", self._open_browser,
                bg="#0a1a2a", fg=self.TEAL, hover_fg="#fff"
                ).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[F] OPEN FOLDER", self._open_folder,
                bg=BG3, fg=TEXT_DIM, hover_fg=self.TEAL
                ).pack(side="left", padx=(0, 6))

        FlatBtn(act, "[X] CLEAR", self._clear_log,
                bg=BG3, fg=TEXT_MUTE, hover_fg=RED).pack(side="right")

        # URLs display
        url_frame = tk.Frame(self, bg=BG3, pady=10)
        url_frame.pack(fill="x", padx=20, pady=(0, 12))
        tk.Label(url_frame, text="  Frontend: http://localhost:8080",
                 font=FONT_MONO, bg=BG3, fg=self.TEAL).pack(side="left", padx=8)
        tk.Label(url_frame, text="|", font=FONT_MONO, bg=BG3, fg=BORDER).pack(side="left")
        tk.Label(url_frame, text="  Backend API: http://127.0.0.1:8001/docs",
                 font=FONT_MONO, bg=BG3, fg="#a78bfa").pack(side="left", padx=8)

        # Log
        log_frame = tk.Frame(self, bg=BG)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        log_hdr = tk.Frame(log_frame, bg=PANEL, pady=6)
        log_hdr.pack(fill="x")
        tk.Label(log_hdr, text=">> STARTUP LOG", font=FONT_MONO,
                 bg=PANEL, fg=self.TEAL).pack(side="left", padx=12)
        self._log_count = tk.Label(log_hdr, text="0 lines", font=FONT_MONO,
                                   bg=PANEL, fg=TEXT_MUTE)
        self._log_count.pack(side="right", padx=12)
        txt_frame = tk.Frame(log_frame, bg=BG2)
        txt_frame.pack(fill="both", expand=True)
        self._log = tk.Text(txt_frame, bg=BG, fg=TEXT_DIM, font=FONT_MONO,
                            relief="flat", bd=0, state="disabled",
                            wrap="word", padx=12, pady=8)
        sb = tk.Scrollbar(txt_frame, command=self._log.yview,
                          bg=BG3, troughcolor=BG, width=6)
        self._log.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log.pack(fill="both", expand=True)
        self._log.tag_config("match",   foreground=NEON)
        self._log.tag_config("error",   foreground=RED)
        self._log.tag_config("info",    foreground=CYAN)
        self._log.tag_config("warn",    foreground=YELLOW)
        self._log.tag_config("done",    foreground=GREEN)
        self._log.tag_config("default", foreground=TEXT_DIM)
        self._log.tag_config("row_a",   background="#03060f")
        self._log.tag_config("row_b",   background="#070d1e")
        self._log.tag_config("ts",      foreground=TEXT_MUTE)

    def _start(self):
        if self._running:
            return
        self._running = True
        self._seconds = 0
        self._btn_start.set_disabled(True)
        self._btn_stop.set_disabled(False)
        self._status_dot.config(fg=self.TEAL)
        self._status_lbl.config(text="STARTING", fg=self.TEAL)
        self._start_pulse(self.TEAL)
        self._append(f"[{datetime.now().strftime('%H:%M:%S')}] Launching Pakistan Orbit Tracker...\n", "info")
        self._tick()
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            # ── Step 1: Start Python backend ─────────────────────────────────
            backend_dir = os.path.join(ORBIT_DIR, "backend")

            # Always use system Python — the venv may have been created on
            # a different machine with a hardcoded path that doesn't exist here.
            # Install requirements into system Python if needed.
            py = sys.executable

            self.after(0, lambda: self._append(f"[Backend] Using Python: {py}\n", "info"))

            # Install backend requirements if not already installed
            req_file = os.path.join(backend_dir, "requirements.txt")
            if os.path.exists(req_file):
                self.after(0, lambda: self._append("[Backend] Installing requirements...\n", "info"))
                subprocess.run(
                    [py, "-m", "pip", "install", "-r", req_file, "--quiet"],
                    cwd=backend_dir, env=ENV,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )

            self.after(0, lambda: self._append("[Backend] Starting FastAPI on port 8001...\n", "info"))

            self._backend_proc = subprocess.Popen(
                [py, "-m", "uvicorn", "main:app",
                 "--host", "127.0.0.1", "--port", "8001"],
                cwd=backend_dir, env=ENV,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace"
            )

            # Stream backend output in background
            threading.Thread(target=self._stream_backend, daemon=True).start()

            # Wait for backend to be ready
            import time, urllib.request
            for i in range(15):
                time.sleep(1)
                try:
                    urllib.request.urlopen("http://127.0.0.1:8001/api/health", timeout=1)
                    self.after(0, lambda: self._append("[Backend] ✅ Ready at http://127.0.0.1:8001\n", "done"))
                    break
                except Exception:
                    self.after(0, lambda i=i: self._append(f"[Backend] Waiting... ({i+1}/15)\n", "default"))
            else:
                self.after(0, lambda: self._append("[Backend] ⚠ Backend may not be ready — continuing anyway\n", "warn"))

            # ── Step 2: Start Vite frontend ───────────────────────────────────
            self.after(0, lambda: self._append("[Frontend] Starting Vite on port 8080...\n", "info"))

            # Verify node_modules — Vite can't start without them
            if not os.path.exists(os.path.join(ORBIT_DIR, "node_modules")):
                self.after(0, lambda: self._append(
                    "[Frontend] ⚠ node_modules missing — running 'npm install' first (this can take 2-3 min)\n", "warn"))
                if os.name == "nt":
                    inst = subprocess.run(
                        "npm.cmd install",
                        cwd=ORBIT_DIR, env=ENV, shell=True,
                        capture_output=True, text=True, encoding="utf-8", errors="replace"
                    )
                else:
                    inst = subprocess.run(
                        ["npm", "install"],
                        cwd=ORBIT_DIR, env=ENV,
                        capture_output=True, text=True, encoding="utf-8", errors="replace"
                    )
                if inst.returncode != 0:
                    self.after(0, lambda: self._append(
                        f"[Frontend] ❌ npm install failed:\n{inst.stderr[:500]}\n", "error"))
                    self.after(0, lambda: self._set_status("ERROR", RED))
                    return

            # Launch Vite via shell on Windows — npm.cmd is a batch file and
            # needs cmd.exe to resolve PATHEXT/PATH properly under subprocess.
            if os.name == "nt":
                self._frontend_proc = subprocess.Popen(
                    "npm.cmd run dev",
                    cwd=ORBIT_DIR, env=ENV, shell=True,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace"
                )
            else:
                self._frontend_proc = subprocess.Popen(
                    ["npm", "run", "dev"],
                    cwd=ORBIT_DIR, env=ENV,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace"
                )

            # Stream frontend output (errors will show up live in the log now)
            threading.Thread(target=self._stream_frontend, daemon=True).start()

            # Poll the actual port — Vite first-run takes 5-10s for dep optimization
            self.after(0, lambda: self._append("[Frontend] Waiting for Vite to be ready...\n", "info"))
            frontend_ready = False
            for i in range(40):                 # up to ~40 seconds
                time.sleep(1)
                # Bail if the process died
                if self._frontend_proc.poll() is not None:
                    self.after(0, lambda: self._append(
                        f"[Frontend] ❌ Vite exited with code {self._frontend_proc.returncode}\n", "error"))
                    self.after(0, lambda: self._set_status("ERROR", RED))
                    return
                try:
                    urllib.request.urlopen("http://localhost:8080", timeout=1)
                    frontend_ready = True
                    self.after(0, lambda: self._append("[Frontend] ✅ Ready at http://localhost:8080\n", "done"))
                    break
                except Exception:
                    if (i + 1) % 5 == 0:
                        self.after(0, lambda i=i: self._append(f"[Frontend] Waiting... ({i+1}/40)\n", "default"))

            if not frontend_ready:
                self.after(0, lambda: self._append(
                    "[Frontend] ⚠ Vite didn't respond within 40s — opening browser anyway\n", "warn"))

            # ── Step 3: Open browser (only after Vite is confirmed ready) ────
            self.after(0, lambda: self._append("[Browser] Opening http://localhost:8080...\n", "match"))
            webbrowser.open("http://localhost:8080")

            self.after(0, lambda: self._set_status("LIVE", self.TEAL))
            self.after(0, lambda: self._append(
                "\n✅ Pakistan Orbit Tracker is running!\n"
                "   Frontend: http://localhost:8080\n"
                "   Backend:  http://127.0.0.1:8001/docs\n\n", "done"))

        except Exception as e:
            self.after(0, lambda: self._append(f"[ERROR] {e}\n", "error"))
            self.after(0, lambda: self._set_status("ERROR", RED))

    def _stream_backend(self):
        if not self._backend_proc:
            return
        for line in self._backend_proc.stdout:
            line = line.rstrip("\n")
            if line.strip():
                tag = "error" if "error" in line.lower() else "default"
                self.after(0, lambda l=line, t=tag: self._append(f"[BE] {l}\n", t))

    def _stream_frontend(self):
        if not self._frontend_proc:
            return
        for line in self._frontend_proc.stdout:
            line = line.rstrip("\n")
            if line.strip():
                tag = "match" if "localhost" in line or "ready" in line.lower() else "default"
                self.after(0, lambda l=line, t=tag: self._append(f"[FE] {l}\n", t))

    def _stop(self):
        self._running = False
        if self._timer_id:
            self.after_cancel(self._timer_id)
            self._timer_id = None
        for proc in (self._backend_proc, self._frontend_proc):
            if proc:
                try:
                    proc.terminate()
                except Exception:
                    pass
        self._backend_proc  = None
        self._frontend_proc = None
        self._btn_start.set_disabled(False)
        self._btn_stop.set_disabled(True)
        self._set_status("OFFLINE", TEXT_MUTE)
        self._append("\n[Stopped] Both services terminated.\n", "warn")

    def _open_browser(self):
        webbrowser.open("http://localhost:8080")

    def _open_folder(self):
        os.startfile(ORBIT_DIR)

    def _tick(self):
        if not self._running:
            return
        self._seconds += 1
        m = self._seconds // 60
        s = self._seconds % 60
        self._timer_lbl.config(text=f"{m:02d}:{s:02d}")
        self._timer_id = self.after(1000, self._tick)

    def _set_status(self, text, color):
        self._stop_pulse()
        self._status_dot.config(fg=color)
        self._status_lbl.config(text=text, fg=color)

    def _start_pulse(self, color):
        self._pulse_color = color
        self._pulse_on    = True
        self._pulse_tick()

    def _stop_pulse(self):
        if self._pulse_id:
            try: self.after_cancel(self._pulse_id)
            except Exception: pass
            self._pulse_id = None
        self._pulse_color = None

    def _pulse_tick(self):
        if not self._pulse_color:
            return
        c = self._pulse_color if self._pulse_on else dim(self._pulse_color, 0.35)
        try:
            self._status_dot.config(fg=c)
        except Exception:
            return
        self._pulse_on = not self._pulse_on
        self._pulse_id = self.after(550, self._pulse_tick)

    def _append(self, text, tag="default"):
        self._log.config(state="normal")
        row_tag = "row_b" if self._row_alt else "row_a"
        self._row_alt = not self._row_alt
        ts = datetime.now().strftime("%H:%M:%S  ")
        self._log.insert("end", ts,   ("ts",  row_tag))
        self._log.insert("end", text, (tag,   row_tag))
        self._log.see("end")
        self._log.config(state="disabled")
        self._lines += 1
        self._log_count.config(text=f"{self._lines} lines")

    def _clear_log(self):
        self._log.config(state="normal")
        self._log.delete("1.0", "end")
        self._log.config(state="disabled")
        self._lines = 0
        self._log_count.config(text="0 lines")

    def stop_process(self):
        self._stop()


# ── Main Application ───────────────────────────────────────────────────────────
class SpaceTrackerApp(tk.Tk):
    """Standalone ATLAS — Space Tracker dashboard."""

    NAV_ITEMS = [
        ("satellite", "🛰️",  "Satellite Tracker"),
        ("launches",  "🚀", "Rocket Launches"),
        ("orbit",     "🌍", "Pakistan Orbit Tracker"),
    ]

    def __init__(self):
        super().__init__()
        self.title("ATLAS — SPACE TRACKER")
        self.geometry("1300x820")
        self.minsize(1000, 640)
        self.configure(bg=BG)
        self._panels = {}
        self._active = None
        self._nav_btns = {}
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── Build UI ───────────────────────────────────────────────────────────────
    def _build(self):
        # ── Title bar — satellite telemetry ────────────────────────────────────
        tb = tk.Frame(self, bg=BG2, height=52)
        tb.pack(fill="x")
        tb.pack_propagate(False)

        # Satellite glyph cluster
        tk.Label(tb, text="🛰", font=("Segoe UI Emoji", 18),
                 bg=BG2, fg=CYAN).pack(side="left", padx=(18, 6))
        tk.Label(tb, text="◉", font=("Segoe UI", 14, "bold"),
                 bg=BG2, fg=NEON).pack(side="left", padx=(0, 10))

        tk.Label(tb, text="ATLAS",
                 font=("Segoe UI", 15, "bold"), bg=BG2, fg=TEXT
                 ).pack(side="left")
        tk.Label(tb, text="ORBITAL  COMMAND",
                 font=("Consolas", 8, "bold"), bg=BG2, fg=CYAN
                 ).pack(side="left", padx=(10, 0), pady=(6, 0))
        tk.Label(tb, text="·  SATELLITE  &  LAUNCH  TELEMETRY",
                 font=("Consolas", 8), bg=BG2, fg=TEXT_MUTE
                 ).pack(side="left", padx=(8, 0), pady=(6, 0))

        # Right side: signal status + UTC clock
        right_tb = tk.Frame(tb, bg=BG2)
        right_tb.pack(side="right", padx=18)
        self._clock_lbl = tk.Label(right_tb, text="--:--:-- UTC",
                                   font=("Consolas", 12, "bold"),
                                   bg=BG2, fg=NEON)
        self._clock_lbl.pack(side="right")
        tk.Label(right_tb, text="◉ SIGNAL LOCK",
                 font=("Consolas", 8, "bold"), bg=BG2, fg=GREEN
                 ).pack(side="right", padx=(0, 14))
        self._tick_clock()

        # Telemetry strip — 3 layered bars (signal-cyan → blue → glow)
        tk.Frame(self, bg=CYAN,   height=2).pack(fill="x")
        tk.Frame(self, bg=ACCENT, height=1).pack(fill="x")
        tk.Frame(self, bg=GLOW,   height=1).pack(fill="x")

        # ── Main layout ────────────────────────────────────────────────────────
        layout = tk.Frame(self, bg=BG)
        layout.pack(fill="both", expand=True)

        # ── Sidebar ────────────────────────────────────────────────────────────
        sidebar = tk.Frame(layout, bg=PANEL, width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # Brand — animated orbital command center
        self._build_orbital_brand(sidebar)
        # Telemetry accent under brand
        tk.Frame(sidebar, bg=CYAN,   height=2).pack(fill="x")
        tk.Frame(sidebar, bg=ACCENT, height=1).pack(fill="x")

        # Nav section label
        nav = tk.Frame(sidebar, bg=PANEL, pady=12)
        nav.pack(fill="x")
        tk.Label(nav, text="◈  TRACKING  MODULES", font=("Consolas", 8, "bold"),
                 bg=PANEL, fg=NEON).pack(anchor="w", padx=14, pady=(8, 4))

        for key, icon, label in self.NAV_ITEMS:
            btn_tuple = self._make_nav_btn(nav, key, icon, label)
            self._nav_btns[key] = btn_tuple

        # Mission control section
        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", pady=(10, 8))
        tk.Label(sidebar, text="◆  MISSION  CONTROL", font=("Consolas", 8, "bold"),
                 bg=PANEL, fg=CYAN).pack(anchor="w", padx=14, pady=(0, 8))

        # HERO — RUN ALL
        hero_wrap = tk.Frame(sidebar, bg=PANEL)
        hero_wrap.pack(fill="x", padx=12, pady=(0, 6))
        tk.Frame(hero_wrap, bg=CYAN, height=2).pack(fill="x")
        FlatBtn(
            hero_wrap, "▶   ENGAGE  ALL  TRACKERS", self._run_all,
            bg=ACCENT, fg="#ffffff",
            hover_bg=NEON, hover_fg=BG,
            font=("Segoe UI", 10, "bold"),
            padx=0, pady=14,
        ).pack(fill="x")
        tk.Frame(hero_wrap, bg=NEON, height=2).pack(fill="x")

        tk.Label(sidebar, text="LAUNCH  ALL  MODULES  IN  PARALLEL",
                 font=("Consolas", 7), bg=PANEL, fg=TEXT_MUTE
                 ).pack(anchor="center", padx=12, pady=(0, 10))

        FlatBtn(sidebar, "■   ABORT  ALL", self._stop_all,
                bg=BG3, fg=RED, hover_bg=RED, hover_fg="#fff",
                font=("Segoe UI", 9, "bold"), padx=0, pady=8
                ).pack(fill="x", padx=12)

        # Footer
        tk.Frame(sidebar, bg=BORDER, height=1).pack(side="bottom", fill="x")
        footer = tk.Frame(sidebar, bg=PANEL, pady=10)
        footer.pack(side="bottom", fill="x")
        tk.Label(footer, text="◉ ONLINE", font=("Consolas", 8, "bold"),
                 bg=PANEL, fg=GREEN).pack(side="left", padx=14)
        tk.Label(footer, text="v1.0", font=FONT_MONO,
                 bg=PANEL, fg=TEXT_MUTE).pack(side="right", padx=14)

        # Sidebar right border
        tk.Frame(layout, bg=BORDER, width=1).pack(side="left", fill="y")

        # ── Content area ───────────────────────────────────────────────────────
        self._content = tk.Frame(layout, bg=BG)
        self._content.pack(side="left", fill="both", expand=True)

        # Build panels
        self._panels["satellite"] = SatellitePanel(self._content)
        self._panels["launches"]  = RocketLaunchPanel(self._content)
        self._panels["orbit"]     = OrbitTrackerPanel(self._content)

        # Show first tab
        self._show_tab("satellite")

    # ── Animated orbital brand ────────────────────────────────────────────────
    def _build_orbital_brand(self, parent):
        """Sidebar brand: animated starfield + concentric orbits + satellite."""
        W, H = 200, 170
        self._brand_canvas = tk.Canvas(
            parent, width=W, height=H, bg=PANEL,
            highlightthickness=0, bd=0,
        )
        self._brand_canvas.pack(fill="x", pady=(14, 10))
        c = self._brand_canvas

        cx, cy = W // 2, H // 2 + 18      # ring center offset down to leave room for text

        # ── Starfield (drawn first so everything renders above it) ──────────
        self._brand_stars = []
        for _ in range(22):
            sx = random.randint(4, W - 4)
            sy = random.randint(4, H - 4)
            # Avoid drawing stars on top of the text band
            r = random.choice([1, 1, 1, 2])
            bright = random.choice([TEXT, NEON, CYAN, ACCENT2])
            d = dim(bright, 0.25)
            item = c.create_oval(sx - r, sy - r, sx + r, sy + r,
                                 fill=bright, outline="")
            self._brand_stars.append({
                "item": item, "bright": bright, "dim": d,
                "phase": random.random() * math.tau,
                "twinkle": random.random() < 0.55,
            })

        # ── Concentric orbit rings ──────────────────────────────────────────
        for r, col in [(58, dim(CYAN, 0.45)),
                       (42, dim(ACCENT, 0.55)),
                       (26, dim(ACCENT2, 0.45))]:
            c.create_oval(cx - r, cy - r, cx + r, cy + r,
                          outline=col, width=1)

        # ── Earth glyph at center ───────────────────────────────────────────
        c.create_oval(cx - 6, cy - 6, cx + 6, cy + 6,
                      fill=ACCENT, outline=NEON, width=1)
        c.create_oval(cx - 9, cy - 9, cx + 9, cy + 9,
                      outline=dim(NEON, 0.5), width=1)

        # ── Satellite (placeholder coords; animated below) ──────────────────
        sat_body  = c.create_rectangle(0, 0, 0, 0, fill=CYAN, outline="")
        sat_left  = c.create_rectangle(0, 0, 0, 0, fill=dim(CYAN, 0.7), outline="")
        sat_right = c.create_rectangle(0, 0, 0, 0, fill=dim(CYAN, 0.7), outline="")
        sat_glow  = c.create_oval(0, 0, 0, 0, outline=NEON, width=1)
        self._brand_sat_items = (sat_body, sat_left, sat_right, sat_glow)
        self._brand_sat_angle = 0.0
        self._brand_sat_orbit_r = 58
        self._brand_center = (cx, cy)

        # ── Text overlay (ATLAS + tagline) ──────────────────────────────────
        c.create_text(W // 2, 14, text="ATLAS",
                      font=("Segoe UI", 18, "bold"), fill=TEXT)
        c.create_text(W // 2, 32, text="ORBITAL  COMMAND  CENTER",
                      font=("Consolas", 7, "bold"), fill=CYAN)

        # ── Start animation ─────────────────────────────────────────────────
        self._brand_anim_id = None
        self._brand_tick = 0
        self._animate_orbital_brand()

    def _animate_orbital_brand(self):
        """Advance satellite + twinkle stars. Re-schedules itself."""
        try:
            c = self._brand_canvas
            cx, cy = self._brand_center
            r = self._brand_sat_orbit_r

            # Satellite position
            self._brand_sat_angle = (self._brand_sat_angle + 0.052) % math.tau
            ang = self._brand_sat_angle
            sx = cx + r * math.cos(ang)
            sy = cy + r * math.sin(ang)

            body, left, right, glow = self._brand_sat_items
            # Body — 5x5 square
            c.coords(body,  sx - 2, sy - 2, sx + 3, sy + 3)
            # Solar panels — thin rectangles flanking the body
            c.coords(left,  sx - 7, sy - 1, sx - 3, sy + 2)
            c.coords(right, sx + 3, sy - 1, sx + 7, sy + 2)
            # Glow halo
            c.coords(glow,  sx - 5, sy - 5, sx + 6, sy + 6)

            # Twinkle ~ every 6 ticks (~360ms)
            self._brand_tick += 1
            if self._brand_tick % 6 == 0:
                for st in self._brand_stars:
                    if not st["twinkle"]:
                        continue
                    st["phase"] = (st["phase"] + 0.6) % math.tau
                    on = math.sin(st["phase"]) > 0
                    c.itemconfig(st["item"],
                                 fill=st["bright"] if on else st["dim"])
        except tk.TclError:
            # Canvas was destroyed — stop the loop quietly
            return
        except Exception:
            _log_exc("orbital brand animation")
            return

        self._brand_anim_id = self.after(60, self._animate_orbital_brand)

    # ── Nav button factory ─────────────────────────────────────────────────────
    def _make_nav_btn(self, parent, key, icon, label):
        f = tk.Frame(parent, bg=PANEL, cursor="hand2")
        f.pack(fill="x", padx=6, pady=2)

        accent_bar = tk.Frame(f, bg=PANEL, width=3)
        accent_bar.pack(side="left", fill="y")

        lbl = tk.Label(f, text=f"  {icon}  {label}", font=FONT_MED,
                       bg=PANEL, fg=TEXT_DIM, anchor="w", padx=10, pady=10)
        lbl.pack(side="left", fill="x", expand=True)

        badge = tk.Label(f, text="—", font=FONT_MONO,
                         bg=BG3, fg=TEXT_MUTE, padx=8, pady=3)
        badge.pack(side="right", padx=10)

        def click(_=None):
            self._show_tab(key)

        for w in (f, lbl, badge, accent_bar):
            w.bind("<Button-1>", click)

        def enter(_):
            if self._active != key:
                f.config(bg=BG3); lbl.config(bg=BG3); accent_bar.config(bg=ACCENT2)
        def leave(_):
            if self._active != key:
                f.config(bg=PANEL); lbl.config(bg=PANEL); accent_bar.config(bg=PANEL)
        for w in (f, lbl):
            w.bind("<Enter>", enter); w.bind("<Leave>", leave)

        return (f, lbl, badge, accent_bar)

    # ── Tab switching ──────────────────────────────────────────────────────────
    def _show_tab(self, key):
        if self._active and self._active in self._nav_btns:
            f, lbl, badge, bar = self._nav_btns[self._active]
            f.config(bg=PANEL); lbl.config(bg=PANEL, fg=TEXT_DIM); bar.config(bg=PANEL)

        self._active = key

        f, lbl, badge, bar = self._nav_btns[key]
        f.config(bg=BG3)
        lbl.config(bg=BG3, fg=CYAN)
        bar.config(bg=CYAN)

        for k, p in self._panels.items():
            p.pack_forget()
        self._panels[key].pack(fill="both", expand=True)

    # ── Bulk actions ───────────────────────────────────────────────────────────
    def _run_all(self):
        for p in self._panels.values():
            if not p._running:
                p._run()

    def _stop_all(self):
        for p in self._panels.values():
            if p._running:
                p._stop()

    # ── Clock ──────────────────────────────────────────────────────────────────
    def _tick_clock(self):
        now = datetime.utcnow().strftime("%Y-%m-%d  %H:%M:%S UTC")
        self._clock_lbl.config(text=now)
        self.after(1000, self._tick_clock)

    # ── Cleanup ────────────────────────────────────────────────────────────────
    def _on_close(self):
        for p in self._panels.values():
            p.stop_process()
        self.destroy()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = SpaceTrackerApp()
    app.mainloop()
