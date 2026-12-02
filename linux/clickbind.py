#!/usr/bin/env python3
"""ClickBind for Linux — mouse and keyboard shortcuts anywhere on the desktop.

A native Linux port of the Windows app: GTK 3 interface, X11 global hooks, the
same settings file format and the same Alt + Shift + letter shortcuts.
"""

import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import actions  # noqa: E402
import settings as config  # noqa: E402

try:
    import gestures
    HAVE_X11 = True
except Exception as exc:  # python3-xlib missing
    gestures = None
    HAVE_X11 = False
    X11_ERROR = str(exc)

APP_NAME = "ClickBind"
MAX_CLIPBOARD = 15
AUTOSTART_FILE = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
    "autostart", "clickbind.desktop")


def friendly_target(target):
    if not target:
        return ""
    if target.endswith(".desktop"):
        return os.path.splitext(os.path.basename(target))[0]
    base = os.path.basename(target.split(" ")[0])
    return base or target


def set_autostart(enabled):
    try:
        if enabled:
            folder = os.path.dirname(AUTOSTART_FILE)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            script = os.path.abspath(__file__)
            with open(AUTOSTART_FILE, "w", encoding="utf-8") as handle:
                handle.write("[Desktop Entry]\n")
                handle.write("Type=Application\n")
                handle.write("Name=ClickBind\n")
                handle.write("Comment=Mouse and keyboard shortcuts\n")
                handle.write('Exec="%s" --hidden\n' % sys.executable)
                handle.write("X-GNOME-Autostart-enabled=true\n")
                handle.write("Terminal=false\n")
                handle.write("Icon=clickbind\n")
            return True
        if os.path.exists(AUTOSTART_FILE):
            os.remove(AUTOSTART_FILE)
        return True
    except OSError:
        return False


class ClickBindWindow(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="ClickBind")
        self.settings = config.Settings().load()
        self.backend = None
        self.clipboard_entries = []
        self._last_clip = None
        self._own_xid = 0

        self.set_default_size(980, 700)
        self.set_position(Gtk.WindowPosition.CENTER)

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title(APP_NAME)
        header.set_subtitle("Mouse and keyboard shortcuts")
        self.set_titlebar(header)

        self.engine_switch = Gtk.Switch()
        self.engine_switch.set_active(self.settings.active)
        self.engine_switch.set_tooltip_text("Pause or resume the mouse gestures")
        self.engine_switch.connect("state-set", self.on_engine_toggled)
        header.pack_end(self.engine_switch)
        header.pack_end(Gtk.Label(label="Active"))

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        self.mouse_list = Gtk.ListBox()
        self.mouse_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.key_list = Gtk.ListBox()
        self.key_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.clip_list = Gtk.ListBox()
        self.clip_list.set_selection_mode(Gtk.SelectionMode.NONE)

        self.theme_combo = Gtk.ComboBoxText()
        for theme in ("light", "dark", "system"):
            self.theme_combo.append_text(theme)
        self.theme_combo.set_active(["light", "dark", "system"].index(self.settings.theme)
                                    if self.settings.theme in ("light", "dark", "system") else 0)
        self.theme_combo.connect("changed", self.on_theme_changed)

        self.autostart_switch = Gtk.Switch()
        self.autostart_switch.set_active(self.settings.start_with_windows)
        self.autostart_switch.connect("state-set", self.on_autostart_toggled)

        self.double_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 120, 600, 10)
        self.double_scale.set_value(self.settings.double_click_ms)
        self.double_scale.set_draw_value(True)
        self.double_scale.connect("value-changed", self.on_timing_changed)

        self.chord_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 30, 200, 5)
        self.chord_scale.set_value(self.settings.chord_ms)
        self.chord_scale.set_draw_value(True)
        self.chord_scale.connect("value-changed", self.on_timing_changed)

        self.stack.add_titled(self._mouse_page(), "mouse", "Mouse")
        self.stack.add_titled(self._keyboard_page(), "keyboard", "Keyboard")
        self.stack.add_titled(self._clipboard_page(), "clipboard", "Clipboard")
        self.stack.add_titled(self._settings_page(), "settings", "Settings")

        sidebar = Gtk.StackSidebar()
        sidebar.set_stack(self.stack)
        sidebar.set_size_request(180, -1)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.pack_start(sidebar, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        self.add(body)

        self.connect("delete-event", self.on_close)
        self.connect("realize", self.on_realize)

        set_autostart(self.settings.start_with_windows)
        self.reload_mouse()
        self.reload_keys()
        self.apply_theme()
        self.start_backend()

        GLib.timeout_add(700, self.poll_clipboard)

    # -- pages ------------------------------------------------------------
    def _mouse_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Mouse shortcuts</b>")
        box.pack_start(title, False, False, 0)
        hint = Gtk.Label(xalign=0)
        hint.set_line_wrap(True)
        hint.set_text("Click, hold or chord a mouse button anywhere on the desktop. "
                      "Each row can be rebound, disabled, or deleted.")
        box.pack_start(hint, False, False, 0)

        frame = Gtk.Frame()
        frame.add(self.mouse_list)
        box.pack_start(frame, True, True, 0)

        add = Gtk.Button(label="Add shortcut")
        add.connect("clicked", self.on_add_mouse)
        box.pack_start(add, False, False, 0)
        return box

    def _keyboard_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Keyboard shortcuts</b>")
        box.pack_start(title, False, False, 0)
        hint = Gtk.Label(xalign=0)
        hint.set_line_wrap(True)
        hint.set_text("Every shortcut is Alt + Shift plus the letter you pick. "
                      "Add as many as you need and choose the app, file or command each one opens.")
        box.pack_start(hint, False, False, 0)

        frame = Gtk.Frame()
        frame.add(self.key_list)
        box.pack_start(frame, True, True, 0)

        add = Gtk.Button(label="Add shortcut")
        add.connect("clicked", self.on_add_key)
        box.pack_start(add, False, False, 0)
        return box

    def _clipboard_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Clipboard</b>")
        box.pack_start(title, False, False, 0)
        hint = Gtk.Label(xalign=0)
        hint.set_line_wrap(True)
        hint.set_text("Text copied anywhere on the desktop, kept until ClickBind exits. "
                      "Images are not captured in the Linux port.")
        box.pack_start(hint, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.clip_list)
        box.pack_start(scroller, True, True, 0)
        return box

    def _settings_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Settings</b>")
        box.pack_start(title, False, False, 0)

        box.pack_start(self._setting_row("Double-click interval",
                                         "Maximum time between two clicks to count as a double click.",
                                         self.double_scale), False, False, 0)
        box.pack_start(self._setting_row("Both-buttons chord window",
                                         "Tolerance when pressing left + right together.",
                                         self.chord_scale), False, False, 0)
        box.pack_start(self._setting_row("Launch ClickBind at sign-in",
                                         "Starts hidden in the background after you log in.",
                                         self.autostart_switch), False, False, 0)
        box.pack_start(self._setting_row("Theme",
                                         "Light, dark, or follow the desktop.",
                                         self.theme_combo), False, False, 0)

        reset = Gtk.Button(label="Reset defaults")
        reset.connect("clicked", self.on_reset)
        box.pack_start(reset, False, False, 0)

        note = Gtk.Label(xalign=0)
        note.set_line_wrap(True)
        note.set_text("Linux port: works on X11 sessions. Wayland does not allow global input "
                      "monitoring, so run an X11 session (or XWayland with an X11 desktop) to use "
                      "gestures. Synthetic input and clipboard access use xdotool and xclip.")
        note.set_sensitive(False)
        box.pack_start(note, False, False, 0)
        return box

    def _setting_row(self, title, caption, control):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        label = Gtk.Label(xalign=0)
        label.set_markup("<b>%s</b>" % title)
        caption_label = Gtk.Label(xalign=0)
        caption_label.set_line_wrap(True)
        caption_label.set_text(caption)
        text.pack_start(label, False, False, 0)
        text.pack_start(caption_label, False, False, 0)
        row.pack_start(text, True, True, 0)
        row.pack_end(control, False, False, 0)
        frame = Gtk.Frame()
        frame.add(row)
        return frame

    # -- lists ------------------------------------------------------------
    def reload_mouse(self):
        for child in self.mouse_list.get_children():
            self.mouse_list.remove(child)

        for trigger in config.TRIGGERS:
            action = self.settings.binding(trigger)
            if action == "None":
                continue

            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_margin_top(8)
            box.set_margin_bottom(8)
            box.set_margin_start(10)
            box.set_margin_end(10)

            trigger_combo = Gtk.ComboBoxText()
            for name in config.TRIGGERS:
                trigger_combo.append(name, config.TRIGGER_TITLES[name])
            trigger_combo.set_active_id(trigger)
            trigger_combo.connect("changed", self.on_trigger_changed, trigger)
            box.pack_start(trigger_combo, False, False, 0)

            box.pack_start(Gtk.Label(label="→"), False, False, 0)

            action_combo = Gtk.ComboBoxText()
            for name in config.ACTIONS:
                action_combo.append(name, config.ACTION_TITLES[name])
            action_combo.set_active_id(action)
            action_combo.connect("changed", self.on_action_changed, trigger)
            box.pack_start(action_combo, False, False, 0)

            enabled = Gtk.Switch()
            enabled.set_active(self.settings.is_enabled(trigger))
            enabled.connect("state-set", self.on_enable_changed, trigger)
            box.pack_end(enabled, False, False, 0)

            delete = Gtk.Button(label="Delete")
            delete.connect("clicked", self.on_delete_mouse, trigger)
            box.pack_end(delete, False, False, 0)

            row.add(box)
            self.mouse_list.add(row)

        self.mouse_list.show_all()

    def reload_keys(self):
        for child in self.key_list.get_children():
            self.key_list.remove(child)

        for number in self.settings.slots():
            slot_id = self.settings.slot_id(number)
            letter = self.settings.letter(slot_id)
            target = self.settings.key_targets.get(slot_id, "")

            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_margin_top(8)
            box.set_margin_bottom(8)
            box.set_margin_start(10)
            box.set_margin_end(10)

            box.pack_start(Gtk.Label(label="Alt + Shift +"), False, False, 0)

            letter_combo = Gtk.ComboBoxText()
            for value in config.allowed_letters():
                letter_combo.append_text(value)
            letter_combo.set_active(config.allowed_letters().index(letter)
                                    if letter in config.allowed_letters() else 0)
            letter_combo.connect("changed", self.on_letter_changed, slot_id)
            box.pack_start(letter_combo, False, False, 0)

            name = Gtk.Label(xalign=0)
            name.set_text(friendly_target(target) if target else "Choose an app or command")
            box.pack_start(name, True, True, 0)

            choose = Gtk.Button(label="Choose app…")
            choose.connect("clicked", self.on_choose_target, slot_id)
            box.pack_end(choose, False, False, 0)

            delete = Gtk.Button(label="Delete")
            delete.set_sensitive(len(self.settings.slots()) > 1)
            delete.connect("clicked", self.on_delete_key, slot_id)
            box.pack_end(delete, False, False, 0)

            row.add(box)
            self.key_list.add(row)

        self.key_list.show_all()

    def reload_clipboard(self):
        for child in self.clip_list.get_children():
            self.clip_list.remove(child)

        for index, entry in enumerate(self.clipboard_entries):
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(10)
            box.set_margin_end(10)

            text = Gtk.Label(xalign=0)
            text.set_ellipsize(3)  # Pango.EllipsizeMode.END
            text.set_text(entry["text"].replace("\n", " ")[:180])
            stamp = time.strftime("%H:%M:%S", time.localtime(entry["at"]))
            meta = Gtk.Label(label=stamp)
            meta.set_sensitive(False)
            box.pack_start(meta, False, False, 0)
            box.pack_start(text, True, True, 0)

            copy = Gtk.Button(label="Copy")
            copy.connect("clicked", self.on_copy_entry, index)
            box.pack_end(copy, False, False, 0)

            row.add(box)
            self.clip_list.add(row)

        self.clip_list.show_all()

    # -- backend ----------------------------------------------------------
    def start_backend(self):
        if not HAVE_X11:
            self.toast("X11 support is missing", "Install python3-xlib to use global shortcuts.")
            return
        self.backend = gestures.X11Backend(self.settings, self.on_gesture, self.on_hotkey_slot)
        self.backend.start()

    def on_realize(self, *_args):
        try:
            self._own_xid = self.get_window().get_xid()
            if self.backend is not None:
                self.backend.set_own_window(self._own_xid)
        except Exception:
            pass

    def on_gesture(self, trigger):
        GLib.idle_add(self.run_action, trigger)

    def run_action(self, trigger):
        settings = self.settings
        action = settings.binding(trigger)
        if action and action != "None":
            if not actions.perform(action):
                self.toast("Action unavailable", "Install the helper tools to use %s." % action)
        return False

    def on_hotkey_slot(self, slot_id):
        target = self.settings.key_targets.get(slot_id)
        if target:
            GLib.idle_add(actions.launch, target)

    def toast(self, title, message):
        if not actions.notify(title, message):
            print("%s: %s" % (title, message))

    # -- mouse handlers ---------------------------------------------------
    def on_trigger_changed(self, combo, old_trigger):
        new_trigger = combo.get_active_id()
        if not new_trigger:
            return
        if new_trigger == old_trigger:
            return
        action = self.settings.binding(old_trigger)
        self.settings.bindings[old_trigger] = "None"
        self.settings.set_binding(new_trigger, action)
        self.persist()
        GLib.idle_add(self.reload_mouse)

    def on_action_changed(self, combo, trigger):
        action = combo.get_active_id()
        if action:
            self.settings.set_binding(trigger, action)
            self.persist()

    def on_enable_changed(self, switch, state, trigger):
        if state:
            self.settings.disabled.discard(trigger)
        else:
            self.settings.disabled.add(trigger)
        self.persist()
        return False

    def on_delete_mouse(self, _button, trigger):
        self.settings.bindings[trigger] = "None"
        self.settings.disabled.discard(trigger)
        self.persist()
        self.reload_mouse()

    def on_add_mouse(self, _button):
        for trigger in config.TRIGGERS:
            if self.settings.binding(trigger) == "None":
                self.settings.set_binding(trigger, "Copy")
                self.persist()
                self.reload_mouse()
                return
        self.toast("Every trigger is bound", "Change or delete one of the existing shortcuts.")

    # -- keyboard handlers ------------------------------------------------
    def on_letter_changed(self, combo, slot_id):
        letter = combo.get_active_text()
        if letter and self.settings.set_letter(slot_id, letter):
            self.persist()
            GLib.idle_add(self.reload_keys)

    def on_choose_target(self, _button, slot_id):
        target = self.pick_app()
        if target:
            self.settings.set_target(slot_id, target)
            self.persist()
            GLib.idle_add(self.reload_keys)

    def pick_app(self):
        try:
            dialog = Gtk.AppChooserDialog(parent=self, flags=Gtk.DialogFlags.MODAL, file=None)
            dialog.set_heading("Choose an app for this shortcut")
            response = dialog.run()
            target = ""
            if response == Gtk.ResponseType.OK:
                info = dialog.get_app_info()
                if info is not None:
                    target = info.get_commandline() or info.get_executable() or ""
                    target = target.replace(" %f", "").replace(" %F", "").replace(" %u", "").replace(" %U", "")
            dialog.destroy()
            return target.strip()
        except Exception:
            dialog = Gtk.FileChooserDialog(title="Choose an app or file",
                                           parent=self, action=Gtk.FileChooserAction.OPEN)
            dialog.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                               Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
            target = ""
            if dialog.run() == Gtk.ResponseType.OK:
                target = dialog.get_filename() or ""
            dialog.destroy()
            return target

    def on_delete_key(self, _button, slot_id):
        if self.settings.remove_slot(slot_id):
            self.persist()
            self.reload_keys()

    def on_add_key(self, _button):
        slot_id = self.settings.add_slot()
        if slot_id is None:
            self.toast("No letters left", "Every allowed letter already has a shortcut.")
            return
        self.persist()
        self.reload_keys()

    # -- clipboard --------------------------------------------------------
    def poll_clipboard(self):
        text = actions.read_clipboard_text()
        if text and text != self._last_clip:
            self._last_clip = text
            if not (self.clipboard_entries and self.clipboard_entries[0]["text"] == text):
                self.clipboard_entries.insert(0, {"text": text, "at": time.time()})
                del self.clipboard_entries[MAX_CLIPBOARD:]
                self.reload_clipboard()
        return True

    def on_copy_entry(self, _button, index):
        if 0 <= index < len(self.clipboard_entries):
            if actions.write_clipboard_text(self.clipboard_entries[index]["text"]):
                self._last_clip = self.clipboard_entries[index]["text"]
                self.toast("Copied", "The entry is back on the clipboard.")

    # -- settings handlers ------------------------------------------------
    def on_engine_toggled(self, switch, state):
        self.settings.active = bool(state)
        self.persist()
        return False

    def on_timing_changed(self, _scale):
        self.settings.double_click_ms = int(self.double_scale.get_value())
        self.settings.chord_ms = int(self.chord_scale.get_value())
        self.persist()

    def on_autostart_toggled(self, switch, state):
        self.settings.start_with_windows = bool(state)
        set_autostart(bool(state))
        self.persist()
        return False

    def on_theme_changed(self, combo):
        self.settings.theme = combo.get_active_text() or "light"
        self.apply_theme()
        self.persist()

    def apply_theme(self):
        try:
            gtk_settings = Gtk.Settings.get_default()
            gtk_settings.set_property("gtk-application-prefer-dark-theme",
                                      self.settings.theme == "dark")
        except Exception:
            pass

    def on_reset(self, _button):
        self.settings.reset()
        self.engine_switch.set_active(True)
        self.double_scale.set_value(self.settings.double_click_ms)
        self.chord_scale.set_value(self.settings.chord_ms)
        self.autostart_switch.set_active(self.settings.start_with_windows)
        self.theme_combo.set_active(0)
        self.apply_theme()
        self.persist()
        self.reload_mouse()
        self.reload_keys()

    def persist(self):
        self.settings.save()
        if self.backend is not None:
            self.backend.refresh_hotkeys()

    def on_close(self, *_args):
        app = self.get_application()
        tray = getattr(app, "tray", None)
        if tray is not None:
            self.hide()
            return True
        # Without a tray icon hiding would strand the app, so closing quits.
        app.quit()
        return True

    def quit(self):
        if self.backend is not None:
            self.backend.stop()
        self.settings.save()


class ClickBindApplication(Gtk.Application):
    def __init__(self, start_hidden=False):
        super().__init__(application_id="io.github.thomasmnjuguna.ClickBind")
        self.start_hidden = start_hidden
        self.window = None
        self.tray = None

    def do_activate(self):
        if self.window is None:
            self.window = ClickBindWindow(self)
            self.window.connect("destroy", self.on_window_destroyed)
            self.build_tray()
        if not self.start_hidden or self.tray is None:
            self.window.show_all()
        else:
            self.window.show_all()
            self.window.hide()

    def build_tray(self):
        try:
            icon = Gtk.StatusIcon()
            icon.set_from_icon_name("input-mouse")
            icon.set_tooltip_text("ClickBind")
            icon.set_visible(True)
            icon.connect("activate", lambda *_a: self.toggle_window())
            icon.connect("popup-menu", self.on_tray_menu)
            self.tray = icon
        except Exception:
            self.tray = None

    def on_tray_menu(self, icon, button, activate_time):
        menu = Gtk.Menu()
        open_item = Gtk.MenuItem(label="Open ClickBind")
        open_item.connect("activate", lambda *_a: self.toggle_window())
        menu.append(open_item)

        pause_item = Gtk.MenuItem(label="Pause gestures" if self.window.settings.active else "Resume gestures")
        pause_item.connect("activate", self.toggle_pause)
        menu.append(pause_item)

        snapshot_item = Gtk.MenuItem(label="Take screen snapshot")
        snapshot_item.connect("activate", lambda *_a: actions.snapshot())
        menu.append(snapshot_item)

        menu.append(Gtk.SeparatorMenuItem())
        quit_item = Gtk.MenuItem(label="Exit")
        quit_item.connect("activate", lambda *_a: self.quit())
        menu.append(quit_item)

        menu.show_all()
        menu.popup_at_pointer(None)

    def toggle_pause(self, *_args):
        if self.window is None:
            return
        active = not self.window.settings.active
        self.window.settings.active = active
        self.window.engine_switch.set_active(active)
        self.window.persist()

    def toggle_window(self):
        if self.window is None:
            return
        if self.window.get_visible():
            self.window.hide()
        else:
            self.window.show_all()
            self.window.present()

    def on_window_destroyed(self, *_args):
        self.window = None

    def do_shutdown(self):
        if self.window is not None:
            self.window.quit()
        Gtk.Application.do_shutdown(self)


def main():
    start_hidden = "--hidden" in sys.argv
    if not HAVE_X11:
        print("ClickBind: python3-xlib is missing — install it with: "
              "sudo apt install python3-xlib", file=sys.stderr)
    app = ClickBindApplication(start_hidden=start_hidden)
    app.run(sys.argv)


if __name__ == "__main__":
    main()
