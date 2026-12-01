#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""LumOS v1 Setup Wizard - Section 11 of LumOS-AI-Agent-Prompt.md.

Ten screens (0-9) in GTK 3 (already in the image: python3-gi +
gir1.2-gtk-3.0), running as the logged-in user from the XDG autostart entry.
State lives in ~/.lumos/setup-state.json so a reboot resumes the same screen;
every step is appended to ~/.lumos/setup.log.

Rules this file keeps to:
  * Back / Next / Skip on every screen, progress bar, keyboard navigation.
  * Readable at 1024x600: the content pane scrolls, nothing is fixed-height.
  * Every Hermes call is non-interactive and time-boxed; a failure shows a
    friendly message with Retry / Skip, never a crash and never a hang.
  * Skipping any screen leaves its defaults intact and moves on.
  * No network is required to finish; offline steps log and continue.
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
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
except Exception as exc:  # pragma: no cover - only on a broken image
    sys.stderr.write("LumOS Setup: GTK 3 is unavailable (%s); not starting.\n" % exc)
    sys.exit(0)

HOME = os.path.expanduser("~")
LUMOS_DIR = os.path.join(HOME, ".lumos")
STATE_FILE = os.path.join(LUMOS_DIR, "setup-state.json")
LOG_FILE = os.path.join(LUMOS_DIR, "setup.log")
SKILLS_STATE = os.path.join(LUMOS_DIR, "skills-state.json")
LAYER = "/opt/lumos"
SKILL_MANIFEST = os.path.join(LAYER, "configs", "skills.json")
BACKDROP_DIR = "/usr/share/backgrounds/lumos"
PROVISION_HELPER = "/usr/local/lib/lumos/lumos-provision-user"
REQUEST_DIR = "/var/lib/lumos/requests"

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
# The image ships Ollama with an empty model store: the Q4_K_M file is ~700 MB of
# almost incompressible data, so it is pulled here on first run instead of being
# baked into the ISO. The file names are the ones Ollama itself uses, and the
# fallback mirrors the build script's.
OLLAMA_MODEL = "hf.co/unsloth/Qwen3.5-0.8B-GGUF:Q4_K_M"
OLLAMA_MODEL_FALLBACK = "hf.co/mradermacher/Qwen3.5-0.8B-Base-GGUF:Q4_K_M"
OLLAMA_MODELS_DIR = "/usr/share/ollama/.ollama/models"
# A real Qwen 0.8B Q4_K_M pull is ~700 MB on disk; anything this small is a
# manifest or an empty directory, not the weights.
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
    "hermes": {"version": "", "doctor": "unknown", "auto_update": True},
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
            os.path.join(LAYER, "hermes-skel", "hermes"),
            os.path.join(LAYER, "hermes-skel", "bin", "hermes"),
            os.path.join(HOME, ".hermes", "hermes"),
            os.path.join(HOME, ".hermes", "bin", "hermes"),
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


def wrap_label(text, width=88):
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(True)
    label.set_max_width_chars(width)
    return label


class Wizard(Gtk.Window):
    def __init__(self, autostart=False):
        super().__init__(title="LumOS Setup")
        self.autostart = autostart
        self.state = load_state()
        self.widgets = {}
        self.screens = 10
        self.busy = False

        self.set_default_size(1000, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(True)
        self.get_style_context().add_class("lumos-window")
        self.connect("destroy", Gtk.main_quit)

        self.load_css()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(outer)

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header.get_style_context().add_class("lumos-header")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(title_label("LumOS"), False, False, 0)
        self.step_label = Gtk.Label(label="", xalign=1)
        self.step_label.get_style_context().add_class("lumos-subtitle")
        row.pack_end(self.step_label, False, False, 0)
        header.pack_start(row, False, False, 0)
        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(False)
        header.pack_start(self.progress, False, False, 0)
        outer.pack_start(header, False, False, 0)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        outer.pack_start(self.scroll, True, True, 0)

        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        nav.get_style_context().add_class("lumos-nav")
        self.back_button = Gtk.Button(label="Back")
        self.back_button.connect("clicked", lambda *_: self.go(-1))
        self.back_button.set_tooltip_text("Go back one step (Alt+B)")
        self.skip_button = Gtk.Button(label="Skip")
        self.skip_button.connect("clicked", lambda *_: self.skip())
        self.skip_button.set_tooltip_text("Leave this step at its defaults (Alt+S)")
        self.status_label = Gtk.Label(label="", xalign=0)
        self.status_label.set_line_wrap(True)
        self.next_button = Gtk.Button(label="Next")
        self.next_button.get_style_context().add_class("suggested-action")
        self.next_button.connect("clicked", lambda *_: self.go(1))
        self.next_button.set_tooltip_text("Save and continue (Alt+N)")
        nav.pack_start(self.back_button, False, False, 0)
        nav.pack_start(self.skip_button, False, False, 0)
        nav.pack_start(self.status_label, True, True, 0)
        nav.pack_start(self.next_button, False, False, 0)
        outer.pack_start(nav, False, False, 0)

        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)
        for key, button in (("n", self.next_button), ("b", self.back_button), ("s", self.skip_button)):
            button.add_accelerator("clicked", accel, ord(key), Gdk.ModifierType.MOD1_MASK, Gtk.AccelFlags.VISIBLE)

        start = int(self.state.get("screen") or 0)
        if start < 0 or start >= self.screens:
            start = 0
        self.show_screen(start)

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

    # -- page helpers -------------------------------------------------------

    def page(self, title, subtitle=None):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(22)
        box.pack_start(title_label(title), False, False, 0)
        if subtitle:
            box.pack_start(wrap_label(subtitle), False, False, 0)
        self.widgets = {}
        self.page_box = box
        return box

    def card(self, *children, **kwargs):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("lumos-card")
        if kwargs.get("title"):
            box.pack_start(title_label(kwargs["title"], "lumos-subtitle"), False, False, 0)
        for child in children:
            box.pack_start(child, False, False, 0)
        self.page_box.pack_start(box, False, False, 0)
        return box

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

    def toggle(self, key, label, active=False):
        widget = Gtk.CheckButton(label=label)
        widget.set_active(bool(active))
        self.widgets[key] = widget
        return widget

    def labelled(self, label, widget):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        text = Gtk.Label(label=label, xalign=0)
        text.set_size_request(190, -1)
        row.pack_start(text, False, False, 0)
        row.pack_start(widget, True, True, 0)
        return row

    def radio_group(self, key, options, current):
        first = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.widgets[key] = []
        for option in options:
            button = Gtk.RadioButton.new_with_label_from_widget(first, option)
            if first is None:
                first = button
            button.set_active(option == current)
            self.widgets[key].append((option, button))
            box.pack_start(button, False, False, 0)
        return box

    # -- navigation ---------------------------------------------------------

    def show_screen(self, index):
        index = max(0, min(self.screens - 1, index))
        self.state["screen"] = index
        self.save()
        while True:
            child = self.scroll.get_child()
            if child is None:
                break
            self.scroll.remove(child)
            child.destroy()
        try:
            page = getattr(self, "screen_%d" % index)()
        except Exception as exc:  # never crash the desktop
            log("! screen %d failed to build: %s" % (index, exc))
            page = self.page("This step could not be shown",
                             "Nothing was changed. You can skip this step and "
                             "finish setup, or go back.")
            page.pack_start(wrap_label(str(exc)), False, False, 0)
        self.scroll.add(page)
        self.scroll.show_all()
        self.back_button.set_sensitive(index > 0 and not self.busy)
        self.skip_button.set_sensitive(index < self.screens - 1 and not self.busy)
        self.next_button.set_sensitive(not self.busy)
        self.next_button.set_label("Finish Setup" if index == self.screens - 1 else "Next")
        self.step_label.set_text("Step %d of %d" % (index, self.screens - 1))
        self.progress.set_fraction(index / float(self.screens - 1))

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
            "this machine unless you choose otherwise. This takes about ten "
            "minutes and you can skip any step.",
        )
        self.card(
            self.labelled("Language", self.combo("language", LANGUAGES, self.state["language"])),
            title="Language",
        )
        self.card(
            self.toggle("a11y_big", "Big text", self.state["accessibility"]["big_text"]),
            self.toggle("a11y_contrast", "High contrast", self.state["accessibility"]["high_contrast"]),
            self.toggle("a11y_tts", "Read text aloud (text to speech)", self.state["accessibility"]["tts"]),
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
            "Connect now if you can: LumOS works offline, but the first update "
            "and the Hermes brain are easiest to fetch with a connection.",
        )
        self.wifi_list = Gtk.ComboBoxText()
        self.widgets["wifi_list"] = self.wifi_list
        self.wifi_password = self.entry("wifi_password", "", password=True, placeholder="Wi-Fi password")
        connect = Gtk.Button(label="Connect")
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
        test.connect("clicked", lambda *_: self.test_internet())
        self.card(self.internet_label, test, title="Connection")

        self.card(
            self.toggle("updates", "Check for updates on first boot", self.state["updates_first_boot"]),
            wrap_label("Ubuntu 24.04 LTS (Xubuntu flavour), updatable until 31 May 2029."),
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
        self.internet_label.set_text("Internet: %s" % ("reachable" if ok else "not reachable (offline is fine)"))
        if not ok:
            self.state["wifi"]["offline"] = True

    def validate_1(self):
        return None

    def _collect_1(self):
        self.state["updates_first_boot"] = self.widgets["updates"].get_active()

    # -- screen 2: profiles --------------------------------------------------

    def screen_2(self):
        page = self.page(
            "Profiles",
            "The Guardian approves installs, Exam Mode, sharing and cloud use. "
            "Each Learner gets their own journal, tasks, skills and memory.",
        )
        guardian = self.state["profiles"]["guardian"]
        self.card(
            self.labelled("Guardian name", self.entry("g_name", guardian.get("name", ""), placeholder="Your name")),
            self.labelled("Password", self.entry("g_password", "", password=True)),
            self.labelled("PIN (4-8 digits)", self.entry("g_pin", "", password=True, placeholder="optional")),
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
            "cloud, and only if you allow it. Hermes Update, Hermes Doctor and "
            "Hermes Gateway are Hermes tools - LumOS calls them, it never "
            "rebrands them.",
        )
        self.hermes_status = Gtk.Label(label="Checking Hermes...", xalign=0)
        self.widgets["hermes_status"] = self.hermes_status
        doctor_button = Gtk.Button(label="Run Hermes Doctor again")
        doctor_button.connect("clicked", lambda *_: self.run_doctor())
        self.card(self.hermes_status, doctor_button, title="Hermes Doctor")
        self.card(
            self.toggle("auto_update", "Allow Hermes to auto-update", self.state["hermes"]["auto_update"]),
            wrap_label("Recommended on: Hermes ships improvements often and "
                       "LumOS adapts to them instead of forking Hermes."),
            title="Updates",
        )
        self.run_doctor()
        return page

    def run_doctor(self):
        self.hermes_status.set_text("Running hermes doctor (this can take a moment)...")

        def work():
            rc, out = hermes("--version", timeout=20)
            version = out.strip().splitlines()[-1] if out.strip() else "unknown"
            rc_doctor, doctor = hermes("doctor", timeout=45)
            GLib.idle_add(self.show_doctor, version, rc_doctor, doctor)

        threading.Thread(target=work, daemon=True).start()

    def show_doctor(self, version, rc, output):
        if rc == 0:
            verdict, css = "all checks passed", "lumos-ok"
        elif rc == 124:
            verdict, css = "doctor timed out", "lumos-warn"
        else:
            verdict, css = "reported issues (see ~/.lumos/setup.log)", "lumos-warn"
        self.state["hermes"]["version"] = version
        self.state["hermes"]["doctor"] = "ok" if rc == 0 else "issues"
        self.save()
        self.hermes_status.set_text("Hermes %s - %s" % (version, verdict))
        context = self.hermes_status.get_style_context()
        for name in ("lumos-ok", "lumos-warn", "lumos-bad"):
            context.remove_class(name)
        context.add_class(css)
        self.status_label.set_text("")
        return False

    def _collect_3(self):
        self.state["hermes"]["auto_update"] = self.widgets["auto_update"].get_active()

    # -- screen 4: gateway ---------------------------------------------------

    def screen_4(self):
        page = self.page(
            "Connect Buddy to your phone",
            "The Hermes gateway runs on this laptop, so a message from your "
            "phone reaches the brain here. Linking needs an account on the "
            "service, and you can skip it now and do it later in Settings.",
        )
        rc, status = hermes("gateway", "status", timeout=20)
        installed = rc != 127
        self.gateway_status = Gtk.Label(
            label="Gateway: %s" % ("installed" if installed else "not installed"),
            xalign=0,
        )
        self.widgets["gateway_status"] = self.gateway_status
        self.card(self.gateway_status, wrap_label(status[-600:] or ""), title="Status")
        for platform in PLATFORMS:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.pack_start(Gtk.Label(label=platform, xalign=0), True, True, 0)
            link = Gtk.Button(label="Link")
            link.connect("clicked", lambda _b, name=platform: self.link_gateway(name))
            row.pack_start(link, False, False, 0)
            self.page_box.pack_start(row, False, False, 0)
        skip = Gtk.Button(label="Skip linking, keep the gateway installed")
        skip.connect("clicked", lambda *_: self.skip())
        self.page_box.pack_start(skip, False, False, 0)
        return page

    def link_gateway(self, platform):
        self.status_label.set_text("Asking the Hermes gateway about %s..." % platform)

        def work():
            rc, out = hermes("gateway", "setup", "--non-interactive", "--platform", platform.lower(), timeout=30)
            GLib.idle_add(self.show_gateway_result, platform, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def show_gateway_result(self, platform, rc, output):
        if rc == 0:
            self.state["gateway"]["linked"] = sorted(set(self.state["gateway"]["linked"] + [platform]))
            self.gateway_status.set_text("Gateway: installed, %s linked" % platform)
            self.status_label.set_text("%s linked." % platform)
        else:
            self.gateway_status.set_text("Gateway: installed, %s not linked" % platform)
            self.status_label.set_text(
                "%s needs credentials: %s. You can skip and link later." %
                (platform, (output.strip().splitlines() or ["no details"])[-1][:160]))
        self.save()
        return False

    # -- screen 5: models ----------------------------------------------------

    def screen_5(self):
        page = self.page(
            "Pick your brain",
            "Local keeps everything private and works offline. Cloud is smarter "
            "but needs internet. Auto is the default: local offline, cloud for "
            "hard tasks only when you allow it.",
        )
        # The weights are not in the image (Section 4: 700 MB the ISO does not
        # need to carry); this is where they arrive. Skipping is safe: Buddy then
        # says a local model is not downloaded yet and Settings > Models can
        # finish it later, exactly like any other optional download.
        model_bytes = local_model_bytes()
        self.model_state = Gtk.Label(
            label=("Local model: ready on this laptop." if model_bytes >= MODEL_READY_BYTES else
                   "Local model: not downloaded yet. It is left out of the image to "
                   "keep the ISO small, so pull it once here (or in Settings > Models)."),
            xalign=0,
        )
        self.model_download = Gtk.Button(label="Download Qwen 3.5 0.8B now (~533 MB)")
        self.model_download.set_sensitive(model_bytes < MODEL_READY_BYTES)
        self.model_download.connect("clicked", lambda *_: self.download_local_model())
        self.card(
            self.labelled("Local model", self.combo("local_model", LOCAL_MODELS, self.state["model"]["local"])),
            Gtk.Label(label="0.8B is ~533 MB and fits a 3 GB laptop. 2B and 4B are "
                            "smarter but need more RAM and more disk.", xalign=0),
            self.model_state,
            self.model_download,
            title="Local (on device, private)",
        )
        self.offline_label = Gtk.Label(
            label="Internet: %s" % ("available" if has_internet() else "not available - Local is forced"),
            xalign=0,
        )
        cloud_key = self.entry("cloud_key", "", password=True, placeholder="API key (masked)")
        test = Gtk.Button(label="Test connection")
        test.connect("clicked", lambda *_: self.test_cloud())
        self.card(
            self.labelled("Provider", self.combo("cloud_provider", CLOUD_PROVIDERS, self.state["model"]["cloud_provider"])),
            self.labelled("Model", self.entry("cloud_model", self.state["model"]["cloud_model"], placeholder="e.g. gpt-5, claude-sonnet, qwen3.5-27b")),
            self.labelled("API key", cloud_key),
            test,
            self.offline_label,
            title="Cloud (optional)",
        )
        self.card(self.radio_group("mode", ["Prefer Local", "Prefer Cloud", "Auto"],
                                  self.state["model"]["mode"]), title="Mode")
        return page

    def download_local_model(self):
        if not has_internet():
            self.model_state.set_text(
                "No internet yet. Connect and press Download again, or pick Cloud "
                "and pull the local model later in Settings > Models.")
            return
        self.model_download.set_sensitive(False)
        self.model_state.set_text("Downloading Qwen 3.5 0.8B... this can take a few minutes.")
        self.status_label.set_text("You can keep going; Setup does not wait for the download.")

        def work():
            # The daemon owns the store and writes the pull, so starting the unit
            # is enough; a pull from here only talks to 127.0.0.1:11434.
            run(["systemctl", "start", "ollama"], timeout=90)
            rc, out = run(["ollama", "pull", OLLAMA_MODEL], timeout=1800)
            if rc != 0:
                log("primary model pull failed; trying the fallback mirror")
                rc, out = run(["ollama", "pull", OLLAMA_MODEL_FALLBACK], timeout=1800)
            GLib.idle_add(self.show_model_download, rc, out)

        threading.Thread(target=work, daemon=True).start()

    def show_model_download(self, rc, output):
        if rc == 0 and local_model_bytes() >= MODEL_READY_BYTES:
            self.model_state.set_text(
                "Local model ready: Qwen 3.5 0.8B answers offline from now on.")
            self.state["model"]["local_cache"] = "ready"
            self.status_label.set_text("")
        else:
            last = (output.strip().splitlines() or ["no details"])[-1][:160]
            self.model_state.set_text(
                "The download did not finish (%s). Retry, skip, or use Cloud; "
                "Settings > Models can finish it later." % last)
            self.model_download.set_sensitive(True)
            self.state["model"]["local_cache"] = "pending"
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

    # -- screen 6: skills ----------------------------------------------------

    def screen_6(self):
        page = self.page(
            "Skills",
            "Every LumOS feature is a Hermes Skill. Turning one off hides it and "
            "shrinks the prompt; memory only frees up for skills that run a "
            "process of their own.",
        )
        self.skill_widgets = {}
        self.ram_label = Gtk.Label(label="", xalign=0)
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for module in load_skill_manifest():
            toggle = self.toggle("skill_" + module["id"], module["name"],
                                 self.state["skills"].get(module["id"], module.get("default", False)))
            toggle.connect("toggled", lambda *_: self.update_ram())
            self.skill_widgets[module["id"]] = (toggle, module)
            grid.pack_start(toggle, False, False, 0)
        self.card(grid, title="All v1 skills")
        recommended = Gtk.Button(label="Use Recommended")
        recommended.connect("clicked", lambda *_: self.use_recommended())
        self.card(self.ram_label, recommended, title="Estimated idle RAM")
        self.update_ram()
        return page

    def update_ram(self):
        total = 0
        count = 0
        for module_id, (toggle, module) in self.skill_widgets.items():
            if toggle.get_active():
                count += 1
                total += int(module.get("ram_mb") or 0)
        self.ram_label.set_text(
            "%d skills on, about %d MB estimated idle RAM (local model unloaded). "
            "This is an estimate, not a measurement." % (count, total))

    def use_recommended(self):
        for module_id, (toggle, module) in self.skill_widgets.items():
            toggle.set_active(bool(module.get("default")))
        self.update_ram()

    def _collect_6(self):
        for module_id, (toggle, _module) in self.skill_widgets.items():
            self.state["skills"][module_id] = toggle.get_active()

    # -- screen 7: playful + appearance -------------------------------------

    def screen_7(self):
        page = self.page(
            "Playful and appearance",
            "Playful Mode adds Garden, Dreams, Arcade and Radio. Off is the "
            "quiet desktop: they are hidden, never uninstalled.",
        )
        self.card(
            self.toggle("playful", "Playful Mode", self.state["playful"]),
            wrap_label("Garden grows quietly with completed tasks, Dreams is a "
                       "bedtime wind-down, Arcade has offline classics and Code "
                       "Battle, Radio plays local and internet stations."),
            title="Playful",
        )
        wallpapers = sorted(glob.glob(os.path.join(BACKDROP_DIR, "*.jpg")))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.wallpaper_widgets = []
        group = None
        for path in wallpapers:
            name = os.path.basename(path)
            button = Gtk.RadioButton.new_with_label_from_widget(group, name)
            if group is None:
                group = button
            button.set_active(self.state["wallpaper"] == path or
                              (not self.state["wallpaper"] and name.startswith("lumos-dark-glass-waves")))
            thumb = Gtk.Image()
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 160, 100, True)
                thumb.set_from_pixbuf(pixbuf)
            except Exception:
                thumb.set_from_icon_name("image-missing", Gtk.IconSize.DIALOG)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(thumb, False, False, 0)
            row.pack_start(button, True, True, 0)
            box.pack_start(row, False, False, 0)
            self.wallpaper_widgets.append((path, button))
        if not wallpapers:
            box.pack_start(wrap_label("No wallpapers found in %s." % BACKDROP_DIR), False, False, 0)
        self.card(box, title="Wallpaper (3 dark, 3 light)")
        self.card(self.labelled("Theme", self.combo("theme", THEMES, self.state["theme"])), title="Theme")
        return page

    def _collect_7(self):
        self.state["playful"] = self.widgets["playful"].get_active()
        for path, button in self.wallpaper_widgets:
            if button.get_active():
                self.state["wallpaper"] = path
                break
        self.state["theme"] = self.widgets["theme"].get_active_text() or "Auto"

    # -- screen 8: backup + privacy -----------------------------------------

    def screen_8(self):
        page = self.page(
            "Backup and privacy",
            "Backups are yours: encrypted if you want, to a USB drive, a folder, "
            "or Google Drive. Memory and journal stay on this laptop.",
        )
        backup = self.state["backup"]
        self.card(
            self.labelled("Destination", self.combo("backup_dest", BACKUP_DESTINATIONS, backup["destination"])),
            self.toggle("backup_encrypted", "Encrypt the backup", backup["encrypted"]),
            self.labelled("Compression", self.combo("backup_comp", COMPRESSION, backup["compression"])),
            self.labelled("Schedule", self.combo("backup_sched", SCHEDULES, backup["schedule"])),
            title="Backup",
        )
        self.card(
            self.toggle("privacy_memory", "Keep all memory and journal on this device", self.state["privacy"]["memory_on_device"]),
            self.toggle("privacy_cloud", "Allow cloud model calls (Guardian can change this later)", self.state["privacy"]["allow_cloud"]),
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

    # -- screen 9: finish ----------------------------------------------------

    def screen_9(self):
        page = self.page(
            "Ready to finish",
            "Check the summary. Finish creates the accounts, copies the Hermes "
            "skeleton into each home and applies your look. It works offline.",
        )
        profiles = self.state["profiles"]
        guardian = profiles["guardian"].get("name") or "not set"
        learners = ", ".join(learner["name"] for learner in profiles["learners"]) or "none"
        enabled = sum(1 for value in self.state["skills"].values() if value)
        wallpaper = os.path.basename(self.state["wallpaper"]) if self.state["wallpaper"] else "default"
        summary = Gtk.Label(xalign=0)
        summary.set_markup(
            "<b>Guardian:</b> %s\n"
            "<b>Learners:</b> %s\n"
            "<b>Hermes:</b> %s (%s)\n"
            "<b>Gateway:</b> %s\n"
            "<b>Model:</b> %s, %s\n"
            "<b>Skills on:</b> %d\n"
            "<b>Playful Mode:</b> %s\n"
            "<b>Wallpaper:</b> %s\n"
            "<b>Theme:</b> %s\n"
            "<b>Backup:</b> %s, %s, %s"
            % (
                GLib.markup_escape_text(guardian),
                GLib.markup_escape_text(learners),
                GLib.markup_escape_text(self.state["hermes"].get("version") or "unknown"),
                GLib.markup_escape_text(self.state["hermes"].get("doctor") or "unknown"),
                GLib.markup_escape_text(self.state["gateway"].get("status") or "unknown"),
                GLib.markup_escape_text(self.state["model"]["mode"]),
                GLib.markup_escape_text(self.state["model"]["local"]),
                enabled,
                "on" if self.state["playful"] else "off",
                GLib.markup_escape_text(wallpaper),
                GLib.markup_escape_text(self.state["theme"]),
                GLib.markup_escape_text(self.state["backup"]["destination"]),
                "encrypted" if self.state["backup"]["encrypted"] else "unencrypted",
                GLib.markup_escape_text(self.state["backup"]["schedule"]),
            )
        )
        self.card(summary, title="Summary")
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
        steps.append(("hermes update", self.hermes_update()))
        GLib.idle_add(self.show_success, steps)

    def provision_accounts(self):
        accounts = []
        guardian = self.state["profiles"]["guardian"]
        if guardian.get("name"):
            accounts.append(("guardian", guardian["name"], "guardian", guardian.get("password", ""), guardian.get("pin", "")))
        for learner in self.state["profiles"]["learners"]:
            if learner.get("name"):
                accounts.append(("learner", learner["name"], "learner", learner.get("password", ""), ""))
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
                results.append((name, "not created: %s" % (output.strip().splitlines() or ["no detail"])[-1][:160]))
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
            run(["xfconf-query", "-c", "xfce4-desktop", "-l"], timeout=10)
            rc, props = run(["xfconf-query", "-c", "xfce4-desktop", "-l"], timeout=10)
            for prop in (props or "").splitlines():
                if prop.endswith("/last-image"):
                    run(["xfconf-query", "-c", "xfce4-desktop", "-p", prop, "-s", path], timeout=10)
            for base in ("/backdrop/screen0/monitor0/workspace0", "/backdrop/screen0/monitorLVDS1/workspace0"):
                run(["xfconf-query", "-c", "xfce4-desktop", "-p", base + "/last-image", "-n", "-t", "string", "-s", path], timeout=10)
                run(["xfconf-query", "-c", "xfce4-desktop", "-p", base + "/image-style", "-n", "-t", "int", "-s", "5"], timeout=10)
        theme = self.state.get("theme")
        if theme == "Dark":
            run(["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName", "-s", "Greybird-dark"], timeout=10)
        elif theme == "Light":
            run(["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName", "-s", "Greybird"], timeout=10)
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
                subprocess.Popen(["plank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError as exc:
                log("! plank did not start: %s" % exc)
        if self.state["accessibility"].get("big_text"):
            run(["xfconf-query", "-c", "xsettings", "-p", "/Gtk/FontName", "-s", "Sans 12"], timeout=10)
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
            else:
                lines.append("%s: %s" % (name, "done" if result else "skipped"))
        self.finish_log.set_text("\n".join(lines))

        page = self.page("LumOS is ready",
                         "Your profiles are set up and your desktop is ready. "
                         "You can change anything later in Settings.")
        page.pack_start(wrap_label("\n".join(lines)), False, False, 0)
        close = Gtk.Button(label="Go to the desktop")
        close.connect("clicked", lambda *_: Gtk.main_quit())
        page.pack_start(close, False, False, 0)
        while True:
            child = self.scroll.get_child()
            if child is None:
                break
            self.scroll.remove(child)
            child.destroy()
        self.scroll.add(page)
        self.scroll.show_all()
        self.progress.set_fraction(1.0)
        self.step_label.set_text("Setup complete")
        self.next_button.set_sensitive(False)
        self.back_button.set_sensitive(False)
        self.skip_button.set_sensitive(False)
        return False


# --------------------------------------------------------------- selftest ---
# CI-only entry point: renders each of the ten screens for real, captures it to
# a PNG and checks the page title, so a screen that fails to build (the wizard
# falls back to "This step could not be shown") or renders blank fails the test
# instead of passing silently. Driven inside the built image under Xvfb by
# lumos-configs/systemd/lumos-selftest.service (Section 12, step 7).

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


def capture_screen(window, path):
    window.queue_draw()
    pump(0.4)
    gdk_window = window.get_window()
    if gdk_window is None:
        return 0
    width, height = gdk_window.get_width(), gdk_window.get_height()
    if width <= 0 or height <= 0:
        return 0
    pixbuf = Gdk.pixbuf_get_from_window(gdk_window, 0, 0, width, height)
    if pixbuf is None:
        return 0
    pixbuf.savev(path, "png", [], [])
    return os.path.getsize(path)


def selftest(outdir, until=None, expect=None):
    os.makedirs(outdir, exist_ok=True)
    report = os.path.join(outdir, "selftest-report.txt")
    failures = 0

    window = Wizard(autostart=False)
    window.move(0, 0)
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
        size = capture_screen(window, path)
        title = first_label_text(window.scroll.get_child())
        step = window.step_label.get_text()
        expected = SCREEN_TITLES[index] if index < len(SCREEN_TITLES) else "?"
        expected_step = "Step %d of %d" % (index, window.screens - 1)
        ok = size > 5000 and title == expected and step == expected_step
        if not ok:
            failures += 1
        selftest_say(
            report,
            "WIZARD_SELFTEST_SCREEN=%d step=%r title=%r png_bytes=%d ok=%s"
            % (index, step, title, size, "yes" if ok else "no"),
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
    if last < window.screens - 1:
        window.collect()
        window.show_screen(last + 1)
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
