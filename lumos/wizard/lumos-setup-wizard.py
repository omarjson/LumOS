#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""LumOS v1 Setup Wizard - Section 11 of LumOS-AI-Agent-Prompt.md.

Ten screens (0-9) in GTK 3 (already in the image: python3-gi +
gir1.2-gtk-3.0), running as the logged-in user from the XDG autostart entry.
State lives in ~/.lumos/setup-state.json so a reboot resumes the same screen;
every step is appended to ~/.lumos/setup.log.

The image carries Xubuntu plus this layer only: Hermes, Ollama and the local
model are fetched on first run through /usr/local/lib/lumos/lumos-install-hermes
(root, via pkexec), which records its progress in /var/lib/lumos/install.status
while this wizard polls it. Every component stays updatable afterwards.

Rules this file keeps to:
  * Back / Next / Skip on every screen, progress, keyboard navigation.
  * Readable at 1024x600: the content pane scrolls, nothing is fixed-height.
  * Every Hermes call and download is non-interactive and time-boxed; a failure
    shows a friendly message with Retry / Skip, never a crash and never a hang.
  * Skipping any screen leaves its defaults intact and moves on.
  * Setup finishes without a network: the agent is installed later, from the
    Settings entry point or from an offline bundle.
"""

import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

try:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
except Exception as exc:  # pragma: no cover - only on a broken image
    sys.stderr.write("LumOS Setup: GTK 3 is unavailable (%s); not starting.\n" % exc)
    sys.exit(0)

try:
    import cairo  # pycairo, shipped with python3-gi-cairo; used for the glass wash
except Exception:  # pragma: no cover
    cairo = None

HOME = os.path.expanduser("~")
LUMOS_DIR = os.path.join(HOME, ".lumos")
STATE_FILE = os.path.join(LUMOS_DIR, "setup-state.json")
LOG_FILE = os.path.join(LUMOS_DIR, "setup.log")
SKILLS_STATE = os.path.join(LUMOS_DIR, "skills-state.json")
LAYER = "/opt/lumos"
SKILL_MANIFEST = os.path.join(LAYER, "configs", "skills.json")
BACKDROP_DIR = "/usr/share/backgrounds/lumos"
PROVISION_HELPER = "/usr/local/lib/lumos/lumos-provision-user"
INSTALL_HELPER = "/usr/local/lib/lumos/lumos-install-hermes"
INSTALL_STATUS = "/var/lib/lumos/install.status"
PENDING_FILE = "/var/lib/lumos/pending"
REQUEST_DIR = "/var/lib/lumos/requests"
# The image's first-run pins live in lumos-install-hermes; the wizard only needs
# to know how much room Hermes wants and which host it comes from, so a stale
# connection or a full disk is reported before the download starts.
INSTALL_NEED_MB = 9000
INSTALL_HOST = "hermes-agent.nousresearch.com"
HERMES_SKEL = os.path.join(LAYER, "hermes-skel")
DEFAULT_BACKDROP = os.path.join(BACKDROP_DIR, "lumos-dark-glass-waves.jpg")

LANGUAGES = [
    "English", "Arabic", "French", "Spanish", "German",
    "Hindi", "Chinese (Simplified)", "Portuguese",
]
CLOUD_PROVIDERS = ["Nous Portal", "OpenRouter", "OpenAI", "Own endpoint"]
PLATFORMS = ["Telegram", "WhatsApp", "Signal", "Discord", "Slack"]
LOCAL_MODELS = [
    "Qwen 3.5 0.8B (~533 MB, recommended)",
    "Qwen 3.5 2B",
    "Qwen 3.5 4B",
    "Custom local path",
]
# The image ships no weights: the Q4_K_M file is ~700 MB of almost
# incompressible data, so lumos-install-hermes pulls it on request. The names are
# the ones Ollama itself uses, and the fallback mirrors the install helper's.
OLLAMA_MODELS_DIR = "/usr/share/ollama/.ollama/models"
MODEL_READY_BYTES = 100 * 1024 * 1024
THEMES = ["Light", "Dark", "Auto"]
BACKUP_DESTINATIONS = ["USB drive", "Local folder", "Google Drive", "Later"]
COMPRESSION = ["None", "Fast", "High", "Ultra (slowest, smallest)"]
SCHEDULES = ["Manual", "Daily", "Weekly"]

DEFAULTS = {
    "version": 1,
    "screen": 0,
    "completed": False,
    "skipped": [],
    "language": "English",
    "accessibility": {"big_text": False, "high_contrast": False, "tts": False},
    "wifi": {"ssid": "", "offline": False},
    "updates_first_boot": True,
    "profiles": {"guardian": {"name": "", "password": "", "pin": ""}, "learners": []},
    "hermes": {"version": "", "doctor": "unknown", "auto_update": True, "installed": False},
    "gateway": {"status": "unknown", "linked": []},
    "model": {"mode": "Auto", "local": LOCAL_MODELS[0], "cloud_provider": "", "cloud_model": ""},
    "skills": {},
    "playful": False,
    "wallpaper": "",
    "theme": "Auto",
    "backup": {"destination": "Later", "encrypted": True, "compression": "High", "schedule": "Weekly"},
    "privacy": {"memory_on_device": True, "allow_cloud": False},
}


# --------------------------------------------------------------- plumbing ---

def log(message):
    try:
        os.makedirs(LUMOS_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), message))
    except OSError:
        pass


def run(cmd, timeout=20, cwd=None):
    """Run a command with a hard timeout. Returns (rc, combined output)."""
    log("$ " + " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd,
            env=dict(os.environ, LANG="C.UTF-8", LC_ALL="C.UTF-8"),
        )
    except FileNotFoundError:
        log("! %s is not installed" % cmd[0])
        return 127, "%s is not installed" % cmd[0]
    except subprocess.TimeoutExpired:
        log("! timed out after %ss: %s" % (timeout, " ".join(cmd)))
        return 124, "That took longer than %s seconds." % timeout
    except OSError as exc:
        log("! %s: %s" % (cmd[0], exc))
        return 1, str(exc)
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    log(output[-4000:] if output else "(no output)")
    return proc.returncode, output


def hermes(*args, timeout=20):
    exe = shutil.which("hermes")
    if not exe:
        for candidate in (
            os.path.join(HERMES_SKEL, "bin", "hermes"),
            os.path.join(HERMES_SKEL, "hermes"),
            os.path.join(HOME, ".hermes", "bin", "hermes"),
            os.path.join(HOME, ".hermes", "hermes"),
        ):
            if os.access(candidate, os.X_OK):
                exe = candidate
                break
    if not exe:
        return 127, "Hermes is not installed for this user yet."
    return run([exe] + list(args), timeout=timeout)


def is_live_session():
    """True while running from the live medium: setup belongs after install."""
    try:
        with open("/proc/cmdline", encoding="utf-8") as handle:
            cmdline = handle.read()
    except OSError:
        cmdline = ""
    return "boot=casper" in cmdline or "casper-rw" in cmdline or os.path.isdir("/run/casper")


def has_internet():
    for host in ("1.1.1.1", "8.8.8.8", "9.9.9.9"):
        try:
            sock = socket.create_connection((host, 443), timeout=3)
            sock.close()
            return True
        except OSError:
            continue
    return False


def local_model_bytes():
    """Bytes of model weights in Ollama's store (0 when nothing is pulled yet)."""
    total = 0
    for root, _dirs, files in os.walk(OLLAMA_MODELS_DIR):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return total


def hermes_installed():
    if shutil.which("hermes"):
        return True
    return os.path.isdir(HERMES_SKEL) and any(
        os.access(os.path.join(HERMES_SKEL, candidate), os.X_OK)
        for candidate in ("bin/hermes", "hermes")
    )


def installer_available():
    return os.access(INSTALL_HELPER, os.X_OK)


def read_install_status():
    try:
        with open(INSTALL_STATUS, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def pending_components():
    """Components lumos-install-hermes queued but did not finish."""
    try:
        with open(PENDING_FILE, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]
    except OSError:
        return []


def preflight_problem(need_mb=INSTALL_NEED_MB, host=INSTALL_HOST):
    """Why a download would fail, in one sentence, or None when it should work."""
    for path in ("/var/lib/lumos", "/opt", "/"):
        try:
            free = shutil.disk_usage(path).free
            break
        except OSError:
            continue
    else:
        free = None
    if free is not None and free < (need_mb + 512) * 1024 * 1024:
        return ("Not enough disk space: %.1f GB free, about %.1f GB needed. "
                "Free some space and press install again."
                % (free / 1e9, (need_mb + 512) / 1000.0))
    try:
        socket.create_connection((host, 443), timeout=8).close()
    except OSError as exc:
        return ("Cannot reach %s yet (%s). Connect to Wi-Fi and press install "
                "again, or use 'Install from file...'." % (host, exc))
    return None


def load_skill_manifest():
    try:
        with open(SKILL_MANIFEST, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        log("! could not read %s (%s); using built-in defaults" % (SKILL_MANIFEST, exc))
        return [
            {"id": "buddy", "name": "Buddy", "default": True, "ram_mb": 60},
            {"id": "brief", "name": "Brief", "default": True, "ram_mb": 40},
            {"id": "tasks", "name": "Tasks", "default": True, "ram_mb": 20},
            {"id": "butler", "name": "Butler", "default": True, "ram_mb": 40},
            {"id": "garden", "name": "Garden", "default": False, "ram_mb": 0},
            {"id": "dreams", "name": "Dreams", "default": False, "ram_mb": 90},
            {"id": "arcade", "name": "Arcade", "default": False, "ram_mb": 60},
            {"id": "radio", "name": "Radio", "default": False, "ram_mb": 50},
        ]


def merge(base, incoming):
    if not isinstance(incoming, dict):
        return base
    for key, value in incoming.items():
        if isinstance(base.get(key), dict) and isinstance(value, dict):
            merge(base[key], value)
        else:
            base[key] = value
    return base


def load_state():
    state = json.loads(json.dumps(DEFAULTS))
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            merge(state, json.load(handle))
    except (OSError, ValueError):
        pass
    for module in load_skill_manifest():
        state["skills"].setdefault(module["id"], bool(module.get("default")))
    return state


def save_state(state):
    os.makedirs(LUMOS_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)
    os.replace(tmp, STATE_FILE)


# ------------------------------------------------------------------- UI -----

def title_label(text, css="lumos-title"):
    label = Gtk.Label(label=text, xalign=0)
    label.get_style_context().add_class(css)
    label.set_line_wrap(True)
    return label


def lede_label(text):
    label = Gtk.Label(label=text, xalign=0)
    label.get_style_context().add_class("lumos-lede")
    label.set_line_wrap(True)
    label.set_max_width_chars(96)
    return label


def body_label(text):
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(True)
    return label


def wrap_label(text, width=88):
    return lede_label(text) if width >= 80 else body_label(text)


def minor_label(text):
    label = Gtk.Label(label=text, xalign=0)
    label.get_style_context().add_class("lumos-footnote")
    label.set_line_wrap(True)
    return label


class Logo(Gtk.DrawingArea):
    """The LumOS mark, drawn with cairo: no SVG loader, no icon theme, crisp at
    every size. A soft gradient squircle with a white aperture ring."""

    def __init__(self, size=40):
        super().__init__()
        self.size = size
        self.set_size_request(size, size)

    def do_draw(self, cr):
        size = min(self.get_allocated_width(), self.get_allocated_height())
        if size <= 0:
            return False
        radius = size * 0.28
        half_pi = 1.5707963

        cr.new_sub_path()
        cr.arc(size - radius, radius, radius, -half_pi, 0)
        cr.arc(size - radius, size - radius, radius, 0, half_pi)
        cr.arc(radius, size - radius, radius, half_pi, 3.14159)
        cr.arc(radius, radius, radius, 3.14159, 3 * half_pi)
        cr.close_path()
        cr.set_source_rgba(0.20, 0.40, 0.86, 1.0)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.16)
        cr.set_line_width(max(1.0, size * 0.03))
        cr.stroke()

        # Aperture: an open ring with a soft inner dot.
        cx = cy = size / 2.0
        cr.set_line_width(max(1.5, size * 0.09))
        cr.set_source_rgba(1, 1, 1, 0.94)
        cr.arc(cx, cy, size * 0.26, 0.6, 0.6 + 5.2)
        cr.stroke()
        cr.set_source_rgba(1, 1, 1, 0.94)
        cr.arc(cx, cy, size * 0.10, 0, 6.2832)
        cr.fill()
        return False


class Backdrop(Gtk.DrawingArea):
    """The blurred wallpaper behind the glass. The source image is decoded at
    48x30, so painting it at any window size *is* the blur - cheap on a G2-class
    GPU and identical under Xvfb in CI."""

    def __init__(self):
        super().__init__()
        self.pixbuf = None
        self.dark = False
        self.cache = (None, None)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.connect("draw", self.on_draw)

    def set_path(self, path):
        try:
            self.pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 48, 30, True)
            self.cache = (None, None)
        except Exception as exc:
            log("! backdrop %s: %s" % (path, exc))
            return False
        self.queue_draw()
        return True

    def on_draw(self, widget, cr):
        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        cr.set_source_rgb(0.91, 0.94, 0.98)
        cr.paint()
        if self.pixbuf is None or width <= 0 or height <= 0:
            return False
        cached_size, cached_buf = self.cache
        if cached_size != (width, height) or cached_buf is None:
            try:
                cached_buf = self.pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.HYPER)
            except Exception:
                return False
            self.cache = ((width, height), cached_buf)
        Gdk.cairo_set_source_pixbuf(cr, cached_buf, 0, 0)
        cr.paint()

        # The readability wash, composited here so it can never be a layer the
        # window manager forgets to draw.
        if cairo is not None:
            try:
                gradient = cairo.LinearGradient(0, 0, 0, height)
                if self.dark:
                    gradient.add_color_stop_rgba(0.0, 0.04, 0.06, 0.10, 0.88)
                    gradient.add_color_stop_rgba(0.5, 0.05, 0.08, 0.13, 0.93)
                    gradient.add_color_stop_rgba(1.0, 0.04, 0.06, 0.11, 0.96)
                else:
                    gradient.add_color_stop_rgba(0.0, 0.94, 0.96, 0.99, 0.80)
                    gradient.add_color_stop_rgba(0.5, 0.91, 0.94, 0.98, 0.86)
                    gradient.add_color_stop_rgba(1.0, 0.93, 0.95, 0.99, 0.92)
                cr.set_source(gradient)
                cr.rectangle(0, 0, width, height)
                cr.fill()
            except Exception:
                pass
        return False


class Wizard(Gtk.Window):
    def __init__(self, autostart=False):
        super().__init__(title="LumOS Setup")
        self.autostart = autostart
        self.state = load_state()
        self.widgets = {}
        self.screen_widgets = {}
        self.pages = {}
        self.build_index = 0
        self.screens = 10
        self.busy = False
        self.install_busy = False
        self.model_busy = False
        self.dots = []
        self.model_state = None
        self.model_progress = None
        self.model_button = None
        self.install_state = None
        self.install_progress = None
        self.install_button = None
        self.install_file_button = None
        self.resume_button = None
        self.pending_label = None
        self.doctor_button = None
        self.hermes_status = None
        self.hermes_version = None
        self.finish_log = None

        self.set_default_size(1000, 570)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(True)
        self.get_style_context().add_class("lumos-window")
        self.connect("destroy", Gtk.main_quit)

        self.load_css()
        self.apply_theme_class()

        overlay = Gtk.Overlay()
        self.backdrop = Backdrop()
        overlay.add(self.backdrop)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_hexpand(True)
        outer.set_vexpand(True)
        outer.pack_start(self.build_header(), False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(220)
        self.stack.set_vexpand(True)
        outer.pack_start(self.stack, True, True, 0)

        outer.pack_start(self.build_nav(), False, False, 0)
        overlay.add_overlay(outer)
        self.add(overlay)

        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)
        for key, button in (("n", self.next_button), ("b", self.back_button), ("s", self.skip_button)):
            button.add_accelerator("clicked", accel, ord(key), Gdk.ModifierType.MOD1_MASK,
                                   Gtk.AccelFlags.VISIBLE)

        self.backdrop.set_path(self.state.get("wallpaper") or DEFAULT_BACKDROP)

        start = int(self.state.get("screen") or 0)
        if start < 0 or start >= self.screens:
            start = 0
        self.show_screen(start)

    # -- shell --------------------------------------------------------------

    def build_header(self):
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        header.get_style_context().add_class("lumos-header")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(Logo(38), False, False, 0)
        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        brand.pack_start(title_label("LumOS Setup", "lumos-brand-title"), False, False, 0)
        self.brand_sub = Gtk.Label(label="", xalign=0)
        self.brand_sub.get_style_context().add_class("lumos-brand-sub")
        brand.pack_start(self.brand_sub, False, False, 0)
        row.pack_start(brand, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        right.set_valign(Gtk.Align.CENTER)
        rail = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        rail.set_halign(Gtk.Align.END)
        for _index in range(self.screens):
            dot = Gtk.Box()
            dot.set_size_request(8, 8)
            dot.set_valign(Gtk.Align.CENTER)
            dot.get_style_context().add_class("lumos-dot")
            rail.pack_start(dot, False, False, 0)
            self.dots.append(dot)
        right.pack_start(rail, False, False, 0)
        self.step_label = Gtk.Label(label="", xalign=1)
        self.step_label.get_style_context().add_class("lumos-step")
        right.pack_start(self.step_label, False, False, 0)
        row.pack_end(right, False, False, 0)

        header.pack_start(row, False, False, 0)
        return header

    def build_nav(self):
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        nav.get_style_context().add_class("lumos-nav")

        self.back_button = Gtk.Button(label="Back")
        self.back_button.get_style_context().add_class("lumos-secondary")
        self.back_button.connect("clicked", lambda *_: self.go(-1))
        self.back_button.set_tooltip_text("Go back one step (Alt+B)")

        self.skip_button = Gtk.Button(label="Skip")
        self.skip_button.get_style_context().add_class("lumos-ghost")
        self.skip_button.connect("clicked", lambda *_: self.skip())
        self.skip_button.set_tooltip_text("Leave this step at its defaults (Alt+S)")

        self.status_label = Gtk.Label(label="", xalign=0)
        self.status_label.get_style_context().add_class("lumos-status")
        self.status_label.set_line_wrap(True)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)

        self.next_button = Gtk.Button(label="Continue")
        self.next_button.get_style_context().add_class("lumos-primary")
        self.next_button.connect("clicked", lambda *_: self.go(1))
        self.next_button.set_tooltip_text("Save and continue (Alt+N)")

        nav.pack_start(self.back_button, False, False, 0)
        nav.pack_start(self.skip_button, False, False, 0)
        nav.pack_start(self.status_label, True, True, 0)
        nav.pack_start(self.next_button, False, False, 0)
        return nav

    def load_css(self):
        provider = Gtk.CssProvider()
        for path in ("/usr/share/lumos/gtk/lumos-glass.css",
                     os.path.join(LAYER, "configs", "gtk", "lumos-glass.css")):
            if os.path.exists(path):
                try:
                    provider.load_from_path(path)
                    Gtk.StyleContext.add_provider_for_screen(
                        Gdk.Screen.get_default(), provider,
                        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
                    return
                except Exception as exc:
                    log("! CSS %s failed: %s" % (path, exc))

    def set_dark(self, dark):
        """One switch for the stylesheet class and the backdrop wash, so the two
        can never disagree (a dark stylesheet over a light wash hides the text)."""
        context = self.get_style_context()
        context.remove_class("lumos-dark")
        if dark:
            context.add_class("lumos-dark")
        if getattr(self, "backdrop", None) is not None:
            self.backdrop.dark = bool(dark)
            self.backdrop.queue_draw()

    def apply_theme_class(self):
        self.set_dark(self.state.get("theme") == "Dark")

    # -- page helpers -------------------------------------------------------

    def page(self, title, subtitle=None):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.get_style_context().add_class("lumos-page")
        box.pack_start(title_label(title), False, False, 0)
        if subtitle:
            box.pack_start(lede_label(subtitle), False, False, 0)
        self.widgets = self.screen_widgets.setdefault(self.build_index, {})
        self.page_box = box
        return box

    def card(self, *children, **kwargs):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("lumos-card")
        title = kwargs.get("title")
        if title:
            eyebrow = Gtk.Label(label=str(title).upper(), xalign=0)
            eyebrow.get_style_context().add_class("lumos-eyebrow")
            box.pack_start(eyebrow, False, False, 0)
        for child in children:
            if child is None:
                continue
            box.pack_start(child, False, False, 0)
        self.page_box.pack_start(box, False, False, 0)
        return box

    def hero(self, title, body, chips):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        box.get_style_context().add_class("lumos-hero")
        box.pack_start(Logo(64), False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        column.pack_start(title_label(title, "lumos-card-title"), False, False, 0)
        column.pack_start(lede_label(body), False, False, 0)
        column.pack_start(self.chips(chips), False, False, 0)
        box.pack_start(column, True, True, 0)
        self.page_box.pack_start(box, False, False, 0)
        return box

    def chips(self, texts):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for text in texts:
            label = Gtk.Label(label=text)
            label.get_style_context().add_class("lumos-pill")
            row.pack_start(label, False, False, 0)
        return row

    def entry(self, key, initial="", password=False, placeholder=""):
        widget = Gtk.Entry()
        widget.set_text(str(initial or ""))
        widget.set_visibility(not password)
        if placeholder:
            widget.set_placeholder_text(placeholder)
        widget.set_hexpand(True)
        widget.connect("changed", lambda *_: self.status_label.set_text(""))
        self.widgets[key] = widget
        return widget

    def combo(self, key, options, current=None):
        widget = Gtk.ComboBoxText()
        for option in options:
            widget.append_text(option)
        current = current if current in options else (options[0] if options else "")
        widget.set_active(options.index(current) if options else -1)
        self.widgets[key] = widget
        return widget

    def switch(self, key, active=False):
        widget = Gtk.Switch()
        widget.set_active(bool(active))
        widget.set_valign(Gtk.Align.CENTER)
        self.widgets[key] = widget
        return widget

    def switch_row(self, text, widget, note=None):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        label = Gtk.Label(label=text, xalign=0)
        column.pack_start(label, False, False, 0)
        if note:
            column.pack_start(minor_label(note), False, False, 0)
        row.pack_start(column, True, True, 0)
        row.pack_start(widget, False, False, 0)
        return row

    def labelled(self, label, widget, width=170):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        text = Gtk.Label(label=label, xalign=0)
        text.set_size_request(width, -1)
        text.get_style_context().add_class("lumos-footnote")
        row.pack_start(text, False, False, 0)
        row.pack_start(widget, True, True, 0)
        return row

    def segmented(self, key, options, current):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.get_style_context().add_class("lumos-seg")
        self.widgets[key] = []
        group = None
        for option in options:
            button = Gtk.RadioButton.new_with_label_from_widget(group, option)
            if group is None:
                group = button
            button.set_active(option == current)
            self.widgets[key].append((option, button))
            box.pack_start(button, False, False, 0)
        return box

    def tile(self, title, body, badge=None, group=None, on_toggle=None):
        button = Gtk.RadioButton.new_from_widget(group)
        button.get_style_context().add_class("lumos-tile")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.pack_start(title_label(title, "lumos-card-title"), True, True, 0)
        if badge:
            pill = Gtk.Label(label=badge)
            pill.get_style_context().add_class("lumos-pill")
            head.pack_end(pill, False, False, 0)
        box.pack_start(head, False, False, 0)
        box.pack_start(minor_label(body), False, False, 0)
        box.show_all()
        button.add(box)
        if on_toggle:
            button.connect("toggled", on_toggle)
        return button

    # -- navigation ---------------------------------------------------------

    @property
    def scroll(self):
        """The ScrolledWindow of the screen the state points at.

        Deliberately not Gtk.Stack.get_visible_child(): during a slide that
        still returns the outgoing page, and the selftest reads the page title
        through this property.
        """
        scroller = self.pages.get(str(self.state.get("screen", 0)))
        return scroller if scroller is not None else self.stack.get_visible_child()

    def build_screen(self, index):
        self.build_index = index
        try:
            page = getattr(self, "screen_%d" % index)()
        except Exception as exc:  # never crash the desktop
            log("! screen %d failed to build: %s" % (index, exc))
            page = self.page("This step could not be shown",
                             "Nothing was changed. You can skip this step and "
                             "finish setup, or go back.")
            page.pack_start(body_label(str(exc)), False, False, 0)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(page)
        self.pages[str(index)] = scroller
        self.stack.add_named(scroller, str(index))
        # Show the page subtree, never the stack: gtk_widget_show_all() on a
        # GtkStack makes every child visible and the visible-child switch stops
        # working, which is exactly how a wizard shows the wrong page.
        scroller.show_all()

    def show_screen(self, index):
        index = max(0, min(self.screens - 1, index))
        self.state["screen"] = index
        self.save()
        name = str(index)
        if name not in self.pages:
            self.build_screen(index)
        self.widgets = self.screen_widgets.get(index, {})
        self.stack.set_visible_child_name(name)

        self.back_button.set_sensitive(index > 0 and not self.busy)
        self.skip_button.set_sensitive(index < self.screens - 1 and not self.busy)
        self.next_button.set_sensitive(not self.busy)
        self.next_button.set_label("Finish setup" if index == self.screens - 1 else "Continue")
        self.step_label.set_text("Step %d of %d" % (index, self.screens - 1))
        self.brand_sub.set_text(SCREEN_TITLES[index].replace("Connect Buddy to your phone", "Gateway"))
        self.update_rail(index)

    def update_rail(self, index):
        for position, dot in enumerate(self.dots):
            context = dot.get_style_context()
            context.remove_class("active")
            context.remove_class("done")
            if position == index:
                context.add_class("active")
                dot.set_size_request(22, 8)
            else:
                dot.set_size_request(8, 8)
                if position < index:
                    context.add_class("done")

    def replace_page(self, page):
        name = str(self.state["screen"])
        old = self.pages.pop(name, None)
        if old is not None:
            self.stack.remove(old)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(page)
        self.pages[name] = scroller
        self.stack.add_named(scroller, name)
        scroller.show_all()
        self.stack.set_visible_child_name(name)

    def save(self):
        try:
            save_state(self.state)
        except OSError as exc:
            log("! could not save state: %s" % exc)

    def go(self, direction):
        if self.busy:
            return
        index = self.state["screen"]
        if direction > 0:
            error = self.validate()
            if error:
                self.status_label.set_text(error)
                self.status_label.get_style_context().add_class("lumos-bad")
                return
            self.status_label.get_style_context().remove_class("lumos-bad")
            self.collect()
            if index >= self.screens - 1:
                self.finish()
                return
        else:
            self.collect()
        self.show_screen(index + direction)

    def skip(self):
        if self.busy:
            return
        index = self.state["screen"]
        if index not in self.state["skipped"]:
            self.state["skipped"].append(index)
        log("skipped screen %d" % index)
        self.show_screen(index + 1)

    def validate(self):
        handler = getattr(self, "validate_%d" % self.state["screen"], None)
        return handler() if handler else None

    def collect(self):
        handler = getattr(self, "_collect_%d" % self.state["screen"], None)
        if handler is None:
            return
        try:
            handler()
        except Exception as exc:  # a bad widget must not lose the whole run
            log("! could not read screen %s: %s" % (self.state["screen"], exc))
            self.status_label.set_text("Something on this step could not be saved.")
        self.save()

    # -- screen 0: welcome --------------------------------------------------

    def screen_0(self):
        page = self.page(
            "Welcome to LumOS",
            "A calm computer that runs its own AI. Everything you do stays on "
            "this machine unless you choose otherwise. Setup takes about ten "
            "minutes and you can skip any step.",
        )
        self.hero(
            "Your laptop, with a brain on board",
            "Profiles, the on-device brain, your skills and your look. Nothing "
            "here leaves the machine unless you ask it to.",
            ["Private by default", "Works offline", "Yours to keep"],
        )
        self.card(self.combo("language", LANGUAGES, self.state["language"]), title="Language")
        self.card(
            self.switch_row("Big text", self.switch("a11y_big",
                            self.state["accessibility"]["big_text"])),
            self.switch_row("High contrast", self.switch("a11y_contrast",
                            self.state["accessibility"]["high_contrast"])),
            self.switch_row("Read text aloud (text to speech)", self.switch("a11y_tts",
                            self.state["accessibility"]["tts"])),
            title="Accessibility",
        )
        return page

    def _collect_0(self):
        self.state["language"] = self.widgets["language"].get_active_text() or "English"
        self.state["accessibility"] = {
            "big_text": self.widgets["a11y_big"].get_active(),
            "high_contrast": self.widgets["a11y_contrast"].get_active(),
            "tts": self.widgets["a11y_tts"].get_active(),
        }

    # -- screen 1: wifi + updates -------------------------------------------

    def screen_1(self):
        page = self.page(
            "Wi-Fi and updates",
            "LumOS works offline. A connection is needed once, to fetch the "
            "Hermes brain, Ollama and the local model, and for Ubuntu's "
            "security updates.",
        )
        self.wifi_list = Gtk.ComboBoxText()
        self.widgets["wifi_list"] = self.wifi_list
        self.wifi_password = self.entry("wifi_password", "", password=True,
                                        placeholder="Wi-Fi password")
        connect = Gtk.Button(label="Connect")
        connect.get_style_context().add_class("lumos-secondary")
        connect.connect("clicked", lambda *_: self.connect_wifi())
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(self.wifi_list, True, True, 0)
        row.pack_start(self.wifi_password, True, True, 0)
        row.pack_start(connect, False, False, 0)
        self.card(row, title="Wi-Fi networks")
        self.refresh_wifi()

        self.internet_label = Gtk.Label(label="Internet: not tested yet", xalign=0)
        self.widgets["internet_label"] = self.internet_label
        test = Gtk.Button(label="Test internet")
        test.get_style_context().add_class("lumos-secondary")
        test.set_halign(Gtk.Align.START)
        test.connect("clicked", lambda *_: self.test_internet())
        self.card(self.internet_label, test, title="Connection")

        self.card(
            self.switch_row("Check for updates on first boot",
                            self.switch("updates", self.state["updates_first_boot"])),
            minor_label("Ubuntu 24.04 LTS (Xubuntu flavour) - updatable until 31 May 2029."),
            title="Updates",
        )
        return page

    def refresh_wifi(self):
        rc, output = run(["nmcli", "-t", "-f", "SSID", "device", "wifi", "list"], timeout=15)
        self.wifi_list.remove_all()
        networks = []
        if rc == 0:
            for line in output.splitlines():
                name = line.strip().replace("\\:", ":")
                if name and name not in networks:
                    networks.append(name)
        if not networks:
            self.wifi_list.append_text("No networks found")
            self.wifi_list.set_active(0)
            return
        for name in networks:
            self.wifi_list.append_text(name)
        self.wifi_list.set_active(0)

    def connect_wifi(self):
        ssid = self.wifi_list.get_active_text() or ""
        if not ssid or ssid == "No networks found":
            self.status_label.set_text("Pick a network first.")
            return
        password = self.wifi_password.get_text()
        cmd = ["nmcli", "device", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        rc, output = run(cmd, timeout=45)
        if rc == 0:
            self.state["wifi"] = {"ssid": ssid, "offline": False}
            self.internet_label.set_text("Connected to %s." % ssid)
            self.status_label.set_text("")
        else:
            self.status_label.set_text("Could not join %s. You can continue offline." % ssid)
            log("wifi connect failed: %s" % output[-500:])

    def test_internet(self):
        ok = has_internet()
        self.internet_label.set_text(
            "Internet: %s" % ("reachable" if ok else "not reachable (offline is fine)"))
        if not ok:
            self.state["wifi"]["offline"] = True

    def _collect_1(self):
        self.state["updates_first_boot"] = self.widgets["updates"].get_active()

    # -- screen 2: profiles -------------------------------------------------

    def screen_2(self):
        page = self.page(
            "Profiles",
            "The Guardian approves installs, Exam Mode, sharing and cloud use. "
            "Each Learner gets their own journal, tasks, skills and memory.",
        )
        guardian = self.state["profiles"]["guardian"]
        self.card(
            self.labelled("Guardian name", self.entry("g_name", guardian.get("name", ""),
                                                      placeholder="Your name")),
            self.labelled("Password", self.entry("g_password", "", password=True)),
            self.labelled("PIN (4-8 digits)", self.entry("g_pin", "", password=True,
                                                         placeholder="optional")),
            title="Guardian (admin)",
        )

        self.learner_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.card(self.learner_rows, title="Learners")
        self.learner_widgets = []
        for learner in self.state["profiles"]["learners"]:
            self.add_learner_row(learner)
        if not self.state["profiles"]["learners"]:
            self.add_learner_row({})
        add = Gtk.Button(label="Add another Learner")
        add.get_style_context().add_class("lumos-secondary")
        add.set_halign(Gtk.Align.START)
        add.connect("clicked", lambda *_: self.add_learner_row({}))
        self.page_box.pack_start(add, False, False, 0)
        return page

    def add_learner_row(self, learner):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name = Gtk.Entry()
        name.set_text(learner.get("name", ""))
        name.set_placeholder_text("Learner name")
        age = Gtk.SpinButton.new_with_range(4, 120, 1)
        age.set_value(int(learner.get("age") or 10))
        password = Gtk.Entry()
        password.set_visibility(False)
        password.set_placeholder_text("Password (optional)")
        row.pack_start(name, True, True, 0)
        row.pack_start(Gtk.Label(label="Age"), False, False, 0)
        row.pack_start(age, False, False, 0)
        row.pack_start(password, True, True, 0)
        self.learner_rows.pack_start(row, False, False, 0)
        self.learner_widgets.append((name, age, password))
        self.learner_rows.show_all()

    def validate_2(self):
        if not self.widgets["g_name"].get_text().strip():
            return "The Guardian needs a name."
        if len(self.widgets["g_password"].get_text()) < 6:
            return "The Guardian password must be at least 6 characters."
        if not any(name.get_text().strip() for name, _age, _pw in self.learner_widgets):
            return "Add at least one Learner."
        return None

    def _collect_2(self):
        self.state["profiles"] = {
            "guardian": {
                "name": self.widgets["g_name"].get_text().strip(),
                "password": self.widgets["g_password"].get_text(),
                "pin": self.widgets["g_pin"].get_text().strip(),
            },
            "learners": [
                {
                    "name": name.get_text().strip(),
                    "age": int(age.get_value()),
                    "password": password.get_text(),
                }
                for name, age, password in self.learner_widgets
                if name.get_text().strip()
            ],
        }

    # -- screen 3: Hermes brain ---------------------------------------------

    def screen_3(self):
        page = self.page(
            "Hermes brain",
            "LumOS is powered by Hermes Agent. The brain, the skills and the "
            "memory run on this laptop; only model inference can go to the "
            "cloud, and only if you allow it.",
        )
        self.hermes_status = Gtk.Label(label="Checking Hermes...", xalign=0)
        self.hermes_status.set_line_wrap(True)
        self.hermes_version = Gtk.Label(label="", xalign=0)
        self.hermes_version.get_style_context().add_class("lumos-footnote")
        self.doctor_button = Gtk.Button(label="Run Hermes Doctor again")
        self.doctor_button.get_style_context().add_class("lumos-secondary")
        self.doctor_button.set_halign(Gtk.Align.START)
        self.doctor_button.connect("clicked", lambda *_: self.run_doctor())
        self.card(self.hermes_status, self.hermes_version, self.doctor_button,
                  title="Hermes status")

        self.install_state = Gtk.Label(
            label=("Hermes is fetched once, from the official installer, so this "
                   "laptop always runs the current version instead of a snapshot "
                   "of the image. It stays updatable with hermes update."),
            xalign=0)
        self.install_state.set_line_wrap(True)
        self.install_progress = Gtk.ProgressBar()
        self.install_progress.set_show_text(False)
        self.install_progress.set_fraction(0.0)
        # Hidden until a download actually starts: an idle bar reads as a rule.
        self.install_progress.set_no_show_all(True)
        self.install_progress.hide()
        self.install_button = Gtk.Button(label="Download and install Hermes")
        self.install_button.get_style_context().add_class("lumos-primary")
        self.install_button.set_halign(Gtk.Align.START)
        self.install_button.connect("clicked", lambda *_: self.install_hermes())
        self.install_file_button = Gtk.Button(label="Install from file...")
        self.install_file_button.get_style_context().add_class("lumos-secondary")
        self.install_file_button.connect("clicked", lambda *_: self.choose_install_file())
        self.resume_button = Gtk.Button(label="Resume download")
        self.resume_button.get_style_context().add_class("lumos-secondary")
        self.resume_button.set_halign(Gtk.Align.START)
        self.resume_button.set_no_show_all(True)
        self.resume_button.hide()
        self.resume_button.connect("clicked", lambda *_: self.resume_install())
        self.pending_label = Gtk.Label(label="", xalign=0)
        self.pending_label.set_line_wrap(True)
        self.pending_label.get_style_context().add_class("lumos-warn")
        self.pending_label.set_no_show_all(True)
        self.pending_label.hide()
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.pack_start(self.install_button, False, False, 0)
        buttons.pack_start(self.install_file_button, False, False, 0)
        buttons.pack_start(self.resume_button, False, False, 0)
        self.card(
            self.install_state,
            self.install_progress,
            self.pending_label,
            buttons,
            minor_label("About 2 GB, one time, pinned to a verified release. It "
                        "downloads in the background, resumes after a reboot "
                        "and keeps its partial file, or install it offline from "
                        "a hermes-skel.tar.zst bundle on a USB stick."),
            title="Install the brain",
        )
        self.card(
            self.switch_row("Allow Hermes to auto-update",
                            self.switch("auto_update", self.state["hermes"]["auto_update"]),
                            "Recommended: Hermes ships improvements often and LumOS "
                            "adapts to them instead of forking Hermes."),
            title="Updates",
        )
        self.refresh_hermes()
        self.refresh_pending()
        return page

    def refresh_pending(self):
        """Show what the installer queued, so a reboot does not look like a reset."""
        if self.pending_label is None or self.resume_button is None:
            return
        pending = pending_components()
        if not pending:
            self.pending_label.set_text("")
            self.pending_label.hide()
            self.resume_button.hide()
            return
        names = {"hermes": "Hermes", "ollama": "Ollama", "model": "the local model"}
        shown = ", ".join(names.get(item, item) for item in pending)
        self.pending_label.set_text(
            "Waiting to finish: %s. The partial download is kept and setup "
            "continues on its own at the next boot, or press Resume download." % shown)
        self.pending_label.show()
        self.resume_button.show()

    def refresh_hermes(self):
        if not hermes_installed():
            if self.hermes_status is not None:
                self.hermes_status.set_text(
                    "Hermes is not installed yet. Install it above, or skip and add "
                    "it later - LumOS still starts and the desktop works.")
                context = self.hermes_status.get_style_context()
                for name in ("lumos-ok", "lumos-warn", "lumos-bad"):
                    context.remove_class(name)
                context.add_class("lumos-warn")
            if self.doctor_button is not None:
                self.doctor_button.set_sensitive(False)
            return
        if self.doctor_button is not None:
            self.doctor_button.set_sensitive(True)
        if self.install_button is not None:
            self.install_button.set_label("Reinstall / update Hermes")
        self.run_doctor()

    def run_doctor(self):
        if self.hermes_status is None:
            return
        if not hermes_installed():
            self.refresh_hermes()
            return
        self.hermes_status.set_text("Running hermes doctor (this can take a moment)...")

        def work():
            rc, out = hermes("--version", timeout=20)
            version = out.strip().splitlines()[-1] if out.strip() else "unknown"
            rc_doctor, doctor = hermes("doctor", timeout=45)
            GLib.idle_add(self.show_doctor, version, rc_doctor, doctor)

        threading.Thread(target=work, daemon=True).start()

    def show_doctor(self, version, rc, output):
        if rc == 127:
            self.refresh_hermes()
            return False
        if rc == 0:
            verdict, css = "all checks passed", "lumos-ok"
        elif rc == 124:
            verdict, css = "doctor timed out", "lumos-warn"
        else:
            verdict, css = "reported issues (see ~/.lumos/setup.log)", "lumos-warn"
        self.state["hermes"]["version"] = version
        self.state["hermes"]["installed"] = True
        self.state["hermes"]["doctor"] = "ok" if rc == 0 else "issues"
        self.save()
        if self.hermes_status is not None:
            self.hermes_status.set_text("Hermes is ready - %s." % verdict)
            context = self.hermes_status.get_style_context()
            for name in ("lumos-ok", "lumos-warn", "lumos-bad"):
                context.remove_class(name)
            context.add_class(css)
        if self.hermes_version is not None:
            self.hermes_version.set_text("Version: %s" % version)
        self.status_label.set_text("")
        return False

    def install_hermes(self, from_file=None):
        if self.install_busy:
            return
        if not installer_available():
            self.install_state.set_text(
                "The LumOS installer is missing from this image "
                "(%s). Install Hermes by hand and press 'Run Hermes Doctor again'."
                % INSTALL_HELPER)
            return
        if from_file is None:
            if not has_internet():
                self.install_state.set_text(
                    "No internet yet. Connect to Wi-Fi and press install again, or use "
                    "'Install from file...' with an offline bundle from a USB stick.")
                return
            problem = preflight_problem()
            if problem:
                self.install_state.set_text(problem)
                return
        self.install_busy = True
        self.install_button.set_sensitive(False)
        self.install_file_button.set_sensitive(False)
        self.install_progress.show()
        self.install_progress.set_fraction(0.02)
        self.install_state.set_text("Starting the installer (this asks for your password)...")
        GLib.timeout_add(700, self.poll_install_status)

        def work():
            cmd = ["pkexec", INSTALL_HELPER, "--component", "hermes"]
            if from_file:
                cmd += ["--from-file", from_file]
            rc, out = run(cmd, timeout=3600)
            GLib.idle_add(self.show_install_result, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def choose_install_file(self):
        dialog = Gtk.FileChooserDialog(
            title="Install Hermes from a file", parent=self,
            action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Install", Gtk.ResponseType.ACCEPT)
        filter_archive = Gtk.FileFilter()
        filter_archive.set_name("Hermes bundle (.tar.zst)")
        filter_archive.add_pattern("*.tar.zst")
        filter_archive.add_pattern("*.tar.gz")
        filter_archive.add_pattern("*.tgz")
        dialog.add_filter(filter_archive)
        response = dialog.run()
        path = dialog.get_filename()
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT and path:
            self.install_hermes(from_file=path)

    def poll_install_status(self):
        status = read_install_status()
        if status and self.install_state is not None:
            try:
                self.install_progress.set_fraction(
                    min(1.0, max(0.0, float(status.get("percent", 0)) / 100.0)))
            except (TypeError, ValueError):
                pass
            message = status.get("message") or ""
            if message:
                self.install_state.set_text(message)
            context = self.install_state.get_style_context()
            for name in ("lumos-ok", "lumos-warn", "lumos-bad"):
                context.remove_class(name)
            if status.get("phase") == "done":
                context.add_class("lumos-ok")
            elif status.get("phase") == "failed":
                context.add_class("lumos-bad")
        return bool(self.install_busy)

    def show_install_result(self, rc, output):
        self.install_busy = False
        for button in (self.install_button, self.install_file_button):
            if button is not None:
                button.set_sensitive(True)
        if rc == 0 and hermes_installed():
            if self.install_progress is not None:
                self.install_progress.set_fraction(1.0)
            self.install_state.set_text("Hermes is installed on this laptop.")
            self.refresh_hermes()
        else:
            last = (output.strip().splitlines() or ["no details"])[-1][:180]
            if self.install_state is not None:
                queued = " It is queued and resumes at the next boot." \
                    if pending_components() else ""
                self.install_state.set_text(
                    "The install did not finish (%s). Press again to resume the "
                    "partial download, install from a file, or skip: LumOS works "
                    "without Hermes and Settings can add it later.%s" % (last, queued))
        self.refresh_pending()
        self.save()
        return False

    def resume_install(self):
        """Continue whatever lumos-install-hermes left in its pending queue."""
        if self.install_busy or not installer_available():
            return
        self.install_busy = True
        for button in (self.install_button, self.install_file_button, self.resume_button):
            if button is not None:
                button.set_sensitive(False)
        self.install_progress.show()
        self.install_progress.set_fraction(0.02)
        self.install_state.set_text(
            "Continuing the interrupted download (this asks for your password)...")
        GLib.timeout_add(700, self.poll_install_status)

        def work():
            rc, out = run(["pkexec", INSTALL_HELPER, "--resume"], timeout=7200)
            GLib.idle_add(self.show_resume_result, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def show_resume_result(self, rc, output):
        self.install_busy = False
        for button in (self.install_button, self.install_file_button, self.resume_button):
            if button is not None:
                button.set_sensitive(True)
        if rc == 0:
            self.install_state.set_text("The download finished.")
            self.refresh_hermes()
        elif rc == 75:
            self.install_state.set_text(
                "Still no usable connection. The partial file is kept and LumOS "
                "tries again at the next boot.")
        else:
            last = (output.strip().splitlines() or ["no details"])[-1][:180]
            self.install_state.set_text(
                "The download did not finish (%s). The partial file is kept." % last)
        self.refresh_pending()
        self.save()
        return False

    def _collect_3(self):
        self.state["hermes"]["auto_update"] = self.widgets["auto_update"].get_active()

    # -- screen 4: gateway --------------------------------------------------

    def screen_4(self):
        page = self.page(
            "Connect Buddy to your phone",
            "The Hermes gateway runs on this laptop, so a message from your "
            "phone reaches the brain here. Linking needs an account on the "
            "service, and you can skip it now and do it later.",
        )
        if hermes_installed():
            rc, status = hermes("gateway", "status", timeout=20)
            installed = rc not in (124, 127)
            detail = (status or "").strip()[-400:]
        else:
            installed, detail = False, "Hermes is not installed yet."
        self.gateway_status = Gtk.Label(
            label="Gateway: %s" % ("installed" if installed else "not installed"), xalign=0)
        self.widgets["gateway_status"] = self.gateway_status
        self.card(self.gateway_status, minor_label(detail or "No details yet."), title="Status")

        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for platform in PLATFORMS:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.pack_start(Gtk.Label(label=platform, xalign=0), True, True, 0)
            link = Gtk.Button(label="Link")
            link.get_style_context().add_class("lumos-secondary")
            link.connect("clicked", lambda _b, name=platform: self.link_gateway(name))
            row.pack_start(link, False, False, 0)
            rows.pack_start(row, False, False, 0)
        self.card(rows, title="Platforms")
        skip = Gtk.Button(label="Skip linking, keep the gateway installed")
        skip.get_style_context().add_class("lumos-ghost")
        skip.set_halign(Gtk.Align.START)
        skip.connect("clicked", lambda *_: self.skip())
        self.page_box.pack_start(skip, False, False, 0)
        return page

    def link_gateway(self, platform):
        if not hermes_installed():
            self.status_label.set_text(
                "Install Hermes first (previous step), then link %s." % platform)
            return
        self.status_label.set_text("Asking the Hermes gateway about %s..." % platform)

        def work():
            rc, out = hermes("gateway", "setup", "--non-interactive", "--platform",
                             platform.lower(), timeout=30)
            GLib.idle_add(self.show_gateway_result, platform, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def show_gateway_result(self, platform, rc, output):
        if rc == 0:
            self.state["gateway"]["linked"] = sorted(set(self.state["gateway"]["linked"] + [platform]))
            self.state["gateway"]["status"] = "linked"
            self.gateway_status.set_text("Gateway: installed, %s linked" % platform)
            self.status_label.set_text("%s linked." % platform)
        else:
            self.state["gateway"]["status"] = "installed"
            self.gateway_status.set_text("Gateway: installed, %s not linked" % platform)
            self.status_label.set_text(
                "%s needs credentials: %s. You can skip and link later." %
                (platform, (output.strip().splitlines() or ["no details"])[-1][:160]))
        self.save()
        return False

    # -- screen 5: models ---------------------------------------------------

    def screen_5(self):
        page = self.page(
            "Pick your brain",
            "Local keeps everything private and works offline. Cloud is smarter "
            "but needs internet. Auto is the default: local offline, cloud for "
            "hard tasks only when you allow it.",
        )
        self.model_state = Gtk.Label(xalign=0)
        self.model_state.set_line_wrap(True)
        self.model_progress = Gtk.ProgressBar()
        self.model_progress.set_show_text(False)
        self.model_progress.set_fraction(0.0)
        self.model_progress.set_no_show_all(True)
        self.model_progress.hide()
        self.model_button = Gtk.Button(label="Download Qwen 3.5 0.8B now (~533 MB)")
        self.model_button.get_style_context().add_class("lumos-secondary")
        self.model_button.set_halign(Gtk.Align.START)
        self.model_button.connect("clicked", lambda *_: self.download_local_model())
        self.card(
            self.labelled("Local model", self.combo("local_model", LOCAL_MODELS,
                                                    self.state["model"]["local"])),
            self.model_state,
            self.model_progress,
            self.model_button,
            minor_label("0.8B is ~533 MB and fits a 3 GB laptop. 2B and 4B are "
                        "smarter but need more RAM and more disk. The weights are "
                        "not baked into the image, so they arrive here."),
            title="Local (on device, private)",
        )
        self.update_model_state()

        self.offline_label = Gtk.Label(
            label="Internet: %s" % ("available" if has_internet()
                                    else "not available - Local is forced"),
            xalign=0)
        self.offline_label.get_style_context().add_class("lumos-footnote")
        cloud_key = self.entry("cloud_key", "", password=True, placeholder="API key (masked)")
        test = Gtk.Button(label="Test connection")
        test.get_style_context().add_class("lumos-secondary")
        test.connect("clicked", lambda *_: self.test_cloud())
        self.card(
            self.labelled("Provider", self.combo("cloud_provider", CLOUD_PROVIDERS,
                                                 self.state["model"]["cloud_provider"])),
            self.labelled("Model", self.entry("cloud_model", self.state["model"]["cloud_model"],
                                              placeholder="e.g. gpt-5, claude-sonnet, qwen3.5-27b")),
            self.labelled("API key", cloud_key),
            test,
            self.offline_label,
            title="Cloud (optional)",
        )
        self.card(self.segmented("mode", ["Prefer Local", "Prefer Cloud", "Auto"],
                                 self.state["model"]["mode"]), title="Mode")
        return page

    def update_model_state(self):
        if self.model_state is None:
            return
        model_bytes = local_model_bytes()
        ready = model_bytes >= MODEL_READY_BYTES
        if ready:
            self.model_state.set_text(
                "Local model ready on this laptop (%d MB)." % (model_bytes // (1024 * 1024)))
            if self.model_button is not None:
                self.model_button.set_label("Check again")
        else:
            self.model_state.set_text(
                "Local model: not downloaded yet. The image leaves it out to stay "
                "small, so pull it once here (or later from Settings > Models).")
        if self.model_button is not None:
            self.model_button.set_sensitive(not self.model_busy)

    def download_local_model(self):
        if self.model_busy:
            return
        if not installer_available():
            self.model_state.set_text(
                "The LumOS installer is missing from this image (%s)." % INSTALL_HELPER)
            return
        if not has_internet():
            self.model_state.set_text(
                "No internet yet. Connect and press Download again, or pick Cloud "
                "and pull the local model later in Settings > Models.")
            return
        self.model_busy = True
        self.model_button.set_sensitive(False)
        self.model_progress.show()
        self.model_progress.set_fraction(0.02)
        self.model_state.set_text("Downloading Qwen 3.5 0.8B... this can take a few minutes.")
        self.status_label.set_text("You can keep going; setup does not wait for the download.")
        GLib.timeout_add(900, self.poll_model_status)

        def work():
            rc, out = run(["pkexec", INSTALL_HELPER, "--component", "model"], timeout=3600)
            GLib.idle_add(self.show_model_download, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def poll_model_status(self):
        status = read_install_status()
        if status and self.model_state is not None:
            try:
                self.model_progress.set_fraction(
                    min(1.0, max(0.0, float(status.get("percent", 0)) / 100.0)))
            except (TypeError, ValueError):
                pass
            message = status.get("message") or ""
            if message:
                self.model_state.set_text(message)
        return bool(self.model_busy)

    def show_model_download(self, rc, output):
        self.model_busy = False
        if self.model_button is not None:
            self.model_button.set_sensitive(True)
        if rc == 0 and local_model_bytes() >= MODEL_READY_BYTES:
            self.state["model"]["local_cache"] = "ready"
            if self.model_progress is not None:
                self.model_progress.set_fraction(1.0)
            self.model_state.set_text(
                "Local model ready: Qwen 3.5 0.8B answers offline from now on.")
            self.status_label.set_text("")
        else:
            last = (output.strip().splitlines() or ["no details"])[-1][:160]
            self.state["model"]["local_cache"] = "pending"
            if self.model_state is not None:
                self.model_state.set_text(
                    "The download did not finish (%s). Retry, skip, or use Cloud; "
                    "Settings > Models can finish it later." % last)
        self.save()
        return False

    def test_cloud(self):
        provider = self.widgets["cloud_provider"].get_active_text() or ""
        key = self.widgets["cloud_key"].get_text().strip()
        if not key:
            self.status_label.set_text("Paste an API key to test %s." % provider)
            return
        if not has_internet():
            self.status_label.set_text("No internet, so %s cannot be tested now." % provider)
            return
        self.status_label.set_text("Key saved for %s; it is tested by Hermes when you chat." % provider)
        self.state["model"]["cloud_provider"] = provider
        self.state["model"]["cloud_key_set"] = True

    def _collect_5(self):
        self.state["model"]["local"] = self.widgets["local_model"].get_active_text() or LOCAL_MODELS[0]
        self.state["model"]["cloud_provider"] = self.widgets["cloud_provider"].get_active_text() or ""
        self.state["model"]["cloud_model"] = self.widgets["cloud_model"].get_text().strip()
        for option, button in self.widgets["mode"]:
            if button.get_active():
                self.state["model"]["mode"] = option
                break

    # -- screen 6: skills ---------------------------------------------------

    def screen_6(self):
        page = self.page(
            "Skills",
            "Every LumOS feature is a Hermes Skill. Turning one off hides it and "
            "shrinks the prompt; memory only frees up for skills that run a "
            "process of their own.",
        )
        self.skill_widgets = {}
        grid = Gtk.Grid()
        grid.set_column_spacing(18)
        grid.set_row_spacing(4)
        for position, module in enumerate(load_skill_manifest()):
            switch = self.switch("skill_" + module["id"],
                                 self.state["skills"].get(module["id"],
                                                          module.get("default", False)))
            switch.connect("notify::active", lambda *_: self.update_ram())
            label = Gtk.Label(label=module["name"], xalign=0)
            cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            cell.pack_start(label, True, True, 0)
            cell.pack_start(switch, False, False, 0)
            grid.attach(cell, position % 2, position // 2, 1, 1)
            self.skill_widgets[module["id"]] = (switch, module)
        self.card(grid, title="All v1 skills")
        self.ram_label = Gtk.Label(label="", xalign=0)
        recommended = Gtk.Button(label="Use recommended")
        recommended.get_style_context().add_class("lumos-secondary")
        recommended.set_halign(Gtk.Align.START)
        recommended.connect("clicked", lambda *_: self.use_recommended())
        self.card(self.ram_label, recommended, title="Estimated idle RAM")
        self.update_ram()
        return page

    def update_ram(self):
        total = 0
        count = 0
        for _module_id, (switch, module) in self.skill_widgets.items():
            if switch.get_active():
                count += 1
                total += int(module.get("ram_mb") or 0)
        self.ram_label.set_text(
            "%d skills on, about %d MB estimated idle RAM (local model unloaded). "
            "This is an estimate, not a measurement." % (count, total))

    def use_recommended(self):
        for _module_id, (switch, module) in self.skill_widgets.items():
            switch.set_active(bool(module.get("default")))
        self.update_ram()

    def _collect_6(self):
        for module_id, (switch, _module) in self.skill_widgets.items():
            self.state["skills"][module_id] = switch.get_active()

    # -- screen 7: playful + appearance -------------------------------------

    def screen_7(self):
        page = self.page(
            "Playful and appearance",
            "Playful Mode adds Garden, Dreams, Arcade and Radio. Off is the "
            "quiet desktop: they are hidden, never uninstalled.",
        )
        self.card(
            self.switch_row("Playful Mode", self.switch("playful", self.state["playful"]),
                            "Garden grows quietly with completed tasks, Dreams is a "
                            "bedtime wind-down, Arcade has offline classics and Code "
                            "Battle, Radio plays local and internet stations."),
            title="Playful",
        )
        wallpapers = sorted(glob.glob(os.path.join(BACKDROP_DIR, "*.jpg")))
        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        grid.set_column_homogeneous(True)
        self.wallpaper_widgets = []
        group = None
        for position, path in enumerate(wallpapers):
            name = os.path.basename(path)
            button = Gtk.RadioButton.new_from_widget(group)
            if group is None:
                group = button
            button.get_style_context().add_class("lumos-tile")
            # The tile itself is the selection: a radio ring next to a thumbnail
            # reads like a form control, not like a wallpaper picker.
            button.set_mode(False)
            button.set_hexpand(True)
            button.set_active(self.state["wallpaper"] == path or
                              (not self.state["wallpaper"] and
                               name.startswith("lumos-dark-glass-waves")))
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            thumb = Gtk.Image()
            try:
                content_image = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 172, 92, True)
                thumb.set_from_pixbuf(content_image)
            except Exception:
                thumb.set_from_icon_name("image-missing", Gtk.IconSize.DIALOG)
            label = name.replace("lumos-", "").replace(".jpg", "")
            label = label.replace("-", " ")
            content.pack_start(thumb, False, False, 0)
            content.pack_start(minor_label(label), False, False, 0)
            content.show_all()
            button.add(content)
            button.connect("toggled", lambda _b, p=path: self.preview_wallpaper(p))
            grid.attach(button, position % 2, position // 2, 1, 1)
            self.wallpaper_widgets.append((path, button))
        if not wallpapers:
            grid.attach(minor_label("No wallpapers found in %s." % BACKDROP_DIR), 0, 0, 1, 1)
        self.card(grid, title="Wallpaper (3 dark, 3 light)")
        self.card(self.segmented("theme", THEMES, self.state["theme"]), title="Theme")
        return page

    def preview_wallpaper(self, path):
        if self.backdrop.set_path(path):
            self.state["wallpaper"] = path
            self.save()

    def _collect_7(self):
        self.state["playful"] = self.widgets["playful"].get_active()
        for path, button in self.wallpaper_widgets:
            if button.get_active():
                self.state["wallpaper"] = path
                break
        for option, button in self.widgets["theme"]:
            if button.get_active():
                self.state["theme"] = option
                break
        self.apply_theme_class()

    # -- screen 8: backup + privacy -----------------------------------------

    def screen_8(self):
        page = self.page(
            "Backup and privacy",
            "Backups are yours: encrypted if you want, to a USB drive, a folder, "
            "or Google Drive. Memory and journal stay on this laptop.",
        )
        backup = self.state["backup"]
        self.card(
            self.labelled("Destination", self.combo("backup_dest", BACKUP_DESTINATIONS,
                                                    backup["destination"])),
            self.switch_row("Encrypt the backup",
                            self.switch("backup_encrypted", backup["encrypted"])),
            self.labelled("Compression", self.combo("backup_comp", COMPRESSION,
                                                    backup["compression"])),
            self.labelled("Schedule", self.combo("backup_sched", SCHEDULES, backup["schedule"])),
            title="Backup",
        )
        self.card(
            self.switch_row("Keep all memory and journal on this device",
                            self.switch("privacy_memory", self.state["privacy"]["memory_on_device"])),
            self.switch_row("Allow cloud model calls (the Guardian can change this later)",
                            self.switch("privacy_cloud", self.state["privacy"]["allow_cloud"])),
            title="Privacy",
        )
        return page

    def _collect_8(self):
        self.state["backup"] = {
            "destination": self.widgets["backup_dest"].get_active_text() or "Later",
            "encrypted": self.widgets["backup_encrypted"].get_active(),
            "compression": self.widgets["backup_comp"].get_active_text() or "High",
            "schedule": self.widgets["backup_sched"].get_active_text() or "Weekly",
        }
        self.state["privacy"] = {
            "memory_on_device": self.widgets["privacy_memory"].get_active(),
            "allow_cloud": self.widgets["privacy_cloud"].get_active(),
        }

    # -- screen 9: finish ---------------------------------------------------

    def screen_9(self):
        page = self.page(
            "Ready to finish",
            "Check the summary. Finish creates the accounts, provisions each "
            "Hermes home and applies your look. It works offline.",
        )
        profiles = self.state["profiles"]
        guardian = profiles["guardian"].get("name") or "not set"
        learners = ", ".join(learner["name"] for learner in profiles["learners"]) or "none"
        enabled = sum(1 for value in self.state["skills"].values() if value)
        wallpaper = os.path.basename(self.state["wallpaper"]) if self.state["wallpaper"] else "default"
        hermes_state = ("installed, %s" % self.state["hermes"].get("doctor") or "unknown") \
            if self.state["hermes"].get("installed") else "not installed yet"

        grid = Gtk.Grid()
        grid.set_column_spacing(18)
        grid.set_row_spacing(6)
        rows = [
            ("Guardian", guardian),
            ("Learners", learners),
            ("Hermes", hermes_state),
            ("Gateway", self.state["gateway"].get("status") or "unknown"),
            ("Model", "%s, %s" % (self.state["model"]["mode"], self.state["model"]["local"])),
            ("Skills on", str(enabled)),
            ("Playful Mode", "on" if self.state["playful"] else "off"),
            ("Wallpaper", wallpaper),
            ("Theme", self.state["theme"]),
            ("Backup", "%s, %s, %s" % (self.state["backup"]["destination"],
                                       "encrypted" if self.state["backup"]["encrypted"] else "unencrypted",
                                       self.state["backup"]["schedule"])),
        ]
        for position, (key, value) in enumerate(rows):
            key_label = Gtk.Label(label=key, xalign=0)
            key_label.get_style_context().add_class("lumos-footnote")
            value_label = Gtk.Label(label=str(value), xalign=0)
            value_label.set_line_wrap(True)
            grid.attach(key_label, 0, position, 1, 1)
            grid.attach(value_label, 1, position, 1, 1)
        self.card(grid, title="Summary")
        self.finish_log = Gtk.Label(label="Nothing has been changed yet.", xalign=0)
        self.finish_log.set_line_wrap(True)
        self.card(self.finish_log, title="Progress")
        return page

    def finish(self):
        self.busy = True
        self.next_button.set_sensitive(False)
        self.back_button.set_sensitive(False)
        self.skip_button.set_sensitive(False)
        self.status_label.set_text("")
        if self.finish_log is not None:
            self.finish_log.set_text("Creating profiles and applying your choices...")
        self.state["completed"] = True
        self.state["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.save()
        threading.Thread(target=self._finish_work, daemon=True).start()

    def _finish_work(self):
        steps = []
        steps.append(("accounts", self.provision_accounts()))
        steps.append(("wallpaper", self.apply_appearance()))
        steps.append(("skills", self.apply_skills()))
        if hermes_installed():
            steps.append(("hermes update", self.hermes_update()))
        else:
            steps.append(("hermes", None))
        GLib.idle_add(self.show_success, steps)

    def provision_accounts(self):
        accounts = []
        guardian = self.state["profiles"]["guardian"]
        if guardian.get("name"):
            accounts.append(("guardian", guardian["name"], "guardian",
                             guardian.get("password", ""), guardian.get("pin", "")))
        for learner in self.state["profiles"]["learners"]:
            if learner.get("name"):
                accounts.append(("learner", learner["name"], "learner",
                                 learner.get("password", ""), ""))
        results = []
        try:
            os.makedirs(REQUEST_DIR, exist_ok=True)
        except OSError as exc:
            log("! cannot create %s: %s" % (REQUEST_DIR, exc))
        for slot, name, role, password, pin in accounts:
            username = re.sub(r"[^a-z0-9_-]", "", name.strip().lower().replace(" ", "-"))[:32]
            if not username:
                results.append((name, "skipped: unusable name"))
                continue
            request = {
                "username": username,
                "display_name": name,
                "role": role,
                "password": password,
                "pin": pin,
            }
            path = os.path.join(REQUEST_DIR, "%s-%s.json" % (slot, username))
            try:
                os.makedirs(REQUEST_DIR, exist_ok=True)
                handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(handle, "w", encoding="utf-8") as out:
                    json.dump(request, out)
            except OSError as exc:
                results.append((name, "skipped: %s" % exc))
                continue
            rc, output = run(["pkexec", PROVISION_HELPER, "--request", path], timeout=240)
            if rc == 127:
                results.append((name, "needs an administrator: %s is missing" % PROVISION_HELPER))
            elif rc != 0:
                results.append((name, "not created: %s" %
                                (output.strip().splitlines() or ["no detail"])[-1][:160]))
            else:
                results.append((name, "ready"))
            try:
                os.unlink(path)
            except OSError:
                pass
        return results

    def apply_appearance(self):
        path = self.state.get("wallpaper")
        if path and os.path.exists(path):
            rc, props = run(["xfconf-query", "-c", "xfce4-desktop", "-l"], timeout=10)
            for prop in (props or "").splitlines():
                if prop.endswith("/last-image"):
                    run(["xfconf-query", "-c", "xfce4-desktop", "-p", prop, "-s", path],
                        timeout=10)
            for base in ("/backdrop/screen0/monitor0/workspace0",
                         "/backdrop/screen0/monitorLVDS1/workspace0"):
                run(["xfconf-query", "-c", "xfce4-desktop", "-p", base + "/last-image",
                     "-n", "-t", "string", "-s", path], timeout=10)
                run(["xfconf-query", "-c", "xfce4-desktop", "-p", base + "/image-style",
                     "-n", "-t", "int", "-s", "5"], timeout=10)
        theme = self.state.get("theme")
        if theme == "Dark":
            run(["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName", "-s", "Greybird-dark"],
                timeout=10)
        elif theme == "Light":
            run(["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName", "-s", "Greybird"],
                timeout=10)
        source = os.path.join(LAYER, "configs", "plank", "dock1")
        target = os.path.join(HOME, ".config", "plank", "dock1")
        if os.path.isdir(source):
            try:
                os.makedirs(target, exist_ok=True)
                for root, _dirs, files in os.walk(source):
                    rel = os.path.relpath(root, source)
                    dest = target if rel == "." else os.path.join(target, rel)
                    os.makedirs(dest, exist_ok=True)
                    for name in files:
                        shutil.copyfile(os.path.join(root, name), os.path.join(dest, name))
            except OSError as exc:
                log("! could not install plank dock: %s" % exc)
        if shutil.which("plank"):
            try:
                subprocess.Popen(["plank"], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as exc:
                log("! plank did not start: %s" % exc)
        if self.state["accessibility"].get("big_text"):
            run(["xfconf-query", "-c", "xsettings", "-p", "/Gtk/FontName", "-s", "Sans 12"],
                timeout=10)
        return True

    def apply_skills(self):
        """Copy only the enabled skills into the user's Hermes skills directory."""
        source_root = os.path.join(LAYER, "skills", "lumos")
        target_root = os.path.join(HOME, ".hermes", "skills", "lumos")
        try:
            os.makedirs(target_root, exist_ok=True)
        except OSError as exc:
            log("! cannot create %s: %s" % (target_root, exc))
            return False
        for module_id, enabled in self.state["skills"].items():
            source = os.path.join(source_root, module_id)
            target = os.path.join(target_root, module_id)
            try:
                if enabled and os.path.isdir(source):
                    if os.path.isdir(target):
                        shutil.rmtree(target)
                    shutil.copytree(source, target)
                elif not enabled and os.path.isdir(target):
                    shutil.rmtree(target)
            except OSError as exc:
                log("! skill %s: %s" % (module_id, exc))
        try:
            with open(SKILLS_STATE, "w", encoding="utf-8") as handle:
                json.dump(self.state["skills"], handle, indent=2)
        except OSError as exc:
            log("! cannot write skills state: %s" % exc)
        return True

    def hermes_update(self):
        rc, _out = hermes("update", "--non-interactive", timeout=180)
        if rc != 0:
            log("hermes update did not complete (offline is fine)")
        return rc == 0

    def show_success(self, steps):
        self.busy = False
        lines = []
        for name, result in steps:
            if isinstance(result, list):
                for account, state in result:
                    lines.append("%s: %s" % (account, state))
            elif result is None:
                lines.append("%s: not installed yet - add it from Settings > Hermes "
                             "when there is a connection" % name)
            else:
                lines.append("%s: %s" % (name, "done" if result else "skipped"))
        if self.finish_log is not None:
            self.finish_log.set_text("\n".join(lines))

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.get_style_context().add_class("lumos-page")
        self.widgets = {}
        self.page_box = page
        self.hero("LumOS is ready",
                  "Your profiles are set up and your desktop is ready. Anything "
                  "here can be changed later.",
                  ["Private", "On device", "Updatable"])
        self.card(body_label("\n".join(lines)), title="What happened")
        close = Gtk.Button(label="Go to the desktop")
        close.get_style_context().add_class("lumos-primary")
        close.set_halign(Gtk.Align.END)
        close.connect("clicked", lambda *_: Gtk.main_quit())
        page.pack_start(close, False, False, 0)
        self.replace_page(page)
        self.step_label.set_text("Setup complete")
        self.brand_sub.set_text("Setup complete")
        self.update_rail(self.screens - 1)
        self.next_button.set_sensitive(False)
        self.back_button.set_sensitive(False)
        self.skip_button.set_sensitive(False)
        return False


# --------------------------------------------------------------- selftest ---
# CI-only entry point: renders each of the ten screens for real, captures it to
# a PNG and checks the page title, so a screen that fails to build (the wizard
# falls back to "This step could not be shown") or renders blank fails the test
# instead of passing silently. Driven inside the built image under Xvfb by
# lumos/configs/systemd/lumos-selftest.service (Section 12, step 7).

SCREEN_TITLES = [
    "Welcome to LumOS",
    "Wi-Fi and updates",
    "Profiles",
    "Hermes brain",
    "Connect Buddy to your phone",
    "Pick your brain",
    "Skills",
    "Playful and appearance",
    "Backup and privacy",
    "Ready to finish",
]

# A flat screen (one or two colours) means the stylesheet or the widgets did not
# load: that is the difference between a designed wizard and a blank window.
MIN_SCREEN_COLOURS = 24


def selftest_say(report, line):
    """Record a marker in the report file, on stdout and on the serial console."""
    print(line, flush=True)
    try:
        with open(report, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass
    try:
        with open("/dev/console", "w", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def pump(seconds):
    """Run the GTK main loop for a bounded time (no user, no Gtk.main())."""
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.02)


def first_label_text(widget):
    """The first non-empty label in a widget tree; the page title comes first."""
    if isinstance(widget, Gtk.Label):
        text = widget.get_text()
        if text:
            return text
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            text = first_label_text(child)
            if text:
                return text
    return ""


def count_colours(pixbuf, samples=1400):
    """Distinct RGB values sampled across the capture."""
    try:
        pixels = pixbuf.get_pixels()
        channels = pixbuf.get_n_channels()
        width = pixbuf.get_width()
        height = pixbuf.get_height()
        rowstride = pixbuf.get_rowstride()
    except Exception:
        return 0
    if not pixels or width <= 0 or height <= 0 or channels < 3:
        return 0
    step_x = max(1, width // 60)
    step_y = max(1, height // 40)
    seen = set()
    for y in range(0, height, step_y):
        row = y * rowstride
        for x in range(0, width, step_x):
            offset = row + x * channels
            seen.add((pixels[offset], pixels[offset + 1], pixels[offset + 2]))
            if len(seen) >= samples:
                return len(seen)
    return len(seen)


def capture_screen(window, path):
    """Save the window as a PNG. Returns (bytes, distinct colours)."""
    window.queue_draw()
    pump(0.4)
    gdk_window = window.get_window()
    if gdk_window is None:
        return 0, 0
    width, height = gdk_window.get_width(), gdk_window.get_height()
    if width <= 0 or height <= 0:
        return 0, 0
    pixbuf = Gdk.pixbuf_get_from_window(gdk_window, 0, 0, width, height)
    if pixbuf is None:
        return 0, 0
    pixbuf.savev(path, "png", [], [])
    return os.path.getsize(path), count_colours(pixbuf)


def selftest(outdir, until=None, expect=None):
    os.makedirs(outdir, exist_ok=True)
    report = os.path.join(outdir, "selftest-report.txt")
    failures = 0

    window = Wizard(autostart=False)
    window.move(0, 0)
    # The dv6 panel is 1024x600: capture the screens at the resolution they are
    # designed for, not at the default window size.
    window.resize(1024, 600)
    window.show_all()
    pump(1.5)

    start = int(window.state.get("screen") or 0)
    selftest_say(report, "WIZARD_SELFTEST_START=%d" % start)
    if window.get_window() is None:
        selftest_say(report, "WIZARD_SELFTEST_WINDOW=missing")
        return 1
    selftest_say(report, "WIZARD_SELFTEST_WINDOW=ok %dx%d" % (
        window.get_window().get_width(), window.get_window().get_height()))

    # The whole point of the reboot between the two phases: the wizard must pick
    # up at the screen it saved, not start over.
    if expect is not None:
        if start == expect:
            selftest_say(report, "WIZARD_SELFTEST_RESUME=ok from=%d" % start)
        else:
            failures += 1
            selftest_say(report, "WIZARD_SELFTEST_RESUME=failed expected=%d got=%d" % (expect, start))

    captured = []
    while True:
        index = int(window.state["screen"])
        path = os.path.join(outdir, "wizard-screen-%02d.png" % index)
        pump(0.6)
        size, colours = capture_screen(window, path)
        title = first_label_text(window.scroll.get_child())
        step = window.step_label.get_text()
        expected = SCREEN_TITLES[index] if index < len(SCREEN_TITLES) else "?"
        expected_step = "Step %d of %d" % (index, window.screens - 1)
        ok = (size > 5000 and colours >= MIN_SCREEN_COLOURS
              and title == expected and step == expected_step)
        if not ok:
            failures += 1
        selftest_say(
            report,
            "WIZARD_SELFTEST_SCREEN=%d step=%r title=%r png_bytes=%d colours=%d ok=%s"
            % (index, step, title, size, colours, "yes" if ok else "no"),
        )
        captured.append(index)
        if until is not None and index >= until:
            break
        if index >= window.screens - 1:
            break
        window.collect()
        window.show_screen(index + 1)
        pump(1.2)

    # Leave the saved state on the next unfinished screen so a restart resumes
    # there; show_screen() is what persists state["screen"].
    last = int(window.state["screen"])
    resume = min(last + 1, window.screens - 1)

    # One dark-theme pass, so a broken dark stylesheet is visible in CI instead
    # of only on a user's laptop.
    dark_ok = True
    window.set_dark(True)
    for index in (0, 5):
        window.show_screen(index)
        pump(0.8)
        path = os.path.join(outdir, "wizard-dark-%02d.png" % index)
        size, colours = capture_screen(window, path)
        if size <= 5000 or colours < MIN_SCREEN_COLOURS:
            dark_ok = False
    window.set_dark(False)
    selftest_say(report, "WIZARD_SELFTEST_DARK=%s" % ("ok" if dark_ok else "failed"))

    window.show_screen(resume)
    pump(0.5)

    selftest_say(report, "WIZARD_SELFTEST_CAPTURED=%s"
                 % ",".join(str(index) for index in captured))
    selftest_say(report, "WIZARD_SELFTEST_COUNT=%d" % len(captured))
    selftest_say(report, "WIZARD_SELFTEST_NEXT=%d" % int(window.state["screen"]))
    selftest_say(report, "WIZARD_SELFTEST_RESULT=%s" % ("ok" if failures == 0 else "failed"))

    window.hide()
    pump(0.3)
    return 0 if failures == 0 else 1


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        outdir = "/tmp/lumos-wizard-selftest"
        if args.index("--selftest") + 1 < len(args):
            outdir = args[args.index("--selftest") + 1]
        until = expect = None
        for flag, name in (("--selftest-until", "until"), ("--selftest-expect", "expect")):
            if flag in args and args.index(flag) + 1 < len(args):
                try:
                    value = int(args[args.index(flag) + 1])
                except ValueError:
                    value = None
                if name == "until":
                    until = value
                else:
                    expect = value
        log("selftest start (outdir=%s until=%s expect=%s)" % (outdir, until, expect))
        return selftest(outdir, until, expect)

    autostart = "--autostart" in args
    try:
        state = load_state()
    except Exception as exc:
        log("! cannot load state: %s" % exc)
        state = json.loads(json.dumps(DEFAULTS))
    if autostart and state.get("completed"):
        log("autostart: setup already complete for this user, not showing")
        return 0
    if autostart and is_live_session():
        log("autostart: live medium detected (Section 11 runs setup after install); not showing")
        return 0
    log("wizard start (autostart=%s, screen=%s)" % (autostart, state.get("screen")))
    window = Wizard(autostart=autostart)
    window.show_all()
    Gtk.main()
    log("wizard closed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as exc:  # last line of defence: never take the desktop down
        log("FATAL: %s" % exc)
        sys.exit(0)
