#!/usr/bin/env python3
"""
╔══════════════════════════════════════════╗
║       JBA VIDEO DOWNLOADER  v1.1         ║
║  Professional Video Download Manager    ║
╚══════════════════════════════════════════╝
Dependencies: yt-dlp, customtkinter, Pillow
Optional:     openai-whisper (transcription)
"""

import sys, os, json, threading, time, webbrowser, subprocess, re, uuid, queue
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, List
import tkinter as tk
from tkinter import filedialog, messagebox

# ── Suppress console window flash on Windows ─────────────────────────────────
# Passed as creationflags to every subprocess call so FFmpeg, pip, explorer
# etc. never show a black cmd window on screen.
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# ══════════════════════════════════════════════════════════════
# YT-DLP SIDE-LOAD INJECTOR
# Must run BEFORE "import yt_dlp" so the update dir shadows the
# frozen bundle when running as a PyInstaller .exe
# ══════════════════════════════════════════════════════════════

_YTDLP_UPDATE_DIR = Path.home() / ".jba_downloader" / "yt_dlp_pkg"


def _inject_ytdlp_path():
    """
    Prepend the user-writable update directory to sys.path so that
    any yt-dlp installed there overrides the version frozen into the exe.
    Safe to call even when the directory does not yet exist.
    """
    udir = str(_YTDLP_UPDATE_DIR)
    if _YTDLP_UPDATE_DIR.is_dir() and udir not in sys.path:
        sys.path.insert(0, udir)


_inject_ytdlp_path()


# ══════════════════════════════════════════════════════════════
# BOOTSTRAP – auto-install required packages on first run
# (dev / non-frozen only — PyInstaller bundles have everything)
# ══════════════════════════════════════════════════════════════

def _bootstrap():
    if getattr(sys, "frozen", False):
        return  # PyInstaller exe: packages already bundled
    root = tk.Tk();
    root.withdraw()
    missing = []
    for mod, pkg in [("yt_dlp", "yt-dlp"), ("customtkinter", "customtkinter"), ("PIL", "Pillow")]:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        if not messagebox.askyesno("JBA Downloader – First Run",
                                   f"Required packages will be installed:\n  {', '.join(missing)}\n\nContinue?"):
            root.destroy();
            sys.exit(0)
        root.destroy()
        for pkg in missing:
            print(f"Installing {pkg}...")
            if subprocess.call([sys.executable, "-m", "pip", "install", "-q", pkg], creationflags=_NO_WINDOW) != 0:
                tk.Tk().withdraw()
                messagebox.showerror("Install Failed",
                                     f"Could not install {pkg}.\nRun manually: pip install {pkg}")
                sys.exit(1)
        os.execv(sys.executable, [sys.executable] + sys.argv)
    else:
        root.destroy()


_bootstrap()

import yt_dlp
import customtkinter as ctk

# ══════════════════════════════════════════════════════════════
# CONSTANTS & PALETTE
# ══════════════════════════════════════════════════════════════

APP = "JBA Video Downloader"
VER = "1.1.0"
CFG_DIR = Path.home() / ".jba_downloader"
CFG_DIR.mkdir(exist_ok=True)

BG = "#07090F";
SURF = "#0D1120";
CARD = "#111827";
CARD2 = "#161E2E"
BDR = "#1A2236";
BDR2 = "#253050";
BAR = "#0A1E2E"
ACC = "#00C8FF";
ACC2 = "#0090BB";
ACCd = "#032D42"
OK = "#00E676";
WARN = "#FFB300";
ERR = "#FF3D57"
T1 = "#E8F0FF"  # primary text  – titles, values, entry text
T2 = "#B0C2D8"  # secondary UI  – buttons, checkboxes, stat labels
T3 = "#8898B8"  # label text    – "URL", "Save to", section heads
DIM = "#3A4A5E"  # intentionally dim: placeholders, cancelled badge, ghost remove btn
TIP_BG = "#0B1829";
TIP_BD = "#1E3A52"

# ── Palette definitions (dark = default, light = alternate) ──────────────────
DARK_PAL = dict(
    BG="#07090F", SURF="#0D1120", CARD="#111827", CARD2="#161E2E",
    BDR="#1A2236", BDR2="#253050", BAR="#0A1E2E",
    ACC="#00C8FF", ACC2="#0090BB", ACCd="#032D42",
    OK="#00E676", WARN="#FFB300", ERR="#FF3D57",
    T1="#E8F0FF", T2="#C0D0E8", T3="#9AAAC8", DIM="#3A4A5E",
    TIP_BG="#0B1829", TIP_BD="#1E3A52",
)
LIGHT_PAL = dict(
    BG="#EBF0F8", SURF="#DDE4F0", CARD="#FFFFFF", CARD2="#F2F6FC",
    BDR="#C4CEE0", BDR2="#A8B8D0", BAR="#C8D8EC",
    ACC="#0072A0", ACC2="#005580", ACCd="#C8E8F8",
    OK="#007A3D", WARN="#A06000", ERR="#C0002A",
    T1="#0A1428", T2="#1A2A48", T3="#2E4268", DIM="#8898B8",
    TIP_BG="#FFFFFF", TIP_BD="#A8B8D0",
)


def _apply_palette(pal: dict):
    """Write every key in *pal* into the module namespace and refresh SC."""
    g = globals()
    for k, v in pal.items():
        g[k] = v
    # SC must stay in sync with palette colours
    g["SC"] = {
        "pending": g["T2"],
        "downloading": g["ACC"],
        "paused": g["WARN"],
        "completed": g["OK"],
        "error": g["ERR"],
        "cancelled": g["DIM"],
    }


QUALS = [
    ("Best", "bestvideo+bestaudio/best"),
    ("1080p", "bestvideo[height<=1080]+bestaudio/best[height<=1080]"),
    ("720p", "bestvideo[height<=720]+bestaudio/best[height<=720]"),
    ("480p", "bestvideo[height<=480]+bestaudio/best[height<=480]"),
    ("360p", "bestvideo[height<=360]+bestaudio/best[height<=360]"),
    ("MP3", "bestaudio/best"),
]
QMAP = dict(QUALS)
QNAMES = [q[0] for q in QUALS]

DEF_S = {
    "download_dir": str(Path.home() / "Downloads" / "JBA Downloader"),
    "max_concurrent": 3,
    "quality": "Best",
    "as_mp3": False,
    "cookies_file": "",
    "cookies_browser": "",
    "whisper_model_dir": str(Path.home() / ".cache" / "whisper"),
    "theme": "dark",
    "show_preview": True,
    "minimize_to_tray": True,
    "desktop_notifications": True,
    "speed_limit": 0,
    "subfolder_scheme": "none",
    "save_thumbnail": False,
    "embed_metadata": True,
    "proxy": "",  # e.g. http://127.0.0.1:8080 or socks5://127.0.0.1:1080
    "ext_server_enabled": True,  # browser extension HTTP endpoint
    "ext_server_port": 47392,
}

# SC is rebuilt by _apply_palette(); define initial value here
SC = {"pending": T2, "downloading": ACC, "paused": WARN, "completed": OK, "error": ERR, "cancelled": DIM}
SI = {"pending": "◌", "downloading": "↓", "paused": "⏸", "completed": "✓", "error": "✗", "cancelled": "⊘"}

FN = ("Consolas", 12)
FNs = ("Consolas", 11)
FNb = ("Consolas", 13, "bold")
FNhdr = ("Courier New", 16, "bold")


# ══════════════════════════════════════════════════════════════
# TOOLTIP SYSTEM
# ══════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════
# DIALOG BASE MIXIN — removes OS title bar, adds header dragging
# ══════════════════════════════════════════════════════════════

class _JBADialog:
    """
    Mixin for all JBA CTkToplevel dialogs.
    Call  self._init_dialog(header_widget)  at the END of __init__
    (after the window is fully built) to:
      1. Remove the native OS title bar (overrideredirect + wm_attributes)
      2. Make the dialog draggable by its header bar
      3. Centre on screen
    """

    def _init_dialog(self, drag_handle=None):
        """
        Finalise a JBA popup dialog:
          1. Strip the native OS title bar (overrideredirect).
          2. Bring the dialog to the front once at open time.
          3. Make it draggable by its header bar.

        Staying above the parent window is handled by  self.transient(parent)
        which each dialog already calls in its __init__.  transient() is the
        correct OS-level mechanism — it tells the window manager this dialog
        belongs to the parent, so the WM keeps it above without making it
        system-wide topmost.  No wm_attributes("-topmost") needed.
        """
        try:
            self.update_idletasks()
        except Exception:
            pass

        # ── Remove OS title bar ───────────────────────────────────────────────
        for fn in (lambda: self.overrideredirect(True),
                   lambda: self.wm_overrideredirect(True)):
            try:
                fn()
            except Exception:
                pass

        # ── Bring to front once at open time ─────────────────────────────────
        try:
            self.lift()
            self.focus_set()
        except Exception:
            pass

        # ── Auto-detect header bar for dragging ───────────────────────────────
        if drag_handle is None:
            try:
                children = self.winfo_children()
                drag_handle = children[0] if children else None
            except Exception:
                drag_handle = None

        # ── Make dialog draggable by its header ───────────────────────────────
        if drag_handle is not None:
            self._dlg_drag_x = 0
            self._dlg_drag_y = 0

            def _start(e):
                self._dlg_drag_x = e.x_root - self.winfo_x()
                self._dlg_drag_y = e.y_root - self.winfo_y()

            def _drag(e):
                self.geometry(f"+{e.x_root - self._dlg_drag_x}"
                              f"+{e.y_root - self._dlg_drag_y}")

            # Re-lift when user grabs the header — brings it back above
            # the main window if they had clicked back to JBA in between.
            def _relift_on_grab(e):
                try:
                    self.lift()
                    self.focus_set()
                except Exception:
                    pass

            try:
                targets = [drag_handle] + list(drag_handle.winfo_children())
            except Exception:
                targets = [drag_handle]

            for w in targets:
                try:
                    w.bind("<ButtonPress-1>", _start, add="+")
                    w.bind("<ButtonPress-1>", _relift_on_grab, add="+")
                    w.bind("<B1-Motion>", _drag, add="+")
                except Exception:
                    pass


class Tooltip:
    """
    Dark-styled hover tooltip for any tkinter / CTk widget.
    Shows after `delay` ms; auto-hides on cursor leave / click / destroy.
    Flips above widget when near the screen bottom; clamps to right edge.

    Safe to use on any widget — bind() failures are caught silently
    (CTkSegmentedButton raises NotImplementedError on bind; use tip_seg() for those).
    """

    def __init__(self, widget, text: str, delay: int = 420):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._win: Optional[tk.Toplevel] = None
        self._job: Optional[str] = None
        self._bind(widget)

    def _bind(self, widget):
        """Attach events; silently skip if the widget doesn't support bind()."""
        try:
            widget.bind("<Enter>", self._schedule, add="+")
            widget.bind("<Leave>", self._cancel, add="+")
            widget.bind("<Button>", self._cancel, add="+")
            widget.bind("<Destroy>", self._cancel, add="+")
        except (NotImplementedError, tk.TclError):
            pass

    def attach_to(self, widget):
        """Attach this tooltip's events to an additional widget (e.g. a child button)."""
        self._bind(widget)
        return self

    def _schedule(self, _=None):
        self._cancel()
        self._job = self.widget.after(self.delay, self._show)

    def _cancel(self, _=None):
        if self._job:
            try:
                self.widget.after_cancel(self._job)
            except:
                pass
            self._job = None
        if self._win:
            try:
                self._win.destroy()
            except:
                pass
            self._win = None

    def _show(self):
        if self._win:
            return
        try:
            wx = self.widget.winfo_rootx()
            wy = self.widget.winfo_rooty()
            wh = self.widget.winfo_height()
        except:
            return

        self._win = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.configure(bg=TIP_BD)

        outer = tk.Frame(tw, bg=TIP_BD, padx=1, pady=1)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg=TIP_BG)
        inner.pack(fill="both", expand=True)

        # Thin accent line at top of tooltip
        tk.Frame(inner, bg=ACC2, height=1).pack(fill="x")

        tk.Label(inner, text=self.text, bg=TIP_BG, fg=T1,
                 font=("Consolas", 9), padx=10, pady=7,
                 justify="left", wraplength=280).pack()

        tw.update_idletasks()
        sw = tw.winfo_screenwidth()
        sh = tw.winfo_screenheight()
        tw_w = tw.winfo_reqwidth()
        tw_h = tw.winfo_reqheight()

        x = wx + 6
        y = wy + wh + 5
        if y + tw_h > sh - 12:  # flip above widget if near bottom
            y = wy - tw_h - 4
        if x + tw_w > sw - 8:  # clamp left so it stays on screen
            x = sw - tw_w - 8

        tw.wm_geometry(f"+{x}+{y}")


def tip(widget, text: str, delay: int = 420) -> Tooltip:
    """Attach a tooltip to any widget and return it."""
    return Tooltip(widget, text, delay)


def tip_seg(seg_widget, text: str, delay: int = 420) -> Tooltip:
    """
    Attach a tooltip to a CTkSegmentedButton.
    CTkSegmentedButton raises NotImplementedError on .bind(), so we attach
    the tooltip events directly to the underlying CTkButton children instead.
    Falls back gracefully if the internal structure changes in a future CTk version.
    """
    tt = Tooltip(seg_widget, text, delay)  # stores widget ref for positioning
    try:
        # CTkSegmentedButton stores child buttons in ._buttons_dict (values are CTkButton)
        buttons = getattr(seg_widget, "_buttons_dict", {})
        for btn in buttons.values():
            tt.attach_to(btn)
        # Also try the internal frame so leaving gaps between buttons hides the tip
        inner = getattr(seg_widget, "_canvas", None) or getattr(seg_widget, "_frame", None)
        if inner:
            tt.attach_to(inner)
    except Exception:
        pass  # future CTk version with different internals — tooltip just won't show
    return tt


# ══════════════════════════════════════════════════════════════
# PLATFORM FILE / FOLDER HELPERS
# ══════════════════════════════════════════════════════════════

def open_file(filepath: str):
    """Open a file using the OS default application."""
    if not filepath or not os.path.exists(filepath):
        messagebox.showwarning("File Not Found",
                               f"The file could not be located:\n{filepath or '(no path recorded)'}")
        return
    try:
        if sys.platform == "win32":
            os.startfile(filepath)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", filepath], creationflags=_NO_WINDOW)
        else:
            subprocess.Popen(["xdg-open", filepath], creationflags=_NO_WINDOW)
    except Exception as e:
        messagebox.showerror("Cannot Open File", f"Could not open file:\n{e}")


def show_in_folder(filepath: str):
    """Reveal a file in Explorer / Finder / Files."""
    if not filepath:
        messagebox.showwarning("No Path", "No file path recorded for this download.")
        return
    folder = str(Path(filepath).parent)
    try:
        if sys.platform == "win32":
            if os.path.exists(filepath):
                # /select, must be combined with the path in one argument string.
                # explorer is a GUI process — do NOT use CREATE_NO_WINDOW (breaks it).
                # Use shell=True with a fully quoted path to handle spaces correctly.
                import shlex
                safe = filepath.replace("/", "\\")
                subprocess.Popen(f'explorer /select,"{safe}"', shell=True)
            else:
                # File not found — open the parent folder instead
                safe_dir = folder.replace("/", "\\")
                subprocess.Popen(f'explorer "{safe_dir}"', shell=True)
        elif sys.platform == "darwin":
            if os.path.exists(filepath):
                subprocess.Popen(["open", "-R", filepath], creationflags=_NO_WINDOW)
            else:
                subprocess.Popen(["open", folder], creationflags=_NO_WINDOW)
        else:
            subprocess.Popen(["xdg-open", folder], creationflags=_NO_WINDOW)
    except Exception as e:
        messagebox.showerror("Cannot Open Folder", f"Could not open folder:\n{e}")


# ══════════════════════════════════════════════════════════════
# SETTINGS
# ══════════════════════════════════════════════════════════════

def load_settings() -> dict:
    f = CFG_DIR / "settings.json"
    if f.exists():
        try:
            return {**DEF_S, **json.loads(f.read_text())}
        except:
            pass
    return DEF_S.copy()


def save_settings(s: dict):
    (CFG_DIR / "settings.json").write_text(json.dumps(s, indent=2), encoding="utf-8")


# ══════════════════════════════════════════════════════════════
# DESKTOP NOTIFICATIONS
# ══════════════════════════════════════════════════════════════

def _notify(title: str, message: str, icon_path: str = ""):
    """
    Fire a desktop notification (best-effort, never raises).
    Windows: plyer toast → win10toast fallback → silent.
    macOS: osascript.   Linux: notify-send.
    """

    def _run():
        try:
            # Try plyer first (cross-platform, optional dep)
            from plyer import notification as _pn
            _pn.notify(
                app_name=APP, title=title, message=message,
                app_icon=icon_path, timeout=6)
            return
        except Exception:
            pass
        try:
            if sys.platform == "win32":
                from win10toast import ToastNotifier
                ToastNotifier().show_toast(
                    title, message, icon_path=icon_path or None,
                    duration=6, threaded=False)
            elif sys.platform == "darwin":
                subprocess.Popen(["osascript", "-e",
                                  f'display notification "{message}" with title "{title}"'], creationflags=_NO_WINDOW)
            else:
                subprocess.Popen(["notify-send", "-t", "6000", title, message], creationflags=_NO_WINDOW)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


# ══════════════════════════════════════════════════════════════
# SYSTEM TRAY MANAGER
# ══════════════════════════════════════════════════════════════

class TrayManager:
    """
    Manages the system tray icon using pystray (optional dep).
    Gracefully degrades to no-op if pystray/PIL are not available.
    """

    def __init__(self, app, icon_path: str = ""):
        self._app = app
        self._icon_path = icon_path
        self._tray = None
        self._available = False
        self._setup()

    def _setup(self):
        try:
            import pystray
            from PIL import Image as _Img
            self._pystray = pystray
            self._PilImg = _Img
            self._available = True
        except ImportError:
            self._available = False

    def start(self):
        if not self._available: return
        try:
            import pystray
            img = self._icon_image()
            menu = pystray.Menu(
                pystray.MenuItem("Show JBA Downloader", self._show, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit JBA Downloader", self._quit),
            )
            # Use empty string for title to suppress the OS balloon notification
            # that some platforms show when the tray icon first appears.
            self._tray = pystray.Icon("jba", img, "", menu)
            threading.Thread(target=self._tray.run, daemon=True).start()
        except Exception as e:
            print(f"[Tray] Could not start: {e}")
            self._available = False

    def stop(self):
        """Stop the tray icon thread cleanly."""
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None

    def hide_to_tray(self):
        """Withdraw the main window — tray icon remains active."""
        if not self._available: return False
        try:
            self._app.withdraw()
            return True
        except Exception:
            return False

    def _show(self, icon=None, item=None):
        """Restore window from tray — runs on tray thread, scheduled onto Tk thread."""
        try:
            self._app.after(0, self._do_show)
        except Exception:
            pass

    def _do_show(self):
        """Must run on the Tk main thread."""
        try:
            self._app.deiconify()
            self._app.lift()
            self._app.focus_force()
        except Exception:
            pass

    def _quit(self, icon=None, item=None):
        """
        Quit from the tray menu.
        Must stop the tray icon FIRST (it runs in its own thread), then
        schedule a force-quit on the Tk main thread.
        Deliberately does NOT call _on_close() to avoid re-triggering
        the minimize-to-tray logic.
        """
        # Stop tray icon thread (safe to call from tray thread)
        self.stop()
        # Schedule the actual shutdown on the Tk event loop
        try:
            self._app.after(0, self._app._force_quit)
        except Exception:
            # Last-resort: if after() fails, try destroy directly
            try:
                self._app.destroy()
            except Exception:
                pass

    def _icon_image(self):
        """Load icon from file or generate a coloured square fallback."""
        try:
            if self._icon_path and os.path.isfile(self._icon_path):
                img = self._PilImg.open(self._icon_path).resize((64, 64))
                return img
        except Exception:
            pass
        img = self._PilImg.new("RGB", (64, 64), "#00C8FF")
        return img

    def __icon_image(self):
        return self._icon_image()


# ══════════════════════════════════════════════════════════════
# WHISPER FROZEN-EXE ASSET PATH FIX
# ══════════════════════════════════════════════════════════════

def _fix_whisper_frozen_assets():
    """
    When running as a PyInstaller frozen exe, whisper loads its data assets
    (mel_filters.npz, *.tiktoken) using Path(__file__).parent / 'assets'.

    In some PyInstaller builds __file__ for frozen modules resolves to a
    path that doesn't match where the assets were actually extracted
    (e.g. the archive path vs. the real _internal/ directory).

    This function explicitly patches the ASSETS Path constants in the
    whisper sub-modules so they always point to the correct location
    inside sys._MEIPASS, regardless of __file__ resolution quirks.

    Safe to call even when not frozen (no-op) or when whisper is not
    installed (catches ImportError silently).
    """
    if not (getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")):
        return  # Running from source — Python resolves paths correctly

    meipass = sys._MEIPASS
    whisper_assets = os.path.join(meipass, "whisper", "assets")

    if not os.path.isdir(whisper_assets):
        # assets dir not in bundle — collect_data_files('whisper') was missing
        # from the spec.  Log a warning; the error will surface when transcribing.
        print(f"[JBA] WARNING: whisper assets dir not found in bundle: {whisper_assets}")
        print("[JBA] Re-run build.py to rebuild with the corrected spec.")
        return

    try:
        from pathlib import Path as _Path
        import whisper as _whisper

        # Patch the top-level whisper package __file__ so Path(__file__).parent
        # resolves to the real _internal/whisper/ directory.
        _whisper.__file__ = os.path.join(meipass, "whisper", "__init__.py")

        # Patch whisper.audio.ASSETS (used to load mel_filters.npz)
        try:
            import whisper.audio as _waudio
            _waudio.ASSETS = _Path(whisper_assets)
            _waudio.__file__ = os.path.join(meipass, "whisper", "audio.py")
        except Exception:
            pass

        # Patch whisper.tokenizer (loads multilingual.tiktoken, gpt2.tiktoken)
        try:
            import whisper.tokenizer as _wtok
            _wtok.ASSETS = _Path(whisper_assets)
            _wtok.__file__ = os.path.join(meipass, "whisper", "tokenizer.py")
        except Exception:
            pass

    except ImportError:
        pass  # whisper not installed — transcription simply won't be available


PYPI_YTDLP_URL = "https://pypi.org/pypi/yt-dlp/json"
YTDLP_PKG_DIR = _YTDLP_UPDATE_DIR  # alias for clarity


def _get_installed_ytdlp_version() -> str:
    """Return the version string of the currently loaded yt-dlp."""
    try:
        return yt_dlp.version.__version__
    except Exception:
        return "unknown"


def _get_latest_ytdlp_version() -> tuple:
    """
    Query PyPI for the latest yt-dlp release.
    Returns (version_str, wheel_url) or raises on network error.
    """
    import urllib.request, json as _json
    with urllib.request.urlopen(PYPI_YTDLP_URL, timeout=10) as r:
        data = _json.loads(r.read())
    latest = data["info"]["version"]
    # Find the universal wheel (py3-none-any) — pure Python, no compilation needed
    for f in data["releases"].get(latest, []):
        if f["filename"].endswith("-py3-none-any.whl"):
            return latest, f["url"]
    # Fallback: use the URL pattern directly
    wheel_name = f"yt_dlp-{latest}-py3-none-any.whl"
    return latest, f"https://files.pythonhosted.org/packages/py3/{wheel_name[0]}/yt_dlp/{wheel_name}"


def _install_ytdlp_wheel(wheel_url: str, progress_cb=None) -> str:
    """
    Download a yt-dlp .whl (zip) from wheel_url and extract it to YTDLP_PKG_DIR.
    progress_cb(fraction: float) called during download if provided.
    Returns the new version string.
    """
    import urllib.request, zipfile, io, shutil

    YTDLP_PKG_DIR.mkdir(parents=True, exist_ok=True)

    # Download with progress
    with urllib.request.urlopen(wheel_url, timeout=60) as r:
        total = int(r.headers.get("Content-Length", 0))
        chunks = []
        downloaded = 0
        while True:
            chunk = r.read(65536)
            if not chunk: break
            chunks.append(chunk)
            downloaded += len(chunk)
            if total and progress_cb:
                progress_cb(downloaded / total)

    if progress_cb: progress_cb(1.0)
    wheel_bytes = b"".join(chunks)

    # Wipe old yt_dlp installation from the update dir only
    old_pkg = YTDLP_PKG_DIR / "yt_dlp"
    old_dist = list(YTDLP_PKG_DIR.glob("yt_dlp-*.dist-info"))
    if old_pkg.exists(): shutil.rmtree(old_pkg)
    for d in old_dist:
        if d.is_dir():
            shutil.rmtree(d)
        elif d.is_file():
            d.unlink()

    # Extract wheel (it's a zip)
    with zipfile.ZipFile(io.BytesIO(wheel_bytes)) as zf:
        # Only extract yt_dlp/ package and its dist-info — nothing else
        for member in zf.namelist():
            if member.startswith("yt_dlp/") or "yt_dlp-" in member:
                zf.extract(member, YTDLP_PKG_DIR)

    # Inject the new path so the running process picks it up immediately
    udir = str(YTDLP_PKG_DIR)
    if udir not in sys.path:
        sys.path.insert(0, udir)

    # Force reimport so the rest of the app gets the new version this session
    import importlib
    for mod in list(sys.modules.keys()):
        if mod == "yt_dlp" or mod.startswith("yt_dlp."):
            sys.modules.pop(mod, None)
    import yt_dlp as _new_ydl  # noqa: F401

    return _get_installed_ytdlp_version()


class YtdlpUpdater:
    """
    Manages background version checking and in-place updating of yt-dlp.

    Works in both dev (pip) and frozen (PyInstaller exe) modes.
    Updates are written to ~/.jba_downloader/yt_dlp_pkg/ which is always
    prepended to sys.path before import, so the installed exe never needs
    to be recompiled to pick up a new yt-dlp version.
    """

    def __init__(self):
        self.current_version = _get_installed_ytdlp_version()
        self.latest_version = ""
        self.latest_wheel_url = ""
        self.state = "idle"  # idle | checking | up_to_date | update_available | updating | updated | error
        self.error_msg = ""
        self._listeners: list = []

    def on_change(self, cb):
        """Register a callback fired whenever state changes (called from bg thread)."""
        self._listeners.append(cb);
        return self

    def _notify(self):
        for cb in self._listeners:
            try:
                cb()
            except Exception:
                pass

    def check_async(self):
        """Background thread: check PyPI for the latest version."""
        if self.state in ("checking", "updating"): return
        self.state = "checking";
        self._notify()
        threading.Thread(target=self._check, daemon=True).start()

    def _check(self):
        try:
            latest, url = _get_latest_ytdlp_version()
            self.latest_version = latest
            self.latest_wheel_url = url
            if latest == self.current_version:
                self.state = "up_to_date"
            else:
                self.state = "update_available"
        except Exception as e:
            self.state = "error"
            self.error_msg = str(e)
        self._notify()

    def update_async(self, progress_cb=None):
        """Background thread: download and install the latest wheel."""
        if self.state != "update_available": return
        self.state = "updating";
        self._notify()
        threading.Thread(target=self._update, args=(progress_cb,), daemon=True).start()

    def _update(self, progress_cb):
        try:
            new_ver = _install_ytdlp_wheel(self.latest_wheel_url, progress_cb)
            self.current_version = new_ver
            self.state = "updated"
        except Exception as e:
            self.state = "error"
            self.error_msg = str(e)
        self._notify()


# ══════════════════════════════════════════════════════════════
# WHISPER MODEL HELPERS
# ══════════════════════════════════════════════════════════════

# Canonical filename for each model name (matches what whisper saves)
WHISPER_MODEL_FILES = {
    "tiny": "tiny.pt",
    "base": "base.pt",
    "small": "small.pt",
    "medium": "medium.pt",
    "large": "large.pt",
}

# Approximate download sizes shown to the user
WHISPER_MODEL_SIZES = {
    "tiny": "~39 MB",
    "base": "~74 MB",
    "small": "~244 MB",
    "medium": "~769 MB",
    "large": "~1.5 GB",
}


def get_whisper_model_dir(settings: dict) -> str:
    """
    Return the directory where Whisper model weights should be stored/loaded from.

    Resolution order (first match wins):
      1. PyInstaller bundle  — <_MEIPASS>/whisper_models/  (only when frozen)
      2. User-configured dir — settings["whisper_model_dir"]
      3. Default cache       — ~/.cache/whisper
    """
    # 1 — Frozen PyInstaller bundle: check _MEIPASS/whisper_models/
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = os.path.join(sys._MEIPASS, "whisper_models")
        if os.path.isdir(bundled):
            return bundled

    # 2 — User-configured directory
    cfg = settings.get("whisper_model_dir", "").strip()
    if cfg:
        return cfg

    # 3 — Whisper default cache
    return str(Path.home() / ".cache" / "whisper")


def get_whisper_model_status(model_dir: str) -> dict:
    """
    Return a dict {model_name: (exists:bool, size_str:str)} for all known models.
    size_str is the actual file size if it exists, else the expected download size.
    """
    result = {}
    for name, fname in WHISPER_MODEL_FILES.items():
        fp = os.path.join(model_dir, fname)
        if os.path.isfile(fp):
            mb = os.path.getsize(fp) / (1024 * 1024)
            size_str = f"{mb:.0f} MB" if mb < 1024 else f"{mb / 1024:.1f} GB"
            result[name] = (True, size_str)
        else:
            result[name] = (False, WHISPER_MODEL_SIZES[name])
    return result


# ══════════════════════════════════════════════════════════════
# ERROR CLASSIFIER
# ══════════════════════════════════════════════════════════════

def classify_error(msg: str) -> tuple:
    """
    Returns (short_label, category) for common yt-dlp errors.
    category drives card colour and action hints.
    """
    m = msg.lower()
    # YouTube bot / cookie wall
    if ("sign in to confirm" in m or "not a bot" in m
            or ("cookies" in m and "youtube" in m)
            or "cookiefile" in m):
        return ("YouTube bot-check — add cookies in ⚙ Settings", "bot")
    # Age restriction
    if "age" in m and ("restrict" in m or "confirm" in m or "gate" in m):
        return ("Age-restricted video — add cookies in ⚙ Settings", "age")
    # Private / deleted
    if "private video" in m:
        return ("Private video — not publicly accessible", "access")
    if "video unavailable" in m or "has been removed" in m:
        return ("Video unavailable or removed", "access")
    # Geographic
    if "not available in your country" in m or "geo" in m and "block" in m:
        return ("Geo-blocked — not available in your region", "geo")
    # Network / connection
    if ("network" in m or "connection" in m or "timeout" in m
            or "10054" in msg or "10060" in msg or "forcibly closed" in m
            or "remote host" in m):
        return ("Network error — check connection and retry (↺)", "network")
    if "416" in msg or "requested range not satisfiable" in m:
        return ("Resume failed (HTTP 416) — JBA retried fresh automatically", "network")
    # FFmpeg missing
    if "ffmpeg" in m and ("not found" in m or "install" in m or "missing" in m):
        return ("FFmpeg not found — install it and add to PATH", "ffmpeg")
    # Format unavailable
    if "requested format" in m or ("format" in m and "not available" in m):
        return ("Requested quality not available — try a lower quality", "format")
    # Generic truncated fallback
    short = msg.replace("ERROR: ", "").replace("[youtube] ", "")
    return (short[:90], "unknown")


# ══════════════════════════════════════════════════════════════
# DATA MODEL
# ══════════════════════════════════════════════════════════════

class DLItem:
    def __init__(self, url, title="", quality="Best", as_mp3=False,
                 save_dir="", iid=None, playlist_id=None, plidx=0,
                 subtitles=False, sub_lang="en", sub_embed=True, sub_format="srt",
                 clip_start="", clip_end="",
                 scheduled_time="",
                 save_thumbnail=False, embed_metadata=True,
                 group_title="",  # playlist/chapter-set title for auto-subfolder
                 chapter_num=0):  # chapter number (1-based) for filename prefix
        self.id = iid or str(uuid.uuid4())[:8]
        self.url = url
        self.title = title or url
        self.quality = quality
        self.as_mp3 = as_mp3
        self.save_dir = save_dir
        self.playlist_id = playlist_id
        self.plidx = plidx
        self.subtitles = subtitles
        self.sub_lang = sub_lang
        self.sub_embed = sub_embed
        self.sub_format = sub_format
        self.clip_start = clip_start
        self.clip_end = clip_end
        self.scheduled_time = scheduled_time
        self.save_thumbnail = save_thumbnail
        self.embed_metadata = embed_metadata
        self.group_title = group_title
        self.chapter_num = chapter_num  # >0 → prefix filename with "{num:02d} — "
        self.status = "pending"
        self.progress = 0.0
        self.speed = ""
        self.eta = ""
        self.error_msg = ""
        self.filepath = ""
        self.created = datetime.now().isoformat()
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_ui_push: float = 0.0

    def to_dict(self):
        return dict(id=self.id, url=self.url, title=self.title, quality=self.quality,
                    as_mp3=self.as_mp3, save_dir=self.save_dir, playlist_id=self.playlist_id,
                    plidx=self.plidx, status=self.status, progress=self.progress,
                    error_msg=self.error_msg, filepath=self.filepath, created=self.created,
                    subtitles=self.subtitles, sub_lang=self.sub_lang,
                    sub_embed=self.sub_embed, sub_format=self.sub_format,
                    clip_start=self.clip_start, clip_end=self.clip_end,
                    scheduled_time=self.scheduled_time,
                    save_thumbnail=self.save_thumbnail, embed_metadata=self.embed_metadata,
                    group_title=self.group_title, chapter_num=self.chapter_num)

    @classmethod
    def from_dict(cls, d):
        it = cls(url=d["url"], title=d.get("title", ""), quality=d.get("quality", "Best"),
                 as_mp3=d.get("as_mp3", False), save_dir=d.get("save_dir", ""),
                 iid=d.get("id"), playlist_id=d.get("playlist_id"), plidx=d.get("plidx", 0),
                 subtitles=d.get("subtitles", False), sub_lang=d.get("sub_lang", "en"),
                 sub_embed=d.get("sub_embed", True), sub_format=d.get("sub_format", "srt"),
                 clip_start=d.get("clip_start", ""), clip_end=d.get("clip_end", ""),
                 scheduled_time=d.get("scheduled_time", ""),
                 save_thumbnail=d.get("save_thumbnail", False),
                 embed_metadata=d.get("embed_metadata", True),
                 group_title=d.get("group_title", ""),
                 chapter_num=d.get("chapter_num", 0))
        it.status = d.get("status", "pending")
        it.progress = d.get("progress", 0.0)
        it.error_msg = d.get("error_msg", "")
        it.filepath = d.get("filepath", "")
        it.created = d.get("created", datetime.now().isoformat())
        if it.status in ("downloading", "paused"): it.status = "pending"; it.progress = 0
        return it


class PLGroup:
    def __init__(self, pid, title, url):
        self.id = pid;
        self.title = title;
        self.url = url
        self.items: List[DLItem] = [];
        self.collapsed = False

    @property
    def total(self):     return len(self.items)

    @property
    def completed(self): return sum(1 for i in self.items if i.status == "completed")

    @property
    def errors(self):    return sum(1 for i in self.items if i.status == "error")

    @property
    def active(self):    return sum(1 for i in self.items if i.status in ("downloading", "pending"))

    @property
    def progress(self):
        return (sum(i.progress for i in self.items) / len(self.items)) if self.items else 0.0

    def to_dict(self):
        return dict(id=self.id, title=self.title, url=self.url, collapsed=self.collapsed)


# ══════════════════════════════════════════════════════════════
# DOWNLOAD ENGINE
# ══════════════════════════════════════════════════════════════

class Engine:
    def __init__(self, on_update, on_title, on_complete, on_error, settings: dict,
                 mgr=None):
        self.on_update = on_update;
        self.on_title = on_title
        self.on_complete = on_complete;
        self.on_error = on_error
        self.settings = settings
        self._mgr = mgr  # reference to Manager for shared video cache

    def _cookie_opts(self) -> dict:
        """Return yt-dlp base options: cookies + proxy."""
        opts = {}
        cf = self.settings.get("cookies_file", "").strip()
        cb = self.settings.get("cookies_browser", "").strip()
        if cf and os.path.isfile(cf):
            opts["cookiefile"] = cf
        elif cb:
            opts["cookiesfrombrowser"] = (cb,)
        proxy = self.settings.get("proxy", "").strip()
        if proxy:
            opts["proxy"] = proxy
        return opts

    def _fmt(self, it: DLItem) -> str:
        if it.as_mp3 or it.quality == "MP3": return "bestaudio/best"
        return QMAP.get(it.quality, "bestvideo+bestaudio/best")

    def fetch_info(self, url: str) -> Optional[dict]:
        try:
            base = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist"}
            base.update(self._cookie_opts())
            with yt_dlp.YoutubeDL(base) as ydl:
                return ydl.extract_info(url, download=False)
        except:
            return None

    def fetch_full_info(self, url: str) -> Optional[dict]:
        """
        Full metadata fetch — no extract_flat, so chapters, thumbnails,
        and all fields are populated.  Slower than fetch_info; only used
        when the user explicitly requests chapter-based download.
        """
        try:
            base = {"quiet": True, "no_warnings": True}
            base.update(self._cookie_opts())
            with yt_dlp.YoutubeDL(base) as ydl:
                return ydl.extract_info(url, download=False)
        except:
            return None

    def _subfolder_path(self, it: DLItem, base_dir: str) -> str:
        """Apply the configured subfolder scheme to produce the actual save directory."""
        scheme = self.settings.get("subfolder_scheme", "none")
        if scheme == "none":
            return base_dir
        sub = ""
        if scheme == "site":
            import urllib.parse as _up
            host = _up.urlparse(it.url).hostname or ""
            sub = host.replace("www.", "").split(".")[0].capitalize()
        elif scheme == "channel":
            sub = re.sub(r'[\\/:*?"<>|]', '_',
                         it.title.split(" - ")[0][:40] if " - " in it.title else "")
        elif scheme == "date":
            sub = datetime.now().strftime("%Y-%m-%d")
        elif scheme == "type":
            sub = "Audio" if (it.as_mp3 or it.quality == "MP3") else "Video"
        return os.path.join(base_dir, sub) if sub else base_dir

    def run(self, it: DLItem):
        it._cancel.clear();
        it._pause.clear()

        # ── Scheduled delay ────────────────────────────────────────────────────
        if it.scheduled_time:
            try:
                target = datetime.fromisoformat(it.scheduled_time)
                while datetime.now() < target:
                    if it._cancel.is_set(): return
                    it.eta = (target - datetime.now()).strftime("%H:%M:%S") \
                        if hasattr(target - datetime.now(), "strftime") else ""
                    time.sleep(5)
            except Exception:
                pass

        base_dir = it.save_dir or str(Path.home() / "Downloads")
        save_dir = self._subfolder_path(it, base_dir)

        # ── Auto-subfolder for playlists and chapter downloads ─────────────────
        # If group_title is set, nest files inside  base_dir/<GroupTitle>/
        # This keeps each playlist and each chapter-set in its own folder.
        if it.group_title:
            safe = re.sub(r'[\\/:*?"<>|]', '_', it.group_title).strip()[:100]
            if safe:
                save_dir = os.path.join(save_dir, safe)

        Path(save_dir).mkdir(parents=True, exist_ok=True)

        # Chapter/clip downloads:
        # download_sections in the yt-dlp Python API does NOT reliably cut video —
        # it requires specific postprocessor ordering and often downloads the full file.
        # Reliable approach: download normally, then cut with FFmpeg directly.
        # We add FFmpegMetadata normally (no conflict since cut happens after).
        is_clip = bool(it.clip_start or it.clip_end)

        pp = []
        as_audio = it.as_mp3 or it.quality == "MP3"
        if as_audio:
            pp.append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"})
            if it.embed_metadata:
                pp.append({"key": "FFmpegMetadata", "add_metadata": True})
            if it.save_thumbnail:
                pp.append({"key": "EmbedThumbnail"})
        else:
            if it.embed_metadata:
                pp.append({"key": "FFmpegMetadata", "add_metadata": True})
            if it.subtitles and it.sub_embed:
                pp.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})

        _hook_filename: list = [""]

        def hook(d):
            if it._cancel.is_set(): raise yt_dlp.utils.DownloadError("Cancelled by user")
            while it._pause.is_set():
                if it._cancel.is_set(): raise yt_dlp.utils.DownloadError("Cancelled by user")
                time.sleep(0.2)
            if d["status"] == "downloading":
                tb = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                pct = (d.get("downloaded_bytes", 0) / tb * 100) if tb else 0
                it.progress = pct
                it.speed = d.get("_speed_str", "").strip()
                it.eta = d.get("_eta_str", "").strip()
                now = time.monotonic()
                if now - it._last_ui_push >= 0.30:
                    it._last_ui_push = now
                    self.on_update(it.id)
            elif d["status"] == "finished":
                fname = d.get("filename", "") or d.get("info_dict", {}).get("filename", "")
                if fname:
                    _hook_filename[0] = os.path.abspath(fname)
                it.progress = 100;
                it.speed = "";
                it.eta = ""
                self.on_update(it.id)

        opts = {
            "format": self._fmt(it),
            "progress_hooks": [hook],
            "quiet": True,
            "no_warnings": True,
            "continuedl": True,
            "postprocessors": pp,
        }

        # For clip/chapter downloads, the full video is downloaded first, then FFmpeg
        # cuts the chapter. Use the video's own title as filename during download;
        # _cut_clip will rename it to the numbered chapter name after cutting.
        opts["outtmpl"] = os.path.join(save_dir, "%(title)s.%(ext)s")

        # Speed limit
        limit_kbs = int(self.settings.get("speed_limit", 0) or 0)
        if limit_kbs > 0:
            opts["ratelimit"] = limit_kbs * 1024

        # Thumbnail file
        if it.save_thumbnail:
            opts["writethumbnail"] = True

        # Subtitles
        if it.subtitles:
            opts["writesubtitles"] = True
            opts["writeautomaticsub"] = True
            opts["subtitleslangs"] = [it.sub_lang] if it.sub_lang != "all" else ["all"]
            opts["subtitlesformat"] = it.sub_format
            if not it.sub_embed:
                opts["embedsubtitles"] = False

        # Clip / time-range — do NOT use download_sections here.
        # We will cut with FFmpeg directly after the full download completes.
        # (download_sections in the Python API is unreliable — it ignores outtmpl
        #  and often downloads the entire file anyway.)

        opts.update(self._cookie_opts())

        # ─────────────────────────────────────────────────────────────────────
        # CHAPTER / CLIP DOWNLOAD — shared full-video cache
        # ─────────────────────────────────────────────────────────────────────
        # Problem: 30 chapters from the same video × 3 concurrent = up to 30
        # full-video downloads in parallel. Insane bandwidth + disk waste.
        #
        # Solution: The first chapter to run downloads the full video and stores
        # the file path in _mgr._video_cache[url]. Every other chapter for that
        # URL waits on a threading.Event, then skips straight to FFmpeg cutting.
        # The shared file is deleted only after ALL chapters have been cut.
        if is_clip and self._mgr is not None:
            cache = self._mgr._video_cache
            cache_lk = self._mgr._video_cache_lock
            url_key = it.url

            with cache_lk:
                entry = cache.get(url_key)
                if entry is None:
                    # We are the first chapter — claim the download slot
                    ev = threading.Event()
                    cache[url_key] = {"state": "downloading", "event": ev,
                                      "path": None, "waiters": 1}
                    must_download = True
                elif entry["state"] == "downloading":
                    # Another chapter already started the download — wait for it
                    entry["waiters"] += 1
                    must_download = False
                    ev = entry["event"]
                else:
                    # "ready" — full video already on disk, go straight to cut
                    must_download = False
                    ev = None
                    entry["waiters"] += 1

            if must_download:
                # ── Download the full video ───────────────────────────────────
                full_fp = None
                try:
                    fp_box = [None]
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(it.url, download=True)
                        if not it._cancel.is_set() and info:
                            title = info.get("title", "")
                            if title and it.title == it.url:
                                self.on_title(it.id, title)
                            fp_box[0] = self._resolve_filepath(
                                info, ydl, save_dir, _hook_filename[0], as_mp3=as_audio)
                    full_fp = fp_box[0]
                    with cache_lk:
                        if full_fp and os.path.isfile(full_fp):
                            cache[url_key]["state"] = "ready"
                            cache[url_key]["path"] = full_fp
                        else:
                            cache.pop(url_key, None)
                except Exception as exc:
                    with cache_lk:
                        cache.pop(url_key, None)
                    raise
                finally:
                    ev.set()  # wake up all waiting chapters

                # Cut our own chapter
                if full_fp and os.path.isfile(full_fp) and not it._cancel.is_set():
                    cut_fp = self._cut_clip(full_fp, it, save_dir,
                                            keep_src=self._has_waiting_chapters(cache, cache_lk, url_key))
                    with cache_lk:
                        entry2 = cache.get(url_key)
                        if entry2:
                            entry2["waiters"] = max(0, entry2["waiters"] - 1)
                            if entry2["waiters"] == 0:
                                cache.pop(url_key, None)
                                try:
                                    os.remove(full_fp)
                                except OSError:
                                    pass
                    self.on_complete(it.id, cut_fp)
                return

            else:
                # ── Wait for the shared download, then cut ────────────────────
                if ev:
                    ev.wait()  # block until the downloading chapter finishes
                with cache_lk:
                    entry = cache.get(url_key)
                full_fp = entry["path"] if (entry and entry.get("state") == "ready") else None

                if not full_fp or not os.path.isfile(full_fp):
                    self.on_error(it.id, "Shared video unavailable — retry this chapter.")
                    return
                if it._cancel.is_set():
                    return

                cut_fp = self._cut_clip(full_fp, it, save_dir,
                                        keep_src=self._has_waiting_chapters(cache, cache_lk, url_key))
                with cache_lk:
                    entry = cache.get(url_key)
                    if entry:
                        entry["waiters"] = max(0, entry["waiters"] - 1)
                        if entry["waiters"] == 0:
                            cache.pop(url_key, None)
                            try:
                                os.remove(full_fp)
                            except OSError:
                                pass
                self.on_complete(it.id, cut_fp)
                return

        # ─────────────────────────────────────────────────────────────────────
        # NORMAL (non-clip) DOWNLOAD
        # ─────────────────────────────────────────────────────────────────────
        def _ydl_download(resume: bool):
            run_opts = dict(opts)
            if not resume:
                run_opts["continuedl"] = False
                try:
                    for fn in os.listdir(save_dir):
                        if fn.endswith(".part") or fn.endswith(".ytdl"):
                            try:
                                os.remove(os.path.join(save_dir, fn))
                            except OSError:
                                pass
                except OSError:
                    pass
            fp_box = [None]
            with yt_dlp.YoutubeDL(run_opts) as ydl:
                info = ydl.extract_info(it.url, download=True)
                if not it._cancel.is_set() and info:
                    title = info.get("title", "")
                    if title and it.title == it.url:
                        self.on_title(it.id, title)
                    fp_box[0] = self._resolve_filepath(
                        info, ydl, save_dir, _hook_filename[0], as_mp3=as_audio)
            return fp_box[0]

        try:
            fp = _ydl_download(resume=True)
            if fp is not None and not it._cancel.is_set():
                self.on_complete(it.id, fp)
        except yt_dlp.utils.DownloadError as e:
            err = str(e)
            if "Cancelled" in err:
                return
            if "416" in err or "Requested Range Not Satisfiable" in err.replace(" ", ""):
                it.progress = 0;
                it.speed = "";
                it.eta = ""
                self.on_update(it.id)
                try:
                    fp = _ydl_download(resume=False)
                    if fp is not None and not it._cancel.is_set():
                        self.on_complete(it.id, fp)
                except yt_dlp.utils.DownloadError as e2:
                    if "Cancelled" not in str(e2): self.on_error(it.id, str(e2))
                except Exception as e2:
                    self.on_error(it.id, str(e2))
            else:
                self.on_error(it.id, err)
        except Exception as e:
            self.on_error(it.id, str(e))

    @staticmethod
    def _has_waiting_chapters(cache, cache_lk, url_key) -> bool:
        """Return True if other chapters are still waiting on this video."""
        with cache_lk:
            entry = cache.get(url_key)
            return bool(entry and entry.get("waiters", 0) > 1)

    @staticmethod
    def _cut_clip(src_fp: str, it: "DLItem", save_dir: str,
                  keep_src: bool = False) -> str:
        """
        Cut a chapter/clip from the full downloaded video using FFmpeg directly.
        Returns the path of the cut file (renamed to numbered chapter name).
        Falls back to returning src_fp unchanged if FFmpeg is unavailable.

        Uses -ss (seek) + -to (end) with -c copy (stream copy — lossless, instant).
        """
        ext = os.path.splitext(src_fp)[1]
        num = it.chapter_num

        # Build chapter filename: "01 — Chapter Title.mp4"
        ch_name = it.title
        base = it.group_title
        if base and ch_name.startswith(base):
            ch_name = ch_name[len(base):].lstrip(" —–-").strip()
        if not ch_name:
            ch_name = it.title
        safe_ch = re.sub(r'[\\/:*?"<>|]', '_', ch_name).strip()[:120]
        prefix = f"{num:02d} — " if num > 0 else ""
        final_name = f"{prefix}{safe_ch}{ext}"
        final_path = os.path.join(save_dir, final_name)

        # Build FFmpeg command: seek to start, copy until end timestamp
        start = it.clip_start or "0"
        end = it.clip_end

        cmd = ["ffmpeg", "-y",
               "-ss", str(start),
               "-i", src_fp]
        if end and end != "inf":
            # -to is relative to the -ss position when -ss is before -i
            # Use absolute end time: end - start duration
            try:
                duration = float(end) - float(start)
                cmd += ["-t", str(duration)]
            except (ValueError, TypeError):
                cmd += ["-to", str(end)]
        cmd += ["-c", "copy",  # stream copy — no re-encode, lossless
                "-avoid_negative_ts", "make_zero",
                final_path]

        result = subprocess.run(cmd, capture_output=True,
                                creationflags=_NO_WINDOW)
        if result.returncode == 0 and os.path.isfile(final_path):
            # Remove the full-video source only if no other chapters still need it
            if not keep_src:
                try:
                    os.remove(src_fp)
                except OSError:
                    pass
            return final_path
        else:
            # FFmpeg failed — rename original to chapter name without cutting
            try:
                if os.path.exists(final_path):
                    os.remove(final_path)
                os.rename(src_fp, final_path)
                return final_path
            except OSError:
                return src_fp

    @staticmethod
    def _resolve_filepath(info: dict, ydl, save_dir: str,
                          hook_filename: str, as_mp3: bool) -> str:
        """
        Determine the actual absolute file path written to disk after
        download + post-processing (merging, MP3 conversion, etc.).

        Resolution order — first candidate that actually exists on disk wins:
          1. info["requested_downloads"][0]["filepath"]  — set after merging
          2. info["requested_downloads"][0]["filename"]  — pre-merge name
          3. hook_filename                               — captured from "finished" hook
          4. ydl.prepare_filename(info)                  — template-based fallback
          5. save_dir scan by title stem                 — last resort

        All relative paths are resolved against save_dir, NOT against CWD,
        because yt-dlp sometimes returns bare filenames without the directory.
        """

        def _to_abs(p: str) -> str:
            """Resolve p absolutely. If p is just a basename, join with save_dir."""
            if not p: return ""
            p = p.strip()
            if os.path.isabs(p):
                return p
            # If the path contains directory separators it's intentionally relative
            if os.sep in p or "/" in p:
                return os.path.abspath(p)
            # Bare filename — resolve against save_dir, not CWD
            return os.path.join(save_dir, p)

        candidates = []

        # 1 & 2 — requested_downloads (populated after format merging)
        for rd in info.get("requested_downloads", []):
            for key in ("filepath", "filename"):
                v = rd.get(key, "")
                if v: candidates.append(_to_abs(v))

        # 3 — hook filename (the raw file before post-processing)
        if hook_filename:
            candidates.append(_to_abs(hook_filename))

        # 4 — prepare_filename (template expansion; may have wrong ext)
        try:
            candidates.append(_to_abs(ydl.prepare_filename(info)))
        except Exception:
            pass

        # For MP3 post-processing: prefer .mp3 variants first, then originals as fallback
        if as_mp3:
            mp3_variants = [os.path.splitext(c)[0] + ".mp3" for c in candidates]
            candidates = mp3_variants + candidates

        # Return the first candidate that actually exists on disk
        for c in candidates:
            if c and os.path.isfile(c):
                return c

        # 5 — Scan save_dir for any file whose stem matches the video title
        title = info.get("title", "")
        if title and os.path.isdir(save_dir):
            safe = re.sub(r'[\\/:*?"<>|]', '_', title)
            exts = ([".mp3"] if as_mp3 else
                    [".mp4", ".mkv", ".webm", ".m4a", ".ogg", ".mp3",
                     ".mov", ".avi", ".flv", ".ts", ".opus", ".aac"])
            # Try the sanitized stem exactly first
            for ext in exts:
                probe = os.path.join(save_dir, safe + ext)
                if os.path.isfile(probe):
                    return probe
            # Broader scan: any media file in save_dir whose name contains the
            # first 40 chars of the title (handles truncation by yt-dlp)
            title_prefix = safe[:40].lower()
            try:
                for fname in os.listdir(save_dir):
                    if fname.lower().startswith(title_prefix):
                        full = os.path.join(save_dir, fname)
                        if os.path.isfile(full):
                            return full
            except OSError:
                pass

        # Last resort: return best non-empty candidate even if it doesn't exist yet
        for c in candidates:
            if c: return c
        return ""


# ══════════════════════════════════════════════════════════════
# DOWNLOAD MANAGER
# ══════════════════════════════════════════════════════════════

class _NullContext:
    """No-op context manager — fallback when no lock is available."""

    def __enter__(self): return self

    def __exit__(self, *_): pass


class Manager:
    def __init__(self, settings: dict, q: queue.Queue, notify_cb=None):
        self.settings = settings;
        self.q = q
        self._notify_cb = notify_cb
        self.items: Dict[str, DLItem] = {}
        self.groups: Dict[str, PLGroup] = {}
        self.order: List[str] = []
        self._active = 0
        self._lock = threading.Lock()  # download scheduler lock
        self._save_lock = threading.Lock()  # serialises all file writes
        self._shutting_down = False  # blocks post-shutdown daemon writes
        # Shared full-video cache for chapter downloads:
        # url → ("downloading", event) while the first chapter is fetching the video
        # url → ("ready", filepath)    once the full video is on disk
        self._video_cache: dict = {}
        self._video_cache_lock = threading.Lock()
        self.engine = Engine(self._upd, self._title, self._done, self._err, settings, mgr=self)

    @property
    def max_c(self):
        return self.settings.get("max_concurrent", 3)

    def find_duplicate(self, url: str) -> "DLItem | None":
        """
        Return an existing DLItem with the same URL if one is in the queue,
        or None if the URL is new.  Strips trailing slashes and query-param
        variations of ?list=... so simple cases are caught automatically.
        Only matches items that are active — completed/cancelled/errored items
        are ignored (re-downloading a finished item is legitimate).
        """
        norm = self._norm_url(url)
        for it in self.items.values():
            if it.status in ("completed", "cancelled", "error"):
                continue  # allow re-download of finished items
            if self._norm_url(it.url) == norm:
                return it
        return None

    @staticmethod
    def _norm_url(url: str) -> str:
        """Normalise a URL for duplicate comparison."""
        import urllib.parse as _up
        try:
            p = _up.urlparse(url.strip().rstrip("/"))
            # For YouTube, only the video ID matters — ignore list/index/t params
            if "youtube.com" in p.netloc or "youtu.be" in p.netloc:
                qs = _up.parse_qs(p.query)
                vid = qs.get("v", [None])[0]
                if vid:
                    return f"youtube:{vid}"
                # youtu.be/VIDEOID
                path = p.path.lstrip("/")
                if path and p.netloc == "youtu.be":
                    return f"youtube:{path.split('/')[0]}"
            return p.netloc.lower() + p.path.rstrip("/").lower()
        except Exception:
            return url.strip().lower()

    def push(self, it: DLItem):
        self.items[it.id] = it;
        self.order.insert(0, it.id)
        self._notify("added", it.id);
        self._sched();
        self._save()

    def push_group(self, grp: PLGroup):
        self.groups[grp.id] = grp
        # Auto-collapse large playlists to keep the UI responsive
        if len(grp.items) > 80:
            grp.collapsed = True
        for it in grp.items:
            self.items[it.id] = it;
            self.order.insert(0, it.id)
        self._notify("group_added", grp.id);
        self._sched();
        self._save()

    def pause(self, iid):
        it = self.items.get(iid)
        if it and it.status == "downloading":
            it._pause.set();
            it.status = "paused"
            self._notify("updated", iid);
            self._save()

    def resume(self, iid):
        it = self.items.get(iid)
        if not it: return
        it._cancel.clear();
        it._pause.clear()
        if it.status in ("paused", "error", "cancelled"): it.status = "pending"
        self._notify("updated", iid);
        self._sched()

    def cancel(self, iid):
        it = self.items.get(iid)
        if it: it._cancel.set(); it._pause.clear(); it.status = "cancelled"
        self._notify("updated", iid);
        self._save()

    def remove(self, iid):
        it = self.items.get(iid)
        if it:
            it._cancel.set()
            del self.items[iid]
            if iid in self.order: self.order.remove(iid)
            self._notify("removed", iid);
            self._save()

    def retry(self, iid):
        it = self.items.get(iid)
        if it:
            it._cancel.clear();
            it._pause.clear()
            it.status = "pending";
            it.progress = 0;
            it.error_msg = ""
            self._notify("updated", iid);
            self._sched()

    def reorder(self, iid: str, before_iid: str):
        """Move iid to just before before_iid in self.order (for drag-to-prioritise)."""
        if iid not in self.order: return
        self.order.remove(iid)
        if before_iid and before_iid in self.order:
            idx = self.order.index(before_iid)
            self.order.insert(idx, iid)
        else:
            self.order.append(iid)
        self._notify("reordered", iid)
        self._save()

    def _sched(self):
        with self._lock:
            for iid in self.order:
                if self._active >= self.max_c: break
                it = self.items.get(iid)
                if it and it.status == "pending": self._start(it)

    def _start(self, it: DLItem):
        self._active += 1;
        it.status = "downloading"
        t = threading.Thread(target=self._run, args=(it,), daemon=True)
        it._thread = t;
        t.start()

    def _run(self, it: DLItem):
        self.engine.run(it)
        with self._lock: self._active = max(0, self._active - 1)
        self._sched()

    def _upd(self, iid):
        # Model (progress/speed/eta) already updated by the hook thread.
        # Just signal the UI to repaint the progress row.
        self._notify("progress", iid)

    def _title(self, iid, title):
        it = self.items.get(iid)
        if it: it.title = title
        self._notify("title", iid)

    def _done(self, iid, fp):
        it = self.items.get(iid)
        if it:
            it.status = "completed";
            it.progress = 100;
            it.filepath = fp
            # Desktop notification (best-effort)
            if self._notify_cb:
                title = it.title[:60] if it.title != it.url else "Download complete"
                fname = os.path.basename(fp) if fp else ""
                self._notify_cb(f"✓ {title}", fname or "File saved successfully.")
            # Persist to all-time history log
            self._append_history(it, fp)
        self._notify("updated", iid);
        self._save()

    def _append_history(self, it: DLItem, fp: str):
        """Append a completed download record to ~/.jba_downloader/history.json."""

        def _w():
            try:
                hfile = CFG_DIR / "history.json"
                hist = []
                if hfile.exists():
                    try:
                        hist = json.loads(hfile.read_text(encoding="utf-8"))
                    except Exception:
                        hist = []
                import urllib.parse as _up
                host = _up.urlparse(it.url).hostname or ""
                site = host.replace("www.", "").split(".")[0].capitalize()
                size = 0
                try:
                    if fp and os.path.isfile(fp):
                        size = os.path.getsize(fp)
                except Exception:
                    pass
                hist.append({
                    "id": it.id,
                    "title": it.title,
                    "url": it.url,
                    "site": site,
                    "quality": it.quality,
                    "as_mp3": it.as_mp3,
                    "filepath": fp,
                    "size": size,
                    "completed": datetime.now().isoformat(),
                })
                # Keep last 2000 entries
                if len(hist) > 2000: hist = hist[-2000:]
                hfile.write_text(json.dumps(hist, indent=2), encoding="utf-8")
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _err(self, iid, msg):
        it = self.items.get(iid)
        if it: it.status = "error"; it.error_msg = msg
        self._notify("updated", iid);
        self._save()

    def _notify(self, ev, iid):
        self.q.put((ev, iid))

    def _save(self):
        """
        Async save — used during normal operation (non-blocking).
        Uses a lock to serialise writes and a shutdown flag to prevent
        stale daemon threads from overwriting the final _save_sync() state.
        """
        if getattr(self, "_shutting_down", False):
            return  # shutdown already saved; do not overwrite

        # Snapshot state now (on caller thread) before spawning worker
        try:
            snapshot = json.dumps({
                "items": {k: v.to_dict() for k, v in self.items.items()},
                "groups": {k: v.to_dict() for k, v in self.groups.items()},
                "order": self.order,
            }, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[JBA] State snapshot error: {e}")
            return

        def _w():
            if getattr(self, "_shutting_down", False):
                return  # shutdown beat us; abort
            lock = getattr(self, "_save_lock", None)
            if lock:
                with lock:
                    if getattr(self, "_shutting_down", False):
                        return
                    try:
                        (CFG_DIR / "state.json").write_text(snapshot, encoding="utf-8")
                    except Exception as e:
                        print(f"[JBA] State save error: {e}")
            else:
                try:
                    (CFG_DIR / "state.json").write_text(snapshot, encoding="utf-8")
                except Exception as e:
                    print(f"[JBA] State save error: {e}")

        threading.Thread(target=_w, daemon=True).start()

    def _save_sync(self):
        """
        Synchronous, exclusive final save — called at shutdown.
        Sets _shutting_down so no subsequent daemon thread can overwrite this.
        """
        lock = getattr(self, "_save_lock", None)
        ctx = lock if lock else _NullContext()
        with ctx:
            self._shutting_down = True  # block all future daemon writes
            try:
                state = {
                    "items": {k: v.to_dict() for k, v in self.items.items()},
                    "groups": {k: v.to_dict() for k, v in self.groups.items()},
                    "order": self.order,
                }
                (CFG_DIR / "state.json").write_text(
                    json.dumps(state, indent=2, ensure_ascii=False),
                    encoding="utf-8")
            except Exception as e:
                print(f"[JBA] Final state save error: {e}")

    def load(self):
        f = CFG_DIR / "state.json"
        if not f.exists(): return
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
            for d in s.get("items", {}).values():
                it = DLItem.from_dict(d);
                self.items[it.id] = it
            for d in s.get("groups", {}).values():
                g = PLGroup(d["id"], d["title"], d["url"])
                g.collapsed = d.get("collapsed", False)
                for it in self.items.values():
                    if it.playlist_id == g.id: g.items.append(it)
                g.items.sort(key=lambda x: x.plidx)
                self.groups[g.id] = g
            saved = s.get("order", [])
            self.order = [o for o in saved if o in self.items]
            for iid in self.items:
                if iid not in self.order: self.order.append(iid)
        except Exception as e:
            print(f"State load error: {e}")


# ══════════════════════════════════════════════════════════════
# TRANSCRIPTION DIALOG
# ══════════════════════════════════════════════════════════════

class TranscribeDialog(_JBADialog, ctk.CTkToplevel):
    """
    Transcription dialog.

    Two modes:
      - Queue mode  : opened from a DLCard (item is a DLItem)
      - Standalone  : opened from the toolbar (item is None)
                      user picks a local file or pastes any URL
    """

    def __init__(self, parent, item: "DLItem | None", settings: dict):
        super().__init__(parent)
        self.item = item  # None in standalone mode
        self.settings = settings
        self.title("Transcribe Audio")
        self.geometry("760x740")
        self.configure(fg_color=SURF)
        self.resizable(True, True)
        self.transient(parent)
        self._whisper_ok = False
        try:
            import whisper; self._whisper_ok = True
        except:
            pass
        # For standalone mode — user-supplied file path or URL
        self._custom_file_var = tk.StringVar()
        self._custom_url_var = tk.StringVar()
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        w, h = 760, 740
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [TranscribeDialog]

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ◈  TRANSCRIBE AUDIO",
                     font=FNhdr, text_color=ACC).pack(side="left", pady=10, padx=16)
        close_btn = ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                                  hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                                  command=self.destroy)
        close_btn.pack(side="right", padx=8)
        tip(close_btn, "Close the transcription dialog")

        body = ctk.CTkScrollableFrame(self, fg_color=SURF, scrollbar_button_color=BDR2)
        body.pack(fill="both", expand=True, padx=16, pady=12)

        # ── Title / source info card ───────────────────────────────────────────
        info_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        info_card.pack(fill="x", pady=(0, 12))
        if self.item:
            ctk.CTkLabel(info_card, text=f"  {self.item.title[:72]}",
                         font=FN, text_color=T1, anchor="w").pack(fill="x", pady=10, padx=12)
        else:
            ctk.CTkLabel(info_card,
                         text="  Standalone transcription — choose a file or URL below",
                         font=FN, text_color=ACC2, anchor="w").pack(fill="x", pady=10, padx=12)

        if not self._whisper_ok:
            self._build_install_prompt(body);
            return

        # ── SOURCE section ─────────────────────────────────────────────────────
        ctk.CTkLabel(body, text="SOURCE", font=("Consolas", 11, "bold"),
                     text_color=T2).pack(anchor="w", pady=(4, 6))

        # Determine which radio options to offer
        _resolved_file = self._resolve_audio_file() if self.item else ""
        self._src = ctk.StringVar(value="file" if _resolved_file else
        ("url" if self.item else "browse"))
        src_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        src_card.pack(fill="x", pady=(0, 10))

        # ── Option A: queue download's file (queue mode only) ──────────────────
        if self.item and _resolved_file:
            opt_a = ctk.CTkFrame(src_card, fg_color="transparent")
            opt_a.pack(fill="x", padx=14, pady=(10, 4))
            rb_a = ctk.CTkRadioButton(opt_a, text="Use downloaded file",
                                      variable=self._src, value="file",
                                      fg_color=ACC, hover_color=ACC2, text_color=T1, font=FN,
                                      command=self._on_src_change)
            rb_a.pack(side="left")
            tip(rb_a, f"Transcribe the file already on disk:\n{_resolved_file}")
            ctk.CTkLabel(opt_a, text=os.path.basename(_resolved_file),
                         font=FNs, text_color=T3, anchor="w").pack(side="left", padx=(10, 0))

        # ── Option B: browse local file (standalone or queue fallback) ─────────
        opt_b = ctk.CTkFrame(src_card, fg_color="transparent")
        opt_b.pack(fill="x", padx=14, pady=4)
        rb_b = ctk.CTkRadioButton(opt_b, text="Browse local file",
                                  variable=self._src, value="browse",
                                  fg_color=ACC, hover_color=ACC2, text_color=T1, font=FN,
                                  command=self._on_src_change)
        rb_b.pack(side="left")
        tip(rb_b, "Pick any audio or video file from your computer.\n"
                  "Supports: MP4, MKV, MP3, WAV, M4A, OGG, WEBM, AVI, MOV…")
        browse_file_btn = ctk.CTkButton(opt_b, text="📂  Choose File",
                                        width=140, height=32, fg_color=BDR2, hover_color=CARD2,
                                        text_color=T1, font=FNs, corner_radius=4,
                                        command=self._browse_file)
        browse_file_btn.pack(side="left", padx=(10, 8))
        tip(browse_file_btn, "Open file picker to select a local audio/video file")
        self._browse_lbl = ctk.CTkLabel(opt_b, text="No file selected",
                                        font=FNs, text_color=T3, anchor="w")
        self._browse_lbl.pack(side="left", fill="x", expand=True)

        # ── Option C: URL (queue download's URL or any URL in standalone mode) ──
        opt_c = ctk.CTkFrame(src_card, fg_color="transparent")
        opt_c.pack(fill="x", padx=14, pady=(4, 10))
        url_label = ("Re-download from URL" if self.item else "Download from URL")
        rb_c = ctk.CTkRadioButton(opt_c, text=url_label,
                                  variable=self._src, value="url",
                                  fg_color=ACC, hover_color=ACC2, text_color=T1, font=FN,
                                  command=self._on_src_change)
        rb_c.pack(side="left")
        tip(rb_c, "Download audio from a web URL (YouTube, Vimeo, etc.) then transcribe.\n"
                  "In queue mode this re-downloads from the original URL.\n"
                  "In standalone mode paste any supported URL.")

        # URL entry row — always shown, pre-filled in queue mode
        url_row = ctk.CTkFrame(src_card, fg_color="transparent")
        url_row.pack(fill="x", padx=36, pady=(0, 10))
        if self.item:
            self._custom_url_var.set(self.item.url)
        self._url_entry = ctk.CTkEntry(url_row, textvariable=self._custom_url_var,
                                       placeholder_text="Paste any video/audio URL here…",
                                       fg_color=CARD2, border_color=BDR2, text_color=T1,
                                       placeholder_text_color=DIM, font=FN, height=36, corner_radius=4)
        self._url_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tip(self._url_entry, "URL for yt-dlp to download audio from.\n"
                             "Supports YouTube, Vimeo, TikTok and 1000+ other sites.")
        paste_btn = ctk.CTkButton(url_row, text="⧉", width=34, height=36,
                                  fg_color=CARD2, hover_color=BDR2, text_color=T2,
                                  font=("Consolas", 14), corner_radius=4,
                                  command=lambda: self._custom_url_var.set(self.clipboard_get()))
        paste_btn.pack(side="left")
        tip(paste_btn, "Paste URL from clipboard")

        # ── Whisper model selector ─────────────────────────────────────────────
        model_dir = get_whisper_model_dir(self.settings)
        status = get_whisper_model_status(model_dir)

        ctk.CTkLabel(body, text="WHISPER MODEL", font=("Consolas", 11, "bold"),
                     text_color=T2).pack(anchor="w", pady=(4, 4))

        dir_bar = ctk.CTkFrame(body, fg_color=CARD, corner_radius=6)
        dir_bar.pack(fill="x", pady=(0, 8))
        dir_inner = ctk.CTkFrame(dir_bar, fg_color="transparent")
        dir_inner.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(dir_inner, text="Models folder:", font=FNs,
                     text_color=T3, anchor="w").pack(side="left")
        ctk.CTkLabel(dir_inner, text=model_dir, font=("Consolas", 10),
                     text_color=T2, anchor="w").pack(side="left", padx=(6, 0))
        open_dir_btn = ctk.CTkButton(dir_inner, text="📁", width=28, height=22,
                                     fg_color="transparent", hover_color=BDR2, text_color=ACC2,
                                     font=("Consolas", 12), corner_radius=3,
                                     command=lambda: show_in_folder(model_dir))
        open_dir_btn.pack(side="right")
        tip(open_dir_btn, f"Open Whisper models folder\n{model_dir}")

        self._model = ctk.StringVar(value="base")
        seg = ctk.CTkSegmentedButton(body, values=list(WHISPER_MODEL_FILES.keys()),
                                     variable=self._model, fg_color=CARD, selected_color=ACCd,
                                     selected_hover_color=ACC2, unselected_color=CARD, text_color=T1, font=FN)
        seg.pack(fill="x", pady=(0, 4))
        tip_seg(seg, "Larger models are more accurate but slower.\n"
                     "✓ = already downloaded  ↓ = will download on first use.")

        badges_row = ctk.CTkFrame(body, fg_color="transparent")
        badges_row.pack(fill="x", pady=(0, 6))
        self._badge_labels: dict = {}
        for name in WHISPER_MODEL_FILES:
            cell = ctk.CTkFrame(badges_row, fg_color="transparent")
            cell.pack(side="left", expand=True, fill="x")
            downloaded, sz = status[name]
            icon = "✓" if downloaded else "↓"
            color = OK if downloaded else DIM
            lbl = ctk.CTkLabel(cell, text=f"{icon} {sz}", font=("Consolas", 9),
                               text_color=color, anchor="center")
            lbl.pack(fill="x")
            self._badge_labels[name] = lbl
            tip(lbl, f"'{name}' — {sz} {'on disk' if downloaded else 'required'}")

        seg.configure(command=self._on_model_select)
        self._on_model_select("base")

        self._minfo = ctk.CTkLabel(body, text="", font=FNs, text_color=T3)
        self._minfo.pack(anchor="w", pady=(0, 10))

        # ── Language ───────────────────────────────────────────────────────────
        ctk.CTkLabel(body, text="LANGUAGE", font=("Consolas", 11, "bold"),
                     text_color=T2).pack(anchor="w", pady=(4, 4))
        self._lang = ctk.CTkComboBox(body,
                                     values=["auto", "en", "es", "fr", "de", "it", "pt", "zh", "ja", "ko", "ar", "hi",
                                             "ru"],
                                     fg_color=CARD, border_color=BDR2, button_color=BDR2,
                                     dropdown_fg_color=CARD2, text_color=T1, font=FN, width=160, height=38)
        self._lang.set("auto");
        self._lang.pack(anchor="w", pady=(0, 14))
        tip(self._lang, "'auto' = Whisper detects the language automatically.")

        # ── Action ─────────────────────────────────────────────────────────────
        self._btn = ctk.CTkButton(body, text="  ◈  START TRANSCRIPTION",
                                  fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                                  corner_radius=6, height=44, border_width=1, border_color=ACC2,
                                  command=self._start)
        self._btn.pack(fill="x", pady=(0, 8))
        tip(self._btn, "Start Whisper transcription on the selected source.")

        self._status_lbl = ctk.CTkLabel(body, text="", font=FNs, text_color=T2)
        self._status_lbl.pack(anchor="w")
        self._pbar = ctk.CTkProgressBar(body, fg_color=BAR, progress_color=ACC, height=6)
        self._pbar.pack(fill="x", pady=6);
        self._pbar.set(0)

        # ── Output ─────────────────────────────────────────────────────────────
        ctk.CTkLabel(body, text="TRANSCRIPTION OUTPUT", font=("Consolas", 11, "bold"),
                     text_color=T2).pack(anchor="w", pady=(10, 4))
        self._result = ctk.CTkTextbox(body, height=200, fg_color=CARD, text_color=T1,
                                      font=FN, border_color=BDR2, border_width=1)
        self._result.pack(fill="both", pady=4)
        self._result.insert("1.0", "Transcription will appear here…")
        self._result.configure(state="disabled")
        tip(self._result, "Transcribed text. Select and copy directly, or use buttons below.")

        act_row = ctk.CTkFrame(body, fg_color="transparent")
        act_row.pack(fill="x", pady=4)
        copy_btn = ctk.CTkButton(act_row, text="⧉  Copy", width=120, height=36,
                                 fg_color=CARD, hover_color=CARD2, text_color=T1, font=FNs,
                                 corner_radius=4, command=self._copy)
        copy_btn.pack(side="left", padx=(0, 8))
        tip(copy_btn, "Copy the entire transcription to clipboard")
        save_btn = ctk.CTkButton(act_row, text="⬇  Save to File", width=140, height=36,
                                 fg_color=CARD, hover_color=CARD2, text_color=T1, font=FNs,
                                 corner_radius=4, command=self._save_file)
        save_btn.pack(side="left")
        tip(save_btn, "Save transcription as a .txt file")

        self._on_src_change()  # set initial enabled state

    def _on_src_change(self):
        """Enable/disable the URL entry based on selected source."""
        src = self._src.get()
        state = "normal" if src == "url" else "disabled"
        try:
            self._url_entry.configure(state=state)
        except Exception:
            pass

    def _browse_file(self):
        """Open file picker for a local audio/video file."""
        fp = filedialog.askopenfilename(
            title="Select audio or video file to transcribe",
            filetypes=[
                ("Audio/Video files",
                 "*.mp4 *.mkv *.webm *.mp3 *.m4a *.wav *.ogg *.flac *.aac "
                 "*.opus *.avi *.mov *.flv *.ts *.wmv"),
                ("All files", "*.*"),
            ])
        if fp:
            self._custom_file_var.set(fp)
            self._src.set("browse")
            self._browse_lbl.configure(
                text=os.path.basename(fp)[:60], text_color=T1)
            self._on_src_change()

    def _on_model_select(self, name: str):
        """Update the detail label and highlight the selected model's badge."""
        detail = {
            "tiny": "~39 MB  ·  Fastest, lower accuracy",
            "base": "~74 MB  ·  Balanced – recommended",
            "small": "~244 MB  ·  Good accuracy",
            "medium": "~769 MB  ·  High accuracy",
            "large": "~1.5 GB  ·  Best quality, slowest",
        }
        if hasattr(self, "_minfo"):
            self._minfo.configure(text=detail.get(name, ""))

    def _build_install_prompt(self, parent):
        fr = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=10)
        fr.pack(fill="x", pady=20, padx=10)
        ctk.CTkLabel(fr, text="OpenAI Whisper is required for transcription.",
                     font=FNb, text_color=T1).pack(pady=(18, 4))
        ctk.CTkLabel(fr, text="Model files range from ~40 MB (tiny) to ~1.5 GB (large).",
                     font=FNs, text_color=T2).pack(pady=(0, 12))
        inst_btn = ctk.CTkButton(fr, text="Install Whisper", fg_color=ACCd,
                                 hover_color=ACC2, text_color=ACC, font=FNhdr, corner_radius=6,
                                 height=40, command=self._install_whisper)
        inst_btn.pack(pady=(0, 18))
        tip(inst_btn, "Run: pip install openai-whisper\nRequires an internet connection.")

    def _install_whisper(self):
        def _run():
            ret = subprocess.call([sys.executable, "-m", "pip", "install", "-q", "openai-whisper"],
                                  creationflags=_NO_WINDOW)
            if ret == 0:
                self._whisper_ok = True
                self.after(0, lambda: [w.destroy() for w in self.winfo_children()])
                self.after(0, self._build)
            else:
                self.after(0, lambda: messagebox.showerror("Error", "Whisper install failed."))

        threading.Thread(target=_run, daemon=True).start()

    def _start(self):
        self._btn.configure(state="disabled", text="  ◈  TRANSCRIBING...")
        src = self._src.get()
        model_name = self._model.get()
        lang = self._lang.get()
        lang = None if lang == "auto" else lang

        def _run():
            _fix_whisper_frozen_assets()
            import whisper
            audio_path = None
            try:
                # ── Source A: queue download's file ───────────────────────────
                if src == "file":
                    audio_path = self._resolve_audio_file()
                    if not audio_path:
                        stored = self.item.filepath if self.item else "(none)"
                        save_dir = self.item.save_dir if self.item else "(none)"
                        raise FileNotFoundError(
                            f"Cannot locate the downloaded file.\n\n"
                            f"Stored path : {stored}\n"
                            f"Save folder : {save_dir}\n\n"
                            f"The file may have been moved or deleted.\n"
                            f"Try 'Browse local file' or 'Download from URL' instead.")

                # ── Source B: user-browsed local file ────────────────────────
                elif src == "browse":
                    fp = self._custom_file_var.get().strip()
                    if not fp:
                        raise ValueError(
                            "No file selected.\nClick '📂 Choose File' to pick a file.")
                    if not os.path.isfile(fp):
                        raise FileNotFoundError(
                            f"File not found:\n{fp}")
                    audio_path = fp

                # ── Source C: download from URL ───────────────────────────────
                else:
                    url = self._custom_url_var.get().strip()
                    if not url:
                        raise ValueError(
                            "No URL provided.\nPaste a video/audio URL in the URL field.")
                    self.after(0, lambda: [
                        self._status_lbl.configure(text="Downloading audio…",
                                                   text_color=T2),
                        self._pbar.set(0.1)])
                    tmp = str(CFG_DIR / "tmp")
                    os.makedirs(tmp, exist_ok=True)
                    opts = {
                        "format": "bestaudio/best",
                        "quiet": True,
                        "outtmpl": os.path.join(tmp, "xcrb_%(id)s.%(ext)s"),
                        "postprocessors": [{"key": "FFmpegExtractAudio",
                                            "preferredcodec": "wav"}],
                    }
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        rds = info.get("requested_downloads", [])
                        fp = (rds[0].get("filepath") or rds[0].get("filename", "")
                              if rds else ydl.prepare_filename(info))
                        fp = os.path.abspath(fp)
                        wav = os.path.splitext(fp)[0] + ".wav"
                        audio_path = wav if os.path.isfile(wav) else fp

                self.after(0, lambda: [
                    self._status_lbl.configure(
                        text=f"Loading {model_name} model…", text_color=T2),
                    self._pbar.set(0.3)])
                model_dir = get_whisper_model_dir(self.settings)
                os.makedirs(model_dir, exist_ok=True)
                model = whisper.load_model(model_name, download_root=model_dir)

                self.after(0, lambda: [
                    self._status_lbl.configure(text="Transcribing…", text_color=T2),
                    self._pbar.set(0.6)])
                kw = {}
                if lang: kw["language"] = lang
                result = model.transcribe(audio_path, **kw)
                text = result["text"].strip()
                self.after(0, lambda: self._show_result(text))

            except Exception as e:
                msg = str(e)
                self.after(0, lambda: [
                    self._status_lbl.configure(
                        text=f"Error: {msg[:140]}", text_color=ERR),
                    self._btn.configure(
                        state="normal", text="  ◈  START TRANSCRIPTION")])

        threading.Thread(target=_run, daemon=True).start()

    def _resolve_audio_file(self) -> str:
        """
        Locate the downloaded file on disk from the stored filepath.
        Returns empty string in standalone mode (no item) or if not found.
        """
        if not self.item: return ""
        stored = (self.item.filepath or "").strip()
        save_dir = (self.item.save_dir or "").strip()

        MEDIA_EXTS = [".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".ogg",
                      ".mov", ".avi", ".flv", ".ts", ".opus", ".aac", ".wav"]

        def _abs(p: str) -> str:
            if not p: return ""
            if os.path.isabs(p): return p
            if save_dir and os.sep not in p and "/" not in p:
                return os.path.join(save_dir, p)
            return os.path.abspath(p)

        if stored:
            full = _abs(stored)
            if os.path.isfile(full):
                return full

        if stored:
            stem = os.path.splitext(_abs(stored))[0]
            for ext in MEDIA_EXTS:
                probe = stem + ext
                if os.path.isfile(probe):
                    return probe

        title = self.item.title or ""
        if title and save_dir and os.path.isdir(save_dir):
            safe = re.sub(r'[\\/:*?"<>|]', '_', title)
            for ext in MEDIA_EXTS:
                probe = os.path.join(save_dir, safe + ext)
                if os.path.isfile(probe):
                    return probe
            title_prefix = safe[:40].lower()
            try:
                matches = []
                for fname in os.listdir(save_dir):
                    if fname.lower().startswith(title_prefix):
                        full = os.path.join(save_dir, fname)
                        if os.path.isfile(full) and os.path.splitext(fname)[1] in MEDIA_EXTS:
                            matches.append(full)
                if matches:
                    matches.sort(key=os.path.getmtime, reverse=True)
                    return matches[0]
            except OSError:
                pass

        return ""

    def _show_result(self, text):
        self._result.configure(state="normal")
        self._result.delete("1.0", "end");
        self._result.insert("1.0", text)
        self._result.configure(state="disabled")
        self._status_lbl.configure(text="✓ Complete", text_color=OK)
        self._pbar.set(1.0)
        self._btn.configure(state="normal", text="  ◈  TRANSCRIBE AGAIN")

    def _copy(self):
        t = self._result.get("1.0", "end").strip()
        self.clipboard_clear();
        self.clipboard_append(t)

    def _save_file(self):
        t = self._result.get("1.0", "end").strip()
        # Derive a sensible default filename
        if self.item:
            default = f"{self.item.title[:40]}_transcript.txt"
        elif self._custom_file_var.get():
            stem = os.path.splitext(os.path.basename(self._custom_file_var.get()))[0]
            default = f"{stem}_transcript.txt"
        else:
            default = "transcript.txt"
        fp = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All", "*.*")],
            initialfile=default)
        if fp: Path(fp).write_text(t, encoding="utf-8")


# ══════════════════════════════════════════════════════════════
# PLAYLIST OPTIONS DIALOG
# ══════════════════════════════════════════════════════════════

class PLDialog(_JBADialog, ctk.CTkToplevel):
    def __init__(self, parent, info: dict, url: str, settings: dict):
        super().__init__(parent)
        self.choice = None
        count = info.get("playlist_count") or len(info.get("entries", []))
        title = info.get("title", "Playlist")
        self.title("Playlist Detected")
        self.geometry("520x280")
        self.configure(fg_color=SURF)
        self.resizable(False, False)
        self.transient(parent);
        self.grab_set()

        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=48)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ☰  PLAYLIST DETECTED",
                     font=FNhdr, text_color=WARN).pack(side="left", padx=16)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=20)
        ctk.CTkLabel(body, text=title[:60], font=FNb, text_color=T1,
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(body, text=f"Contains {count} video(s)",
                     font=FN, text_color=T2, anchor="w").pack(fill="x", pady=(4, 16))

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")

        single_btn = ctk.CTkButton(btn_row, text="Single Video Only",
                                   width=190, height=40, fg_color=CARD, hover_color=CARD2,
                                   text_color=T1, font=FN, corner_radius=6,
                                   border_width=1, border_color=BDR2,
                                   command=lambda: self._pick("single"))
        single_btn.pack(side="left", padx=(0, 12))
        tip(single_btn, "Download only the first video from this playlist URL")

        all_btn = ctk.CTkButton(btn_row, text=f"Download All  ({count})",
                                width=190, height=40, fg_color=ACCd, hover_color=ACC2,
                                text_color=ACC, font=FNhdr, corner_radius=6,
                                border_width=1, border_color=ACC2,
                                command=lambda: self._pick("all"))
        all_btn.pack(side="left")
        tip(all_btn, f"Queue all {count} videos as a grouped playlist download")

        cancel_btn = ctk.CTkButton(body, text="Cancel", fg_color="transparent",
                                   hover_color=CARD, text_color=DIM, font=FNs,
                                   command=lambda: self._pick(None))
        cancel_btn.pack(anchor="w", pady=(12, 0))
        tip(cancel_btn, "Dismiss without adding any downloads")
        self._init_dialog()  # remove OS title bar + enable dragging [PLDialog]

    def _pick(self, v):
        self.choice = v;
        self.grab_release();
        self.destroy()


# ══════════════════════════════════════════════════════════════
# ERROR DETAIL DIALOG
# ══════════════════════════════════════════════════════════════

# Guidance shown for specific error categories
_ERROR_GUIDE = {
    "bot": (
        "YouTube is blocking this download because it looks like automated access.\n\n"
        "Fix options (in order of ease):\n"
        "  1.  In ⚙ Settings → Cookies → select your browser (e.g. Chrome).\n"
        "      JBA will borrow your logged-in YouTube cookies automatically.\n\n"
        "  2.  Export cookies manually from your browser:\n"
        "      • Install the 'Get cookies.txt LOCALLY' browser extension.\n"
        "      • Visit youtube.com while logged in, export the file.\n"
        "      • In ⚙ Settings → Cookies file → Browse to that file.\n\n"
        "  3.  Use a VPN or different network and retry."
    ),
    "age": (
        "YouTube requires you to be signed in and age-verified to watch this video.\n\n"
        "Fix: add your browser cookies in ⚙ Settings → Cookies.\n"
        "Your YouTube account must have completed age verification."
    ),
    "network": (
        "The download was interrupted by a network error.\n\n"
        "• Check your internet connection.\n"
        "• Click ↺ Retry — yt-dlp will resume from the .part file.\n"
        "• If the problem persists, try a lower quality setting."
    ),
    "ffmpeg": (
        "FFmpeg is required for MP3 conversion and some video formats.\n\n"
        "Install instructions:\n"
        "  Windows : Download from https://ffmpeg.org/download.html\n"
        "            Extract and add the 'bin' folder to your system PATH.\n"
        "  macOS   : brew install ffmpeg\n"
        "  Linux   : sudo apt install ffmpeg  (or your package manager)"
    ),
    "format": (
        "The requested quality/format is not available for this video.\n\n"
        "• Select a lower quality (e.g. 720p instead of 1080p).\n"
        "• Use 'Best' to let yt-dlp choose the highest available format."
    ),
    "access": (
        "This video is private, deleted, or otherwise inaccessible.\n\n"
        "• Verify the URL is correct and the video is publicly visible.\n"
        "• If the video requires a login, add cookies in ⚙ Settings."
    ),
    "geo": (
        "This content is geo-restricted and not available in your region.\n\n"
        "• Use a VPN to a region where the content is available.\n"
        "• Some platforms allow cookies-based access — try adding cookies."
    ),
}


class ErrorDetailDialog(_JBADialog, ctk.CTkToplevel):
    """Full error display with category-specific fix guidance."""

    def __init__(self, parent, item: DLItem):
        super().__init__(parent)
        self.item = item
        short, cat = classify_error(item.error_msg)
        self.title("Download Error — Details")
        self.geometry("680x520")
        self.configure(fg_color=SURF)
        self.resizable(True, True)
        self.transient(parent)

        # Header
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=48)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ✗  ERROR DETAILS", font=FNhdr,
                     text_color=ERR).pack(side="left", padx=16)
        cb = ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                           hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                           command=self.destroy)
        cb.pack(side="right", padx=8)
        tip(cb, "Close")

        body = ctk.CTkScrollableFrame(self, fg_color=SURF, scrollbar_button_color=BDR2)
        body.pack(fill="both", expand=True, padx=16, pady=12)

        # Video title
        ctk.CTkLabel(body, text=item.title[:80], font=FNb, text_color=T1,
                     anchor="w").pack(fill="x", pady=(0, 8))

        # Short classified message
        ctk.CTkFrame(body, fg_color=CARD, corner_radius=6).pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(body.winfo_children()[-1], text=f"  {short}",
                     font=FN, text_color=ERR, anchor="w").pack(fill="x", pady=8, padx=8)

        # Fix guidance (if available for this category)
        guide = _ERROR_GUIDE.get(cat)
        if guide:
            ctk.CTkLabel(body, text="HOW TO FIX", font=("Consolas", 10, "bold"),
                         text_color=T3).pack(anchor="w", pady=(4, 4))
            guide_box = ctk.CTkTextbox(body, height=160, fg_color=CARD,
                                       text_color=T1, font=FNs, border_color=BDR2, border_width=1)
            guide_box.pack(fill="x", pady=(0, 10))
            guide_box.insert("1.0", guide);
            guide_box.configure(state="disabled")

        # Raw error
        ctk.CTkLabel(body, text="RAW ERROR LOG", font=("Consolas", 10, "bold"),
                     text_color=T3).pack(anchor="w", pady=(4, 4))
        raw_box = ctk.CTkTextbox(body, height=130, fg_color=CARD,
                                 text_color=T2, font=("Consolas", 9), border_color=BDR2, border_width=1)
        raw_box.pack(fill="both", pady=(0, 8))
        raw_box.insert("1.0", item.error_msg);
        raw_box.configure(state="disabled")

        act = ctk.CTkFrame(body, fg_color="transparent")
        act.pack(fill="x")
        cp = ctk.CTkButton(act, text="⧉  Copy Error", width=120, height=32,
                           fg_color=CARD, hover_color=CARD2, text_color=T1, font=FNs,
                           corner_radius=4, command=lambda: [
                self.clipboard_clear(), self.clipboard_append(item.error_msg)])
        cp.pack(side="left", padx=(0, 8))
        tip(cp, "Copy the full error message to clipboard")

        if cat == "bot":
            sb = ctk.CTkButton(act, text="⚙  Open Settings", width=130, height=32,
                               fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                               corner_radius=4, command=lambda: [self.destroy(),
                                                                 self.master._open_settings_from_error()])
            sb.pack(side="left")
            tip(sb, "Jump straight to the Settings panel to configure cookies")

        self._init_dialog()  # remove OS title bar + enable dragging [ErrorDetailDialog]


# ══════════════════════════════════════════════════════════════
# ICON BUTTON HELPER
# ══════════════════════════════════════════════════════════════

def _ibtn(parent, text: str, cmd, color=T2, w=32, tooltip_text=""):
    b = ctk.CTkButton(parent, text=text, width=w, height=26,
                      fg_color="transparent", hover_color=BDR2, text_color=color,
                      font=("Consolas", 13), corner_radius=4, command=cmd)
    if tooltip_text:
        tip(b, tooltip_text)
    return b


# ══════════════════════════════════════════════════════════════
# DOWNLOAD CARD WIDGET
# ══════════════════════════════════════════════════════════════

class DLCard(ctk.CTkFrame):
    def __init__(self, parent, item: DLItem, mgr: Manager, app, is_sub=False):
        super().__init__(parent, fg_color=CARD, corner_radius=8,
                         border_width=1, border_color=BDR)
        self.item = item;
        self.mgr = mgr;
        self.app = app;
        self.is_sub = is_sub
        self._build()

    def _bind_right_click(self, widget):
        """
        Bind <Button-3> on every widget in this card's tree.
        Uses add="+" so existing bindings (drag, etc.) are not replaced.
        Returning "break" from the handler prevents the event bubbling further.
        """
        try:
            widget.bind("<Button-3>", self._show_context_menu, add="+")
        except Exception:
            pass
        for child in widget.winfo_children():
            self._bind_right_click(child)

    def _build(self):
        it = self.item
        # Bind right-click on the card frame itself
        self.bind("<Button-3>", self._show_context_menu)

        # ── Row 1: drag handle · status icon · title · quality tags · badge ─────
        r1 = ctk.CTkFrame(self, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(7, 2))

        # Drag handle — only pending items can be reordered
        self._drag_lbl = ctk.CTkLabel(r1, text="⠿", width=14,
                                      font=("Consolas", 14), text_color=DIM, cursor="hand2")
        self._drag_lbl.pack(side="left")
        tip(self._drag_lbl, "Drag up/down to reprioritise in the queue\n"
                            "(only affects pending items)")
        self._drag_lbl.bind("<ButtonPress-1>", self._drag_start)
        self._drag_lbl.bind("<B1-Motion>", self._drag_motion)
        self._drag_lbl.bind("<ButtonRelease-1>", self._drag_end)
        self._drag_data = {}  # drag state

        self._ico = ctk.CTkLabel(r1, text=SI[it.status], width=18,
                                 font=("Consolas", 14, "bold"), text_color=SC[it.status])
        self._ico.pack(side="left")
        tip(self._ico, "Download status indicator")

        q_tag = f" [{it.quality}]" if it.quality != "Best" else ""
        mp3_tag = " [MP3]" if it.as_mp3 else ""
        self._title_lbl = ctk.CTkLabel(r1, text=self._shorten(it.title, 52),
                                       font=FN, text_color=T1, anchor="w")
        self._title_lbl.pack(side="left", padx=(6, 0))
        tip(self._title_lbl, f"Title: {it.title}\nURL: {it.url}")

        if q_tag or mp3_tag:
            qlbl = ctk.CTkLabel(r1, text=q_tag + mp3_tag, font=FNs, text_color=ACC2, anchor="w")
            qlbl.pack(side="left", padx=2)
            tip(qlbl, f"Quality: {it.quality}" + (" · MP3 conversion enabled" if it.as_mp3 else ""))

        self._badge = ctk.CTkLabel(r1, text=it.status.upper(), width=90,
                                   font=("Consolas", 9, "bold"), text_color=SC[it.status])
        self._badge.pack(side="right")
        tip(self._badge, "Current download status")

        # ── Row 2: progress bar canvas ────────────────────────────────────────
        self._cnv = tk.Canvas(self, height=5, bg=BAR, highlightthickness=0, bd=0)
        self._cnv.pack(fill="x", padx=10, pady=1)
        self._cnv.bind("<Configure>", lambda e: self._draw_bar())
        tip(self._cnv, "Download progress — filled portion shows % completed")

        # ── Row 3: info text · action buttons ─────────────────────────────────
        self._r3 = ctk.CTkFrame(self, fg_color="transparent")
        self._r3.pack(fill="x", padx=10, pady=(2, 7))

        self._info_lbl = ctk.CTkLabel(self._r3, text=self._info_str(),
                                      font=FNs, text_color=T2, anchor="w")
        self._info_lbl.pack(side="left", fill="x", expand=True)
        self._info_tip = tip(self._info_lbl,
                             "Download speed  ·  estimated time remaining  ·  progress %\n"
                             "Shows filename when complete, error message when failed.")

        self._acts = ctk.CTkFrame(self._r3, fg_color="transparent")
        self._acts.pack(side="right")
        self._last_status = None
        self._fill_actions()
        # Propagate right-click to all children after build is complete
        self.after(0, lambda: self._bind_right_click(self))

    def _fill_actions(self):
        for w in self._acts.winfo_children(): w.destroy()
        it = self.item

        # ── Status-dependent: pause / resume / retry / cancel ─────────────────
        if it.status == "downloading":
            _ibtn(self._acts, "⏸", lambda: self.mgr.pause(it.id), WARN,
                  tooltip_text="Pause download\n"
                               "Partial progress is saved; resume picks up where it left off"
                  ).pack(side="left", padx=1)

        elif it.status in ("paused", "error", "pending", "cancelled"):
            _ibtn(self._acts, "▷", lambda: self.mgr.resume(it.id), OK,
                  tooltip_text="Resume or start this download\n"
                               "yt-dlp resumes from the .part file automatically"
                  ).pack(side="left", padx=1)

        if it.status == "error":
            _ibtn(self._acts, "↺", lambda: self.mgr.retry(it.id), ACC,
                  tooltip_text="Retry this download from the beginning"
                  ).pack(side="left", padx=1)
            _ibtn(self._acts, "ⓘ", self._show_error, ERR, w=28,
                  tooltip_text="View full error details and fix guidance"
                  ).pack(side="left", padx=1)

        if it.status not in ("completed", "cancelled", "error"):
            _ibtn(self._acts, "✕", lambda: self.mgr.cancel(it.id), ERR,
                  tooltip_text="Cancel this download\n"
                               "The partial .part file remains on disk (can free it manually)"
                  ).pack(side="left", padx=1)
        else:
            _ibtn(self._acts, "⊗", self._remove, DIM,
                  tooltip_text="Remove this entry from the list\n"
                               "(the downloaded file on disk is NOT deleted)"
                  ).pack(side="left", padx=1)

        # ── Completed-only: open file + show in folder ─────────────────────────
        if it.status == "completed":
            fname = os.path.basename(it.filepath) if it.filepath else "file"
            folder = str(Path(it.filepath).parent) if it.filepath else "folder"
            _ibtn(self._acts, "▶", lambda: open_file(it.filepath), OK, w=30,
                  tooltip_text=f"Open with default application\n{fname}"
                  ).pack(side="left", padx=1)
            _ibtn(self._acts, "📁", lambda: show_in_folder(it.filepath), ACC2, w=30,
                  tooltip_text=f"Reveal in file manager\n{folder}"
                  ).pack(side="left", padx=1)

        # ── Always visible: copy URL · open browser · transcribe ──────────────
        _ibtn(self._acts, "⧉", self._copy_url, T2,
              tooltip_text="Copy the video URL to clipboard"
              ).pack(side="left", padx=1)

        _ibtn(self._acts, "↗", lambda: webbrowser.open(it.url), T2,
              tooltip_text="Open this URL in your default web browser"
              ).pack(side="left", padx=1)

        _ibtn(self._acts, "◈", self._transcribe, ACC,
              tooltip_text="Transcribe audio with Whisper AI\n"
                           "Works from the downloaded file or directly from the URL"
              ).pack(side="left", padx=1)

        # Re-bind right-click on newly created action buttons
        self._bind_right_click(self._acts)

    # ── Refresh helpers ────────────────────────────────────────────────────────

    def refresh_progress(self):
        """
        Cheap path — called on every "progress" tick.
        Skipped while the user is scrolling to prevent visual glitches.
        """
        if getattr(self.app, "_scroll_pending", False):
            return
        try:
            self._info_lbl.configure(text=self._info_str())
            self._draw_bar()
        except Exception:
            pass

    def refresh(self):
        """
        Full refresh — called only when status or title changes.
        Rebuilds action buttons only if status actually changed.
        """
        if getattr(self.app, "_scroll_pending", False):
            return
        it = self.item
        try:
            self._ico.configure(text=SI[it.status], text_color=SC[it.status])
            self._title_lbl.configure(text=self._shorten(it.title, 52))
            self._badge.configure(text=it.status.upper(), text_color=SC[it.status])
            self._info_lbl.configure(text=self._info_str())
        except Exception:
            pass

        # Update info tooltip text only for error state (string swap, no widget touch)
        if it.status == "error" and it.error_msg:
            self._info_tip.text = (
                    "Full error (hover · click ⓘ for details):\n\n"
                    f"{it.error_msg[:350]}"
                    + (" …" if len(it.error_msg) > 350 else ""))
        else:
            self._info_tip.text = (
                "Download speed  ·  estimated time remaining  ·  progress %\n"
                "Shows filename when complete, error when failed.")

        self._draw_bar()

        border = SC.get(it.status, BDR)
        if it.status not in ("downloading", "error", "completed"): border = BDR
        # Only call configure if color actually changed — avoids needless redraws
        if border != getattr(self, "_last_border", None):
            self._last_border = border
            try:
                self.configure(border_color=border)
            except Exception:
                pass

        # Rebuild action buttons ONLY when the status changes — not on every tick
        if it.status != self._last_status:
            self._last_status = it.status
            self._fill_actions()

    def _draw_bar(self):
        try:
            c = self._cnv
            w = c.winfo_width();
            h = 5
            if w < 4: return  # widget not yet sized — skip silently
            fw = max(0, min(int(w * self.item.progress / 100), w))
            c.delete("all")
            c.configure(bg=BAR)
            if fw > 0:
                clr = SC.get(self.item.status, ACC)
                c.create_rectangle(0, 0, fw, h, fill=clr, outline="")
                if self.item.status == "downloading" and fw < w - 4:
                    c.create_rectangle(max(0, fw - 10), 0, fw, h, fill=ACC, outline="")
        except Exception:
            pass

    def _info_str(self):
        it = self.item
        if it.status == "downloading":
            parts = []
            if it.speed: parts.append(it.speed)
            if it.eta:   parts.append(f"ETA {it.eta}")
            parts.append(f"{it.progress:.1f}%")
            return "   ".join(parts)
        elif it.status == "error":
            short, _ = classify_error(it.error_msg)
            return f"✗  {short}"
        elif it.status == "completed":
            fn = os.path.basename(it.filepath) if it.filepath else ""
            return f"✓  {fn[:60]}"
        elif it.status == "paused":
            return f"Paused  {it.progress:.1f}%"
        return it.status.capitalize()

    def _shorten(self, t, n):
        return (t[:n - 1] + "…") if len(t) > n else t

    def _copy_url(self):
        self.clipboard_clear();
        self.clipboard_append(self.item.url)

    def _remove(self):
        self.mgr.remove(self.item.id)

    def _show_error(self):
        ErrorDetailDialog(self.app, self.item)

    def _transcribe(self):
        TranscribeDialog(self.app, self.item, self.app.settings)

    def _show_context_menu(self, event):
        """Right-click context menu — custom CTk popup, no native menu borders."""
        it = self.item
        root = self.winfo_toplevel()

        # ── Build item list ───────────────────────────────────────────────────
        # Each entry is either ("icon", "Label", callback) or None (separator)
        entries = []

        if it.status == "completed" and it.filepath:
            entries += [
                ("▶", "Open File", lambda: open_file(it.filepath)),
                ("📁", "Show in Folder", lambda: show_in_folder(it.filepath)),
                None,
                ("⚙", "Convert Format…", lambda: ConvertDialog(self.app, it)),
                None,
            ]

        entries += [
            ("⧉", "Copy URL", self._copy_url),
            ("⧉", "Copy Title", lambda: [self.clipboard_clear(),
                                         self.clipboard_append(it.title)]),
            None,
        ]

        if it.status == "downloading":
            entries.append(("⏸", "Pause", lambda: self.mgr.pause(it.id)))
        if it.status in ("paused", "error", "cancelled"):
            entries.append(("▷", "Resume", lambda: self.mgr.resume(it.id)))
        if it.status in ("error", "cancelled", "completed"):
            entries.append(("↺", "Retry", lambda: self.mgr.retry(it.id)))
        if it.status not in ("completed", "cancelled", "error"):
            entries.append(("✕", "Cancel", lambda: self.mgr.cancel(it.id)))
        entries.append(("⊗", "Remove from List", self._remove))
        entries += [None, ("◈", "Transcribe Audio…", self._transcribe)]

        # ── Popup window ──────────────────────────────────────────────────────
        popup = tk.Toplevel(root)
        popup.wm_overrideredirect(True)  # no title bar / window chrome
        popup.configure(bg=CARD2)
        popup.attributes("-topmost", True)

        # Rounded-look outer frame
        outer = ctk.CTkFrame(popup, fg_color=CARD2, corner_radius=10,
                             border_width=1, border_color=BDR2)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        def _close(cb=None):
            try:
                popup.destroy()
            except Exception:
                pass
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        # Click outside closes the popup
        popup.bind("<FocusOut>", lambda e: _close())
        popup.bind("<Escape>", lambda e: _close())

        for entry in entries:
            if entry is None:
                # Thin separator
                sep = ctk.CTkFrame(outer, fg_color=BDR2, height=1, corner_radius=0)
                sep.pack(fill="x", padx=10, pady=2)
                continue

            icon, label, cmd = entry

            row = ctk.CTkFrame(outer, fg_color="transparent", corner_radius=6)
            row.pack(fill="x", padx=6, pady=1)

            # Icon label
            icon_lbl = ctk.CTkLabel(row, text=icon, width=24,
                                    font=("Consolas", 13), text_color=T2, anchor="center")
            icon_lbl.pack(side="left", padx=(6, 2), pady=4)

            # Text label
            text_lbl = ctk.CTkLabel(row, text=label,
                                    font=FN, text_color=T1, anchor="w")
            text_lbl.pack(side="left", fill="x", expand=True,
                          padx=(0, 14), pady=4)

            # Hover + click for the whole row
            def _bind_row(r, ic, tx, callback):
                def _on_enter(e):
                    r.configure(fg_color=ACCd)
                    ic.configure(text_color=ACC)
                    tx.configure(text_color=ACC)

                def _on_leave(e):
                    r.configure(fg_color="transparent")
                    ic.configure(text_color=T2)
                    tx.configure(text_color=T1)

                def _on_click(e):
                    _close(callback)

                for w in (r, ic, tx):
                    w.bind("<Enter>", _on_enter)
                    w.bind("<Leave>", _on_leave)
                    w.bind("<Button-1>", _on_click)

            _bind_row(row, icon_lbl, text_lbl, cmd)

        # ── Position on screen ────────────────────────────────────────────────
        popup.update_idletasks()
        pw = popup.winfo_reqwidth()
        ph = popup.winfo_reqheight()
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        # Keep inside screen bounds
        x = min(event.x_root, sw - pw - 4)
        y = min(event.y_root, sh - ph - 4)
        popup.geometry(f"+{x}+{y}")
        popup.focus_set()

        return "break"

    # ── Drag-to-reorder ───────────────────────────────────────────────────────

    def _drag_start(self, e):
        if self.item.status not in ("pending", "paused"):
            return
        self._drag_data = {"y_start": e.y_root, "moved": False}
        self.configure(border_color=WARN)  # highlight while dragging

    def _drag_motion(self, e):
        if not self._drag_data:
            return
        self._drag_data["moved"] = True
        # Find which card the cursor is over
        x_root, y_root = e.x_root, e.y_root
        self.app._drag_hover_highlight(self, x_root, y_root)

    def _drag_end(self, e):
        if not self._drag_data or not self._drag_data.get("moved"):
            self._drag_data = {}
            self.configure(border_color=BDR)
            return
        # Find the card under the cursor
        target_iid = self.app._drag_find_target(self, e.x_root, e.y_root)
        if target_iid and target_iid != self.item.id:
            self.mgr.reorder(self.item.id, target_iid)
        self._drag_data = {}
        self.configure(border_color=BDR)
        self.app._drag_clear_highlights()


# ══════════════════════════════════════════════════════════════
# PLAYLIST HEADER WIDGET
# ══════════════════════════════════════════════════════════════

class PLHeader(ctk.CTkFrame):
    def __init__(self, parent, grp: PLGroup, mgr: Manager, app):
        super().__init__(parent, fg_color=CARD2, corner_radius=8,
                         border_width=1, border_color=BDR2)
        self.grp = grp;
        self.mgr = mgr;
        self.app = app
        self._build()

    def _build(self):
        g = self.grp
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(8, 4))

        ico = "▼" if not g.collapsed else "▶"
        self._toggle_btn = ctk.CTkButton(top, text=ico, width=22, height=22,
                                         fg_color="transparent", hover_color=BDR2, text_color=ACC,
                                         font=("Consolas", 11), corner_radius=3, command=self._toggle)
        self._toggle_btn.pack(side="left", padx=(0, 6))
        self._update_toggle_tip()

        pl_ico = ctk.CTkLabel(top, text="☰", width=18, font=("Consolas", 13), text_color=WARN)
        pl_ico.pack(side="left")
        tip(pl_ico, "Playlist group – multiple videos queued from the same playlist URL")

        self._title_lbl = ctk.CTkLabel(top,
                                       text=(g.title[:55] + "…" if len(g.title) > 55 else g.title),
                                       font=("Consolas", 11, "bold"), text_color=T1, anchor="w")
        self._title_lbl.pack(side="left", padx=(6, 0))
        tip(self._title_lbl, f"Playlist: {g.title}\nURL: {g.url}")

        self._count_lbl = ctk.CTkLabel(top, text=self._count_str(), font=FNs, text_color=T2)
        self._count_lbl.pack(side="right", padx=6)
        tip(self._count_lbl, "Total videos  ·  ✓ completed  ·  ✗ errors  ·  ↓ active/pending")

        # ── Action buttons ─────────────────────────────────────────────────────
        acts = ctk.CTkFrame(top, fg_color="transparent")
        acts.pack(side="right")

        _ibtn(acts, "⧉", self._copy_url, T2,
              tooltip_text="Copy the playlist URL to clipboard"
              ).pack(side="left", padx=1)
        _ibtn(acts, "↗", lambda: webbrowser.open(g.url), T2,
              tooltip_text="Open the playlist in your default web browser"
              ).pack(side="left", padx=1)

        # Stop all active/pending downloads in this group
        _ibtn(acts, "⏹", self._stop_all, ERR,
              tooltip_text="Stop all active and pending downloads in this playlist"
              ).pack(side="left", padx=1)

        # Restart all (retry cancelled/failed, resume pending)
        _ibtn(acts, "↺", self._restart_all, OK,
              tooltip_text="Restart / retry all stopped, failed or cancelled downloads in this playlist"
              ).pack(side="left", padx=1)

        # Delete all items in this group from the list
        _ibtn(acts, "🗑", self._delete_all, DIM,
              tooltip_text="Remove ALL items in this playlist from the queue\n"
                           "(downloaded files on disk are NOT deleted)"
              ).pack(side="left", padx=1)

        self._cnv = tk.Canvas(self, height=4, bg=BAR, highlightthickness=0, bd=0)
        self._cnv.pack(fill="x", padx=10, pady=(0, 8))
        self._cnv.bind("<Configure>", lambda e: self._draw_bar())
        tip(self._cnv, "Overall playlist completion progress")

    def _update_toggle_tip(self):
        tip(self._toggle_btn,
            "Click to collapse – hide individual video rows\n"
            "and show a single summary entry"
            if not self.grp.collapsed else
            "Click to expand – show all individual video download rows")

    def refresh(self):
        self._count_lbl.configure(text=self._count_str())
        self._toggle_btn.configure(text="▼" if not self.grp.collapsed else "▶")
        self._update_toggle_tip()
        self._draw_bar()

    def _draw_bar(self):
        c = self._cnv;
        w = c.winfo_width();
        h = 4
        c.delete("all");
        c.configure(bg=BAR)
        if w < 4: return
        fw = int(w * self.grp.progress / 100)
        if fw > 0: c.create_rectangle(0, 0, fw, h, fill=WARN, outline="")

    def _count_str(self):
        g = self.grp
        parts = [f"{g.total} videos"]
        if g.completed: parts.append(f"✓{g.completed}")
        if g.errors:    parts.append(f"✗{g.errors}")
        if g.active:    parts.append(f"↓{g.active}")
        return "  ".join(parts)

    def _toggle(self):
        self.grp.collapsed = not self.grp.collapsed
        self.mgr._save();
        self.app._rebuild_list()

    def _copy_url(self):
        self.clipboard_clear();
        self.clipboard_append(self.grp.url)

    def _stop_all(self):
        """Cancel all active/pending downloads in this group."""
        for it in self.grp.items:
            if it.id in self.mgr.items and it.status in ("downloading", "pending", "paused"):
                self.mgr.cancel(it.id)

    def _restart_all(self):
        """Retry all cancelled/failed items and resume paused ones."""
        for it in self.grp.items:
            if it.id in self.mgr.items and it.status in ("cancelled", "error", "paused"):
                self.mgr.retry(it.id)

    def _delete_all(self):
        """Remove all items in this group from the list (files on disk untouched)."""
        from tkinter import messagebox as _mb
        if not _mb.askyesno("Delete Playlist",
                            f"Remove all {self.grp.total} items in\n'{self.grp.title[:50]}'\nfrom the queue?\n\n"
                            "Downloaded files on disk are NOT deleted.",
                            parent=self.app):
            return
        iids = [it.id for it in self.grp.items if it.id in self.mgr.items]
        for iid in iids:
            it = self.mgr.items.get(iid)
            if it and it.status in ("downloading", "pending", "paused"):
                it._cancel.set();
                it._pause.clear()
            self.mgr.items.pop(iid, None)
            if iid in self.mgr.order: self.mgr.order.remove(iid)
        self.mgr.groups.pop(self.grp.id, None)
        self.mgr._notify("removed", self.grp.id)
        self.mgr._save()


# ══════════════════════════════════════════════════════════════
# HELP DIALOG
# ══════════════════════════════════════════════════════════════

# ── Help content ──────────────────────────────────────────────────────────────
_HELP_SECTIONS = [

    # ─── Getting Started ──────────────────────────────────────────────────────
    ("▶  Getting Started", [
        ("How do I download a video?",
         "1. Copy a video URL from your browser (YouTube, Vimeo, TikTok, etc.).\n"
         "2. Paste it into the URL field at the top (Ctrl+V or click ⧉).\n"
         "3. Choose a quality from the dropdown (Best, 1080p, 720p, 480p, 360p, MP3).\n"
         "4. Press Enter or click ↓ DOWNLOAD.\n"
         "5. A preview card appears — confirm details, set subtitle/clip options, then\n"
         "   click 'Queue Download'.\n"
         "6. The download appears in the queue and starts automatically.\n\n"
         "Tip: JBA auto-detects playlists and asks whether to download one video or all.\n"
         "Tip: Disable the preview card in ⚙ Settings → 'Show preview before download'."),

        ("What sites are supported?",
         "JBA uses yt-dlp which supports 1000+ websites including:\n\n"
         "  • YouTube, YouTube Music    • Vimeo\n"
         "  • Twitter / X               • TikTok\n"
         "  • Dailymotion               • Facebook (public)\n"
         "  • Instagram (public)        • SoundCloud\n"
         "  • Twitch (clips & VODs)     • Reddit video posts\n"
         "  • And hundreds more…\n\n"
         "Full list: https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md"),

        ("Where are files saved?",
         "Default save location:\n\n"
         "  Windows : C:\\Users\\<you>\\Downloads\\JBA Downloader\\\n"
         "  macOS   : ~/Downloads/JBA Downloader/\n"
         "  Linux   : ~/Downloads/JBA Downloader/\n\n"
         "To change it: ⚙ Settings → Downloads tab → 'Download to' → Browse.\n\n"
         "You can also auto-sort into subfolders by site, channel, date, or type —\n"
         "see ⚙ Settings → Downloads → 'Subfolder by'."),

        ("How do I choose video quality?",
         "Use the quality dropdown in the URL bar before clicking Download:\n\n"
         "  Best   — Highest resolution available (default)\n"
         "  1080p  — Full HD  (1920×1080)\n"
         "  720p   — HD       (1280×720)\n"
         "  480p   — SD       (854×480)\n"
         "  360p   — Low      (640×360)\n"
         "  MP3    — Audio only, 192 kbps MP3\n\n"
         "The MP3 checkbox forces audio-only even when a video quality is selected.\n"
         "FFmpeg must be installed for MP3 conversion and HD video merging."),

        ("How do I drag and drop a URL?",
         "Drag any URL directly from your browser's address bar and drop it onto the\n"
         "JBA window — it is pasted into the URL field and queued automatically.\n\n"
         "Requires one of:\n"
         "  • tkinterdnd2   (pip install tkinterdnd2)  — cross-platform, recommended\n"
         "  • Native Tk DnD — built into Windows and macOS with Tk 8.6+\n\n"
         "If neither is available, drag-and-drop is silently disabled — paste with\n"
         "Ctrl+V or click the ⧉ button instead."),
    ]),

    # ─── Downloads ────────────────────────────────────────────────────────────
    ("⏬  Downloads", [
        ("How do I pause and resume a download?",
         "Every active download shows a ⏸ Pause button on its card.\n\n"
         "• Click ⏸ to pause — the partial file is kept on disk.\n"
         "• Click ▷ Resume — yt-dlp continues from where it stopped.\n\n"
         "Paused downloads survive app restarts. On relaunch the item shows as\n"
         "'pending' and restarts automatically when a slot is free."),

        ("How do I cancel or remove a download?",
         "• ✕ Cancel — stops an active/pending download. Partial file stays on disk.\n"
         "• ⊗ Remove — removes a completed/cancelled/failed card from the list.\n"
         "  The downloaded file on disk is NOT deleted.\n"
         "• ✕ Clear Completed (header) — removes all finished, cancelled and errored\n"
         "  entries in one click.\n\n"
         "Right-click any card for the full context menu including Cancel and Remove."),

        ("How do I re-prioritise the queue?",
         "Drag the ⠿ handle on the left of any pending card up or down to reorder it.\n"
         "The scheduler downloads items in top-to-bottom order.\n\n"
         "Only pending (queued) items can be reordered — active downloads cannot be\n"
         "interrupted by dragging."),

        ("How do I search or filter the download list?",
         "Use the filter bar directly above the download list:\n\n"
         "  Text search — type any part of the title, URL, status, or quality.\n"
         "                Results update live as you type.\n\n"
         "  Status chips — click All / ↓ / ◌ / ✓ / ✗ to show only downloads\n"
         "                 with that status.\n\n"
         "Both filters combine. Click ✕ or the 'All' chip to clear."),

        ("How do I use the right-click context menu?",
         "Right-click any download card to open a context menu with:\n\n"
         "  ▶  Open File             — open with default app (completed only)\n"
         "  📁  Show in Folder       — reveal in Explorer/Finder (completed only)\n"
         "  ⚙  Convert Format…      — transcode to another format (completed only)\n"
         "  ⧉  Copy URL             — copy the video URL to clipboard\n"
         "  ⧉  Copy Title           — copy the video title to clipboard\n"
         "  ⏸/▷ Pause / Resume      — toggle pause state\n"
         "  ↺  Retry                — restart a failed or cancelled download\n"
         "  ✕  Cancel               — stop an active download\n"
         "  ⊗  Remove from List     — remove the card\n"
         "  ◈  Transcribe Audio…    — open the transcription dialog"),

        ("How do concurrent downloads work?",
         "JBA downloads multiple videos at the same time. Default limit is 3.\n\n"
         "To change: ⚙ Settings → Downloads → 'Max parallel' (1–6).\n\n"
         "  1 = sequential (lowest bandwidth)   3 = default   6 = maximum\n\n"
         "Pending items start automatically as active downloads finish."),

        ("Can I schedule a download to start later?",
         "Yes. Click the ⏰ clock button in the URL bar before clicking Download.\n\n"
         "1. The Scheduler dialog opens (pre-filled with tomorrow at 2:00 AM).\n"
         "2. Enter the date and time in  YYYY-MM-DD HH:MM  format.\n"
         "3. Click '⏰ Schedule'.\n\n"
         "The ⏰ icon turns amber to confirm a schedule is set. The download\n"
         "appears in the queue immediately with status 'pending' and waits until\n"
         "the target time before starting. Click 'Start Immediately' to cancel the\n"
         "schedule.\n\n"
         "Tip: Schedule heavy playlist downloads overnight to avoid peak hours."),

        ("How do I limit download speed?",
         "⚙ Settings → Network → 'Max speed' field.\n\n"
         "Enter a value in KB/s:\n"
         "  500   = 500 KB/s  ≈  4 Mbps\n"
         "  1000  = 1 MB/s    ≈  8 Mbps\n"
         "  2000  = 2 MB/s    ≈  16 Mbps\n"
         "  0     = unlimited (default)\n\n"
         "The limit applies immediately to all new downloads without restarting."),

        ("Can I open or reveal a finished download from JBA?",
         "Yes. Completed cards show:\n\n"
         "  ▶  Open File       — opens with your default media player.\n"
         "  📁  Show in Folder — reveals the file in Explorer / Finder / Files.\n\n"
         "Both are also available in the right-click context menu."),
    ]),

    # ─── Batch & Preview ──────────────────────────────────────────────────────
    ("⋮  Batch & Preview", [
        ("How do I download multiple URLs at once?",
         "Click the ⋮ (batch) button to the right of ↓ DOWNLOAD.\n\n"
         "The Batch Download dialog opens:\n"
         "  • Paste one URL per line in the text area.\n"
         "  • Or click '📂 Import .txt' to load URLs from a text file.\n"
         "  • Blank lines and duplicates are ignored automatically.\n"
         "  • A counter shows how many valid URLs are detected.\n\n"
         "Click '↓ Queue All' to add every URL to the queue at once using the\n"
         "current quality and MP3 settings."),

        ("What does the preview card show?",
         "When 'Show preview before download' is enabled (⚙ Settings → Downloads),\n"
         "clicking Download fetches video info and shows a preview card with:\n\n"
         "  • Video title         • Duration\n"
         "  • Uploader / channel  • Site name\n"
         "  • Estimated file size • Save destination\n\n"
         "The preview also exposes per-download options:\n"
         "  • Subtitles / Captions (language, format, embed in video)\n"
         "  • Clip / Time Range   (download only part of the video)\n\n"
         "Click '↓ Queue Download' to confirm, or Cancel to abort.\n"
         "Disable the preview in ⚙ Settings → Downloads if you want instant queuing."),

        ("How do I download subtitles?",
         "Enable subtitles in the Preview dialog (appears after clicking Download):\n\n"
         "  1. Tick 'Download subtitles / captions'.\n"
         "  2. Choose a language (en, es, fr, de, zh… or 'all' for every available).\n"
         "  3. Choose a format: srt, vtt, ass, lrc.\n"
         "  4. Optionally tick 'Embed in video' to bake them into the container.\n\n"
         "Without embedding, a separate subtitle file is saved alongside the video.\n"
         "Embedding requires FFmpeg and works best with .mkv output."),

        ("How do I download only a clip / time range?",
         "Enable clip mode in the Preview dialog:\n\n"
         "  1. Tick 'Download a clip (time range only)'.\n"
         "  2. Enter Start time  (e.g.  1:30  or  0:02:15).\n"
         "  3. Enter End time    (e.g.  4:00  or  leave blank for end of video).\n\n"
         "JBA passes this range to yt-dlp using  download_sections, which uses\n"
         "FFmpeg to cut at exact keyframes. Requires FFmpeg.\n\n"
         "Format: H:MM:SS  or  M:SS  or  bare seconds (e.g. 90)."),

        ("How do I save the video thumbnail?",
         "⚙ Settings → Downloads → tick 'Save thumbnail'.\n\n"
         "This saves the video cover art as a .jpg file alongside every download.\n"
         "For MP3 downloads, the thumbnail is also embedded as album art.\n\n"
         "Note: requires FFmpeg for MP3 album art embedding."),

        ("How do I embed metadata into downloaded files?",
         "⚙ Settings → Downloads → tick 'Embed metadata' (on by default).\n\n"
         "For video files: embeds title, uploader, upload date, and URL.\n"
         "For MP3 files: embeds full ID3 tags — title, artist (channel name),\n"
         "album art (if 'Save thumbnail' is also enabled).\n\n"
         "Uses yt-dlp's built-in FFmpegMetadata post-processor. Requires FFmpeg."),

        ("How do I auto-sort downloads into subfolders?",
         "⚙ Settings → Downloads → 'Subfolder by' dropdown:\n\n"
         "  none    — all files saved directly in the download folder (default)\n"
         "  site    — sorted by site name  (YouTube/, Vimeo/, Tiktok/…)\n"
         "  channel — sorted by the uploader / channel name\n"
         "  date    — sorted by download date  (YYYY-MM-DD/)\n"
         "  type    — sorted by content type  (Video/  or  Audio/)\n\n"
         "Subfolders are created automatically if they don't exist."),
    ]),

    # ─── Playlists ────────────────────────────────────────────────────────────
    ("☰  Playlists", [
        ("How do I download a playlist?",
         "Paste any playlist URL (YouTube playlist, channel page, etc.) and click\n"
         "↓ DOWNLOAD. JBA detects the playlist and shows a dialog:\n\n"
         "  • Single Video Only  — downloads only the first video.\n"
         "  • Download All (N)   — queues all N videos as a named group.\n\n"
         "Playlist groups appear under a collapsible header showing overall progress,\n"
         "completion count, and error count."),

        ("How do I collapse / expand a playlist group?",
         "Click the ▼/▶ toggle arrow at the left of the playlist header.\n\n"
         "  ▼ Expanded   — shows every video as its own card.\n"
         "  ▶ Collapsed  — single summary row with counts and an overall bar.\n\n"
         "Collapse state is saved and restored on next launch."),
    ]),

    # ─── Transcription ────────────────────────────────────────────────────────
    ("◈  Transcription", [
        ("How do I transcribe a downloaded video?",
         "Click the ◈ button on any download card, or right-click → Transcribe Audio.\n\n"
         "The dialog offers three sources:\n\n"
         "  Use downloaded file — fastest; transcribes the file already on disk.\n"
         "  Browse local file   — pick any audio or video file from your computer.\n"
         "  Download from URL   — downloads audio from the original URL first.\n\n"
         "Steps:\n"
         "1. Choose source.\n"
         "2. Select Whisper model (accuracy vs. speed).\n"
         "3. Set language ('auto' = Whisper detects it).\n"
         "4. Click ◈ START TRANSCRIPTION.\n"
         "5. Result appears in the text box — copy or save as .txt."),

        ("Can I transcribe any file — not just JBA downloads?",
         "Yes. Click the '◈  Transcribe' button in the main header bar to open\n"
         "standalone transcription mode — no download required.\n\n"
         "In standalone mode:\n"
         "  • Browse local file — click '📂 Choose File' to pick any audio or video.\n"
         "    Supported: MP4, MKV, MP3, WAV, M4A, OGG, WEBM, AVI, MOV, FLAC, AAC…\n"
         "  • Download from URL — paste any YouTube / Vimeo / etc. URL.\n\n"
         "The transcript can be copied to clipboard or saved as a .txt file."),

        ("Which Whisper model should I use?",
         "Larger models are slower but more accurate:\n\n"
         "  tiny   (~39 MB)   — Very fast. Good for clear speech.\n"
         "  base   (~74 MB)   — Recommended. Great balance. (default)\n"
         "  small  (~244 MB)  — Better with accents and background noise.\n"
         "  medium (~769 MB)  — High accuracy. Needs ~4 GB RAM.\n"
         "  large  (~1.5 GB)  — Best quality. Needs ~8 GB RAM. Slow on CPU.\n\n"
         "The ✓/↓ badge below each model shows whether it is already downloaded.\n"
         "Models are cached after first download — no re-download on next use."),

        ("Where are Whisper model files stored?",
         "Default location:\n\n"
         "  Windows : C:\\Users\\<you>\\.cache\\whisper\\\n"
         "  macOS   : ~/.cache/whisper/\n"
         "  Linux   : ~/.cache/whisper/\n\n"
         "Change it: ⚙ Settings → AI Models → Browse.\n\n"
         "Model files: tiny.pt  base.pt  small.pt  medium.pt  large.pt"),
    ]),

    # ─── History & Statistics ─────────────────────────────────────────────────
    ("📊  History", [
        ("How do I view my download history?",
         "Click the '📊 History' button in the DOWNLOADS sub-header.\n\n"
         "The History panel shows:\n\n"
         "  Stats bar   — total downloads, total data downloaded, number of sites,\n"
         "                and the most-used site.\n"
         "  Table       — date/time, title, site, quality, file size for every\n"
         "                completed download.\n"
         "  Open button — ▶ opens the file directly if it still exists on disk.\n\n"
         "History is stored in ~/.jba_downloader/history.json and persists across\n"
         "sessions. Up to 2000 entries are kept."),

        ("How do I search the history?",
         "Type in the search box at the top of the History panel.\n"
         "Searches title, URL, and site name in real time.\n\n"
         "Click a title row to copy its URL to the clipboard."),

        ("How do I clear the download history?",
         "Click '🗑 Clear History' in the History panel header.\n\n"
         "A confirmation prompt appears. Confirming deletes all records from\n"
         "history.json permanently.\n\n"
         "The actual downloaded files on disk are NOT deleted — only the log."),
    ]),

    # ─── Format Converter ─────────────────────────────────────────────────────
    ("⚙  Convert", [
        ("How do I convert a downloaded file to another format?",
         "Right-click any completed download card → '⚙ Convert Format…'\n\n"
         "The converter dialog opens:\n"
         "  1. Source file is shown at the top.\n"
         "  2. Choose output format from the dropdown.\n"
         "  3. Output filename is auto-generated (original_converted.ext).\n"
         "     Click '…' to choose a custom save location.\n"
         "  4. Click '⚙ Convert' to start FFmpeg transcoding.\n\n"
         "The original file is never deleted — a new file is created alongside it."),

        ("What formats can I convert to?",
         "Video formats (transcode):\n"
         "  MP4  — H.264 video + AAC audio  (most compatible)\n"
         "  MKV  — copy streams directly    (fast, lossless)\n"
         "  AVI  — H.264 video + AAC audio\n"
         "  MOV  — H.264 video + AAC audio  (Apple)\n"
         "  WEBM — WebM container copy      (fast)\n\n"
         "Audio-only extraction:\n"
         "  MP3  — lossy audio, universal support\n"
         "  WAV  — uncompressed, highest quality, large files\n"
         "  FLAC — lossless compressed audio\n"
         "  M4A  — AAC audio in MP4 container (Apple)\n"
         "  OGG  — open-source Vorbis audio\n\n"
         "Requires FFmpeg installed and on system PATH."),
    ]),

    # ─── System Tray & Notifications ─────────────────────────────────────────
    ("🔔  Tray & Notifications", [
        ("How does minimize to system tray work?",
         "When 'Minimize to system tray' is enabled (⚙ Settings → Downloads):\n\n"
         "  • Clicking the window X button hides JBA to the system tray\n"
         "    instead of quitting.\n"
         "  • Downloads continue running in the background.\n"
         "  • Right-click the tray icon for options:\n"
         "      'Show JBA Downloader' — restores the window.\n"
         "      'Quit JBA Downloader' — fully exits the app.\n\n"
         "Requires:  pip install pystray\n"
         "If pystray is not installed, closing the window quits as normal."),

        ("How do desktop notifications work?",
         "When 'Completion notifications' is enabled (⚙ Settings → Downloads),\n"
         "a desktop notification pops up whenever a download finishes.\n\n"
         "The notification shows the video title and filename.\n\n"
         "Platform support:\n"
         "  Windows — plyer (recommended) or win10toast\n"
         "  macOS   — built-in via osascript\n"
         "  Linux   — notify-send (usually pre-installed)\n\n"
         "Install:  pip install plyer         (cross-platform, recommended)\n"
         "          pip install win10toast    (Windows fallback)"),

        ("How do I bring JBA to the front with a keyboard shortcut?",
         "Press  Ctrl + Alt + J  from any application to bring JBA to the\n"
         "foreground — even when it is minimized to the system tray.\n\n"
         "Requires one of:\n"
         "  pip install keyboard    (Windows; may need admin on some systems)\n"
         "  pip install pynput      (cross-platform fallback)\n\n"
         "If neither is installed, the hotkey is silently unavailable.\n"
         "All other JBA features work normally without it."),
    ]),

    # ─── Cookies & Authentication ─────────────────────────────────────────────
    ("🍪  Cookies", [
        ("Why does YouTube say 'Sign in to confirm you're not a bot'?",
         "YouTube requires authentication for automated downloads. Add cookies:\n\n"
         "Option 1 — Browser auto-extract (easiest):\n"
         "  ⚙ Settings → Network → 'Or browser' → select Chrome / Firefox / Edge…\n"
         "  Make sure you are signed in to YouTube in that browser.\n\n"
         "Option 2 — cookies.txt file (most reliable):\n"
         "  1. Install the 'Get cookies.txt LOCALLY' extension in your browser.\n"
         "  2. Visit youtube.com while signed in.\n"
         "  3. Export cookies.txt.\n"
         "  4. ⚙ Settings → Network → Cookies file → Browse → select the file.\n"
         "  5. Save Settings, then retry the download."),

        ("What about age-restricted or private videos?",
         "Age-restricted videos: add browser cookies (see above). Your YouTube\n"
         "account must have completed age verification.\n\n"
         "Private videos: only downloadable if you own them or have been granted\n"
         "access. Add cookies for your account and retry."),
    ]),

    # ─── yt-dlp Updates ───────────────────────────────────────────────────────
    ("⚙  yt-dlp", [
        ("Why and how do I update yt-dlp?",
         "yt-dlp is the download engine. Sites change their protocols frequently\n"
         "and yt-dlp releases updates (sometimes daily) to stay compatible.\n\n"
         "Symptoms of an outdated yt-dlp:\n"
         "  • Previously-working downloads suddenly fail.\n"
         "  • 'Unsupported URL' errors on known sites.\n\n"
         "How to update:\n"
         "  1. Click ⚙ Settings → scroll to the yt-dlp row.\n"
         "  2. Click 'Check for Update'.\n"
         "  3. If a newer version is found, click '↑ Update to vX.X'.\n"
         "  4. The update (~3 MB) downloads and installs immediately.\n"
         "  5. No restart required — the new version is active right away.\n\n"
         "Updates are stored in ~/.jba_downloader/yt_dlp_pkg/\n"
         "To revert: delete that folder — the bundled version is used again."),
    ]),

    # ─── Troubleshooting ─────────────────────────────────────────────────────
    ("🔧  Troubleshooting", [
        ("Downloads fail with 'ERROR: ...'",
         "Check the error on the card (hover for a summary, click ⓘ for details).\n\n"
         "  'Sign in to confirm you're not a bot'\n"
         "  → Add browser cookies in ⚙ Settings → Network → Cookies.\n\n"
         "  'Video unavailable' / 'This video has been removed'\n"
         "  → The video no longer exists or is region-locked. Try a VPN.\n\n"
         "  'Requested format not available'\n"
         "  → Try a lower quality setting.\n\n"
         "  'ffmpeg not found'\n"
         "  → Install FFmpeg and add it to your system PATH (see FFmpeg section).\n\n"
         "  'Network error' / 'Connection forcibly closed'\n"
         "  → Temporary internet issue. Click ↺ Retry.\n\n"
         "  'Geo-blocked'\n"
         "  → Content is not available in your region. Use a VPN."),

        ("FFmpeg is not found — how do I install it?",
         "FFmpeg is required for MP3, HD video merging, subtitles, clips, and\n"
         "format conversion.\n\n"
         "Windows:\n"
         "  1. Download from https://ffmpeg.org/download.html (gyan.dev builds)\n"
         "  2. Extract the zip.\n"
         "  3. Add the 'bin' folder to system PATH:\n"
         "     System Properties → Environment Variables → Path → New\n"
         "     → paste path to the bin folder (e.g.  C:\\ffmpeg\\bin)\n"
         "  4. Restart JBA.\n\n"
         "macOS:   brew install ffmpeg\n"
         "Linux:   sudo apt install ffmpeg   (Ubuntu / Debian)"),

        ("Videos download as .webm instead of .mp4",
         "Normal for 1080p+ YouTube: video and audio are separate streams merged\n"
         "by FFmpeg. Without FFmpeg, yt-dlp downloads the combined 480p stream\n"
         "which is often .webm.\n\n"
         "Fix: install FFmpeg (see above).\n\n"
         "Already have .webm but need .mp4? Right-click the card →\n"
         "'⚙ Convert Format…' → choose MP4 → Convert."),

        ("Transcription fails with 'No such file or directory'",
         "The compiled exe is missing Whisper's asset files (mel_filters.npz, etc.).\n\n"
         "Fix:\n"
         "  1. Install whisper in your build environment:\n"
         "       pip install openai-whisper\n"
         "  2. Re-run build.py — it includes collect_data_files('whisper').\n"
         "  3. Rebuild the exe.\n\n"
         "Running from PyCharm? Reinstall: pip install --upgrade openai-whisper"),

        ("The app is in the tray but 'Quit' doesn't close it",
         "This was a bug in earlier versions — it is fixed.\n\n"
         "If you still see it with the latest version:\n"
         "  1. Kill the process in Task Manager.\n"
         "  2. Relaunch the app.\n\n"
         "The correct quit path:\n"
         "  Tray icon right-click → 'Quit JBA Downloader'\n"
         "  This stops the tray thread first, then cleanly exits.\n"
         "  Window X button → hides to tray (if 'Minimize to tray' is on)."),

        ("Downloads are very slow",
         "• Add cookies (⚙ Settings → Network) — authenticated users get full speed.\n"
         "• Reduce 'Max parallel' — concurrent downloads share bandwidth.\n"
         "• Set a speed limit (⚙ Settings → Network → Max speed) so JBA doesn't\n"
         "  saturate your connection while you work.\n"
         "• VPNs add overhead — try disabling temporarily.\n"
         "• Some sites rate-limit automated access regardless of settings."),

        ("The download list is empty after restarting",
         "State is saved to ~/.jba_downloader/state.json on every status change.\n\n"
         "If the list is empty:\n"
         "  • The file may have been deleted or corrupted.\n"
         "  • Avoid force-killing the process — use the window X button or\n"
         "    tray → Quit so the final save completes.\n\n"
         "Note: history.json records all completed downloads separately and is\n"
         "not affected by state.json loss. Click 📊 History to see past downloads."),

        ("A second JBA window opens when I launch the app",
         "JBA uses a single-instance guard (loopback socket on port 47391) to\n"
         "prevent multiple copies running at once.\n\n"
         "If you launch JBA while it is already running (e.g. minimised to tray):\n"
         "  • The new launch detects the running instance.\n"
         "  • It sends a 'show' signal to the first instance.\n"
         "  • The existing window is restored to the foreground.\n"
         "  • The second launch exits immediately — no duplicate window.\n\n"
         "If you see two windows anyway, kill both in Task Manager and relaunch."),
    ]),

    # ─── Proxy / VPN ──────────────────────────────────────────────────────────
    ("🌐  Proxy / VPN", [
        ("How do I use a proxy with JBA?",
         "⚙ Settings → Network → Proxy URL.\n\n"
         "Supported formats:\n\n"
         "  HTTP proxy  :  http://host:port\n"
         "               http://user:pass@host:port\n"
         "  HTTPS proxy :  https://host:port\n"
         "  SOCKS5      :  socks5://host:port\n"
         "  SOCKS5h     :  socks5h://host:port  (remote DNS, more private)\n\n"
         "Examples:\n"
         "  http://127.0.0.1:8080        — local HTTP proxy (e.g. Burp, mitmproxy)\n"
         "  socks5://127.0.0.1:1080      — local SOCKS5 proxy (e.g. SSH tunnel)\n"
         "  socks5h://proxy.example.com:1080\n\n"
         "Leave blank to use a direct connection (no proxy).\n\n"
         "The proxy is passed to yt-dlp and applies to all download traffic.\n"
         "It does NOT affect transcription, yt-dlp update checks, or other\n"
         "network requests made by the app itself."),

        ("When would I use a proxy instead of a VPN?",
         "A proxy in JBA settings only routes yt-dlp download traffic through\n"
         "the proxy — the rest of your computer's traffic is unaffected.\n\n"
         "Use cases:\n\n"
         "  • You have a VPN / proxy running locally (e.g. Shadowsocks, Clash,\n"
         "    V2Ray, SSH tunnel) and want JBA to use it without routing all\n"
         "    system traffic through it.\n\n"
         "  • You need to bypass a geo-block on one specific site while keeping\n"
         "    other apps on your direct connection.\n\n"
         "  • Corporate network: route only download traffic through a proxy.\n\n"
         "For full-system VPN routing, just connect your VPN normally — JBA\n"
         "will automatically use it and you don't need to set a proxy here."),

        ("Why does a proxy not help with YouTube bot-checks?",
         "YouTube bot-checks require authentication proof (cookies), not just\n"
         "a different IP address. A proxy may help with simple geo-blocks but\n"
         "will not fix a 'Sign in to confirm you're not a bot' error.\n\n"
         "For YouTube bot-checks: ⚙ Settings → Network → Cookies (see 🍪 section)."),
    ]),

    # ─── Browser Extension ────────────────────────────────────────────────────
    ("🔌  Browser Extension", [
        ("What is the browser extension?",
         "JBA includes a companion browser extension that adds a one-click\n"
         "'↓ Download with JBA' button to your browser toolbar.\n\n"
         "When you click it on any video page, the URL is sent directly to JBA\n"
         "and queued for download — no copy-paste required.\n\n"
         "The extension communicates with JBA via a local HTTP server on\n"
         "127.0.0.1 (your computer only — not accessible from the internet)."),

        ("How do I install the browser extension?",
         "JBA automatically writes the extension files to:\n\n"
         "  ~/.jba_downloader/browser_extension/\n"
         "  (Windows: C:\\Users\\<you>\\.jba_downloader\\browser_extension\\)\n\n"
         "A README.txt in that folder has full instructions. Summary:\n\n"
         "Chrome / Edge / Brave:\n"
         "  1. Open  chrome://extensions/\n"
         "  2. Enable 'Developer mode' (toggle, top right).\n"
         "  3. Click 'Load unpacked'.\n"
         "  4. Select the  browser_extension  folder.\n"
         "  5. The JBA icon appears in your toolbar.\n\n"
         "Firefox:\n"
         "  1. Open  about:debugging#/runtime/this-firefox\n"
         "  2. Click 'Load Temporary Add-on…'\n"
         "  3. Select  manifest.json  in the  browser_extension  folder.\n"
         "  Note: Firefox temporary add-ons are removed on restart.\n"
         "  For permanent installation, use a signed extension (advanced)."),

        ("How do I use the extension?",
         "1. Make sure JBA is running.\n"
         "2. Navigate to any video page in your browser.\n"
         "3. Click the JBA icon in the browser toolbar.\n"
         "4. The popup shows the current page URL.\n"
         "5. Click '↓ Download with JBA'.\n"
         "6. JBA's window comes to the foreground and the URL is queued\n"
         "   automatically — exactly as if you had pasted and clicked Download.\n\n"
         "If JBA is not running, the extension shows:\n"
         "  '✗ JBA not running. Launch the app first.'"),

        ("How do I enable or disable the extension server?",
         "⚙ Settings → Network → 'Enable browser extension endpoint' checkbox.\n\n"
         "The server listens on  http://127.0.0.1:47392  by default.\n"
         "To change the port: ⚙ Settings → Network → Port field.\n\n"
         "Restart JBA after changing the port, and update the extension's\n"
         "manifest.json host_permissions to match the new port.\n\n"
         "The server only accepts connections from localhost (127.0.0.1) — it\n"
         "is not exposed to your local network or the internet."),

        ("The extension shows 'JBA not running' but JBA is open",
         "This usually means the extension server is disabled or on a different port.\n\n"
         "Checklist:\n"
         "  1. ⚙ Settings → Network → 'Enable browser extension endpoint' is ticked.\n"
         "  2. The port in Settings matches the port in the extension's manifest.json.\n"
         "  3. JBA was restarted after enabling the server.\n"
         "  4. Your browser/OS firewall isn't blocking loopback connections.\n\n"
         "Test the server manually: open a browser tab and go to\n"
         "  http://127.0.0.1:47392/ping\n"
         "You should see:  {\"app\":\"JBA Video Downloader\",\"running\":true}"),
    ]),

    # ─── Chapter Download ─────────────────────────────────────────────────────
    ("▤  Chapters", [
        ("What is chapter-based download?",
         "Many long videos (lectures, podcasts, documentaries) are split into\n"
         "named chapters by the uploader.\n\n"
         "JBA can detect these chapters and download each one as a separate\n"
         "file — so instead of one 3-hour lecture you get:\n\n"
         "  Introduction — 00:00–05:30\n"
         "  Chapter 1: Setup — 05:30–22:45\n"
         "  Chapter 2: Theory — 22:45–01:08:10\n"
         "  …\n\n"
         "Each chapter becomes its own DLItem in the download queue,\n"
         "named  <Video Title> — <Chapter Title>.\n"
         "Files are cut using FFmpeg's keyframe-accurate splitting."),

        ("How do I download by chapters?",
         "1. Paste the video URL and click ↓ DOWNLOAD.\n"
         "2. The Preview dialog appears. If chapters are detected, a\n"
         "   '▤ N Chapters' button appears next to 'Queue Download'.\n"
         "3. Click '▤ N Chapters' to open the Chapter Download dialog.\n"
         "4. All chapters are listed with title, timestamps, and duration.\n"
         "5. Tick or untick the chapters you want (all selected by default).\n"
         "6. Use 'Select All' or 'Select None' for bulk selection.\n"
         "7. Click '▤ Queue Selected Chapters'.\n"
         "8. Each selected chapter is added to the download queue separately.\n\n"
         "Note: The '▤ Chapters' button only appears if the video has chapter\n"
         "markers. Not all videos include them."),

        ("What if the video has no chapters?",
         "The '▤ Chapters' button will not appear in the Preview dialog.\n\n"
         "Alternatives for splitting long videos:\n\n"
         "  • Clip / Time Range — manually specify start and end time in the\n"
         "    Preview dialog. Works for any video regardless of chapters.\n\n"
         "  • Download the full video and use the '⚙ Convert Format…' option\n"
         "    (right-click the completed card) to convert/extract sections\n"
         "    with any FFmpeg-based tool after download.\n\n"
         "  • If you know the timestamps, add multiple downloads with different\n"
         "    clip ranges using the Batch or Preview dialog."),

        ("Chapter downloads fail or cut at wrong points",
         "Chapter downloads use yt-dlp's  download_sections  feature which\n"
         "requires FFmpeg for precise keyframe-aware cutting.\n\n"
         "If downloads fail:\n"
         "  1. Make sure FFmpeg is installed and on your PATH.\n"
         "     Test: open a terminal and type  ffmpeg -version\n"
         "  2. If FFmpeg is found but cuts are imprecise, this is normal —\n"
         "     video files can only be split at keyframe boundaries.\n"
         "     The actual cut may be a few seconds before/after the chapter marker.\n\n"
         "  3. yt-dlp must be up to date for the  download_sections  option\n"
         "     to work correctly — ⚙ Settings → yt-dlp → Check for Update."),
    ]),

    # ─── About ────────────────────────────────────────────────────────────────
    ("ℹ  About", [
        ("About JBA Video Downloader",
         f"JBA Video Downloader  v{VER}\n\n"
         "A professional desktop video download manager.\n\n"
         "Core dependencies:\n"
         "  • yt-dlp         — download engine (1000+ supported sites)\n"
         "  • CustomTkinter  — modern dark/light UI framework\n"
         "  • Pillow         — image processing\n"
         "  • FFmpeg         — audio/video processing (strongly recommended)\n\n"
         "Optional enhancements:\n"
         "  pip install openai-whisper  — audio transcription\n"
         "  pip install pystray        — system tray minimize\n"
         "  pip install plyer          — desktop completion notifications\n"
         "  pip install tkinterdnd2    — drag-and-drop URL onto window\n"
         "  pip install keyboard       — Ctrl+Alt+J global hotkey\n"
         "  pip install pynput         — Ctrl+Alt+J fallback (if keyboard fails)\n\n"
         "All optional packages degrade gracefully — app works without them."),

        ("Developer & Contact",
         "Developed by  JBAdonaiVentures\n\n"
         "  Company  :  JBAdonaiVentures\n"
         "  Email    :  jbadonaiventures@yahoo.com\n"
         "              jbadonaiventures@gmail.com\n"
         "  Phone    :  +234 802 222 4284\n\n"
         "For support, bug reports, or feature requests, reach out via email\n"
         "with the subject line 'JBA Video Downloader — <your topic>'."),

        ("Keyboard shortcuts & hotkeys",
         "  Enter          — Start download (URL field focused)\n"
         "  Ctrl+V         — Paste URL from clipboard\n"
         "  Ctrl+Alt+J     — Bring JBA window to foreground from any app\n"
         "                   (requires  pip install keyboard  or  pip install pynput)\n\n"
         "Mouse:\n"
         "  Right-click    — Context menu on any download card\n"
         "  Drag ⠿ handle  — Reorder pending downloads in the queue\n\n"
         "All other actions use buttons, chips, or the right-click context menu.\n"
         "Hover any button or label to see its tooltip."),

        ("File locations reference",
         "  Settings         : ~/.jba_downloader/settings.json\n"
         "  Download state   : ~/.jba_downloader/state.json\n"
         "  All-time history : ~/.jba_downloader/history.json\n"
         "  yt-dlp updates   : ~/.jba_downloader/yt_dlp_pkg/\n"
         "  Temp audio       : ~/.jba_downloader/tmp/\n"
         "  Browser extension: ~/.jba_downloader/browser_extension/\n"
         "  Whisper models   : ~/.cache/whisper/  (configurable in Settings)\n\n"
         "  On Windows,  ~  =  C:\\Users\\<YourName>"),
    ]),
]


# ══════════════════════════════════════════════════════════════
# PREVIEW DIALOG  (shown after info-fetch, before queuing)
# ══════════════════════════════════════════════════════════════

def _fmt_duration(secs) -> str:
    if not secs: return "Unknown"
    s = int(secs);
    h = s // 3600;
    m = (s % 3600) // 60;
    s = s % 60
    return (f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")


def _fmt_bytes(b) -> str:
    if not b: return "Unknown"
    for u in ["B", "KB", "MB", "GB"]:
        if b < 1024: return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} TB"


class PreviewDialog(_JBADialog, ctk.CTkToplevel):
    """
    Shows video metadata before queuing and lets the user configure
    subtitle and clip/time-range options per download.
    """

    def __init__(self, parent, info: dict, url: str,
                 quality: str, as_mp3: bool, save_dir: str):
        super().__init__(parent)
        self.confirmed = False
        self.chapter_mode = False  # set True when user picks chapter download
        self.sub_opts = {}
        self.clip_opts = {}
        self._info = info
        self._url = url
        self._quality = quality
        self._as_mp3 = as_mp3
        self._save_dir = save_dir

        self.title("Preview — Confirm Download")
        self.geometry("620x570")
        self.minsize(540, 480)
        self.configure(fg_color=SURF)
        self.resizable(True, True)
        self.transient(parent);
        self.grab_set()
        self._build(info)
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"620x570+{(sw - 620) // 2}+{(sh - 570) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [PreviewDialog]

    def _build(self, info: dict):
        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=46)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ⬇  DOWNLOAD PREVIEW",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=14)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)

        body = ctk.CTkScrollableFrame(self, fg_color=SURF, scrollbar_button_color=BDR2)
        body.pack(fill="both", expand=True, padx=16, pady=10)

        # ── Metadata card ──────────────────────────────────────────────────────
        meta = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        meta.pack(fill="x", pady=(0, 10))
        title = info.get("title", "") or self._url
        ctk.CTkLabel(meta, text=title[:80], font=FNb, text_color=T1,
                     anchor="w", wraplength=555, justify="left").pack(fill="x", padx=14, pady=(12, 6))
        for label, val in [
            ("Duration", _fmt_duration(info.get("duration"))),
            ("Uploader", info.get("uploader") or info.get("channel") or "Unknown"),
            ("Site", info.get("extractor_key") or info.get("ie_key") or "Unknown"),
            ("Quality", f"{self._quality}" + ("  [MP3]" if self._as_mp3 else "")),
            ("Est. size", _fmt_bytes(info.get("filesize") or info.get("filesize_approx"))),
            ("Save to", self._save_dir or "Default download folder"),
        ]:
            r = ctk.CTkFrame(meta, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=1)
            ctk.CTkLabel(r, text=f"{label}:", width=72, font=FNs,
                         text_color=T3, anchor="w").pack(side="left")
            ctk.CTkLabel(r, text=str(val)[:72], font=FNs,
                         text_color=T2, anchor="w").pack(side="left", padx=(4, 0))
        ctk.CTkFrame(meta, fg_color="transparent", height=8).pack()

        # ── Subtitle options ───────────────────────────────────────────────────
        ctk.CTkLabel(body, text="SUBTITLES / CAPTIONS",
                     font=("Consolas", 10, "bold"), text_color=T3).pack(anchor="w", pady=(4, 4))
        sub_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        sub_card.pack(fill="x", pady=(0, 10))
        sub_top = ctk.CTkFrame(sub_card, fg_color="transparent")
        sub_top.pack(fill="x", padx=14, pady=(10, 0))

        self._sub_var = ctk.BooleanVar(value=False)
        sub_cb = ctk.CTkCheckBox(sub_top, text="Download subtitles / captions",
                                 variable=self._sub_var, fg_color=ACCd, hover_color=ACC2,
                                 checkmark_color=ACC, text_color=T1, font=FN,
                                 command=self._toggle_sub_opts)
        sub_cb.pack(anchor="w")
        tip(sub_cb, "Download subtitle files alongside the video.\n"
                    "Requires FFmpeg to embed inside the video container.")

        self._sub_opts_frame = ctk.CTkFrame(sub_card, fg_color="transparent")
        sub_row = ctk.CTkFrame(self._sub_opts_frame, fg_color="transparent")
        sub_row.pack(fill="x", padx=14, pady=(6, 10))
        ctk.CTkLabel(sub_row, text="Language:", font=FNs, text_color=T3).pack(side="left")
        self._sub_lang_var = tk.StringVar(value="en")
        ctk.CTkComboBox(sub_row,
                        values=["en", "es", "fr", "de", "pt", "zh", "ja", "ko", "ar", "hi", "ru", "all"],
                        variable=self._sub_lang_var, fg_color=CARD, border_color=BDR2,
                        button_color=BDR2, dropdown_fg_color=CARD2, text_color=T1,
                        font=FNs, width=80, height=30, corner_radius=4).pack(side="left", padx=(4, 16))
        ctk.CTkLabel(sub_row, text="Format:", font=FNs, text_color=T3).pack(side="left")
        self._sub_fmt_var = tk.StringVar(value="srt")
        ctk.CTkComboBox(sub_row, values=["srt", "vtt", "ass", "lrc"],
                        variable=self._sub_fmt_var, fg_color=CARD, border_color=BDR2,
                        button_color=BDR2, dropdown_fg_color=CARD2, text_color=T1,
                        font=FNs, width=70, height=30, corner_radius=4).pack(side="left", padx=(4, 16))
        self._sub_embed_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(sub_row, text="Embed in video",
                        variable=self._sub_embed_var, fg_color=ACCd, hover_color=ACC2,
                        checkmark_color=ACC, text_color=T2, font=FNs).pack(side="left", padx=4)

        # ── Clip / Time-range options ──────────────────────────────────────────
        ctk.CTkLabel(body, text="CLIP  /  TIME RANGE",
                     font=("Consolas", 10, "bold"), text_color=T3).pack(anchor="w", pady=(4, 4))
        clip_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        clip_card.pack(fill="x", pady=(0, 10))
        clip_top = ctk.CTkFrame(clip_card, fg_color="transparent")
        clip_top.pack(fill="x", padx=14, pady=(10, 0))

        self._clip_var = ctk.BooleanVar(value=False)
        clip_cb = ctk.CTkCheckBox(clip_top, text="Download a clip (time range only)",
                                  variable=self._clip_var, fg_color=ACCd, hover_color=ACC2,
                                  checkmark_color=ACC, text_color=T1, font=FN,
                                  command=self._toggle_clip_opts)
        clip_cb.pack(anchor="w")
        tip(clip_cb, "Extract only the specified portion of the video.\n"
                     "Requires FFmpeg.  Leave End empty to download to end of video.")

        self._clip_opts_frame = ctk.CTkFrame(clip_card, fg_color="transparent")
        clip_row = ctk.CTkFrame(self._clip_opts_frame, fg_color="transparent")
        clip_row.pack(fill="x", padx=14, pady=(6, 10))
        ctk.CTkLabel(clip_row, text="Start:", font=FNs, text_color=T3).pack(side="left")
        self._clip_start_var = tk.StringVar()
        ctk.CTkEntry(clip_row, textvariable=self._clip_start_var,
                     placeholder_text="0:00", fg_color=CARD, border_color=BDR2,
                     text_color=T1, placeholder_text_color=DIM, font=FN,
                     width=100, height=30, corner_radius=4).pack(side="left", padx=(4, 16))
        ctk.CTkLabel(clip_row, text="End:", font=FNs, text_color=T3).pack(side="left")
        self._clip_end_var = tk.StringVar()
        ctk.CTkEntry(clip_row, textvariable=self._clip_end_var,
                     placeholder_text="end", fg_color=CARD, border_color=BDR2,
                     text_color=T1, placeholder_text_color=DIM, font=FN,
                     width=100, height=30, corner_radius=4).pack(side="left", padx=(4, 0))
        ctk.CTkLabel(clip_row, text="  (HH:MM:SS)",
                     font=FNs, text_color=T3).pack(side="left", padx=(8, 0))

        # ── Confirm / Cancel ───────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x", pady=(6, 0))
        ctk.CTkButton(btn_row, text="Cancel", width=100, height=38,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FN,
                      corner_radius=6, command=self.destroy).pack(side="left", padx=(0, 8))

        # Chapter button — always shown for single videos.
        # Chapters are fetched on demand (full re-fetch) when clicked,
        # because the initial extract_flat fetch omits chapter metadata.
        chapters_known = info.get("chapters") or []
        ch_label = f"▤  {len(chapters_known)} Chapters" if chapters_known else "▤  Chapters"
        ctk.CTkButton(btn_row, text=ch_label, height=38,
                      fg_color=CARD2, hover_color=BDR2, text_color=WARN, font=FNhdr,
                      corner_radius=6, border_width=1, border_color=WARN,
                      command=self._pick_chapters).pack(side="left", padx=(0, 8))
        tip(btn_row.winfo_children()[-1],
            "Download this video chapter by chapter.\n"
            "JBA will load the full chapter list — click to proceed.")

        ctk.CTkButton(btn_row, text="  ↓  Queue Download", height=38,
                      fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                      corner_radius=6, border_width=1, border_color=ACC2,
                      command=self._confirm).pack(side="left", fill="x", expand=True)

    def _toggle_sub_opts(self):
        if self._sub_var.get():
            self._sub_opts_frame.pack(fill="x")
        else:
            self._sub_opts_frame.pack_forget()

    def _toggle_clip_opts(self):
        if self._clip_var.get():
            self._clip_opts_frame.pack(fill="x")
        else:
            self._clip_opts_frame.pack_forget()

    def _pick_chapters(self):
        """Signal the parent to open ChapterDialog instead of queuing normally."""
        self.chapter_mode = True
        self.confirmed = True  # must be True or _process_info exits at 'if not dlg.confirmed'
        self.grab_release();
        self.destroy()

    def _confirm(self):
        self.confirmed = True
        self.sub_opts = dict(
            subtitles=self._sub_var.get(),
            sub_lang=self._sub_lang_var.get(),
            sub_embed=self._sub_embed_var.get(),
            sub_format=self._sub_fmt_var.get(),
        )
        self.clip_opts = dict(
            clip_start=self._clip_start_var.get().strip() if self._clip_var.get() else "",
            clip_end=self._clip_end_var.get().strip() if self._clip_var.get() else "",
        )
        self.grab_release();
        self.destroy()


# ══════════════════════════════════════════════════════════════
# BATCH INPUT DIALOG
# ══════════════════════════════════════════════════════════════

class BatchInputDialog(_JBADialog, ctk.CTkToplevel):
    """Paste multiple URLs (one per line) or import from a .txt file."""

    def __init__(self, parent):
        super().__init__(parent)
        self.urls: List[str] = []
        self.title("Batch Download — Multiple URLs")
        self.geometry("640x460")
        self.configure(fg_color=SURF)
        self.resizable(True, True)
        self.transient(parent)
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"640x460+{(sw - 640) // 2}+{(sh - 460) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [BatchInputDialog]

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=46)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ⋮  BATCH DOWNLOAD",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=14)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)

        body = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0)
        body.pack(fill="both", expand=True, padx=16, pady=10)

        ctk.CTkLabel(body,
                     text="Paste one URL per line.  Blank lines and duplicates are ignored.",
                     font=FNs, text_color=T3, anchor="w").pack(fill="x", pady=(0, 6))

        self._txt = ctk.CTkTextbox(body, fg_color=CARD, text_color=T1,
                                   font=FN, border_color=BDR2, border_width=1, corner_radius=6)
        self._txt.pack(fill="both", expand=True, pady=(0, 6))
        self._txt.bind("<KeyRelease>", lambda e: self._update_count())

        self._count_lbl = ctk.CTkLabel(body, text="0 URLs", font=FNs, text_color=T3)
        self._count_lbl.pack(anchor="w", pady=(0, 8))

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")

        imp_btn = ctk.CTkButton(btn_row, text="📂  Import .txt", width=130, height=36,
                                fg_color=CARD, hover_color=CARD2, text_color=T2, font=FNs,
                                corner_radius=4, command=self._import_file)
        imp_btn.pack(side="left", padx=(0, 8))
        tip(imp_btn, "Load URLs from a plain text file — one URL per line")

        ctk.CTkButton(btn_row, text="✕  Clear", width=80, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FNs,
                      corner_radius=4, command=lambda: [
                self._txt.delete("1.0", "end"), self._update_count()]
                      ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="  ↓  Queue All", height=36,
                      fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                      corner_radius=6, border_width=1, border_color=ACC2,
                      command=self._confirm).pack(side="right")

    def _update_count(self):
        n = len(self._parse())
        self._count_lbl.configure(
            text=f"{n} valid URL{'s' if n != 1 else ''} detected",
            text_color=ACC if n > 0 else T3)

    def _parse(self) -> List[str]:
        text = self._txt.get("1.0", "end")
        seen = set();
        result = []
        for line in text.splitlines():
            u = line.strip()
            if u and (u.startswith("http://") or u.startswith("https://")) and u not in seen:
                seen.add(u);
                result.append(u)
        return result

    def _import_file(self):
        fp = filedialog.askopenfilename(
            title="Select URL list", filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not fp: return
        try:
            self._txt.insert("end", "\n" + Path(fp).read_text(encoding="utf-8", errors="ignore"))
            self._update_count()
        except Exception as e:
            messagebox.showerror("Import Error", str(e))

    def _confirm(self):
        self.urls = self._parse()
        if not self.urls:
            messagebox.showwarning("No URLs", "No valid URLs found.\nPaste at least one http:// URL.")
            return
        self.grab_release();
        self.destroy()


class SchedulerDialog(_JBADialog, ctk.CTkToplevel):
    """
    Let the user set a specific date/time for a download to start.
    Returns .scheduled_time as an ISO datetime string, or "" for immediate.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.scheduled_time = ""
        self.title("Schedule Download")
        self.geometry("420x260")
        self.configure(fg_color=SURF)
        self.resizable(False, False)
        self.transient(parent);
        self.grab_set()
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"420x260+{(sw - 420) // 2}+{(sh - 260) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [SchedulerDialog]

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=46)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ⏰  SCHEDULE DOWNLOAD",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=14)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)

        body = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        ctk.CTkLabel(body,
                     text="Start download at a specific date and time.",
                     font=FNs, text_color=T3, anchor="w").pack(fill="x", pady=(0, 12))

        # Pre-fill with tomorrow at midnight
        now = datetime.now()
        tomorrow = now.replace(hour=2, minute=0, second=0, microsecond=0)
        if tomorrow <= now:
            tomorrow = tomorrow.replace(day=now.day + 1)

        time_row = ctk.CTkFrame(body, fg_color="transparent")
        time_row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(time_row, text="Date & time:", font=FNs,
                     text_color=T3, width=80, anchor="w").pack(side="left")

        self._dt_var = tk.StringVar(value=tomorrow.strftime("%Y-%m-%d %H:%M"))
        dt_entry = ctk.CTkEntry(time_row, textvariable=self._dt_var,
                                fg_color=CARD, border_color=BDR2, text_color=T1,
                                font=FN, height=34, width=180, corner_radius=4)
        dt_entry.pack(side="left", padx=(4, 0))
        tip(dt_entry, "Format: YYYY-MM-DD HH:MM\nExample: 2025-06-15 02:00")

        ctk.CTkLabel(body, text="Format: YYYY-MM-DD HH:MM",
                     font=("Consolas", 9), text_color=DIM, anchor="w").pack(fill="x", pady=(0, 16))

        self._err_lbl = ctk.CTkLabel(body, text="", font=FNs, text_color=ERR)
        self._err_lbl.pack(fill="x")

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")

        ctk.CTkButton(btn_row, text="Start Immediately", width=130, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FNs,
                      corner_radius=4, command=self._immediate).pack(side="left", padx=(0, 8))

        ctk.CTkButton(btn_row, text="⏰  Schedule", height=36,
                      fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                      corner_radius=6, border_width=1, border_color=ACC2,
                      command=self._confirm).pack(side="right")

    def _immediate(self):
        self.scheduled_time = ""
        self.grab_release();
        self.destroy()

    def _confirm(self):
        raw = self._dt_var.get().strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(raw, fmt)
                if dt <= datetime.now():
                    self._err_lbl.configure(
                        text="⚠  That time is in the past. Choose a future time.")
                    return
                self.scheduled_time = dt.isoformat()
                self.grab_release();
                self.destroy()
                return
            except ValueError:
                continue
        self._err_lbl.configure(
            text="⚠  Invalid format. Use  YYYY-MM-DD HH:MM")

        self._err_lbl.configure(
            text="⚠  Invalid format. Use  YYYY-MM-DD HH:MM")


# ══════════════════════════════════════════════════════════════
# SETTINGS DIALOG  (popup window)
# ══════════════════════════════════════════════════════════════

_SROW = ("Consolas", 13)  # settings label font  (was 12)
_SVAL = ("Consolas", 13)  # settings value font   (was 12)
_SHDR = ("Courier New", 15, "bold")  # section header font   (was 13)
_SLW = 116  # label column width    (was 100)


def _sep(parent):
    """Thin separator line."""
    ctk.CTkFrame(parent, fg_color=BDR2, height=1).pack(fill="x", padx=0, pady=(12, 12))


def _section_hdr(parent, text):
    """Bright section label inside a tab."""
    ctk.CTkLabel(parent, text=text, font=_SHDR, text_color=ACC,
                 anchor="w").pack(fill="x", pady=(6, 10))


class SettingsDialog(_JBADialog, ctk.CTkToplevel):
    """
    Full settings window in its own popup — tabbed, large fonts, bright labels.
    Tabs: Downloads  ·  Network  ·  Subtitles & Metadata  ·  Appearance  ·  About
    """

    def __init__(self, parent):
        super().__init__(parent)
        self._app = parent
        self.title("JBA Video Downloader — Settings")
        self.geometry("940x720")
        self.minsize(780, 580)
        self.configure(fg_color=BG)
        self.resizable(True, True)
        self.transient(parent)
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"940x720+{(sw - 940) // 2}+{(sh - 720) // 2}")
        try:
            ico = parent.iconbitmap()
            if ico: self.iconbitmap(ico)
        except Exception:
            pass

        # ── helpers to reduce repetition ──────────────────────────────────────────
        self._init_dialog()  # remove OS title bar + enable dragging [SettingsDialog]

    def _row(self, parent, pady=(6, 6)):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="x", pady=pady)
        return f

    def _lbl(self, parent, text, width=_SLW):
        return ctk.CTkLabel(parent, text=text, font=_SROW,
                            text_color=T2, width=width, anchor="w")  # T2 (bright) not T3

    def _entry(self, parent, var, width=0, ph="", **kw):
        e = ctk.CTkEntry(parent, textvariable=var,
                         fg_color=CARD, border_color=BDR2, text_color=T1,
                         placeholder_text=ph, placeholder_text_color=DIM,
                         font=_SVAL, height=40, corner_radius=6, **kw)  # height 40 (was 36)
        if width: e.configure(width=width)
        return e

    def _check(self, parent, text, var, cmd=None):
        cb = ctk.CTkCheckBox(parent, text=text, variable=var,
                             fg_color=ACCd, hover_color=ACC2, checkmark_color=ACC,
                             text_color=T1, font=_SROW,  # T1 (bright white) not T2
                             command=cmd or (lambda: None))
        return cb

    def _optmenu(self, parent, values, var, width=120, cmd=None):
        return ctk.CTkOptionMenu(parent, values=values, variable=var,
                                 fg_color=CARD, button_color=CARD2, button_hover_color=BDR2,
                                 dropdown_fg_color=CARD2, text_color=T1, font=_SVAL,
                                 width=width, height=40, corner_radius=6,  # height 40 (was 36)
                                 command=cmd or (lambda v: None))

    # ── Build ──────────────────────────────────────────────────────────────────

    def _build(self):
        s = self._app.settings

        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ⚙  SETTINGS", font=FNhdr,
                     text_color=ACC).pack(side="left", padx=18, pady=12)
        ctk.CTkButton(hdr, text="✕", width=38, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=10)

        # ── Tab bar ───────────────────────────────────────────────────────────
        self._tabs = ctk.CTkTabview(self, fg_color=BG,
                                    segmented_button_fg_color=CARD,
                                    segmented_button_selected_color=ACCd,
                                    segmented_button_selected_hover_color=ACC2,
                                    segmented_button_unselected_color=CARD,
                                    text_color=T2, text_color_disabled=DIM)
        self._tabs.pack(fill="both", expand=True, padx=10, pady=(8, 0))

        for tab in ["Downloads", "Network", "Subtitles & Meta", "Appearance", "About"]:
            self._tabs.add(tab)

        self._build_downloads_tab(s)
        self._build_network_tab(s)
        self._build_meta_tab(s)
        self._build_appearance_tab(s)
        self._build_about_tab()

        # ── Footer ────────────────────────────────────────────────────────────
        ftr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        ftr.pack(fill="x");
        ftr.pack_propagate(False)
        ctk.CTkLabel(ftr, text=f"  Settings saved to  ~/.jba_downloader/settings.json",
                     font=("Consolas", 12), text_color=T2).pack(side="left", padx=16)
        save_btn = ctk.CTkButton(ftr, text="💾  Save Settings", width=160, height=36,
                                 fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                                 corner_radius=6, border_width=1, border_color=ACC2,
                                 command=self._save)
        save_btn.pack(side="right", padx=12, pady=8)
        tip(save_btn, "Save all settings to disk — takes effect immediately.")

    # ── Downloads tab ──────────────────────────────────────────────────────────

    def _build_downloads_tab(self, s):
        p = ctk.CTkScrollableFrame(self._tabs.tab("Downloads"),
                                   fg_color="transparent", scrollbar_button_color=BDR2)
        p.pack(fill="both", expand=True, padx=4, pady=4)

        _section_hdr(p, "📁  Save Location")

        r = self._row(p)
        self._lbl(r, "Download to").pack(side="left")
        self._dir_var = tk.StringVar(value=s.get("download_dir", ""))
        self._entry(r, self._dir_var).pack(side="left", fill="x", expand=True, padx=(8, 6))
        ctk.CTkButton(r, text="Browse", width=80, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=_SROW,
                      corner_radius=6, command=self._browse_dir).pack(side="left")
        tip(r.winfo_children()[-1], "Open a folder picker")

        r2 = self._row(p)
        self._lbl(r2, "Subfolder by").pack(side="left")
        self._sf_var = tk.StringVar(value=s.get("subfolder_scheme", "none"))
        sf = self._optmenu(r2, ["none", "site", "channel", "date", "type"],
                           self._sf_var, width=130)
        sf.pack(side="left", padx=(8, 16))
        tip(sf, "Auto-sort downloads into subfolders:\n"
                "  none    = flat (default)\n  site    = YouTube/, Vimeo/…\n"
                "  channel = by uploader\n  date    = YYYY-MM-DD/\n  type    = Video/ or Audio/")
        ctk.CTkLabel(r2, text="(organise downloaded files into subfolders automatically)",
                     font=("Consolas", 12), text_color=T3).pack(side="left")

        _sep(p)
        _section_hdr(p, "⚡  Queue Behaviour")

        r3 = self._row(p)
        self._lbl(r3, "Max parallel").pack(side="left")
        self._conc_var = tk.StringVar(value=str(s.get("max_concurrent", 3)))
        cm = self._optmenu(r3, ["1", "2", "3", "4", "5", "6"], self._conc_var, width=80)
        cm.pack(side="left", padx=(8, 16))
        tip(cm, "Concurrent downloads:\n1 = sequential  ·  3 = default  ·  6 = maximum")
        ctk.CTkLabel(r3, text="simultaneous downloads",
                     font=("Consolas", 12), text_color=T3).pack(side="left")

        r4 = self._row(p)
        self._preview_var = ctk.BooleanVar(value=s.get("show_preview", True))
        cb = self._check(r4, "Show preview before queuing a download", self._preview_var)
        cb.pack(side="left");
        tip(cb, "Shows title, duration, size + subtitle/clip options")

        _sep(p)
        _section_hdr(p, "🔔  Notifications & Tray")

        r5 = self._row(p)
        self._tray_var = ctk.BooleanVar(value=s.get("minimize_to_tray", True))
        cb5 = self._check(r5, "Minimize to system tray when window is closed", self._tray_var)
        cb5.pack(side="left")
        tip(cb5, "Requires  pip install pystray\nRight-click tray icon → Show / Quit")

        r6 = self._row(p)
        self._notif_var = ctk.BooleanVar(value=s.get("desktop_notifications", True))
        cb6 = self._check(r6, "Show desktop notification when download completes", self._notif_var)
        cb6.pack(side="left")
        tip(cb6, "Requires  pip install plyer  (or win10toast on Windows)")

    # ── Network tab ───────────────────────────────────────────────────────────

    def _build_network_tab(self, s):
        p = ctk.CTkScrollableFrame(self._tabs.tab("Network"),
                                   fg_color="transparent", scrollbar_button_color=BDR2)
        p.pack(fill="both", expand=True, padx=4, pady=4)

        _section_hdr(p, "🐢  Speed Limiter")

        r = self._row(p)
        self._lbl(r, "Max speed").pack(side="left")
        self._spd_var = tk.StringVar(value=str(s.get("speed_limit", 0)))
        spd = self._entry(r, self._spd_var, width=100)
        spd.pack(side="left", padx=(8, 8))
        ctk.CTkLabel(r, text="KB/s  (0 = unlimited)",
                     font=_SROW, text_color=T3).pack(side="left")
        tip(spd, "Examples:\n  500 = 500 KB/s ≈ 4 Mbps\n  2000 = 2 MB/s\n  0 = no limit")

        _sep(p)
        _section_hdr(p, "🍪  Cookies (YouTube bot-check fix)")

        r2 = self._row(p)
        self._lbl(r2, "Cookies file").pack(side="left")
        self._ck_file_var = tk.StringVar(value=s.get("cookies_file", ""))
        self._entry(r2, self._ck_file_var, ph="Path to cookies.txt  (optional)"
                    ).pack(side="left", fill="x", expand=True, padx=(8, 6))
        ctk.CTkButton(r2, text="Browse", width=80, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=_SROW,
                      corner_radius=6, command=self._browse_cookies).pack(side="left")
        tip(r2.winfo_children()[-1], "Select exported cookies.txt file")

        r3 = self._row(p)
        self._lbl(r3, "Or browser").pack(side="left")
        BROWSERS = ["(none)", "chrome", "firefox", "edge", "brave", "opera", "safari", "chromium"]
        self._ck_browser_var = tk.StringVar(
            value=s.get("cookies_browser", "") or "(none)")
        bm = self._optmenu(r3, BROWSERS, self._ck_browser_var, width=140)
        bm.pack(side="left", padx=(8, 16))
        tip(bm, "Auto-extract cookies from your browser.\n"
                "Must be signed in to YouTube in that browser.")
        ctk.CTkLabel(r3, text="(auto-extract cookies from installed browser)",
                     font=("Consolas", 12), text_color=T3).pack(side="left")

        _sep(p)
        _section_hdr(p, "🌐  Proxy / VPN")

        r_px = self._row(p)
        self._lbl(r_px, "Proxy URL").pack(side="left")
        self._proxy_var = tk.StringVar(value=s.get("proxy", ""))
        px_entry = self._entry(r_px, self._proxy_var,
                               ph="http://host:port  or  socks5://host:port")
        px_entry.pack(side="left", fill="x", expand=True, padx=(8, 6))
        tip(px_entry,
            "Proxy server for all downloads.\n\n"
            "Formats:\n"
            "  http://127.0.0.1:8080\n"
            "  https://user:pass@proxy:8080\n"
            "  socks5://127.0.0.1:1080\n"
            "  socks5h://127.0.0.1:1080  (remote DNS)\n\n"
            "Leave blank to use the system default (no proxy).\n"
            "Useful for bypassing geo-blocks on specific downloads\n"
            "without routing all system traffic through a VPN.")
        clr_px = ctk.CTkButton(r_px, text="✕", width=32, height=36,
                               fg_color=CARD, hover_color=CARD2, text_color=T3, font=_SROW,
                               corner_radius=6, command=lambda: self._proxy_var.set(""))
        clr_px.pack(side="left")
        tip(clr_px, "Clear proxy — revert to direct connection")

        ctk.CTkLabel(p,
                     text="  Supports HTTP, HTTPS and SOCKS5 proxies. "
                          "Passed directly to yt-dlp for download traffic only.",
                     font=("Consolas", 11), text_color=T3, anchor="w").pack(fill="x", pady=(0, 4))

        _sep(p)
        _section_hdr(p, "🔌  Browser Extension Server")

        r_ext = self._row(p)
        self._ext_en_var = ctk.BooleanVar(value=s.get("ext_server_enabled", True))
        ext_cb = self._check(r_ext, "Enable browser extension endpoint",
                             self._ext_en_var)
        ext_cb.pack(side="left")
        tip(ext_cb,
            "Start a local HTTP server so the JBA browser extension can\n"
            "send URLs directly to JBA with one click — no copy-paste needed.\n"
            "Only accessible from localhost (127.0.0.1) — not exposed to network.")

        r_ext2 = self._row(p)
        self._lbl(r_ext2, "Port").pack(side="left")
        self._ext_port_var = tk.StringVar(value=str(s.get("ext_server_port", 47392)))
        ext_port = self._entry(r_ext2, self._ext_port_var, width=90)
        ext_port.pack(side="left", padx=(8, 16))
        tip(ext_port, "Port the extension endpoint listens on.\nDefault: 47392")
        ctk.CTkLabel(r_ext2,
                     text="(restart app after changing port)",
                     font=("Consolas", 11), text_color=T3).pack(side="left")

        _sep(p)
        _section_hdr(p, "🤖  yt-dlp Engine")

        r4 = self._row(p)
        ver_lbl = ctk.CTkLabel(r4, text="Version", font=_SROW,
                               text_color=T3, width=_SLW, anchor="w")
        ver_lbl.pack(side="left")
        self._ytdlp_ver_lbl = ctk.CTkLabel(r4,
                                           text=f"v{self._app._updater.current_version}",
                                           font=("Consolas", 12, "bold"), text_color=T1)
        self._ytdlp_ver_lbl.pack(side="left", padx=(8, 8))
        self._ytdlp_latest_lbl = ctk.CTkLabel(r4, text="", font=_SROW, text_color=T3)
        self._ytdlp_latest_lbl.pack(side="left")
        self._ytdlp_pbar = ctk.CTkProgressBar(r4, fg_color=BAR,
                                              progress_color=ACC, height=6, width=120)
        # packed when update starts

        self._ytdlp_btn = ctk.CTkButton(r4, text="Check for Update", width=160,
                                        height=36, fg_color=CARD, hover_color=CARD2,
                                        text_color=T2, font=_SROW, corner_radius=6,
                                        command=self._app._ytdlp_check)
        self._ytdlp_btn.pack(side="right", padx=(8, 0))
        tip(self._ytdlp_btn, "Check PyPI for latest yt-dlp.\nUpdates take effect immediately.")
        # Wire updater callback into this dialog's labels
        self._app._updater.on_change(lambda: self.after(0, self._refresh_ytdlp_ui))

    def _refresh_ytdlp_ui(self):
        """Mirror the main window ytdlp updater state into this dialog."""
        try:
            u = self._app._updater
            self._ytdlp_ver_lbl.configure(text=f"v{u.current_version}")
            if u.state == "checking":
                self._ytdlp_btn.configure(state="disabled", text="Checking…", text_color=T3)
                self._ytdlp_latest_lbl.configure(text="")
            elif u.state == "up_to_date":
                self._ytdlp_btn.configure(state="normal", text="✓ Up to date",
                                          text_color=OK)
                self._ytdlp_latest_lbl.configure(text="")
            elif u.state == "update_available":
                self._ytdlp_btn.configure(state="normal",
                                          text=f"↑ Update to {u.latest_version}", text_color=WARN)
                self._ytdlp_latest_lbl.configure(
                    text=f"→ {u.latest_version}", text_color=WARN)
            elif u.state == "updating":
                self._ytdlp_btn.configure(state="disabled",
                                          text="Installing…", text_color=ACC)
                self._ytdlp_pbar.pack(side="right", padx=(0, 8))
                self._ytdlp_pbar.set(0)
            elif u.state == "updated":
                try:
                    self._ytdlp_pbar.pack_forget()
                except Exception:
                    pass
                self._ytdlp_btn.configure(state="normal",
                                          text=f"✓ Updated to {u.current_version}", text_color=OK)
                self._ytdlp_latest_lbl.configure(text="")
            elif u.state == "error":
                try:
                    self._ytdlp_pbar.pack_forget()
                except Exception:
                    pass
                self._ytdlp_btn.configure(state="normal", text="⚠ Retry", text_color=ERR)
                self._ytdlp_latest_lbl.configure(
                    text=u.error_msg[:40], text_color=ERR)
        except Exception:
            pass

    # ── Subtitles & Metadata tab ──────────────────────────────────────────────

    def _build_meta_tab(self, s):
        p = ctk.CTkScrollableFrame(self._tabs.tab("Subtitles & Meta"),
                                   fg_color="transparent", scrollbar_button_color=BDR2)
        p.pack(fill="both", expand=True, padx=4, pady=4)

        _section_hdr(p, "🖼  Thumbnail & Metadata")

        r = self._row(p)
        self._thumb_var = ctk.BooleanVar(value=s.get("save_thumbnail", False))
        cb = self._check(r, "Save thumbnail image (.jpg) alongside each download",
                         self._thumb_var)
        cb.pack(side="left")
        tip(cb, "Saves the cover image as a separate .jpg file.\n"
                "For MP3 downloads, also embeds it as album art.")

        r2 = self._row(p)
        self._meta_var = ctk.BooleanVar(value=s.get("embed_metadata", True))
        cb2 = self._check(r2, "Embed metadata  (title, artist, year, URL) into file",
                          self._meta_var)
        cb2.pack(side="left")
        tip(cb2, "Writes ID3/MP4 tags using FFmpeg.\n"
                 "MP3: title, artist, album art.\n"
                 "Video: title, uploader, upload date.\nRequires FFmpeg.")

        _sep(p)
        _section_hdr(p, "🤫  Whisper AI Models")

        r3 = self._row(p)
        self._lbl(r3, "Models folder").pack(side="left")
        self._wm_var = tk.StringVar(value=s.get("whisper_model_dir", ""))
        self._entry(r3, self._wm_var).pack(side="left", fill="x", expand=True, padx=(8, 6))
        ctk.CTkButton(r3, text="Browse", width=80, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=_SROW,
                      corner_radius=6, command=self._browse_whisper_dir).pack(side="left", padx=(0, 4))
        ctk.CTkButton(r3, text="📁", width=36, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=ACC2,
                      font=("Consolas", 14), corner_radius=6,
                      command=self._open_whisper_dir).pack(side="left")

        # Model badges
        self._wm_status_frame = ctk.CTkFrame(p, fg_color="transparent")
        self._wm_status_frame.pack(fill="x", pady=(6, 0))
        self._build_model_badges()

    def _build_model_badges(self):
        for w in self._wm_status_frame.winfo_children(): w.destroy()
        model_dir = self._wm_var.get().strip() or get_whisper_model_dir(self._app.settings)
        status = get_whisper_model_status(model_dir)
        for name in WHISPER_MODEL_FILES:
            downloaded, sz = status[name]
            icon = "✓" if downloaded else "↓"
            color = OK if downloaded else DIM
            cell = ctk.CTkFrame(self._wm_status_frame, fg_color=CARD, corner_radius=6)
            cell.pack(side="left", padx=(0, 6), pady=4)
            ctk.CTkLabel(cell, text=f"  {name}  ", font=_SROW, text_color=T2
                         ).pack(side="left")
            ctk.CTkLabel(cell, text=f"{icon} {sz}  ", font=("Consolas", 11),
                         text_color=color).pack(side="left")
            tip(cell,
                f"'{name}' — {'on disk (' + sz + ')' if downloaded else 'not downloaded · ' + sz}\n"
                f"{os.path.join(model_dir, WHISPER_MODEL_FILES[name])}")

    # ── Appearance tab ────────────────────────────────────────────────────────

    def _build_appearance_tab(self, s):
        p = ctk.CTkScrollableFrame(self._tabs.tab("Appearance"),
                                   fg_color="transparent", scrollbar_button_color=BDR2)
        p.pack(fill="both", expand=True, padx=4, pady=4)

        _section_hdr(p, "🎨  Theme")

        is_dark = s.get("theme", "dark") == "dark"
        theme_row = self._row(p)
        self._lbl(theme_row, "Colour theme").pack(side="left")
        self._theme_seg_var = tk.StringVar(value="Dark" if is_dark else "Light")
        seg = ctk.CTkSegmentedButton(theme_row, values=["Dark", "Light"],
                                     variable=self._theme_seg_var,
                                     fg_color=CARD, selected_color=ACCd,
                                     selected_hover_color=ACC2, unselected_color=CARD,
                                     text_color=T1, font=_SROW,
                                     command=self._on_theme_seg)
        seg.pack(side="left", padx=(8, 0))
        tip(seg, "Switch between dark and light colour themes.\n"
                 "Takes effect immediately — no restart needed.")

        ctk.CTkFrame(p, fg_color="transparent", height=12).pack()
        ctk.CTkLabel(p,
                     text="  The theme switch takes effect immediately.\n"
                          "  Your preference is saved automatically.",
                     font=("Consolas", 11), text_color=T3, justify="left").pack(anchor="w")

    def _on_theme_seg(self, value: str):
        new = "dark" if value == "Dark" else "light"
        self._app.settings["theme"] = new
        save_settings(self._app.settings)
        _apply_palette(DARK_PAL if new == "dark" else LIGHT_PAL)
        ctk.set_appearance_mode(new)
        self._app._rebuild_ui()
        # Reopen settings in new theme
        self.after(100, lambda: SettingsDialog(self._app))

    # ── About tab ─────────────────────────────────────────────────────────────

    def _build_about_tab(self):
        p = ctk.CTkScrollableFrame(self._tabs.tab("About"),
                                   fg_color="transparent", scrollbar_button_color=BDR2)
        p.pack(fill="both", expand=True, padx=4, pady=4)

        _section_hdr(p, f"▶  {APP}  v{VER}")

        info_card = ctk.CTkFrame(p, fg_color=CARD, corner_radius=8)
        info_card.pack(fill="x", pady=(0, 10))
        for label, val in [
            ("Developer", "JBAdonaiVentures"),
            ("Email", "jbadonaiventures@yahoo.com  ·  jbadonaiventures@gmail.com"),
            ("Phone", "+234 802 222 4284"),
            ("Engine", "yt-dlp  (1000+ supported sites)"),
            ("UI", "CustomTkinter"),
            ("Transcription", "OpenAI Whisper  (optional)"),
            ("Settings", "~/.jba_downloader/settings.json"),
            ("State", "~/.jba_downloader/state.json"),
        ]:
            r = ctk.CTkFrame(info_card, fg_color="transparent")
            r.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(r, text=f"{label}:", width=120, font=("Consolas", 12, "bold"),
                         text_color=T3, anchor="w").pack(side="left")
            ctk.CTkLabel(r, text=val, font=("Consolas", 12),
                         text_color=T1, anchor="w").pack(side="left", padx=(6, 0))

        ctk.CTkButton(p, text="  ↗  Open yt-dlp GitHub", height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=ACC2, font=_SROW,
                      corner_radius=6, anchor="w",
                      command=lambda: webbrowser.open("https://github.com/yt-dlp/yt-dlp")
                      ).pack(anchor="w", pady=(10, 0))

    # ── File dialogs ──────────────────────────────────────────────────────────

    def _browse_dir(self):
        d = filedialog.askdirectory(initialdir=self._dir_var.get() or str(Path.home()))
        if d: self._dir_var.set(d)

    def _browse_cookies(self):
        f = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Cookies", "*.txt"), ("All", "*.*")],
            initialdir=str(Path.home()))
        if f: self._ck_file_var.set(f)

    def _browse_whisper_dir(self):
        d = filedialog.askdirectory(
            title="Select Whisper models folder",
            initialdir=self._wm_var.get() or str(Path.home()))
        if d:
            self._wm_var.set(d)
            self._build_model_badges()

    def _open_whisper_dir(self):
        d = self._wm_var.get().strip() or get_whisper_model_dir(self._app.settings)
        if not os.path.isdir(d):
            try:
                os.makedirs(d, exist_ok=True)
            except Exception:
                pass
        pt = next((os.path.join(d, f) for f in os.listdir(d)
                   if f.endswith(".pt")), None) if os.path.isdir(d) else None
        show_in_folder(pt or d)

    # ── Save ──────────────────────────────────────────────────────────────────

    def _save(self):
        s = self._app.settings
        s["download_dir"] = self._dir_var.get()
        s["max_concurrent"] = int(self._conc_var.get())
        s["subfolder_scheme"] = self._sf_var.get()
        s["show_preview"] = self._preview_var.get()
        s["minimize_to_tray"] = self._tray_var.get()
        s["desktop_notifications"] = self._notif_var.get()
        try:
            s["speed_limit"] = max(0, int(self._spd_var.get() or 0))
        except ValueError:
            s["speed_limit"] = 0
        s["cookies_file"] = self._ck_file_var.get().strip()
        br = self._ck_browser_var.get()
        s["cookies_browser"] = "" if br == "(none)" else br
        s["whisper_model_dir"] = self._wm_var.get().strip()
        s["save_thumbnail"] = self._thumb_var.get()
        s["embed_metadata"] = self._meta_var.get()
        s["proxy"] = self._proxy_var.get().strip()
        s["ext_server_enabled"] = self._ext_en_var.get()
        try:
            s["ext_server_port"] = max(1024, min(65535,
                                                 int(self._ext_port_var.get() or 47392)))
        except ValueError:
            s["ext_server_port"] = 47392
        save_settings(s)
        self._app.settings = s
        for w in self.winfo_children():
            if isinstance(w, ctk.CTkFrame):
                for child in w.winfo_children():
                    if isinstance(child, ctk.CTkButton) and "Save" in child.cget("text"):
                        child.configure(text="✓  Saved!")
                        self.after(1500, lambda: child.configure(text="💾  Save Settings")
                        if child.winfo_exists() else None)


# ══════════════════════════════════════════════════════════════
# HISTORY DIALOG
# ══════════════════════════════════════════════════════════════

class HistoryDialog(_JBADialog, ctk.CTkToplevel):
    """All-time download history with statistics and search/filter."""

    HIST_FILE = CFG_DIR / "history.json"

    def __init__(self, parent):
        super().__init__(parent)
        self.title("JBA — Download History & Statistics")
        self.geometry("980x660")
        self.minsize(780, 500)
        self.configure(fg_color=BG)
        self.resizable(True, True)
        self.transient(parent)
        self._records: list = []
        self._filtered: list = []
        self._load()
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"980x660+{(sw - 980) // 2}+{(sh - 660) // 2}")
        try:
            ico = parent.iconbitmap()
            if ico: self.iconbitmap(ico)
        except Exception:
            pass
        self._init_dialog()  # remove OS title bar + enable dragging [HistoryDialog]

    def _load(self):
        try:
            if self.HIST_FILE.exists():
                self._records = json.loads(
                    self.HIST_FILE.read_text(encoding="utf-8"))
        except Exception:
            self._records = []
        self._filtered = list(reversed(self._records))  # newest first

    def _build(self):
        # Header
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  📊  DOWNLOAD HISTORY",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=16)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)
        clr_btn = ctk.CTkButton(hdr, text="🗑  Clear History", width=130, height=30,
                                fg_color="transparent", hover_color=CARD2, text_color=ERR, font=FNs,
                                corner_radius=4, command=self._clear_history)
        clr_btn.pack(side="right", padx=4)
        tip(clr_btn, "Delete all history records permanently.\nDownloaded files are NOT affected.")

        # Stats bar
        stats = self._calc_stats()
        sf = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=52)
        sf.pack(fill="x");
        sf.pack_propagate(False)
        sf_inner = ctk.CTkFrame(sf, fg_color="transparent")
        sf_inner.pack(fill="x", padx=20, pady=8)
        for label, val in [
            ("Total downloads", str(stats["total"])),
            ("Total data", stats["size_str"]),
            ("Sites", str(stats["sites"])),
            ("Most used", stats["top_site"]),
        ]:
            cell = ctk.CTkFrame(sf_inner, fg_color=CARD, corner_radius=6)
            cell.pack(side="left", padx=(0, 12), ipadx=10, ipady=4)
            ctk.CTkLabel(cell, text=label, font=FNs, text_color=T3).pack(padx=10)
            ctk.CTkLabel(cell, text=val, font=FNb, text_color=ACC).pack(padx=10)

        # Search bar
        sb = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=42)
        sb.pack(fill="x");
        sb.pack_propagate(False)
        sb_in = ctk.CTkFrame(sb, fg_color="transparent")
        sb_in.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(sb_in, text="🔍", font=("Consolas", 13), text_color=T3
                     ).pack(side="left", padx=(0, 6))
        self._hsearch = tk.StringVar()
        self._hsearch.trace_add("write", lambda *_: self._filter())
        ctk.CTkEntry(sb_in, textvariable=self._hsearch,
                     placeholder_text="Search title, URL or site…",
                     fg_color=CARD, border_color=BDR2, text_color=T1,
                     placeholder_text_color=DIM, font=FNs, height=28, corner_radius=4
                     ).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(sb_in, text="✕", width=26, height=26, fg_color="transparent",
                      hover_color=CARD2, text_color=T3, font=FNs, corner_radius=4,
                      command=lambda: self._hsearch.set("")).pack(side="left")

        # Column headers
        ch = ctk.CTkFrame(self, fg_color=CARD2, corner_radius=0, height=30)
        ch.pack(fill="x");
        ch.pack_propagate(False)
        ch_in = ctk.CTkFrame(ch, fg_color="transparent")
        ch_in.pack(fill="x", padx=14, pady=4)
        for col, w in [("Date & Time", 148), ("Title", 0), ("Site", 90),
                       ("Quality", 70), ("Size", 70)]:
            expand = (w == 0)
            ctk.CTkLabel(ch_in, text=col, font=("Consolas", 10, "bold"),
                         text_color=T3, width=w or 1, anchor="w"
                         ).pack(side="left", fill="x" if expand else None,
                                expand=expand, padx=(0, 8))

        # History list
        self._list_frame = ctk.CTkScrollableFrame(self, fg_color=BG,
                                                  scrollbar_button_color=BDR2)
        self._list_frame.pack(fill="both", expand=True)

        self._status_lbl = ctk.CTkLabel(self, text="", font=FNs, text_color=T3)
        self._status_lbl.pack(anchor="w", padx=16, pady=4)

        self._render()

    def _calc_stats(self):
        total = len(self._records)
        size = sum(r.get("size", 0) for r in self._records)
        sites = {r.get("site", "?") for r in self._records if r.get("site")}
        from collections import Counter
        top = Counter(r.get("site", "?") for r in self._records if r.get("site"))
        top_site = top.most_common(1)[0][0] if top else "—"
        return {"total": total, "size_str": _fmt_bytes(size),
                "sites": len(sites), "top_site": top_site}

    def _filter(self):
        q = self._hsearch.get().strip().lower()
        recs = list(reversed(self._records))
        if q:
            recs = [r for r in recs if
                    q in r.get("title", "").lower() or
                    q in r.get("url", "").lower() or
                    q in r.get("site", "").lower()]
        self._filtered = recs
        self._render()

    def _render(self):
        for w in self._list_frame.winfo_children(): w.destroy()
        recs = self._filtered
        self._status_lbl.configure(
            text=f"Showing {len(recs)} of {len(self._records)} records")

        if not recs:
            ctk.CTkLabel(self._list_frame,
                         text="No history records found.",
                         font=FNb, text_color=DIM).pack(pady=40)
            return

        for r in recs[:500]:  # cap render at 500 for performance
            row = ctk.CTkFrame(self._list_frame, fg_color=CARD, corner_radius=4)
            row.pack(fill="x", padx=8, pady=2)
            row_in = ctk.CTkFrame(row, fg_color="transparent")
            row_in.pack(fill="x", padx=10, pady=5)

            # Date
            dt_raw = r.get("completed", "")
            try:
                dt_str = datetime.fromisoformat(dt_raw).strftime("%Y-%m-%d %H:%M")
            except Exception:
                dt_str = dt_raw[:16]
            ctk.CTkLabel(row_in, text=dt_str, font=FNs, text_color=T3,
                         width=148, anchor="w").pack(side="left")

            # Title (clickable — copies URL)
            title = r.get("title", "(no title)")[:64]
            tl = ctk.CTkLabel(row_in, text=title, font=FNs, text_color=T1,
                              anchor="w", cursor="hand2")
            tl.pack(side="left", fill="x", expand=True, padx=(0, 8))
            tl.bind("<Button-1>", lambda e, u=r.get("url", ""): [
                self.clipboard_clear(), self.clipboard_append(u)])
            tip(tl, f"URL: {r.get('url', '')}\nClick to copy URL")

            # Site
            ctk.CTkLabel(row_in, text=r.get("site", "?")[:12],
                         font=FNs, text_color=T2, width=90, anchor="w").pack(side="left")

            # Quality
            q_str = "MP3" if r.get("as_mp3") else r.get("quality", "?")
            ctk.CTkLabel(row_in, text=q_str, font=FNs, text_color=T2,
                         width=70, anchor="w").pack(side="left")

            # Size
            ctk.CTkLabel(row_in, text=_fmt_bytes(r.get("size", 0)),
                         font=FNs, text_color=T2, width=70, anchor="w").pack(side="left")

            # Open button (if file still exists)
            fp = r.get("filepath", "")
            if fp and os.path.isfile(fp):
                ob = ctk.CTkButton(row_in, text="▶", width=26, height=22,
                                   fg_color="transparent", hover_color=BDR2, text_color=OK,
                                   font=FNs, corner_radius=3,
                                   command=lambda f=fp: open_file(f))
                ob.pack(side="right")
                tip(ob, f"Open: {os.path.basename(fp)}")

    def _clear_history(self):
        from tkinter import messagebox as _mb
        if not _mb.askyesno("Clear History",
                            "Delete all history records?\n\nDownloaded files on disk are NOT affected.",
                            parent=self):
            return
        try:
            self.HIST_FILE.write_text("[]", encoding="utf-8")
        except Exception:
            pass
        self._records = [];
        self._filtered = []
        self._render()
        self._status_lbl.configure(text="History cleared.")


# ══════════════════════════════════════════════════════════════
# FORMAT CONVERTER DIALOG
# ══════════════════════════════════════════════════════════════

class ConvertDialog(_JBADialog, ctk.CTkToplevel):
    """
    Post-download format converter using FFmpeg.
    Transcodes the completed file to a chosen format — no re-download.
    """
    FORMATS = ["MP4", "MKV", "AVI", "MOV", "MP3", "WAV", "FLAC", "M4A", "OGG", "WEBM"]

    def __init__(self, parent, item: DLItem):
        super().__init__(parent)
        self._item = item
        self.title("Convert Format")
        self.geometry("500x360")
        self.minsize(460, 320)
        self.configure(fg_color=SURF)
        self.resizable(False, False)
        self.transient(parent)
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"500x360+{(sw - 500) // 2}+{(sh - 360) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [ConvertDialog]

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=48)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ⚙  CONVERT FORMAT",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=14)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)

        body = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        # Source info
        src_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=8)
        src_card.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(src_card,
                     text=f"  {os.path.basename(self._item.filepath)[:60]}",
                     font=FNs, text_color=T2, anchor="w").pack(fill="x", padx=12, pady=8)

        # Format selector
        fmt_row = ctk.CTkFrame(body, fg_color="transparent")
        fmt_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(fmt_row, text="Convert to:", font=FN, text_color=T2,
                     width=100, anchor="w").pack(side="left")
        self._fmt_var = tk.StringVar(value="MP4")
        fmt_menu = ctk.CTkOptionMenu(fmt_row, values=self.FORMATS,
                                     variable=self._fmt_var, fg_color=CARD, button_color=CARD2,
                                     button_hover_color=BDR2, dropdown_fg_color=CARD2,
                                     text_color=T1, font=FN, width=120, height=36, corner_radius=6)
        fmt_menu.pack(side="left", padx=(8, 16))
        tip(fmt_menu, "Choose the output format.\n"
                      "MP3/WAV/FLAC/M4A/OGG = audio-only extraction.\n"
                      "MP4/MKV/AVI/MOV/WEBM = video transcode.")

        # Output path row
        out_row = ctk.CTkFrame(body, fg_color="transparent")
        out_row.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(out_row, text="Save as:", font=FN, text_color=T2,
                     width=100, anchor="w").pack(side="left")
        self._out_var = tk.StringVar()
        self._update_out_path()
        self._fmt_var.trace_add("write", lambda *_: self._update_out_path())
        out_entry = ctk.CTkEntry(out_row, textvariable=self._out_var,
                                 fg_color=CARD, border_color=BDR2, text_color=T1,
                                 font=FNs, height=34, corner_radius=4)
        out_entry.pack(side="left", fill="x", expand=True, padx=(8, 6))
        ctk.CTkButton(out_row, text="…", width=32, height=34,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FN,
                      corner_radius=4, command=self._browse_out).pack(side="left")

        # Status
        self._status_lbl = ctk.CTkLabel(body, text="", font=FNs, text_color=T2)
        self._status_lbl.pack(anchor="w", pady=(0, 6))
        self._pbar = ctk.CTkProgressBar(body, fg_color=BAR, progress_color=ACC, height=5)
        self._pbar.pack(fill="x", pady=(0, 10));
        self._pbar.set(0)

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")
        ctk.CTkButton(btn_row, text="Cancel", width=100, height=36,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FN,
                      corner_radius=6, command=self.destroy).pack(side="left", padx=(0, 10))
        self._convert_btn = ctk.CTkButton(btn_row, text="⚙  Convert", height=36,
                                          fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                                          corner_radius=6, border_width=1, border_color=ACC2,
                                          command=self._start)
        self._convert_btn.pack(side="left", fill="x", expand=True)
        tip(self._convert_btn, "Start FFmpeg conversion.\nThe original file is NOT deleted.")

    def _update_out_path(self):
        src = self._item.filepath or ""
        stem = os.path.splitext(src)[0]
        ext = "." + self._fmt_var.get().lower()
        self._out_var.set(stem + "_converted" + ext)

    def _browse_out(self):
        ext = self._fmt_var.get().lower()
        fp = filedialog.asksaveasfilename(
            defaultextension=f".{ext}",
            filetypes=[(self._fmt_var.get(), f"*.{ext}"), ("All", "*.*")],
            initialfile=os.path.basename(self._out_var.get()))
        if fp: self._out_var.set(fp)

    def _start(self):
        src = self._item.filepath;
        dst = self._out_var.get().strip()
        if not src or not os.path.isfile(src):
            self._status_lbl.configure(
                text="Source file not found.", text_color=ERR);
            return
        if not dst:
            self._status_lbl.configure(
                text="No output path specified.", text_color=ERR);
            return
        self._convert_btn.configure(state="disabled", text="Converting…")
        self._pbar.set(0.1)

        def _run():
            try:
                fmt = self._fmt_var.get().upper()
                audio_only = fmt in ("MP3", "WAV", "FLAC", "M4A", "OGG")
                cmd = ["ffmpeg", "-y", "-i", src]
                if audio_only:
                    if fmt == "MP3":
                        cmd += ["-q:a", "2"]
                    elif fmt == "FLAC":
                        cmd += ["-compression_level", "8"]
                    cmd += ["-vn", dst]
                else:
                    cmd += ["-c:v", "libx264", "-c:a", "aac", "-b:a", "192k", dst] \
                        if fmt in ("MP4", "AVI", "MOV") else ["-c", "copy", dst]
                self.after(0, lambda: self._pbar.set(0.4))
                result = subprocess.run(cmd, capture_output=True, text=True, creationflags=_NO_WINDOW)
                if result.returncode == 0:
                    self.after(0, lambda: [
                        self._status_lbl.configure(
                            text=f"✓ Saved: {os.path.basename(dst)}", text_color=OK),
                        self._pbar.set(1.0),
                        self._convert_btn.configure(
                            state="normal", text="⚙  Convert Again")])
                else:
                    err = (result.stderr or "FFmpeg error")[-120:]
                    self.after(0, lambda: [
                        self._status_lbl.configure(text=f"Error: {err}", text_color=ERR),
                        self._pbar.set(0),
                        self._convert_btn.configure(state="normal", text="⚙  Convert")])
            except FileNotFoundError:
                self.after(0, lambda: [
                    self._status_lbl.configure(
                        text="FFmpeg not found. Install it and add to PATH.", text_color=ERR),
                    self._pbar.set(0),
                    self._convert_btn.configure(state="normal", text="⚙  Convert")])

        threading.Thread(target=_run, daemon=True).start()


# ══════════════════════════════════════════════════════════════
# CHAPTER-BASED DOWNLOAD DIALOG
# ══════════════════════════════════════════════════════════════

class ChapterDialog(_JBADialog, ctk.CTkToplevel):
    """
    Shows the chapter list for a video and lets the user choose which
    chapters to download as separate files.
    Each selected chapter becomes an independent DLItem using
    yt-dlp's  download_sections  option.
    """

    def __init__(self, parent, info: dict, url: str,
                 quality: str, as_mp3: bool, save_dir: str, settings: dict):
        super().__init__(parent)
        self._parent = parent
        self._info = info
        self._url = url
        self._quality = quality
        self._as_mp3 = as_mp3
        self._save_dir = save_dir
        self._settings = settings
        self._checks: list = []  # BooleanVar per chapter

        chapters = info.get("chapters") or []
        self._chapters = chapters

        self.title("Chapter Download")
        self.geometry("640x520")
        self.minsize(540, 380)
        self.configure(fg_color=SURF)
        self.resizable(True, True)
        self.transient(parent)
        self._build()
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        self.geometry(f"640x520+{(sw - 640) // 2}+{(sh - 520) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [ChapterDialog]

    def _ts(self, secs) -> str:
        """Format seconds → H:MM:SS."""
        s = int(secs or 0)
        h = s // 3600;
        m = (s % 3600) // 60;
        s = s % 60
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ▤  CHAPTER DOWNLOAD",
                     font=FNhdr, text_color=ACC).pack(side="left", padx=16)
        ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                      hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                      command=self.destroy).pack(side="right", padx=8)

        # Video title
        title_card = ctk.CTkFrame(self, fg_color=CARD2, corner_radius=0)
        title_card.pack(fill="x")
        title = self._info.get("title", "")[:72]
        ctk.CTkLabel(title_card, text=f"  {title}", font=FNs, text_color=T2,
                     anchor="w").pack(fill="x", padx=14, pady=8)

        if not self._chapters:
            body = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0)
            body.pack(fill="both", expand=True, padx=20, pady=20)
            ctk.CTkLabel(body,
                         text="⚠  No chapters found in this video.\n\n"
                              "This video has no chapter markers.\n"
                              "Use the Preview dialog's Clip option to download a time range instead.",
                         font=FNb, text_color=WARN, justify="center").pack(pady=40)
            ctk.CTkButton(body, text="Close", width=120, height=36,
                          fg_color=CARD, hover_color=CARD2, text_color=T2, font=FN,
                          corner_radius=6, command=self.destroy).pack()
            return

        # Select all / none toolbar
        tb = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=38)
        tb.pack(fill="x");
        tb.pack_propagate(False)
        tb_in = ctk.CTkFrame(tb, fg_color="transparent")
        tb_in.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(tb_in, text=f"{len(self._chapters)} chapters",
                     font=FNs, text_color=T3).pack(side="left", padx=(0, 16))
        ctk.CTkButton(tb_in, text="Select All", width=90, height=24,
                      fg_color=CARD, hover_color=CARD2, text_color=ACC, font=FNs,
                      corner_radius=4, command=lambda: [v.set(True) for v in self._checks]
                      ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(tb_in, text="Select None", width=90, height=24,
                      fg_color=CARD, hover_color=CARD2, text_color=T2, font=FNs,
                      corner_radius=4, command=lambda: [v.set(False) for v in self._checks]
                      ).pack(side="left")

        # Chapter list
        list_frame = ctk.CTkScrollableFrame(self, fg_color=BG,
                                            scrollbar_button_color=BDR2)
        list_frame.pack(fill="both", expand=True, padx=0, pady=0)

        for i, ch in enumerate(self._chapters):
            var = ctk.BooleanVar(value=True)
            self._checks.append(var)
            row = ctk.CTkFrame(list_frame, fg_color=CARD, corner_radius=6)
            row.pack(fill="x", padx=14, pady=(0, 4))
            row_in = ctk.CTkFrame(row, fg_color="transparent")
            row_in.pack(fill="x", padx=10, pady=6)

            cb = ctk.CTkCheckBox(row_in, text="", variable=var,
                                 fg_color=ACCd, hover_color=ACC2, checkmark_color=ACC, width=20)
            cb.pack(side="left")

            # Chapter number
            ctk.CTkLabel(row_in, text=f"{i + 1:3d}.", font=FNs,
                         text_color=T3, width=36, anchor="e").pack(side="left")

            # Title
            ch_title = ch.get("title", "") or f"Chapter {i + 1}"
            ctk.CTkLabel(row_in, text=ch_title[:52], font=FN,
                         text_color=T1, anchor="w").pack(side="left", padx=(8, 0), fill="x", expand=True)

            # Timestamps
            start = self._ts(ch.get("start_time", 0))
            end = self._ts(ch.get("end_time", 0))
            dur_s = (ch.get("end_time", 0) or 0) - (ch.get("start_time", 0) or 0)
            dur = self._ts(dur_s)
            ctk.CTkLabel(row_in,
                         text=f"{start} – {end}  ({dur})",
                         font=FNs, text_color=T3, anchor="e").pack(side="right")

        # Footer buttons
        ftr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=56)
        ftr.pack(fill="x");
        ftr.pack_propagate(False)
        ftr_in = ctk.CTkFrame(ftr, fg_color="transparent")
        ftr_in.pack(fill="x", padx=14, pady=10)

        ctk.CTkButton(ftr_in, text="Cancel", width=100, height=36,
                      fg_color=BDR2, hover_color=CARD2, text_color=T2, font=FN,
                      corner_radius=6, command=self.destroy).pack(side="left", padx=(0, 10))

        self._queue_btn = ctk.CTkButton(ftr_in,
                                        text="  ▤  Queue Selected Chapters", height=36,
                                        fg_color=ACCd, hover_color=ACC2, text_color=ACC, font=FNhdr,
                                        corner_radius=6, border_width=1, border_color=ACC2,
                                        command=self._queue)
        self._queue_btn.pack(side="left", fill="x", expand=True)
        tip(self._queue_btn,
            "Add each selected chapter as a separate download.\n"
            "Chapter timestamps are passed to yt-dlp's download_sections.\n"
            "Requires FFmpeg for accurate cuts.")

    def _queue(self):
        selected = [
            (self._chapters[i], var.get())
            for i, var in enumerate(self._checks)
            if var.get()
        ]
        if not selected:
            messagebox.showwarning("No Selection",
                                   "Please select at least one chapter.", parent=self)
            return

        mgr = self._parent.mgr
        quality = self._quality
        as_mp3 = self._as_mp3
        save_dir = self._save_dir
        base_title = self._info.get("title", "Video")

        for ch_idx, (ch, _) in enumerate(selected, start=1):
            ch_title = ch.get("title", "") or f"Chapter {ch_idx}"
            start_secs = ch.get("start_time", 0) or 0
            end_secs = ch.get("end_time", 0) or 0
            start = self._ts(start_secs)  # H:MM:SS for display only
            end = self._ts(end_secs)
            item_title = f"{base_title} — {ch_title}"
            it = DLItem(
                self._url,
                title=item_title[:120],
                quality=quality,
                as_mp3=as_mp3,
                save_dir=save_dir,
                # Store as raw seconds so yt-dlp download_sections parses correctly.
                # H:MM:SS format is NOT supported by download_sections — use floats.
                clip_start=str(float(start_secs)),
                clip_end=str(float(end_secs)),
                group_title=base_title,
                chapter_num=ch_idx,
                embed_metadata=self._settings.get("embed_metadata", True),
                save_thumbnail=self._settings.get("save_thumbnail", False),
            )
            mgr.push(it)

        self.grab_release()
        self.destroy()


# ══════════════════════════════════════════════════════════════
# BROWSER EXTENSION HTTP ENDPOINT
# ══════════════════════════════════════════════════════════════

class ExtensionServer:
    """
    Minimal HTTP server (loopback only, port 47392 by default) that accepts
    POST /download  { "url": "..." }  from the JBA browser extension.

    The extension sends:  POST http://127.0.0.1:47392/download
                          Content-Type: application/json
                          Body: {"url": "https://..."}

    CORS headers allow browser extension content scripts to call it directly.
    Degrades silently if the port is already in use.
    """

    _EXTENSION_DIR = CFG_DIR / "browser_extension"

    def __init__(self, app, settings: dict):
        self._app = app
        self._settings = settings
        self._server = None
        self._thread = None

    def start(self):
        if not self._settings.get("ext_server_enabled", True):
            return
        port = int(self._settings.get("ext_server_port", 47392))
        app = self._app

        import http.server, json as _json

        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass  # silence access log

            def _cors(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

            def do_OPTIONS(self):
                self.send_response(204)
                self._cors();
                self.end_headers()

            def do_POST(self):
                if self.path != "/download":
                    self.send_response(404);
                    self.end_headers();
                    return
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    body = self.rfile.read(length)
                    data = _json.loads(body)
                    url = (data.get("url", "") or "").strip()
                    if url and (url.startswith("http://") or url.startswith("https://")):
                        # Queue the download on the Tk main thread
                        app.after(0, lambda u=url: app._queue_from_extension(u))
                        self.send_response(200)
                        self._cors()
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        self.wfile.write(b'{"status":"queued"}')
                    else:
                        self.send_response(400);
                        self._cors();
                        self.end_headers()
                        self.wfile.write(b'{"error":"invalid url"}')
                except Exception:
                    self.send_response(500);
                    self._cors();
                    self.end_headers()

            def do_GET(self):
                """Status endpoint — lets the extension check if JBA is running."""
                if self.path == "/ping":
                    self.send_response(200)
                    self._cors()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"app":"JBA Video Downloader","running":true}')
                else:
                    self.send_response(404);
                    self.end_headers()

        try:
            import socketserver as _ss
            srv = _ss.TCPServer(("127.0.0.1", port), _Handler)
            srv.allow_reuse_address = True
            self._server = srv
            self._thread = threading.Thread(target=srv.serve_forever, daemon=True)
            self._thread.start()
            print(f"[JBA Extension] HTTP endpoint active on http://127.0.0.1:{port}")
        except OSError:
            print(f"[JBA Extension] Port {port} in use — extension server not started.")

    def stop(self):
        if self._server:
            try:
                self._server.shutdown()
            except Exception:
                pass

    def write_extension_files(self):
        """Write the Chrome/Firefox extension files to ~/.jba_downloader/browser_extension/"""
        d = self._EXTENSION_DIR
        d.mkdir(parents=True, exist_ok=True)
        port = int(self._settings.get("ext_server_port", 47392))

        # ── Generate icons from jicon.ico or draw simple PNG fallback ─────────
        for size in (16, 48, 128):
            icon_path = d / f"icon{size}.png"
            if icon_path.exists(): continue  # don't overwrite user-replaced icons
            generated = False
            # Try to convert jicon.ico → PNG
            if self._app._icon_path and os.path.isfile(self._app._icon_path):
                try:
                    from PIL import Image as _PILImg
                    img = _PILImg.open(self._app._icon_path).resize(
                        (size, size), _PILImg.LANCZOS).convert("RGBA")
                    img.save(str(icon_path), "PNG")
                    generated = True
                except Exception:
                    pass
            if not generated:
                # Fallback: write a minimal 1×1 blue PNG (valid, won't crash Chrome)
                try:
                    # Minimal valid PNG bytes for a solid cyan pixel, scaled via CSS
                    import struct, zlib
                    def _make_png(w, h, color=(0, 200, 255, 255)):
                        raw = b""
                        for _ in range(h):
                            raw += b"\x00" + bytes(color) * w
                        idat = zlib.compress(raw)

                        def chunk(tag, data):
                            c = struct.pack(">I", len(data)) + tag + data
                            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

                        png = b"\x89PNG\r\n\x1a\n"
                        png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                        png += chunk(b"IDAT", idat)
                        png += chunk(b"IEND", b"")
                        return png

                    icon_path.write_bytes(_make_png(size, size))
                    generated = True
                except Exception:
                    pass

        # ── manifest.json ──────────────────────────────────────────────────────
        manifest = {
            "manifest_version": 3,
            "name": "JBA Video Downloader",
            "version": "1.1",
            "description": "Send any video page to JBA Video Downloader with one click.",
            "permissions": ["activeTab", "tabs"],
            "host_permissions": [f"http://127.0.0.1:{port}/*"],
            "action": {
                "default_popup": "popup.html",
                "default_icon": {
                    "16": "icon16.png",
                    "48": "icon48.png",
                    "128": "icon128.png"
                }
            },
            "icons": {
                "16": "icon16.png",
                "48": "icon48.png",
                "128": "icon128.png"
            }
        }
        import json as _j
        (d / "manifest.json").write_text(_j.dumps(manifest, indent=2), encoding="utf-8")

        # ── popup.html — no inline scripts (MV3 CSP requirement) ───────────────
        popup_html = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="popup.css">
</head>
<body>
<h2>&#9654; JBA VIDEO DOWNLOADER</h2>
<div class="lbl">Current page</div>
<div class="url" id="url-display">Detecting URL&#8230;</div>
<button id="dl-btn" disabled>&#8595; Download with JBA</button>
<div class="status" id="status"></div>
<script src="popup.js"></script>
</body>
</html>"""
        (d / "popup.html").write_text(popup_html, encoding="utf-8")

        # ── popup.css ──────────────────────────────────────────────────────────
        popup_css = """\
body {
  font-family: Consolas, monospace;
  background: #111827;
  color: #E8F0FF;
  margin: 0;
  padding: 16px;
  min-width: 300px;
  max-width: 400px;
}
h2 {
  color: #00C8FF;
  margin: 0 0 10px;
  font-size: 14px;
  letter-spacing: 1px;
}
.lbl {
  font-size: 10px;
  color: #445570;
  text-transform: uppercase;
  letter-spacing: .5px;
  margin-bottom: 3px;
}
.url {
  font-size: 11px;
  color: #8898B8;
  word-break: break-all;
  background: #0D1120;
  padding: 6px 8px;
  border-radius: 4px;
  min-height: 30px;
  margin-bottom: 10px;
}
button {
  background: #032D42;
  color: #00C8FF;
  border: 1px solid #0090BB;
  border-radius: 6px;
  padding: 11px 16px;
  width: 100%;
  cursor: pointer;
  font-family: inherit;
  font-size: 13px;
  font-weight: bold;
}
button:hover:not(:disabled) { background: #0090BB; color: #fff; }
button:disabled { opacity: .5; cursor: default; }
.status { font-size: 11px; margin-top: 8px; color: #8898B8; min-height: 16px; }
.ok   { color: #00E676; }
.err  { color: #FF3D57; }
.warn { color: #FFB300; }
"""
        (d / "popup.css").write_text(popup_css, encoding="utf-8")

        # ── popup.js — all logic in an external file (required by MV3 CSP) ─────
        # PORT is injected by Python as a literal integer in the JS source.
        popup_js = f"""\
// JBA Video Downloader — popup script
// MV3: no inline scripts; PORT baked in at extension-file generation time.
const PORT = {port};

// Chrome / Firefox API compatibility shim
var _api = (typeof browser !== 'undefined') ? browser : chrome;

var currentUrl = '';

function setUrl(url) {{
  currentUrl = url || '';
  var el  = document.getElementById('url-display');
  var btn = document.getElementById('dl-btn');
  var st  = document.getElementById('status');

  if (!currentUrl) {{
    el.textContent  = '(no URL detected)';
    btn.disabled    = true;
    st.textContent  = 'Could not read page URL.';
    st.className    = 'status warn';
    return;
  }}

  if (currentUrl.indexOf('http://') !== 0 && currentUrl.indexOf('https://') !== 0) {{
    el.textContent = currentUrl.substring(0, 80);
    btn.disabled   = true;
    st.textContent = 'Not a downloadable URL (must start with http/https).';
    st.className   = 'status warn';
    return;
  }}

  el.textContent = currentUrl.length > 90
    ? currentUrl.substring(0, 87) + '...'
    : currentUrl;
  btn.disabled   = false;
  st.textContent = '';
  st.className   = 'status';
}}

// Read the active tab URL via the tabs API
_api.tabs.query({{ active: true, currentWindow: true }}, function(tabs) {{
  var url = (tabs && tabs[0] && tabs[0].url) ? tabs[0].url : '';
  setUrl(url);
}});

document.getElementById('dl-btn').addEventListener('click', function() {{
  if (!currentUrl) return;
  var btn = document.getElementById('dl-btn');
  var st  = document.getElementById('status');
  btn.disabled   = true;
  btn.textContent = 'Sending...';
  st.textContent  = '';
  st.className    = 'status';

  fetch('http://127.0.0.1:' + PORT + '/download', {{
    method:  'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body:    JSON.stringify({{ url: currentUrl }})
  }})
  .then(function(r) {{ return r.json(); }})
  .then(function() {{
    st.textContent  = 'Queued in JBA!';
    st.className    = 'status ok';
    btn.textContent = 'Queued';
    setTimeout(function() {{
      btn.textContent = 'Download with JBA';
      btn.disabled    = false;
    }}, 2000);
  }})
  .catch(function() {{
    st.textContent  = 'JBA is not running. Launch the app first.';
    st.className    = 'status err';
    btn.textContent = 'Download with JBA';
    btn.disabled    = false;
  }});
}});
"""
        (d / "popup.js").write_text(popup_js, encoding="utf-8")

        readme = (
            f"JBA Video Downloader — Browser Extension\n"
            f"=========================================\n\n"
            f"Installation (Chrome / Edge / Brave):\n"
            f"  1. Open chrome://extensions/\n"
            f"  2. Enable 'Developer mode' (top right toggle).\n"
            f"  3. Click 'Load unpacked'.\n"
            f"  4. Select this folder:\n"
            f"     {d}\n\n"
            f"Installation (Firefox):\n"
            f"  1. Open about:debugging#/runtime/this-firefox\n"
            f"  2. Click 'Load Temporary Add-on…'\n"
            f"  3. Select the manifest.json file in this folder.\n\n"
            f"Usage:\n"
            f"  Navigate to any video page.\n"
            f"  Click the JBA extension icon in your browser toolbar.\n"
            f"  Click '↓ Download with JBA'.\n"
            f"  The URL is queued in JBA automatically.\n\n"
            f"Requires JBA to be running and the extension server enabled\n"
            f"(⚙ Settings → Network → Enable browser extension endpoint).\n\n"
            f"Port: {port}  (change in ⚙ Settings → Network)\n"
        )
        (d / "README.txt").write_text(readme, encoding="utf-8")
        return d


class HelpDialog(_JBADialog, ctk.CTkToplevel):
    """
    Comprehensive Help & Troubleshooting dialog.
    Left panel: section navigation.
    Right panel: scrollable Q&A content.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.title("JBA Video Downloader — Help & Troubleshooting")
        self.geometry("1000x680")
        self.minsize(780, 500)
        self.configure(fg_color=BG)
        self.transient(parent)

        # Try to apply icon from parent
        try:
            ico = parent.iconbitmap()
            if ico: self.iconbitmap(ico)
        except Exception:
            pass

        self._current_section = 0
        self._build()
        self._show_section(0)

        # Centre on screen
        self.update_idletasks()
        sw = self.winfo_screenwidth();
        sh = self.winfo_screenheight()
        w = 1000;
        h = 680
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
        self._init_dialog()  # remove OS title bar + enable dragging [HelpDialog]

    def _build(self):
        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=52)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="  ?  HELP & TROUBLESHOOTING",
                     font=("Courier New", 16, "bold"), text_color=ACC
                     ).pack(side="left", padx=16, pady=12)
        close_btn = ctk.CTkButton(hdr, text="✕", width=36, fg_color="transparent",
                                  hover_color=ERR, text_color=T2, font=FNb, corner_radius=4,
                                  command=self.destroy)
        close_btn.pack(side="right", padx=8)
        tip(close_btn, "Close the help window")

        # ── Search bar ────────────────────────────────────────────────────────
        search_row = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=46)
        search_row.pack(fill="x");
        search_row.pack_propagate(False)
        ctk.CTkLabel(search_row, text="  🔍", font=("Consolas", 14), text_color=T3
                     ).pack(side="left", padx=(12, 0), pady=8)
        self._search_var = tk.StringVar()
        self._search_job = None
        self._search_var.trace_add("write", lambda *_: self._schedule_search())
        search_ent = ctk.CTkEntry(search_row, textvariable=self._search_var,
                                  placeholder_text="Search help topics…",
                                  fg_color=CARD, border_color=BDR2, text_color=T1,
                                  placeholder_text_color=DIM, font=("Consolas", 12), height=32, corner_radius=4)
        search_ent.pack(side="left", fill="x", expand=True, padx=8, pady=7)
        clr = ctk.CTkButton(search_row, text="✕", width=30, height=30,
                            fg_color="transparent", hover_color=CARD2, text_color=T3,
                            font=("Consolas", 12), corner_radius=4,
                            command=lambda: self._search_var.set(""))
        clr.pack(side="left", padx=(0, 10))

        # ── Body: nav + content ───────────────────────────────────────────────
        body = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # Left nav panel
        nav_outer = ctk.CTkFrame(body, fg_color=CARD, corner_radius=0, width=232)
        nav_outer.grid(row=0, column=0, sticky="nsw")
        nav_outer.pack_propagate(False)
        ctk.CTkFrame(nav_outer, fg_color=BDR, width=1).pack(side="right", fill="y")
        self._nav_scroll = ctk.CTkScrollableFrame(nav_outer, fg_color=CARD,
                                                  scrollbar_button_color=BDR2, width=230)
        self._nav_scroll.pack(fill="both", expand=True)

        self._nav_buttons = []
        for i, (title, _) in enumerate(_HELP_SECTIONS):
            btn = ctk.CTkButton(self._nav_scroll, text=title,
                                height=40, corner_radius=4, anchor="w",
                                fg_color="transparent", hover_color=BDR2,
                                text_color=T2, font=("Consolas", 12),
                                command=lambda idx=i: self._show_section(idx))
            btn.pack(fill="x", padx=6, pady=2)
            self._nav_buttons.append(btn)

        # Right content panel
        self._content = ctk.CTkScrollableFrame(body, fg_color=BG,
                                               scrollbar_button_color=BDR2, scrollbar_button_hover_color=CARD2)
        self._content.grid(row=0, column=1, sticky="nsew")

        # ── Footer ────────────────────────────────────────────────────────────
        ftr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=36)
        ftr.pack(fill="x");
        ftr.pack_propagate(False)
        ctk.CTkLabel(ftr, text=f"  JBA Video Downloader v{VER}  ·  Powered by yt-dlp",
                     font=("Consolas", 11), text_color=T3).pack(side="left", padx=12, pady=8)
        ytdlp_link = ctk.CTkButton(ftr, text="yt-dlp GitHub ↗", width=120, height=24,
                                   fg_color="transparent", hover_color=CARD2, text_color=ACC2,
                                   font=("Consolas", 11), corner_radius=3,
                                   command=lambda: webbrowser.open("https://github.com/yt-dlp/yt-dlp"))
        ytdlp_link.pack(side="right", padx=10, pady=6)
        tip(ytdlp_link, "Open the yt-dlp project page in your browser")

    # ── Navigation ────────────────────────────────────────────────────────────

    def _show_section(self, idx: int):
        self._current_section = idx

        # Highlight active nav button
        for i, btn in enumerate(self._nav_buttons):
            btn.configure(
                fg_color=ACCd if i == idx else "transparent",
                text_color=ACC if i == idx else T2)

        self._render_section(_HELP_SECTIONS[idx])

    def _render_section(self, section: tuple):
        """Render a section's Q&A pairs into the content panel."""
        for w in self._content.winfo_children():
            w.destroy()
        title, items = section

        # Section title
        ctk.CTkLabel(self._content, text=title,
                     font=("Courier New", 17, "bold"), text_color=ACC,
                     anchor="w").pack(fill="x", padx=20, pady=(18, 10))
        ctk.CTkFrame(self._content, fg_color=BDR2, height=1
                     ).pack(fill="x", padx=20, pady=(0, 14))

        for q, a in items:
            self._qa_card(self._content, q, a)

        ctk.CTkFrame(self._content, fg_color="transparent", height=20).pack()

    def _qa_card(self, parent, question: str, answer: str):
        """
        Render one Q&A pair as a compact card.
        Uses plain tk widgets inside so height is determined only by text —
        no CTkFrame canvas overhead, no invisible internal padding.
        """
        # Outer CTkFrame for the rounded card border
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=8,
                            border_width=1, border_color=BDR)
        card.pack(fill="x", padx=20, pady=(0, 10))

        # ── Question row: accent bar + question text ───────────────────────────
        # Use grid so the 3-px bar spans exactly the height of the text row
        q_frame = tk.Frame(card, bg=CARD2)
        q_frame.pack(fill="x")

        # Left accent bar (3 px, same height as q_frame via place)
        q_frame.update_idletasks()  # ensure geometry is ready
        accent = tk.Frame(q_frame, bg=ACC, width=3)
        accent.place(x=0, y=0, relheight=1.0)  # fills exactly the row height

        # Question label (left-padded to clear the accent bar)
        q_lbl = tk.Label(q_frame,
                         text=question,
                         font=("Consolas", 13, "bold"),
                         fg=T1, bg=CARD2,
                         anchor="w", justify="left",
                         padx=14, pady=9,
                         wraplength=700)
        q_lbl.pack(fill="x", side="left", expand=True)

        # ── Answer text ────────────────────────────────────────────────────────
        a_lbl = tk.Label(card,
                         text=answer,
                         font=("Consolas", 12),
                         fg=T2, bg=CARD,
                         anchor="nw", justify="left",
                         padx=16, pady=12,
                         wraplength=700)
        a_lbl.pack(fill="x")

    # ── Search ────────────────────────────────────────────────────────────────

    def _schedule_search(self):
        """Debounce: cancel any pending search job and re-schedule 250 ms out."""
        if self._search_job:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
        self._search_job = self.after(250, self._do_search)

    def _do_search(self):
        self._search_job = None
        query = self._search_var.get().strip().lower()

        if not query:
            for btn in self._nav_buttons:
                btn.configure(state="normal")
            self._show_section(self._current_section)
            return

        # Dim nav buttons while search is active
        for btn in self._nav_buttons:
            btn.configure(fg_color="transparent", text_color=DIM)

        # Collect matches
        matches = []
        for sec_title, items in _HELP_SECTIONS:
            for q, a in items:
                if query in q.lower() or query in a.lower():
                    matches.append((sec_title, q, a))

        # Rebuild content panel (single pass — fast)
        for w in self._content.winfo_children():
            w.destroy()

        if not matches:
            ctk.CTkLabel(self._content,
                         text=f"\n\n  No results found for  '{self._search_var.get()}'",
                         font=("Consolas", 13, "bold"), text_color=T3
                         ).pack(anchor="w", padx=20, pady=20)
            return

        ctk.CTkLabel(self._content,
                     text=f"  Search results for  '{self._search_var.get()}'  —  {len(matches)} match{'es' if len(matches) != 1 else ''}",
                     font=("Courier New", 14, "bold"), text_color=ACC, anchor="w"
                     ).pack(fill="x", padx=20, pady=(18, 10))
        ctk.CTkFrame(self._content, fg_color=BDR2, height=1
                     ).pack(fill="x", padx=20, pady=(0, 14))

        for sec_title, q, a in matches:
            ctk.CTkLabel(self._content, text=f"  {sec_title}",
                         font=("Consolas", 11), text_color=T3, anchor="w"
                         ).pack(fill="x", padx=20, pady=(0, 4))
            self._qa_card(self._content, q, a)


# ══════════════════════════════════════════════════════════════
# MAIN APPLICATION
# ══════════════════════════════════════════════════════════════

class App(ctk.CTk):
    def __init__(self, icon_path: str = ""):
        # ── Create the one and only Tk root ───────────────────────────────────
        super().__init__()

        # Hide immediately — splash covers the screen during init
        self.withdraw()

        # Apply icon before anything is visible
        if icon_path:
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass
            try:
                self.wm_iconbitmap(icon_path)
            except Exception:
                pass

        # ── Show splash as Toplevel child (same Tk root = no conflict) ────────
        splash = SplashScreen(self, icon_path)
        splash.set_status("Initialising…")

        # ── App configuration ─────────────────────────────────────────────────
        self.settings = load_settings()

        # Apply saved theme palette before any widget is created
        _theme = self.settings.get("theme", "dark")
        _apply_palette(DARK_PAL if _theme == "dark" else LIGHT_PAL)

        self.ui_q = queue.Queue()
        self.mgr = Manager(self.settings, self.ui_q,
                           notify_cb=self._on_dl_complete_notify)
        self.cards: Dict[str, DLCard] = {}
        self.pl_headers: Dict[str, PLHeader] = {}
        self._sett_vis = False
        self._fetching = False
        self._icon_path = icon_path
        self._updater = YtdlpUpdater()
        self._updater.on_change(lambda: self.after(0, self._on_updater_change))
        self._tray = TrayManager(self, icon_path)
        self._ext_server = ExtensionServer(self, self.settings)
        self._ext_server.start()
        self._ext_server.write_extension_files()

        ctk.set_appearance_mode("dark" if self.settings.get("theme", "dark") == "dark" else "light")
        ctk.set_default_color_theme("dark-blue")
        self.title(APP)
        self.geometry("950x650")
        self.minsize(860, 560)
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # ── Build UI (heaviest step) ──────────────────────────────────────────
        splash.set_status("Building interface…")
        self._build_ui()

        # ── Restore saved downloads ───────────────────────────────────────────
        splash.set_status("Restoring downloads…")
        self.mgr.load()
        self._rebuild_list()
        self._update_stats()

        # ── Start background tasks ────────────────────────────────────────────
        self._poll()
        self.after(500, self.mgr._sched)
        self.after(4000, self._updater.check_async)
        # Register global hotkey Ctrl+Alt+J (needs keyboard or pynput)
        threading.Thread(target=self._setup_hotkey, daemon=True).start()
        # Start network connectivity + speed monitor
        self._start_net_monitor()

        # ── Tear down splash and reveal main window centred on screen ────────
        splash.set_status("Ready")
        splash.close()
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w = 950;
        h = 650
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        self.focus_force()
        # Start system tray (runs in its own daemon thread)
        self._tray.start()

    # ─── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self):

        # ── Header bar ────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=54)
        hdr.pack(fill="x");
        hdr.pack_propagate(False)

        app_lbl = ctk.CTkLabel(hdr, text="▶ JBA VIDEO DOWNLOADER",
                               font=FNhdr, text_color=ACC)
        app_lbl.pack(side="left", padx=20, pady=12)
        tip(app_lbl, f"{APP}  v{VER}\n"
                     "Powered by yt-dlp – supports YouTube, Vimeo, TikTok,\n"
                     "Dailymotion, Twitter/X and 1000+ other sites.")

        ctk.CTkLabel(hdr, text=f"v{VER}", font=("Consolas", 9), text_color=T2
                     ).pack(side="left", pady=16)

        self._stat_lbl = ctk.CTkLabel(hdr, text="", font=FNs, text_color=T2)
        self._stat_lbl.pack(side="right", padx=16)
        tip(self._stat_lbl, "Live queue statistics:\n"
                            "↓ actively downloading\n"
                            "◌ waiting in queue\n"
                            "✓ successfully completed\n"
                            "✗ failed with error")

        # ── Network status indicator ──────────────────────────────────────────
        net_frame = ctk.CTkFrame(hdr, fg_color="transparent")
        net_frame.pack(side="left", padx=(16, 0))

        self._net_dot = ctk.CTkLabel(net_frame, text="●", width=16,
                                     font=("Consolas", 14), text_color=DIM)
        self._net_dot.pack(side="left")

        self._net_lbl = ctk.CTkLabel(net_frame, text="Checking…",
                                     font=FNs, text_color=T3, width=110, anchor="w")
        self._net_lbl.pack(side="left", padx=(4, 0))
        tip(net_frame, "Network status — updated every 5 seconds.\n"
                       "Green ● = connected   Red ● = offline\n"
                       "Speed is measured by a small test download.")

        clear_btn = ctk.CTkButton(hdr, text="✕ Clear Completed", width=130, height=30,
                                  fg_color="transparent", hover_color=CARD2, text_color=T2, font=FNs,
                                  corner_radius=4, command=self._clear_completed)
        clear_btn.pack(side="right", padx=4)
        tip(clear_btn, "Remove all completed, cancelled, and failed entries from the list.\n"
                       "Downloaded files on disk are NOT affected.")

        self._sett_btn = ctk.CTkButton(hdr, text="⚙  Settings", width=100, height=30,
                                       fg_color="transparent", hover_color=CARD2, text_color=T2, font=FNs,
                                       corner_radius=4, command=self._toggle_settings)
        self._sett_btn.pack(side="right", padx=4)
        tip(self._sett_btn, "Toggle the settings panel.\n"
                            "Configure download folder, max parallel downloads, and default quality.")

        help_btn = ctk.CTkButton(hdr, text="?  Help", width=76, height=30,
                                 fg_color="transparent", hover_color=CARD2, text_color=T2, font=FNs,
                                 corner_radius=4, command=lambda: HelpDialog(self))
        help_btn.pack(side="right", padx=0)
        tip(help_btn, "Open the Help & Troubleshooting guide")

        transcribe_btn = ctk.CTkButton(hdr, text="◈  Transcribe", width=110, height=30,
                                       fg_color="transparent", hover_color=CARD2, text_color=T2, font=FNs,
                                       corner_radius=4,
                                       command=lambda: TranscribeDialog(self, None, self.settings))
        transcribe_btn.pack(side="right", padx=0)
        tip(transcribe_btn, "Transcribe any audio or video file\n"
                            "Browse a local file  ·  paste any URL\n"
                            "Powered by OpenAI Whisper")

        _is_dark = self.settings.get("theme", "dark") == "dark"
        self._theme_btn = ctk.CTkButton(hdr,
                                        text="☀" if _is_dark else "☾",
                                        width=36, height=30,
                                        fg_color="transparent", hover_color=CARD2,
                                        text_color=T2, font=("Consolas", 15),
                                        corner_radius=4, command=self._toggle_theme)
        self._theme_btn.pack(side="right", padx=0)
        tip(self._theme_btn,
            "Switch to Light theme" if _is_dark else "Switch to Dark theme")

        # ── Top area – URL input + collapsible settings ───────────────────────
        self._top = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0)
        self._top.pack(fill="x")

        url_area = ctk.CTkFrame(self._top, fg_color="transparent")
        url_area.pack(fill="x", padx=18, pady=(12, 8))

        url_lbl = ctk.CTkLabel(url_area, text="URL", font=("Consolas", 10, "bold"),
                               text_color=T3, width=28)
        url_lbl.pack(side="left")
        tip(url_lbl, "Paste a video or playlist URL from any supported site.\n"
                     "Press Enter or click DOWNLOAD.")

        self._url_var = tk.StringVar()
        self._url_entry = ctk.CTkEntry(url_area, textvariable=self._url_var,
                                       placeholder_text="Paste video or playlist URL  (YouTube, Vimeo, TikTok, Dailymotion …)",
                                       fg_color=CARD, border_color=BDR2, text_color=T1,
                                       placeholder_text_color=DIM, font=FN, height=40, corner_radius=6)
        self._url_entry.pack(side="left", fill="x", expand=True, padx=(8, 6))
        self._url_entry.bind("<Return>", lambda e: self._on_add())
        tip(self._url_entry,
            "Enter a video or playlist URL.\n"
            "• Single video → queued immediately\n"
            "• Playlist → dialog asks single or all\n"
            "Press Enter or click ↓ DOWNLOAD to start.")

        paste_btn = ctk.CTkButton(url_area, text="⧉", width=36, height=40,
                                  corner_radius=4, fg_color=CARD, hover_color=CARD2, text_color=T2,
                                  font=("Consolas", 14), command=self._paste_url)
        paste_btn.pack(side="left", padx=(0, 4))
        tip(paste_btn, "Paste URL from clipboard into the URL field\n(Ctrl+V also works)")

        self._qual_var = ctk.StringVar(value=self.settings.get("quality", "Best"))
        qual_menu = ctk.CTkComboBox(url_area, values=QNAMES, variable=self._qual_var,
                                    fg_color=CARD, border_color=BDR2, button_color=BDR2,
                                    button_hover_color=CARD2, dropdown_fg_color=CARD2,
                                    dropdown_hover_color=BDR2, text_color=T1, font=FNs,
                                    width=95, height=40, corner_radius=6)
        qual_menu.pack(side="left", padx=(0, 4))
        tip(qual_menu,
            "Video quality to download:\n"
            "• Best  – highest resolution available (default)\n"
            "• 1080p / 720p / 480p / 360p  – capped resolution\n"
            "• MP3  – audio only, converted via FFmpeg\n"
            "Availability depends on the source site.")

        self._mp3_var = ctk.BooleanVar(value=self.settings.get("as_mp3", False))
        mp3_cb = ctk.CTkCheckBox(url_area, text="MP3", variable=self._mp3_var,
                                 fg_color=ACCd, hover_color=ACC2, checkmark_color=ACC,
                                 text_color=T2, font=FNs)
        mp3_cb.pack(side="left", padx=(0, 8))
        tip(mp3_cb,
            "Force audio-only download and convert to MP3 (192 kbps).\n"
            "FFmpeg must be installed and on your system PATH.")

        self._dl_btn = ctk.CTkButton(url_area, text="  ↓  DOWNLOAD",
                                     height=40, width=140, fg_color=ACCd, hover_color=ACC2,
                                     text_color=ACC, font=FNhdr, corner_radius=6,
                                     border_width=1, border_color=ACC2, command=self._on_add)
        self._dl_btn.pack(side="left")
        tip(self._dl_btn,
            "Fetch video/playlist info and add to the download queue.\n"
            "• Playlist URLs show a dialog to choose single or all videos.\n"
            "• Shortcut: press Enter in the URL field.")

        batch_btn = ctk.CTkButton(url_area, text="⋮", width=36, height=40,
                                  fg_color=CARD, hover_color=CARD2, text_color=T2,
                                  font=("Consolas", 16), corner_radius=6,
                                  command=self._open_batch)
        batch_btn.pack(side="left", padx=(6, 0))
        tip(batch_btn, "Batch Download — paste or import multiple URLs at once\n"
                       "One URL per line, duplicates ignored")

        self._scheduled_time = ""  # "" = start immediately; ISO string = scheduled
        sched_btn = ctk.CTkButton(url_area, text="⏰", width=36, height=40,
                                  fg_color=CARD, hover_color=CARD2, text_color=T2,
                                  font=("Consolas", 15), corner_radius=6,
                                  command=self._open_scheduler)
        sched_btn.pack(side="left", padx=(4, 0))
        tip(sched_btn, "Schedule download — set a future date/time to start\n"
                       "Orange = schedule active; click again to clear")

        # ── Settings launches as a popup window (no inline panel) ───────────────
        # _sett_frame/_sett_inner kept as dummy references so _rebuild_ui doesn't crash
        self._sett_frame = ctk.CTkFrame(self._top, fg_color="transparent")
        self._sett_inner = ctk.CTkFrame(self._sett_frame, fg_color=CARD, corner_radius=8)
        # (not packed — settings open in SettingsDialog instead)

        # Separator
        ctk.CTkFrame(self, fg_color=BDR, height=1).pack(fill="x")

        # ── Downloads sub-header ──────────────────────────────────────────────
        dl_bar = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        dl_bar.pack(fill="x")
        dl_inner = ctk.CTkFrame(dl_bar, fg_color="transparent")
        dl_inner.pack(fill="x", padx=18, pady=5)

        dl_hdr_lbl = ctk.CTkLabel(dl_inner, text="DOWNLOADS",
                                  font=("Consolas", 9, "bold"), text_color=T3)
        dl_hdr_lbl.pack(side="left")
        tip(dl_hdr_lbl, "Download queue – newest items at the top.\n"
                        "State is saved automatically and restored on relaunch.")

        self._count_lbl = ctk.CTkLabel(dl_inner, text="", font=FNs, text_color=T2)
        self._count_lbl.pack(side="left", padx=10)
        tip(self._count_lbl, "Queue summary: total items  ·  ↓ downloading  ·  ◌ pending")

        hist_btn = ctk.CTkButton(dl_inner, text="📊 History", width=90, height=26,
                                 fg_color="transparent", hover_color=CARD2, text_color=T2, font=FNs,
                                 corner_radius=4, command=lambda: HistoryDialog(self))
        hist_btn.pack(side="right", padx=(8, 0))
        tip(hist_btn, "View all-time download history and statistics")

        # ── Search / filter bar ───────────────────────────────────────────────
        search_bar = ctk.CTkFrame(self, fg_color=SURF, corner_radius=0, height=40)
        search_bar.pack(fill="x");
        search_bar.pack_propagate(False)
        sb_inner = ctk.CTkFrame(search_bar, fg_color="transparent")
        sb_inner.pack(fill="x", padx=14, pady=4)

        ctk.CTkLabel(sb_inner, text="🔍", font=("Consolas", 13),
                     text_color=T3).pack(side="left", padx=(0, 6))
        self._filter_var = tk.StringVar()
        self._filter_var.trace_add("write", lambda *_: self._apply_filter())
        filter_ent = ctk.CTkEntry(sb_inner, textvariable=self._filter_var,
                                  placeholder_text="Filter by title, URL, status, quality…",
                                  fg_color=CARD, border_color=BDR2, text_color=T1,
                                  placeholder_text_color=DIM, font=FNs, height=28, corner_radius=4)
        filter_ent.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tip(filter_ent, "Live filter — searches title, URL, status and quality.\n"
                        "Clear to show all downloads.")
        filter_clr = ctk.CTkButton(sb_inner, text="✕", width=26, height=26,
                                   fg_color="transparent", hover_color=CARD2, text_color=T3,
                                   font=FNs, corner_radius=4,
                                   command=lambda: self._filter_var.set(""))
        filter_clr.pack(side="left")
        tip(filter_clr, "Clear filter and show all downloads")

        # Status-filter chips
        self._status_filter_var = tk.StringVar(value="all")
        chips_frame = ctk.CTkFrame(sb_inner, fg_color="transparent")
        chips_frame.pack(side="left", padx=(10, 0))
        for val, label in [("all", "All"), ("downloading", "↓"), ("pending", "◌"),
                           ("completed", "✓"), ("error", "✗")]:
            color = SC.get(val, T2) if val != "all" else T2
            btn = ctk.CTkButton(chips_frame, text=label, width=32, height=24,
                                fg_color=CARD if val != "all" else CARD2,
                                hover_color=BDR2, text_color=color, font=FNs, corner_radius=12,
                                command=lambda v=val: self._set_status_filter(v))
            btn.pack(side="left", padx=2)
            tip(btn, f"Show only {val} downloads" if val != "all" else "Show all downloads")

        # ── Drag-and-drop URL onto the main window ────────────────────────────
        # Works natively on Windows/macOS via tk DnD; on Linux needs tkinterdnd2.
        # Gracefully degrades if neither is available.
        self._setup_dnd()

        # ── Scrollable download list ──────────────────────────────────────────
        self._scroll = ctk.CTkScrollableFrame(self, fg_color=BG,
                                              scrollbar_button_color=BDR2, scrollbar_button_hover_color=CARD2)
        self._scroll.pack(fill="both", expand=True)

        # Suppress intermediate redraws while scrolling to prevent card glitches.
        # We pause structural rebuilds during scroll and resume 120ms after it stops.
        self._scroll_pending = False

        def _on_scroll_start(e):
            self._scroll_pending = True

        def _on_scroll_end(e=None):
            self._scroll_pending = False

        try:
            canvas = self._scroll._parent_canvas
            canvas.bind("<MouseWheel>", _on_scroll_start, add="+")
            canvas.bind("<ButtonRelease-4>", _on_scroll_end, add="+")
            canvas.bind("<ButtonRelease-5>", _on_scroll_end, add="+")

            # Schedule resume after wheel stops
            def _wheel_end(e):
                self.after(120, _on_scroll_end)

            canvas.bind("<MouseWheel>", _wheel_end, add="+")
        except Exception:
            pass

    def _build_settings_panel(self):
        """No-op — settings are now managed by SettingsDialog popup."""
        pass

    def _toggle_theme(self):
        """Switch between dark and light theme without restarting."""
        new_theme = "light" if self.settings.get("theme", "dark") == "dark" else "dark"
        self.settings["theme"] = new_theme
        save_settings(self.settings)
        _apply_palette(DARK_PAL if new_theme == "dark" else LIGHT_PAL)
        ctk.set_appearance_mode("dark" if new_theme == "dark" else "light")
        self._rebuild_ui()

    def _rebuild_ui(self):
        """
        Destroy and recreate the entire UI after a palette change.
        Download state (Manager, items, groups) is preserved — only
        the visual layer is torn down and rebuilt with the new colours.
        """
        # Preserve stateful vars that live in the UI
        url_val = self._url_var.get() if hasattr(self, "_url_var") else ""
        qual_val = self._qual_var.get() if hasattr(self, "_qual_var") else self.settings.get("quality", "Best")
        mp3_val = self._mp3_var.get() if hasattr(self, "_mp3_var") else False
        sett_vis = self._sett_vis

        # Destroy all current child widgets
        for child in self.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass

        # Reset UI state flags
        self._sett_vis = False
        self.cards = {}
        self.pl_headers = {}

        # Update main window background
        self.configure(fg_color=BG)

        # Rebuild everything from scratch
        self._build_ui()

        # Restore transient UI state
        self._url_var.set(url_val)
        self._qual_var.set(qual_val)
        self._mp3_var.set(mp3_val)
        if sett_vis:
            self._toggle_settings()

        self._rebuild_list()
        self._update_stats()

    # ─── Settings Controls ─────────────────────────────────────────────────────

    def _toggle_settings(self):
        """Open the Settings popup window (or focus it if already open)."""
        # Check if a settings window is already open
        for w in self.winfo_children():
            if isinstance(w, SettingsDialog):
                try:
                    w.lift(); w.focus_force()
                except Exception:
                    pass
                return
        SettingsDialog(self)

    def _open_settings_from_error(self):
        """Open settings window (called from ErrorDetailDialog)."""
        self._toggle_settings()

    # ─── yt-dlp Updater UI ────────────────────────────────────────────────────

    def _ytdlp_check(self):
        u = self._updater
        if u.state == "update_available":
            # Second click → perform the update
            self._ytdlp_btn.configure(state="disabled", text="Updating…")
            self._ytdlp_pbar.pack(side="right", padx=(0, 8))
            self._ytdlp_pbar.set(0)
            u.update_async(progress_cb=lambda f: self.after(0,
                                                            lambda frac=f: self._ytdlp_pbar.set(frac)))
        else:
            # First click → check for updates
            u.check_async()

    def _on_updater_change(self):
        """Called on the main thread whenever updater state changes."""
        u = self._updater
        if not hasattr(self, "_ytdlp_btn"): return  # panel not built yet

        # Always show current version
        self._ytdlp_ver_lbl.configure(text=f"v{u.current_version}")

        if u.state == "checking":
            self._ytdlp_btn.configure(state="disabled", text="Checking…",
                                      text_color=T3, fg_color=CARD)
            self._ytdlp_latest_lbl.configure(text="")

        elif u.state == "up_to_date":
            self._ytdlp_btn.configure(state="normal", text="✓ Up to date",
                                      text_color=OK, fg_color=CARD)
            self._ytdlp_latest_lbl.configure(text="")
            tip(self._ytdlp_btn, f"yt-dlp {u.current_version} is the latest version.")

        elif u.state == "update_available":
            self._ytdlp_btn.configure(state="normal",
                                      text=f"↑ Update to {u.latest_version}",
                                      text_color=WARN, fg_color=CARD,
                                      hover_color=CARD2)
            self._ytdlp_latest_lbl.configure(
                text=f"→ {u.latest_version}", text_color=WARN)
            tip(self._ytdlp_btn,
                f"yt-dlp {u.latest_version} is available (you have {u.current_version}).\n"
                "Click to download and install — takes effect immediately.\n"
                "Installed to: ~/.jba_downloader/yt_dlp_pkg/\n"
                "No recompile of the exe needed.")

        elif u.state == "updating":
            self._ytdlp_btn.configure(state="disabled", text="Installing…",
                                      text_color=ACC, fg_color=CARD)

        elif u.state == "updated":
            self._ytdlp_pbar.pack_forget()
            self._ytdlp_btn.configure(state="normal",
                                      text=f"✓ Updated to {u.current_version}",
                                      text_color=OK, fg_color=CARD)
            self._ytdlp_latest_lbl.configure(text="")
            tip(self._ytdlp_btn,
                f"yt-dlp successfully updated to {u.current_version}.\n"
                "The new version is active immediately — no restart needed.")

        elif u.state == "error":
            self._ytdlp_pbar.pack_forget()
            self._ytdlp_btn.configure(state="normal", text="⚠ Retry",
                                      text_color=ERR, fg_color=CARD)
            self._ytdlp_latest_lbl.configure(
                text=u.error_msg[:40], text_color=ERR)
            tip(self._ytdlp_btn,
                f"Update check failed:\n{u.error_msg}\n\nClick to retry.")

    def _setup_dnd(self):
        """
        Attach drag-and-drop URL handling to the main window.
        Tries tkinterdnd2 first (cross-platform), then falls back to
        native Tk DnD (Windows/macOS only via tkdnd), then gives up
        gracefully — app works fine without it.
        """

        def _handle_drop(url: str):
            url = url.strip().strip("{}")  # Windows wraps paths in {}
            if url.startswith("http://") or url.startswith("https://"):
                self._url_var.set(url)
                self._on_add()

        # Try tkinterdnd2
        try:
            import tkinterdnd2 as _dnd  # noqa
            self.drop_target_register(_dnd.DND_TEXT)
            self.dnd_bind("<<Drop>>", lambda e: _handle_drop(e.data))
            return
        except Exception:
            pass

        # Try native Tk DnD (Tk 8.6+ on Windows/macOS)
        try:
            self.tk.call("package", "require", "tkdnd")

            def _dnd_drop(e):
                _handle_drop(self.tk.eval("tkdnd::drop_target get [winfo id .]") or "")

            self.tk.call("tkdnd::drop_target", "register", self._w, "text/uri-list")
            self.bind("<<Drop>>", _dnd_drop)
        except Exception:
            pass  # DnD not available — silently continue

    def _paste_url(self):
        try:
            self._url_var.set(self.clipboard_get())
        except:
            pass

    def _open_scheduler(self):
        dlg = SchedulerDialog(self)
        self.wait_window(dlg)
        self._scheduled_time = dlg.scheduled_time
        # Visual feedback — find the schedule button and highlight if active
        # (button is in url_area, reached via _top frame children)
        for w in self.winfo_children():
            try:
                for row in w.winfo_children():
                    for child in row.winfo_children():
                        try:
                            if hasattr(child, 'cget') and child.cget("text") == "⏰":
                                child.configure(
                                    text_color=WARN if self._scheduled_time else T2)
                        except Exception:
                            pass
            except Exception:
                pass

    def _confirm_duplicate(self, existing: DLItem) -> bool:
        """
        Show a dialog when a URL is already in the queue.
        Returns True  → user wants to download again anyway.
        Returns False → user chose to skip / cancel.
        """
        status_str = existing.status.upper()
        title_str = existing.title[:60] if existing.title != existing.url else "(no title)"
        msg = (
            f"This URL is already in your queue:\n\n"
            f"  Title  : {title_str}\n"
            f"  Status : {status_str}\n\n"
            f"Download it again anyway?"
        )
        return messagebox.askyesno(
            "Duplicate Detected", msg, parent=self,
            default=messagebox.NO)

    def _open_batch(self):
        dlg = BatchInputDialog(self)
        self.wait_window(dlg)
        if not dlg.urls: return
        quality = self._qual_var.get()
        as_mp3 = self._mp3_var.get()
        save_dir = self.settings.get("download_dir", "")
        sched = getattr(self, "_scheduled_time", "")
        thumb = self.settings.get("save_thumbnail", False)
        meta = self.settings.get("embed_metadata", True)
        skipped = 0
        queued = 0
        for url in dlg.urls:
            if self.mgr.find_duplicate(url):
                skipped += 1
                continue
            it = DLItem(url, title=url, quality=quality, as_mp3=as_mp3,
                        save_dir=save_dir, scheduled_time=sched,
                        save_thumbnail=thumb, embed_metadata=meta)
            self.mgr.push(it)
            queued += 1
        if skipped:
            messagebox.showinfo(
                "Batch — Duplicates Skipped",
                f"{queued} URL{'s' if queued != 1 else ''} queued.\n"
                f"{skipped} duplicate{'s' if skipped != 1 else ''} already in queue "
                f"{'were' if skipped != 1 else 'was'} skipped.",
                parent=self)

    # ─── Add Download ──────────────────────────────────────────────────────────

    def _on_add(self):
        url = self._url_var.get().strip()
        if not url:
            messagebox.showwarning("No URL", "Please paste a video URL first.")
            return
        if self._fetching: return
        self._set_fetching(True)
        threading.Thread(target=self._fetch_and_add, args=(url,), daemon=True).start()

    def _set_fetching(self, v):
        self._fetching = v
        if v:
            self._dl_btn.configure(state="disabled", text="  ⌛  Fetching...")
        else:
            self._dl_btn.configure(state="normal", text="  ↓  DOWNLOAD")

    def _fetch_and_add(self, url):
        info = self.mgr.engine.fetch_info(url)
        self.after(0, lambda: self._process_info(url, info))

    def _process_info(self, url, info):
        self._set_fetching(False)
        quality = self._qual_var.get()
        as_mp3 = self._mp3_var.get()
        save_dir = self.settings.get("download_dir", "")
        show_preview = self.settings.get("show_preview", True)
        sched = getattr(self, "_scheduled_time", "")
        thumb = self.settings.get("save_thumbnail", False)
        meta = self.settings.get("embed_metadata", True)

        sub_opts = dict(subtitles=False, sub_lang="en", sub_embed=True, sub_format="srt")
        clip_opts = dict(clip_start="", clip_end="")
        extra = dict(scheduled_time=sched, save_thumbnail=thumb, embed_metadata=meta)

        if info is None:
            # Even without info, check for duplicate URL
            dup = self.mgr.find_duplicate(url)
            if dup and not self._confirm_duplicate(dup):
                self._url_var.set("");
                return
            it = DLItem(url, title=url, quality=quality, as_mp3=as_mp3,
                        save_dir=save_dir, **sub_opts, **clip_opts, **extra)
            self.mgr.push(it);
            self._url_var.set("");
            return

        is_playlist = (info.get("_type") == "playlist" and
                       info.get("entries") and len(info.get("entries", [])) > 1)

        # ── Single video duplicate check ───────────────────────────────────────
        if not is_playlist:
            dup = self.mgr.find_duplicate(url)
            if dup and not self._confirm_duplicate(dup):
                self._url_var.set("");
                return

        if show_preview and not is_playlist:
            dlg = PreviewDialog(self, info, url, quality, as_mp3, save_dir)
            self.wait_window(dlg)
            if not dlg.confirmed: return
            if getattr(dlg, "chapter_mode", False):
                # The initial fetch used extract_flat which omits chapter data.
                # Re-fetch fully so ChapterDialog gets the actual chapter list.
                self._set_fetching(True)
                self._dl_btn.configure(text="  ⌛  Loading chapters…")

                def _load_chapters():
                    full = self.mgr.engine.fetch_full_info(url)
                    self.after(0, lambda: _open_chapter_dlg(full or info))

                def _open_chapter_dlg(full_info):
                    self._set_fetching(False)
                    if not full_info.get("chapters"):
                        messagebox.showinfo(
                            "No Chapters",
                            "This video has no chapter markers.\n\n"
                            "Use the Clip / Time Range option in the preview\n"
                            "to download a specific time range instead.",
                            parent=self)
                        self._url_var.set("");
                        return
                    ChapterDialog(self, full_info, url, quality,
                                  as_mp3, save_dir, self.settings)
                    self._url_var.set("")

                threading.Thread(target=_load_chapters, daemon=True).start()
                return
            sub_opts = dlg.sub_opts
            clip_opts = dlg.clip_opts

        if is_playlist:
            dlg = PLDialog(self, info, url, self.settings)
            self.wait_window(dlg)
            choice = dlg.choice
            if choice is None: return
            if choice == "single":
                entry = info["entries"][0] if info.get("entries") else None
                entry_url = (entry.get("url") or entry.get("webpage_url") or url) if entry else url
                entry_title = entry.get("title", "") if entry else ""
                # Duplicate check for single entry from playlist
                dup = self.mgr.find_duplicate(entry_url)
                if dup and not self._confirm_duplicate(dup):
                    self._url_var.set("");
                    return
                it = DLItem(entry_url, title=entry_title, quality=quality,
                            as_mp3=as_mp3, save_dir=save_dir,
                            **sub_opts, **clip_opts, **extra)
                self.mgr.push(it)
            else:
                playlist_title = info.get("title", "Playlist") or "Playlist"
                pid = str(uuid.uuid4())[:8]
                grp = PLGroup(pid, playlist_title, url)
                skipped = 0
                for idx, entry in enumerate(info.get("entries", [])):
                    if not entry: continue
                    entry_url = (entry.get("url") or entry.get("webpage_url") or
                                 f"https://www.youtube.com/watch?v={entry.get('id', '')}")
                    entry_title = entry.get("title", "") or f"Video {idx + 1}"
                    # Silently skip duplicates in bulk playlist push
                    if self.mgr.find_duplicate(entry_url):
                        skipped += 1
                        continue
                    it = DLItem(entry_url, title=entry_title, quality=quality,
                                as_mp3=as_mp3, save_dir=save_dir,
                                playlist_id=pid, plidx=idx,
                                group_title=playlist_title,  # → saves in its own folder
                                **sub_opts, **clip_opts, **extra)
                    grp.items.append(it)
                if skipped:
                    messagebox.showinfo(
                        "Duplicates Skipped",
                        f"{skipped} video{'s' if skipped != 1 else ''} already in your queue "
                        f"{'were' if skipped != 1 else 'was'} skipped.",
                        parent=self)
                if grp.items:
                    self.mgr.push_group(grp)
        else:
            title = info.get("title", "") or url
            it = DLItem(url, title=title, quality=quality, as_mp3=as_mp3,
                        save_dir=save_dir, **sub_opts, **clip_opts, **extra)
            self.mgr.push(it)

        self._url_var.set("")

    # ─── List Management ───────────────────────────────────────────────────────

    def _rebuild_list(self):
        for w in self._scroll.winfo_children(): w.destroy()
        self.cards.clear();
        self.pl_headers.clear()

        shown_groups = set();
        has_any = False
        # Cap individual cards rendered per pass to prevent UI freeze on large playlists.
        # Collapsed playlist items are never rendered individually.
        MAX_CARDS = 200
        cards_rendered = 0

        for iid in self.mgr.order:
            it = self.mgr.items.get(iid)
            if not it: continue

            # Apply search / status filter
            if not self._item_matches_filter(it): continue

            has_any = True

            if it.playlist_id and it.playlist_id in self.mgr.groups:
                pid = it.playlist_id
                if pid in shown_groups: continue
                shown_groups.add(pid)
                grp = self.mgr.groups[pid]

                ph = PLHeader(self._scroll, grp, self.mgr, self)
                ph.pack(fill="x", padx=14, pady=(6, 0))
                self.pl_headers[pid] = ph

                if not grp.collapsed:
                    # Only render up to MAX_CARDS individual items per playlist
                    rendered_in_grp = 0
                    for git in grp.items:
                        if git.id not in self.mgr.items: continue
                        if cards_rendered >= MAX_CARDS:
                            # Show a "... N more not shown" stub
                            remaining = sum(1 for g2 in grp.items
                                            if g2.id in self.mgr.items
                                            and g2.plidx > git.plidx)
                            if remaining > 0:
                                stub = ctk.CTkLabel(self._scroll,
                                                    text=f"  … {remaining + 1} more items not rendered "
                                                         f"(collapse then expand to refresh, "
                                                         f"or collapse to keep UI responsive)",
                                                    font=FNs, text_color=T3, anchor="w")
                                stub.pack(fill="x", padx=30, pady=4)
                            break
                        c = DLCard(self._scroll, git, self.mgr, self, is_sub=True)
                        c.pack(fill="x", padx=(30, 14), pady=(2, 0))
                        self.cards[git.id] = c
                        cards_rendered += 1
                        rendered_in_grp += 1
            else:
                if cards_rendered < MAX_CARDS:
                    c = DLCard(self._scroll, it, self.mgr, self)
                    c.pack(fill="x", padx=14, pady=(6, 0))
                    self.cards[iid] = c
                    cards_rendered += 1

        if not has_any:
            ctk.CTkFrame(self._scroll, fg_color="transparent", height=40).pack()
            ctk.CTkLabel(self._scroll,
                         text="◌  No downloads yet\n\nPaste a URL above and press  ↓ DOWNLOAD",
                         font=("Consolas", 13), text_color=DIM, justify="center").pack(pady=40)
        else:
            ctk.CTkFrame(self._scroll, fg_color="transparent", height=16).pack()

        self._update_stats()

    # ─── UI Event Loop ─────────────────────────────────────────────────────────

    def _poll(self):
        structural_change = False
        progress_iids: set = set()
        full_iids: set = set()
        pl_iids: set = set()

        try:
            while True:
                ev, iid = self.ui_q.get_nowait()
                if ev in ("added", "removed", "group_added", "reordered"):
                    structural_change = True
                elif ev == "progress":
                    progress_iids.add(iid)
                    it = self.mgr.items.get(iid)
                    if it and it.playlist_id:
                        pl_iids.add(it.playlist_id)
                elif ev in ("updated", "title"):
                    full_iids.add(iid)
                    progress_iids.discard(iid)
                    it = self.mgr.items.get(iid)
                    if it and it.playlist_id:
                        pl_iids.add(it.playlist_id)
                    if ev == "updated" and not self.mgr.items.get(iid):
                        structural_change = True
        except queue.Empty:
            pass

        # Structural rebuilds are debounced: schedule one rebuild 350 ms from
        # now rather than rebuilding immediately for every event in a burst.
        # This prevents 380 sequential completions each triggering a full
        # widget teardown/rebuild cycle.
        if structural_change:
            if hasattr(self, "_rebuild_pending"):
                try:
                    self.after_cancel(self._rebuild_pending)
                except Exception:
                    pass
            self._rebuild_pending = self.after(350, self._rebuild_list)
        else:
            # Skip cheap repaints while user is scrolling to prevent glitches
            if not getattr(self, "_scroll_pending", False):
                for iid in progress_iids:
                    c = self.cards.get(iid)
                    if c: c.refresh_progress()

                for iid in full_iids:
                    c = self.cards.get(iid)
                    if c: c.refresh()

                for pid in pl_iids:
                    ph = self.pl_headers.get(pid)
                    if ph: ph.refresh()

            self._update_stats()

        # Scale poll interval with queue size to reduce CPU on large playlists
        total = len(self.mgr.items)
        interval = 400 if total > 100 else 250
        self.after(interval, self._poll)

    def _update_stats(self):
        items = list(self.mgr.items.values())
        active = sum(1 for i in items if i.status == "downloading")
        pending = sum(1 for i in items if i.status == "pending")
        completed = sum(1 for i in items if i.status == "completed")
        errors = sum(1 for i in items if i.status == "error")
        total = len(items)

        parts = []
        if active:    parts.append(f"↓ {active} downloading")
        if pending:   parts.append(f"◌ {pending} pending")
        if completed: parts.append(f"✓ {completed} done")
        if errors:    parts.append(f"✗ {errors} errors")
        self._stat_lbl.configure(text="   ".join(parts))

        count_parts = [f"{total} total"]
        if active:  count_parts.append(f"↓{active}")
        if pending: count_parts.append(f"◌{pending}")
        self._count_lbl.configure(text="  ".join(count_parts))

    def _drag_hover_highlight(self, source_card, x_root: int, y_root: int):
        """Highlight the card under the cursor while dragging."""
        for iid, card in self.cards.items():
            if card is source_card: continue
            try:
                cx = card.winfo_rootx();
                cy = card.winfo_rooty()
                cw = card.winfo_width();
                ch = card.winfo_height()
                if cx <= x_root <= cx + cw and cy <= y_root <= cy + ch:
                    card.configure(border_color=ACC2)
                else:
                    card.configure(border_color=BDR)
            except Exception:
                pass

    def _drag_find_target(self, source_card, x_root: int, y_root: int) -> str:
        """Return the iid of the card under the cursor, or '' if none."""
        for iid, card in self.cards.items():
            if card is source_card: continue
            try:
                cx = card.winfo_rootx();
                cy = card.winfo_rooty()
                cw = card.winfo_width();
                ch = card.winfo_height()
                if cx <= x_root <= cx + cw and cy <= y_root <= cy + ch:
                    return iid
            except Exception:
                pass
        return ""

    def _drag_clear_highlights(self):
        for card in self.cards.values():
            try:
                card.configure(border_color=BDR)
            except Exception:
                pass

    def _apply_filter(self):
        """Rebuild the visible download list applying the current text + status filter."""
        self._rebuild_list()

    def _set_status_filter(self, val: str):
        self._status_filter_var.set(val)
        self._rebuild_list()

    def _item_matches_filter(self, it: DLItem) -> bool:
        """Return True if item should be visible given current filter state."""
        # Status chip filter
        sf = self._status_filter_var.get() if hasattr(self, "_status_filter_var") else "all"
        if sf != "all" and it.status != sf:
            return False
        # Text filter
        q = self._filter_var.get().strip().lower() if hasattr(self, "_filter_var") else ""
        if not q:
            return True
        return (q in it.title.lower() or
                q in it.url.lower() or
                q in it.status.lower() or
                q in it.quality.lower())

    def _setup_hotkey(self):
        """
        Register Ctrl+Alt+J global hotkey to bring JBA to foreground.
        Uses keyboard library if installed (pip install keyboard).
        Falls back to pynput, then silently skips.
        """

        def _show():
            try:
                self.after(0, lambda: [
                    self.deiconify(), self.lift(), self.focus_force()])
            except Exception:
                pass

        # Try keyboard library first (Windows, works without admin on some versions)
        try:
            import keyboard as _kb
            _kb.add_hotkey("ctrl+alt+j", _show, suppress=False)
            return
        except Exception:
            pass

        # Try pynput as fallback
        try:
            from pynput import keyboard as _pnk
            from pynput.keyboard import Key, KeyCode

            combo = {Key.ctrl_l, Key.alt_l, KeyCode(char='j')}
            pressed = set()

            def on_press(key):
                pressed.add(key)
                if combo.issubset(pressed): _show()

            def on_release(key):
                pressed.discard(key)

            listener = _pnk.Listener(on_press=on_press, on_release=on_release)
            listener.daemon = True
            listener.start()
        except Exception:
            pass  # Hotkey silently unavailable

    # ─── Network Status Monitor ────────────────────────────────────────────────

    def _start_net_monitor(self):
        """Start a daemon thread that checks connectivity and speed every 5 s."""

        def _monitor():
            while True:
                online, speed_str = self._check_network()
                try:
                    self.after(0, lambda o=online, s=speed_str:
                    self._update_net_ui(o, s))
                except Exception:
                    break
                time.sleep(5)

        t = threading.Thread(target=_monitor, daemon=True)
        t.start()

    def _check_network(self) -> tuple:
        """
        Returns (online: bool, speed_str: str).
        Pings a reliable host; if up, downloads a small chunk to measure speed.
        """
        import urllib.request as _ur
        import socket as _sock

        # Quick reachability check (no data transfer)
        try:
            _sock.setdefaulttimeout(3)
            _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM
                         ).connect(("8.8.8.8", 53))
        except Exception:
            return False, ""

        # Speed measurement — download ~100 KB from a CDN
        try:
            url = "https://speed.cloudflare.com/__down?bytes=102400"
            req = _ur.Request(url, headers={"User-Agent": "JBA/1.1"})
            t0 = time.monotonic()
            with _ur.urlopen(req, timeout=6) as resp:
                data = resp.read(102400)
            elapsed = max(time.monotonic() - t0, 0.001)
            kbps = len(data) / elapsed / 1024  # KB/s
            if kbps >= 1024:
                speed_str = f"{kbps / 1024:.1f} MB/s"
            else:
                speed_str = f"{kbps:.0f} KB/s"
        except Exception:
            speed_str = ""

        return True, speed_str

    def _update_net_ui(self, online: bool, speed: str):
        """Update the network dot + label on the Tk main thread."""
        if not hasattr(self, "_net_dot"):
            return
        try:
            if online:
                self._net_dot.configure(text_color=OK)
                self._net_lbl.configure(
                    text=speed if speed else "Online",
                    text_color=T2)
            else:
                self._net_dot.configure(text_color=ERR)
                self._net_lbl.configure(text="Offline", text_color=ERR)
        except Exception:
            pass

    def _clear_completed(self):
        to_remove = [iid for iid, it in self.mgr.items.items()
                     if it.status in ("completed", "cancelled", "error")]
        for iid in to_remove: self.mgr.remove(iid)

    def _on_dl_complete_notify(self, title: str, body: str):
        """Called from Manager._done (background thread) when a download completes."""
        if not self.settings.get("desktop_notifications", True): return
        _notify(title, body, self._icon_path)

    def _restore_from_tray(self):
        """Bring the window to the foreground (called by second-instance signal)."""
        try:
            self.deiconify()
            self.state("normal")
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _queue_from_extension(self, url: str):
        """Queue a download sent by the browser extension (called on Tk thread)."""
        self._restore_from_tray()
        # Check for duplicate before queuing
        dup = self.mgr.find_duplicate(url)
        if dup:
            _notify(
                "JBA — Duplicate Detected",
                f"Already in queue ({dup.status}): {dup.title[:50]}",
                self._icon_path)
            return
        self._url_var.set(url)
        self._on_add()

    def _force_quit(self):
        """
        Hard shutdown — cancels all downloads, saves state, stops tray,
        releases the single-instance socket, destroys window.
        """
        # Release the single-instance lock so a new instance can start
        try:
            _try_become_primary._server_sock.close()
        except Exception:
            pass
        # Stop extension HTTP server
        try:
            self._ext_server.stop()
        except Exception:
            pass
        # Stop tray (safe to call even if already stopped)
        try:
            self._tray.stop()
        except Exception:
            pass
        # Cancel all active downloads cleanly
        for it in self.mgr.items.values():
            if it.status in ("downloading", "pending"):
                it._cancel.set();
                it._pause.clear()
        # SYNCHRONOUS save — must complete before process exits.
        # _save() uses a daemon thread which gets killed by destroy();
        # _save_sync() writes inline so the file is always up to date.
        self.mgr._save_sync()
        try:
            self.destroy()
        except Exception:
            pass

    def _on_close(self):
        """
        Called when the user clicks the window's X button.
        If 'minimize to tray' is on and pystray is available → hide to tray.
        Otherwise → full quit via _force_quit().
        """
        if self.settings.get("minimize_to_tray", True) and self._tray._available:
            self._tray.hide_to_tray()
            return
        self._force_quit()


# ══════════════════════════════════════════════════════════════
# ICON PATH RESOLVER
# ══════════════════════════════════════════════════════════════

def _get_icon_path() -> str:
    """
    Find jicon.ico in order:
      1. PyInstaller _MEIPASS/_internal/  (frozen exe)
      2. Same directory as this script    (dev / portable)
      3. CFG_DIR (~/.jba_downloader/)     (user-placed fallback)
    Returns empty string if not found anywhere.
    """
    fname = "jicon.ico"
    candidates = []

    # 1 — PyInstaller bundle
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, fname))

    # 2 — beside the .py / .exe
    try:
        script_dir = os.path.dirname(os.path.abspath(
            sys.executable if getattr(sys, "frozen", False) else __file__))
        candidates.append(os.path.join(script_dir, fname))
    except Exception:
        pass

    # 3 — user config dir
    candidates.append(str(CFG_DIR / fname))

    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


# ══════════════════════════════════════════════════════════════
# SPLASH SCREEN
# ══════════════════════════════════════════════════════════════

class SplashScreen:
    """
    Borderless dark splash shown while App.__init__ runs.

    IMPORTANT: takes the App (ctk.CTk) as parent and uses tk.Toplevel
    so there is only ONE Tk root in the whole process.  Never create a
    second tk.Tk() — that breaks the event loop and hides the main window.

    Layout (480 × 310 px, centred on screen):
      ┌──────────────────────────────────────┐
      │  [top accent stripe]                 │
      │       [icon 72×72]                   │
      │   JBA VIDEO DOWNLOADER               │
      │   Professional Video Download Mgr   │
      │   ─────────────────────────────      │
      │   [status text]              v1.1    │
      │   [sliding progress bar]             │
      └──────────────────────────────────────┘
    """
    W, H = 480, 310

    def __init__(self, parent: tk.Misc, icon_path: str = ""):
        self._parent = parent
        self._animating = True

        self._win = tk.Toplevel(parent)
        w = self._win
        w.overrideredirect(True)
        w.configure(bg=SURF)
        w.attributes("-topmost", True)
        w.withdraw()  # hide while we position, then reveal cleanly

        # Centre on screen (update_idletasks ensures screen metrics are ready)
        parent.update_idletasks()
        sw = w.winfo_screenwidth()
        sh = w.winfo_screenheight()
        x = (sw - self.W) // 2
        y = (sh - self.H) // 2
        w.geometry(f"{self.W}x{self.H}+{x}+{y}")
        w.deiconify()
        w.lift()

        self._build(icon_path)
        parent.update()  # pump the parent (the real Tk root) to render

    def _build(self, icon_path: str):
        w = self._win

        # Outer border frame (accent colour, 1 px)
        border = tk.Frame(w, bg=ACC2, padx=1, pady=1)
        border.pack(fill="both", expand=True)
        body = tk.Frame(border, bg=SURF)
        body.pack(fill="both", expand=True)

        # Top accent stripe
        tk.Frame(body, bg=ACC, height=2).pack(fill="x")

        # Icon
        icon_frame = tk.Frame(body, bg=SURF, height=100)
        icon_frame.pack(fill="x", pady=(20, 0))
        icon_frame.pack_propagate(False)
        if icon_path:
            try:
                from PIL import Image, ImageTk
                img = Image.open(icon_path).resize((72, 72), Image.LANCZOS)
                self._icon_img = ImageTk.PhotoImage(img)
                tk.Label(icon_frame, image=self._icon_img, bg=SURF).pack()
            except Exception:
                tk.Label(icon_frame, text="▶", font=("Courier New", 40, "bold"),
                         fg=ACC, bg=SURF).pack()
        else:
            tk.Label(icon_frame, text="▶", font=("Courier New", 40, "bold"),
                     fg=ACC, bg=SURF).pack()

        # App name + tagline
        tk.Label(body, text="JBA VIDEO DOWNLOADER",
                 font=("Courier New", 16, "bold"), fg=ACC, bg=SURF).pack(pady=(8, 2))
        tk.Label(body, text="Professional Video Download Manager",
                 font=("Consolas", 10), fg=T2, bg=SURF).pack()

        # Separator
        tk.Frame(body, bg=BDR2, height=1).pack(fill="x", padx=40, pady=(14, 0))

        # Status + version row
        row = tk.Frame(body, bg=SURF)
        row.pack(fill="x", padx=40, pady=(7, 4))
        self._status_var = tk.StringVar(value="Starting…")
        tk.Label(row, textvariable=self._status_var,
                 font=("Consolas", 9), fg=T3, bg=SURF, anchor="w"
                 ).pack(side="left", fill="x", expand=True)
        tk.Label(row, text=f"v{VER}",
                 font=("Consolas", 9), fg=T3, bg=SURF).pack(side="right")

        # Animated progress bar
        self._bar_canvas = tk.Canvas(body, height=4, bg=BAR,
                                     highlightthickness=0, bd=0)
        self._bar_canvas.pack(fill="x", padx=40, pady=(0, 18))
        self._bar_pos = 0.0
        self._bar_width = 0.35
        self._animate()

    def _animate(self):
        if not self._animating:
            return
        try:
            c = self._win  # keep ref before potential destroy
            bar = self._bar_canvas
            pw = bar.winfo_width()
            if pw < 4:
                self._parent.after(40, self._animate)
                return
            bar.delete("all")
            bar.create_rectangle(0, 0, pw, 4, fill=BAR, outline="")
            x1 = int(self._bar_pos * pw)
            x2 = int((self._bar_pos + self._bar_width) * pw)
            bar.create_rectangle(x1, 0, x2, 4, fill=ACC, outline="")
            bar.create_rectangle(max(0, x2 - 6), 0, x2, 4, fill="#80EAFF", outline="")
            self._bar_pos += 0.014
            if self._bar_pos > 1.0:
                self._bar_pos = -self._bar_width
            self._parent.after(30, self._animate)
        except Exception:
            pass

    def set_status(self, text: str):
        """Update the status line — must be called from the main thread."""
        try:
            self._status_var.set(text)
            self._parent.update()  # render the new text immediately
        except Exception:
            pass

    def close(self):
        """Destroy the splash Toplevel — call from main thread."""
        self._animating = False
        try:
            self._win.destroy()
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════
# SINGLE-INSTANCE GUARD
# ══════════════════════════════════════════════════════════════

import socket as _socket

_SINGLE_INSTANCE_PORT = 47391  # arbitrary fixed loopback port for IPC
_SINGLE_INSTANCE_MAGIC = b"JBA_SHOW_WINDOW"


def _try_become_primary() -> bool:
    """
    Try to bind the single-instance socket.
    Returns True  → this is the first (primary) instance — proceed normally.
    Returns False → another instance is already running; a 'show' signal
                    has been sent to it. The caller should exit immediately.
    """
    try:
        sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 0)
        sock.bind(("127.0.0.1", _SINGLE_INSTANCE_PORT))
        sock.listen(5)
        # Store on the module so it stays alive until the process exits
        _try_become_primary._server_sock = sock
        return True
    except OSError:
        # Port already in use → another instance is running.  Send show signal.
        try:
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect(("127.0.0.1", _SINGLE_INSTANCE_PORT))
            s.sendall(_SINGLE_INSTANCE_MAGIC)
            s.close()
        except Exception:
            pass
        return False


def _start_show_listener(app):
    """
    Run in a daemon thread: accept connections on the single-instance socket
    and call app._restore_from_tray() on the Tk thread when a show signal arrives.
    """
    sock = _try_become_primary._server_sock

    def _listen():
        while True:
            try:
                conn, _ = sock.accept()
                data = conn.recv(64)
                conn.close()
                if _SINGLE_INSTANCE_MAGIC in data:
                    # Schedule window restore on the Tk main thread
                    try:
                        app.after(0, app._restore_from_tray)
                    except Exception:
                        pass
            except Exception:
                break  # socket closed (app shutting down)

    t = threading.Thread(target=_listen, daemon=True)
    t.start()


# ══════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # ── Single-instance check ─────────────────────────────────────────────────
    if not _try_become_primary():
        # Another instance is already running — we sent it a 'show' signal.
        # Exit this second instance silently.
        sys.exit(0)

    # ── Launch app ────────────────────────────────────────────────────────────
    # App IS the only Tk root.  Everything else — including the splash — is
    # a Toplevel child of it.  Never create a second tk.Tk().
    icon_path = _get_icon_path()
    app = App(icon_path=icon_path)

    # Start the listener that restores the window when a second launch is attempted
    _start_show_listener(app)

    app.mainloop()

    # Release the lock when the app exits cleanly
    try:
        _try_become_primary._server_sock.close()
    except Exception:
        pass