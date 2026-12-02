"""Launching apps and sending key chords on Linux.

Uses xdotool for synthetic input and the standard X11 clipboard tools, so no
Python binding beyond GTK is needed. Everything degrades to a clear error when a
helper is missing instead of failing silently.
"""

import os
import shutil
import subprocess

DEVNULL = subprocess.DEVNULL

# The action each shortcut performs, expressed as an xdotool chord.
KEY_CHORDS = {
    "Copy": ["ctrl+c"],
    "Paste": ["ctrl+v"],
    "Cut": ["ctrl+x"],
    "Undo": ["ctrl+z"],
    "Redo": ["ctrl+y"],
    "SelectAll": ["ctrl+a"],
}

# GNOME/KDE/XFCE use different keys for their window switcher.
TASK_VIEW_CHORDS = [["super+s"], ["super+tab"], ["ctrl+alt+down"]]

SNAPSHOT_COMMANDS = [
    ["gnome-screenshot", "-a"],
    ["spectacle", "-r"],
    ["flameshot", "gui"],
    ["xfce4-screenshooter", "-r"],
    ["mate-screenshot", "-a"],
]


def have(command):
    return shutil.which(command) is not None


def run(command, background=False):
    """Start a command; background means do not wait and detach from the console."""
    if background:
        subprocess.Popen(command, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)
        return 0
    return subprocess.call(command, stdout=DEVNULL, stderr=DEVNULL)


def send_keys(chord):
    if not have("xdotool"):
        return False
    run(["xdotool", "key", "--clearmodifiers", chord])
    return True


def snapshot():
    for command in SNAPSHOT_COMMANDS:
        if have(command[0]):
            run(command, background=True)
            return True
    return False


def task_view():
    if not have("xdotool"):
        return False
    for chord in TASK_VIEW_CHORDS:
        run(["xdotool", "key", "--clearmodifiers", chord[0]])
        return True
    return False


def perform(action):
    """Runs a bound action. Returns True when something was started."""
    if action in KEY_CHORDS:
        return send_keys(KEY_CHORDS[action][0])
    if action == "Snapshot":
        return snapshot()
    if action == "TaskView":
        return task_view()
    return False


def launch(target):
    """Opens an app, file, URL or shell command."""
    target = (target or "").strip()
    if not target:
        return False

    if target.endswith(".desktop") and os.path.isfile(target) and have("gtk-launch"):
        name = os.path.basename(target)[: -len(".desktop")]
        return run(["gtk-launch", name]) == 0

    if os.path.isdir(target):
        if have("xdg-open"):
            run(["xdg-open", target], background=True)
            return True
        return False

    if os.path.exists(target):
        if have("xdg-open"):
            run(["xdg-open", target], background=True)
            return True

    # Anything else is a command line, so shell quoting and arguments work the way
    # people expect from a run box.
    try:
        subprocess.Popen(target, shell=True, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def read_clipboard_text():
    if have("xclip"):
        command = ["xclip", "-selection", "clipboard", "-o"]
    elif have("xsel"):
        command = ["xsel", "--clipboard", "--output"]
    else:
        return None
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=DEVNULL,
                                timeout=1, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace")


def write_clipboard_text(text):
    if have("xclip"):
        command = ["xclip", "-selection", "clipboard", "-i"]
    elif have("xsel"):
        command = ["xsel", "--clipboard", "--input"]
    else:
        return False
    try:
        subprocess.run(command, input=text.encode("utf-8"), stdout=DEVNULL,
                       stderr=DEVNULL, timeout=2, check=False)
        return True
    except (subprocess.TimeoutExpired, OSError):
        return False


def notify(title, message):
    if have("notify-send"):
        run(["notify-send", "-a", "ClickBind", title, message], background=True)
        return True
    return False
