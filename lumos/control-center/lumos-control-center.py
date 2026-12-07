#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""LumOS Control Center - one small glass window for the machine itself.

The Setup Wizard runs once; this is the always-available surface for the things
a LumOS box needs afterwards:

  Status    what the machine is, first-run state, mode, last update/learn
  Autopilot auto-update and nightly learning switches, plus Run now
  Headless  turn a desktop install into a console/SSH box and back
  Learn     the night's local digest, observations and the offline tip pack

It is GTK 3, reads only local files, and changes system state through pkexec
(lumos-mode, lumos-autopilot) - it never runs anything as root itself.
"""

import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

try:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
except Exception as exc:  # pragma: no cover - only on a broken image
    sys.stderr.write("LumOS Control Center: GTK 3 is unavailable (%s).\n" % exc)
    sys.exit(1)

HOME = os.path.expanduser("~")
LUMOS_DIR = os.path.join(HOME, ".lumos")
LEARNING_DIR = os.path.join(LUMOS_DIR, "learning")
LAYER = "/opt/lumos"
CSS_PATHS = (
    "/usr/share/lumos/gtk/lumos-glass.css",
    os.path.join(LAYER, "configs", "gtk", "lumos-glass.css"),
)
DATA_DIRS = ("/usr/share/lumos/data", os.path.join(LAYER, "data"))
MODE_FILE = "/etc/lumos/mode"
HEADLESS_MARKER = "/etc/lumos/headless"
AUTOPILOT_STATE = "/var/lib/lumos/autopilot.json"
HEADLESS_STATE = "/var/lib/lumos/headless.state"
INSTALL_RECORD = "/var/lib/lumos/install.json"
PENDING_FILE = "/var/lib/lumos/pending"
INSTALLER = "/usr/local/lib/lumos/lumos-install-hermes"


# ------------------------------------------------------------------ helpers --

def read_text(path, fallback=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return fallback


def read_json(path, fallback=None):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, (dict, list)) else (fallback if fallback is not None else {})
    except (OSError, ValueError):
        return fallback if fallback is not None else {}


def read_state_file(path):
    values = {}
    for line in read_text(path).splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip()
    return values


def human_bytes(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%.0f %s" if unit in ("B", "KB") else "%.1f %s") % (value, unit)
        value /= 1024


def human_uptime(seconds):
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return "%dd %dh" % (days, hours)
    if hours:
        return "%dh %dm" % (hours, minutes)
    return "%dm" % minutes


def machine_facts():
    facts = {}
    facts["hostname"] = socket.gethostname()
    try:
        facts["addresses"] = subprocess.run(
            ["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        facts["addresses"] = []
    mem = {}
    for line in read_text("/proc/meminfo").splitlines():
        key, _, value = line.partition(":")
        parts = value.strip().split()
        if parts:
            mem[key] = int(parts[0])
    facts["ram_total"] = mem.get("MemTotal", 0) * 1024
    facts["ram_available"] = mem.get("MemAvailable", 0) * 1024
    try:
        usage = shutil.disk_usage("/")
        facts["disk_total"] = usage.total
        facts["disk_free"] = usage.free
    except OSError:
        facts["disk_total"] = facts["disk_free"] = 0
    try:
        facts["uptime"] = float(read_text("/proc/uptime").split()[0])
    except (ValueError, IndexError):
        facts["uptime"] = 0
    return facts


def first_existing(paths, default=""):
    for path in paths:
        if os.path.exists(path):
            return path
    return default


def data_file(name):
    for directory in DATA_DIRS:
        path = os.path.join(directory, name)
        if os.path.exists(path):
            return path
    return ""


def text_label(text, css=None, xalign=0.0, wrap=True):
    label = Gtk.Label(label=text)
    label.set_xalign(xalign)
    if wrap:
        label.set_line_wrap(True)
        label.set_line_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR without the import
    if css:
        label.get_style_context().add_class(css)
    return label


# ------------------------------------------------------------------- window --

class ControlCenter(Gtk.Window):
    def __init__(self):
        super().__init__(title="LumOS Control Center")
        self.set_default_size(980, 600)
        self.set_size_request(760, 480)
        self.set_border_width(0)
        self.get_style_context().add_class("lumos-window")
        self.get_style_context().add_class("lumos-cc")
        self._syncing = False
        self._busy = False
        self._values = {}
        self._switches = {}
        self._load_css()

        overlay = Gtk.Overlay()
        self.add(overlay)
        backdrop = Gtk.Box()
        backdrop.get_style_context().add_class("lumos-backdrop")
        overlay.add(backdrop)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.get_style_context().add_class("lumos-wash")
        overlay.add_overlay(outer)

        outer.pack_start(self._build_header(), False, False, 0)
        self.notebook = Gtk.Notebook()
        self.notebook.set_border_width(0)
        self.notebook.get_style_context().add_class("lumos-cc-tabs")
        for title, page in (
            ("Status", self._build_status_page()),
            ("Autopilot", self._build_autopilot_page()),
            ("Headless", self._build_headless_page()),
            ("Learn", self._build_learn_page()),
        ):
            self.notebook.append_page(page, Gtk.Label(label=title))
        outer.pack_start(self.notebook, True, True, 0)
        outer.pack_start(self._build_footer(), False, False, 0)

        self.refresh()
        GLib.timeout_add_seconds(30, self._auto_refresh)

    def _auto_refresh(self):
        # Keep the window honest after a timer run or a terminal command, but
        # never fight a user action that is waiting on authorization.
        if not self._busy:
            self.refresh()
        return True

    # -- chrome -------------------------------------------------------------

    def _load_css(self):
        screen = self.get_screen()
        provider = Gtk.CssProvider()
        loaded = False
        for path in CSS_PATHS:
            if not os.path.exists(path):
                continue
            try:
                provider.load_from_path(path)
                loaded = True
                break
            except Exception:
                continue
        if loaded:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # The selftest reports this: without the stylesheet the window still
        # builds, it just looks like an unstyled GTK demo.
        self.css_loaded = loaded

    def _build_header(self):
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.get_style_context().add_class("lumos-header")
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(text_label("LumOS Control Center", "lumos-brand-title"), False, False, 0)
        self.subtitle = text_label("this machine", "lumos-brand-sub")
        titles.pack_start(self.subtitle, False, False, 0)
        header.pack_start(titles, True, True, 0)
        refresh = Gtk.Button(label="Refresh")
        refresh.get_style_context().add_class("lumos-secondary")
        refresh.set_tooltip_text("Re-read status, mode and autopilot state")
        refresh.connect("clicked", lambda _b: self.refresh())
        header.pack_end(refresh, False, False, 0)
        return header

    def _build_footer(self):
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("lumos-cc-footer")
        self.status_label = text_label("Ready.", "lumos-status")
        footer.pack_start(self.status_label, True, True, 0)
        for label, command, title in (
            ("Hermes Doctor", "hermes doctor", "Hermes Doctor"),
            ("Hermes Update", "hermes update", "Hermes Update"),
            ("Journal", None, None),
        ):
            button = Gtk.Button(label=label)
            button.get_style_context().add_class("lumos-ghost")
            if command:
                button.set_tooltip_text("Opens a terminal: %s" % command)
                button.connect("clicked", lambda _b, c=command, t=title: self.open_terminal(c, t))
            else:
                button.set_tooltip_text("Open ~/.lumos/journal")
                button.connect("clicked", lambda _b: self.open_journal())
            footer.pack_end(button, False, False, 0)
        return footer

    # -- pages --------------------------------------------------------------

    def _page(self, title, lede):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.get_style_context().add_class("lumos-page")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        box.set_border_width(14)
        box.pack_start(text_label(title, "lumos-title"), False, False, 0)
        # A wrapping label only wraps when its parent gives it the width to
        # wrap in: packed without fill it asks for the whole line and runs off
        # the right edge of a 1024x600 screen.
        lede_label = text_label(lede, "lumos-lede")
        lede_label.set_max_width_chars(96)
        box.pack_start(lede_label, False, False, 0)
        scroller.add(box)
        scroller.page_box = box
        return scroller

    def _card(self, parent, title, expand=False):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("lumos-card")
        card.pack_start(text_label(title.upper(), "lumos-eyebrow"), False, False, 0)
        parent.pack_start(card, expand, expand, 0)
        return card

    @staticmethod
    def _value_row(card, key, label):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.pack_start(text_label(label, "lumos-status"), False, False, 0)
        value = text_label("...", "lumos-cc-value", xalign=1.0)
        value.set_hexpand(True)
        row.pack_end(value, True, True, 0)
        card.pack_start(row, False, False, 0)
        return value

    def _build_status_page(self):
        page = self._page(
            "This machine",
            "Status is read from local files. Nothing is uploaded, and no button "
            "here changes anything without asking for authorization.")
        box = page.page_box

        # Two columns, not one: the four headline cards sit left, the detail
        # rows and the retry action right. Stacked, they cannot fit 600 px even
        # before the title, and a half-drawn card above the footer looks broken.
        columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.pack_start(columns, False, False, 0)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.set_size_request(360, -1)
        columns.pack_start(left, True, True, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_size_request(320, -1)
        columns.pack_start(right, True, True, 0)

        grid = Gtk.Grid(column_spacing=9, row_spacing=9)
        grid.set_column_homogeneous(True)
        left.pack_start(grid, False, False, 0)

        system = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        system.get_style_context().add_class("lumos-card")
        system.pack_start(text_label("SYSTEM", "lumos-eyebrow"), False, False, 0)
        self._values["host"] = text_label("...", "lumos-cc-big")
        system.pack_start(self._values["host"], False, False, 0)
        self._values["system_detail"] = text_label("...", "lumos-status")
        system.pack_start(self._values["system_detail"], False, False, 0)
        grid.attach(system, 0, 0, 1, 1)

        first_run = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        first_run.get_style_context().add_class("lumos-card")
        first_run.pack_start(text_label("FIRST RUN", "lumos-eyebrow"), False, False, 0)
        self._values["brain"] = text_label("...", "lumos-cc-big")
        first_run.pack_start(self._values["brain"], False, False, 0)
        self._values["brain_detail"] = text_label("...", "lumos-status")
        first_run.pack_start(self._values["brain_detail"], False, False, 0)
        grid.attach(first_run, 1, 0, 1, 1)

        autopilot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        autopilot.get_style_context().add_class("lumos-card")
        autopilot.pack_start(text_label("AUTOPILOT", "lumos-eyebrow"), False, False, 0)
        self._values["autopilot"] = text_label("...", "lumos-cc-big")
        autopilot.pack_start(self._values["autopilot"], False, False, 0)
        self._values["autopilot_detail"] = text_label("...", "lumos-status")
        autopilot.pack_start(self._values["autopilot_detail"], False, False, 0)
        grid.attach(autopilot, 0, 1, 1, 1)

        mode = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mode.get_style_context().add_class("lumos-card")
        mode.pack_start(text_label("MODE", "lumos-eyebrow"), False, False, 0)
        self._values["mode"] = text_label("...", "lumos-cc-big")
        mode.pack_start(self._values["mode"], False, False, 0)
        self._values["mode_detail"] = text_label("...", "lumos-status")
        mode.pack_start(self._values["mode_detail"], False, False, 0)
        grid.attach(mode, 1, 1, 1, 1)

        details = self._card(right, "Details")
        for key, label in (
            ("memory", "Memory"),
            ("disk", "Disk"),
            ("uptime", "Uptime"),
            ("addresses", "Address"),
            ("reboot", "Reboot needed"),
            ("pin", "Pinned first-run"),
        ):
            self._values[key] = self._value_row(details, key, label)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.get_style_context().add_class("lumos-card")
        actions.pack_start(text_label("First-run downloads", "lumos-eyebrow"), False, False, 0)
        resume = Gtk.Button(label="Retry pending downloads")
        resume.get_style_context().add_class("lumos-secondary")
        resume.set_tooltip_text("Runs the same resume path the wizard and boot unit use")
        resume.connect("clicked", lambda _b: self.run_privileged(
            [INSTALLER, "--resume"], "Resume finished", timeout=7200))
        actions.pack_end(resume, False, False, 0)
        right.pack_start(actions, False, False, 0)
        return page

    def _build_autopilot_page(self):
        page = self._page(
            "Autopilot",
            "Keeps Ubuntu and Hermes current, and lets the agent learn from the "
            "day's Journal, notes and voice notes while the machine is idle.")
        box = page.page_box

        update_card = self._card(box, "Auto-update")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.pack_start(text_label(
            "apt update + upgrade, then hermes update for every profile. "
            "Runs nightly at 03:30, or once after boot if the machine was off.",
            "lumos-status"), True, True, 0)
        switch = Gtk.Switch()
        switch.connect("notify::active", self._on_update_switch)
        row.pack_end(switch, False, False, 0)
        update_card.pack_start(row, False, False, 0)
        self._switches["update"] = switch
        self._values["update_last"] = text_label("...", "lumos-footnote")
        update_card.pack_start(self._values["update_last"], False, False, 0)

        learn_card = self._card(box, "Auto-learning")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.pack_start(text_label(
            "Builds a local digest from the last day of each profile's own notes "
            "and queues it for the next Hermes session. Nothing leaves the device.",
            "lumos-status"), True, True, 0)
        switch = Gtk.Switch()
        switch.connect("notify::active", self._on_learn_switch)
        row.pack_end(switch, False, False, 0)
        learn_card.pack_start(row, False, False, 0)
        self._switches["learn"] = switch
        self._values["learn_last"] = text_label("...", "lumos-footnote")
        learn_card.pack_start(self._values["learn_last"], False, False, 0)

        # The last two cards share a row: stacked they push "Run now" under
        # the footer on a 600 px screen.
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bottom.set_homogeneous(True)
        bottom.set_hexpand(True)
        bottom.set_halign(Gtk.Align.FILL)
        box.pack_start(bottom, False, False, 0)

        schedule = self._card(bottom, "Update interval", expand=True)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.pack_start(text_label("Check for updates every", "lumos-status"), False, False, 0)
        spin = Gtk.SpinButton.new_with_range(1, 168, 1)
        spin.set_value(24)
        spin.set_width_chars(3)
        spin.set_max_width_chars(4)
        spin.set_valign(Gtk.Align.CENTER)
        self._interval = spin
        row.pack_start(spin, False, False, 0)
        row.pack_start(text_label("hours", "lumos-status"), False, False, 0)
        apply = Gtk.Button(label="Apply")
        apply.get_style_context().add_class("lumos-secondary")
        apply.connect("clicked", lambda _b: self.run_privileged(
            ["/usr/local/lib/lumos/lumos-autopilot", "set", "interval",
             str(int(spin.get_value()))], "Interval saved"))
        row.pack_end(apply, False, False, 0)
        schedule.pack_start(row, False, False, 0)

        run_card = self._card(bottom, "Run now", expand=True)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        update_now = Gtk.Button(label="Update now")
        update_now.get_style_context().add_class("lumos-secondary")
        update_now.connect("clicked", lambda _b: self.confirm(
            "Update now?",
            "This runs apt upgrade and hermes update. On a slow connection it can "
            "take ten minutes or more; the window can stay open.",
            lambda: self.run_privileged(
                ["/usr/local/lib/lumos/lumos-autopilot", "update"],
                "Update finished", timeout=7200)))
        learn_now = Gtk.Button(label="Learning pass now")
        learn_now.get_style_context().add_class("lumos-secondary")
        learn_now.connect("clicked", lambda _b: self.run_privileged(
            ["/usr/local/lib/lumos/lumos-autopilot", "learn"],
            "Learning pass finished"))
        row.pack_start(update_now, False, False, 0)
        row.pack_start(learn_now, False, False, 0)
        run_card.pack_start(row, False, False, 0)
        self._values["run_result"] = text_label("", "lumos-footnote")
        run_card.pack_start(self._values["run_result"], False, False, 0)
        return page

    def _build_headless_page(self):
        page = self._page(
            "Headless",
            "For a mini PC, a home server or a laptop with a broken screen. "
            "The desktop and every app stay installed; only what boots changes.")
        box = page.page_box

        columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.pack_start(columns, False, False, 0)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.set_size_request(330, -1)
        columns.pack_start(left, True, True, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_size_request(330, -1)
        columns.pack_start(right, True, True, 0)

        card = self._card(left, "Boot mode")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.pack_start(text_label(
            "Boot without a desktop (multi-user.target)", "lumos-card-title"), True, True, 0)
        switch = Gtk.Switch()
        switch.set_tooltip_text("Applies at the next boot; the desktop and its apps stay installed")
        switch.connect("notify::active", self._on_headless_switch)
        row.pack_end(switch, False, False, 0)
        card.pack_start(row, False, False, 0)
        self._switches["headless"] = switch
        note = text_label(
            "Headless enables sshd and starts the Hermes gateway for each profile. "
            "It applies at the next boot; the desktop is one command away.",
            "lumos-status")
        note.set_max_width_chars(96)
        card.pack_start(note, True, True, 0)

        details = self._card(right, "Access")
        for key, label in (
            ("mode_now", "Current mode"),
            ("ssh", "SSH"),
            ("address", "Address"),
            ("gateway", "Gateway"),
        ):
            self._values[key] = self._value_row(details, key, label)

        tips = self._card(right, "What still works")
        for tip in (
            "SSH and the phone gateway: the agent runs on this machine, not in the cloud.",
            "The nightly autopilot update and learning pass.",
            "First-run downloads still resume: retry from the Status tab or wait for boot.",
            "Console login on a monitor or a serial cable, with the access summary printed at boot.",
        ):
            tips.pack_start(text_label("- " + tip, "lumos-status"), False, False, 0)

        footer = self._card(left, "From a terminal")
        footer_note = text_label(
            "The switch asks for authorization and saves the mode; it applies at the "
            "next boot. The same thing is one command:", "lumos-footnote")
        footer_note.set_max_width_chars(64)
        footer.pack_start(footer_note, False, False, 0)
        footer.pack_start(text_label("sudo lumos-mode headless", "lumos-mono"), False, False, 0)
        footer.pack_start(text_label("sudo lumos-mode desktop", "lumos-mono"), False, False, 0)
        return page

    def _build_learn_page(self):
        page = self._page(
            "Learn",
            "What the autopilot noticed, and a small offline reference that ships "
            "in the image instead of in a browser tab.")
        box = page.page_box

        digest_card = self._card(box, "Nightly digests")
        self._values["digest_status"] = text_label("...", "lumos-status")
        digest_card.pack_start(self._values["digest_status"], False, False, 0)
        self.digest_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        digest_card.pack_start(self.digest_box, False, False, 0)

        reference = read_json(data_file("reference.json"), {})
        categories = reference.get("categories", []) if isinstance(reference, dict) else []
        tips = self._card(box, "Offline reference")
        if not categories:
            tips.pack_start(text_label("No reference data installed.", "lumos-status"), False, False, 0)
        for category in categories[:6]:
            name = str(category.get("name", "")).strip()
            if not name:
                continue
            tips.pack_start(text_label(name, "lumos-card-title"), False, False, 0)
            for tip in category.get("tips", [])[:5]:
                tips.pack_start(text_label("- " + str(tip), "lumos-status"), False, False, 0)
        return page

    # -- refresh ------------------------------------------------------------

    def refresh(self):
        facts = machine_facts()
        self.subtitle.set_text("%s  -  %s" % (facts["hostname"],
                                              "headless" if os.path.exists(HEADLESS_MARKER) else "desktop"))
        self._values["host"].set_text(facts["hostname"])
        self._values["system_detail"].set_text("%s free of %s RAM  -  %s" % (
            human_bytes(facts["ram_available"]), human_bytes(facts["ram_total"]),
            "LumOS v1"))
        self._values["memory"].set_text("%s available of %s" % (
            human_bytes(facts["ram_available"]), human_bytes(facts["ram_total"])))
        self._values["disk"].set_text("%s free of %s" % (
            human_bytes(facts["disk_free"]), human_bytes(facts["disk_total"])))
        self._values["uptime"].set_text(human_uptime(facts["uptime"]))
        self._values["addresses"].set_text(" ".join(facts["addresses"]) or "no IPv4 address yet")

        record = read_json(INSTALL_RECORD, {})
        pending = [line.strip() for line in read_text(PENDING_FILE).splitlines() if line.strip()]
        version = str(record.get("version") or "").strip()
        pinned = str(record.get("pinned_version") or "").strip()
        self._values["brain"].set_text(version or "not installed yet")
        detail = "pinned first-run install, verified"
        if pending:
            detail = "pending: " + ", ".join(pending)
        elif not version:
            detail = "the Setup Wizard installs it on request"
        self._values["brain_detail"].set_text(detail)
        self._values["pin"].set_text(
            ("%s  (recorded, hash verified)" % pinned) if pinned else "no first-run record yet")
        self._values["reboot"].set_text(
            "yes - restart to finish updates" if os.path.exists("/var/run/reboot-required")
            else "no")

        state = read_json(AUTOPILOT_STATE, {})
        config = read_state_file("/etc/lumos/autopilot.conf")
        update_on = config.get("LUMOS_AUTOUPDATE", "on") != "off"
        learn_on = config.get("LUMOS_AUTOLEARN", "on") != "off"
        self._values["autopilot"].set_text(
            "Every %sh" % config.get("LUMOS_UPDATE_INTERVAL_HOURS", "24"))
        self._values["autopilot_detail"].set_text(
            "update %s  -  learning %s" % ("on" if update_on else "off",
                                           "on" if learn_on else "off"))
        self._values["update_last"].set_text(
            "Last update: %s%s" % (state.get("last_update", "never"),
                                   "" if state.get("last_update_detail") in (None, "") else
                                   "  (%s)" % state.get("last_update_detail")))
        self._values["learn_last"].set_text(
            "Last pass: %s  -  %s note(s)" % (state.get("last_learn", "never"),
                                              state.get("last_learn_notes", 0)))
        self._values["run_result"].set_text(str(state.get("last_result", "") or ""))

        mode = read_text(MODE_FILE, "desktop") or "desktop"
        headless = os.path.exists(HEADLESS_MARKER)
        self._values["mode"].set_text("Headless" if headless else "Desktop")
        self._values["mode_detail"].set_text(
            "console + SSH + gateway" if headless else "Xfce desktop, setup wizard")
        self._values["mode_now"].set_text("headless" if headless else "desktop")

        headless_state = read_state_file(HEADLESS_STATE)
        self._values["ssh"].set_text(headless_state.get(
            "SSH", "enabled when headless" if not headless else "unknown"))
        self._values["address"].set_text(
            headless_state.get("ADDRESS", " ".join(facts["addresses"]) or "unknown"))
        self._values["gateway"].set_text(headless_state.get("GATEWAY", "starts in headless mode"))

        self._syncing = True
        try:
            self._switches["update"].set_active(update_on)
            self._switches["learn"].set_active(learn_on)
            self._switches["headless"].set_active(headless)
            try:
                self._interval.set_value(float(config.get("LUMOS_UPDATE_INTERVAL_HOURS", "24") or 24))
            except ValueError:
                pass
        finally:
            self._syncing = False
        self._refresh_digests()

    def _refresh_digests(self):
        for child in self.digest_box.get_children():
            self.digest_box.remove(child)
        digests = sorted(glob.glob(os.path.join(LEARNING_DIR, "digest-*.md")), reverse=True)[:6]
        observations = 0
        try:
            with open(os.path.join(LEARNING_DIR, "observations.jsonl"), encoding="utf-8") as handle:
                observations = sum(1 for _line in handle if _line.strip())
        except OSError:
            pass
        if not os.path.isdir(LEARNING_DIR):
            self._values["digest_status"].set_text(
                "No learning pass yet. The autopilot writes here after the first night, "
                "or use Learning pass now on the Autopilot tab.")
            return
        queue = os.path.join(LEARNING_DIR, "next-session.md")
        delivered = sorted(glob.glob(os.path.join(LEARNING_DIR, "delivered-*.md")),
                           reverse=True)
        state = "%d observation(s) recorded locally. Nothing was uploaded." % observations
        if os.path.exists(queue):
            state += " The queue is waiting for the next Hermes session."
        elif delivered:
            state += " Last queue delivered: %s." % os.path.basename(delivered[0])[10:-3]
        self._values["digest_status"].set_text(state)
        if not digests:
            self.digest_box.pack_start(text_label("No digest yet.", "lumos-footnote"), False, False, 0)
            return
        for path in digests:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(text_label(os.path.basename(path), "lumos-status"), True, True, 0)
            open_button = Gtk.Button(label="Open")
            open_button.get_style_context().add_class("lumos-ghost")
            open_button.connect("clicked", lambda _b, p=path: self.open_path(p))
            row.pack_end(open_button, False, False, 0)
            self.digest_box.pack_start(row, False, False, 0)

    # -- actions ------------------------------------------------------------

    def _on_update_switch(self, switch, _param):
        if self._syncing or self._busy:
            return
        self.run_privileged(
            ["/usr/local/lib/lumos/lumos-autopilot", "set", "update",
             "on" if switch.get_active() else "off"], "Auto-update saved")

    def _on_learn_switch(self, switch, _param):
        if self._syncing or self._busy:
            return
        self.run_privileged(
            ["/usr/local/lib/lumos/lumos-autopilot", "set", "learn",
             "on" if switch.get_active() else "off"], "Auto-learning saved")

    def _on_headless_switch(self, switch, _param):
        if self._syncing or self._busy:
            return
        self.apply_headless(switch.get_active())

    def apply_headless(self, wanted=None):
        if wanted is None:
            wanted = self._switches["headless"].get_active()
        self.run_privileged(
            ["/usr/local/bin/lumos-mode", "headless" if wanted else "desktop"],
            "Headless mode" if wanted else "Desktop mode", timeout=120)

    def confirm(self, title, body, action):
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
        dialog.format_secondary_text(body)
        if dialog.run() == Gtk.ResponseType.OK:
            dialog.destroy()
            action()
        else:
            dialog.destroy()

    def run_privileged(self, args, done_message, timeout=300):
        if self._busy:
            self.set_status("Another action is running; wait for it to finish.")
            return
        command = list(args)
        if command and not os.path.isabs(command[0]):
            command[0] = shutil.which(command[0]) or command[0]
        if not shutil.which("pkexec"):
            self.set_status("pkexec is not available; run the command in a terminal as root.")
            return
        self._busy = True
        self._set_sensitive(False)
        self.set_status("Waiting for authorization...")

        def worker():
            ok, output = False, ""
            try:
                proc = subprocess.run(["pkexec"] + command, capture_output=True,
                                      text=True, timeout=timeout)
                ok = proc.returncode == 0
                output = ((proc.stdout or "") + (proc.stderr or "")).strip()
            except subprocess.TimeoutExpired:
                output = "timed out after %ss" % timeout
            except OSError as exc:
                output = str(exc)
            GLib.idle_add(self._privileged_done, ok, output, done_message)

        threading.Thread(target=worker, daemon=True).start()

    def _privileged_done(self, ok, output, done_message):
        self._busy = False
        self._set_sensitive(True)
        detail = output.splitlines()[-1] if output else ""
        self.set_status("%s: %s%s" % (done_message, "done" if ok else "failed",
                                      (" - " + detail) if detail else ""))
        self.refresh()
        return False

    def _set_sensitive(self, sensitive):
        for switch in self._switches.values():
            switch.set_sensitive(sensitive)

    def set_status(self, text):
        self.status_label.set_text(text)

    def open_terminal(self, command, title):
        terminal = shutil.which("xfce4-terminal")
        if terminal:
            try:
                subprocess.Popen([terminal, "--title", title, "--hold", "-x",
                                  "bash", "-lc", command])
                return
            except OSError:
                pass
        terminal = shutil.which("x-terminal-emulator")
        if terminal:
            try:
                subprocess.Popen([terminal, "-e", "bash -lc '%s'" % command.replace("'", "'\\''")])
                return
            except OSError:
                pass
        self.set_status("No terminal launcher found; run: %s" % command)

    def open_journal(self):
        path = os.path.join(LUMOS_DIR, "journal")
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass
        self.open_path(path)

    def open_path(self, path):
        try:
            subprocess.Popen(["xdg-open", path])
        except OSError:
            self.set_status("Could not open %s" % path)


# --------------------------------------------------------------- selftest ---
# CI-only entry point, the Control Center's half of Section 12: open the real
# window on the image's own GTK theme, walk the four tabs, capture each one at
# 1024x600 and record the page title, the tab label and whether the page needed
# to scroll. Driven inside the built image under Xvfb by
# lumos/test/lumos-wizard-selftest.sh, whose screenshots the CI job uploads.

CC_TABS = [
    ("Status", "This machine"),
    ("Autopilot", "Autopilot"),
    ("Headless", "Headless"),
    ("Learn", "Learn"),
]

# The Learn page is a long offline reference and scrolls on purpose. The other
# three fit 1024x600, and a page that starts scrolling again means a card is
# being sliced by the footer - the exact defect this check exists to catch.
CC_SCROLLING_TABS = ("Learn",)
MIN_SCREEN_COLOURS = 24


def selftest_say(report, line):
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
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.02)


def first_label_text(widget):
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


def capture_window(window, path):
    from gi.repository import Gdk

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


def selftest(outdir):
    os.makedirs(outdir, exist_ok=True)
    report = os.path.join(outdir, "control-center-report.txt")
    failures = 0

    window = ControlCenter()
    window.move(0, 0)
    window.resize(1024, 600)
    window.show_all()
    pump(1.5)

    try:
        theme = Gtk.Settings.get_default().get_property("gtk-theme-name") or "?"
    except Exception:
        theme = "?"
    selftest_say(report, "CC_SELFTEST_START=1")
    selftest_say(report, "CC_SELFTEST_THEME=%s" % theme)
    selftest_say(report, "CC_SELFTEST_CSS=%s" % ("ok" if getattr(window, "css_loaded", False) else "missing"))
    if not getattr(window, "css_loaded", False):
        failures += 1
    if window.get_window() is None:
        selftest_say(report, "CC_SELFTEST_WINDOW=missing")
        return 1
    width, height = window.get_window().get_width(), window.get_window().get_height()
    selftest_say(report, "CC_SELFTEST_WINDOW=ok %dx%d" % (width, height))
    if (width, height) != (1024, 600):
        failures += 1

    captured = []
    for index, (tab, title) in enumerate(CC_TABS):
        if index >= window.notebook.get_n_pages():
            failures += 1
            selftest_say(report, "CC_SELFTEST_TAB=%d name=%s ok=no missing-tab" % (index, tab))
            continue
        window.notebook.set_current_page(index)
        pump(0.9)
        page = window.notebook.get_nth_page(index)
        slug = "".join(c if c.isalnum() else "-" for c in tab.lower())
        path = os.path.join(outdir, "control-center-%d-%s.png" % (index, slug))
        size, colours = capture_window(window, path)
        tab_label = window.notebook.get_tab_label_text(page) or ""
        page_title = first_label_text(page.get_child())
        adjustment = page.get_vadjustment()
        overflow = int(adjustment.get_upper() - adjustment.get_page_size()) if adjustment else 0
        # The theme decides the real paddings, so allow it to add a little;
        # the defect this catches was a card being cut by the footer, which is
        # tens of pixels, not two.
        scrolls_ok = overflow <= 40 or tab in CC_SCROLLING_TABS
        ok = (size > 5000 and colours >= MIN_SCREEN_COLOURS
              and tab_label == tab and page_title == title and scrolls_ok)
        if not ok:
            failures += 1
        selftest_say(
            report,
            "CC_SELFTEST_TAB=%d name=%r title=%r png_bytes=%d colours=%d "
            "overflow=%d ok=%s"
            % (index, tab_label, page_title, size, colours, overflow,
               "yes" if ok else "no"),
        )
        captured.append(tab)

    selftest_say(report, "CC_SELFTEST_CAPTURED=%s" % ",".join(captured))
    selftest_say(report, "CC_SELFTEST_COUNT=%d" % len(captured))
    selftest_say(report, "CC_SELFTEST_RESULT=%s" % ("ok" if failures == 0 else "failed"))

    window.hide()
    pump(0.3)
    return 0 if failures == 0 else 1


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        outdir = "/tmp/lumos-control-center-selftest"
        if args.index("--selftest") + 1 < len(args):
            outdir = args[args.index("--selftest") + 1]
        return selftest(outdir)

    window = ControlCenter()
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
