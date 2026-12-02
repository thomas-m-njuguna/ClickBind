"""Settings model for the ClickBind Linux port.

The file format matches the Windows app (settings.txt), so a settings file can be
copied between machines:

    active=true
    start_with_windows=true
    theme=light
    double_click_ms=280
    chord_ms=90
    bind.DoubleRight=Copy
    off.MiddleClick=true
    key.slot-1=/usr/bin/firefox
    letter.slot-1=N
"""

import os

TRIGGERS = [
    "HotCorner",
    "DoubleRight",
    "DoubleLeft",
    "LeftRight",
    "MiddleClick",
    "SideBack",
    "SideForward",
    "HoldLeft",
    "HoldRight",
    "HoldBoth",
]

ACTIONS = [
    "None",
    "Copy",
    "Paste",
    "Snapshot",
    "Cut",
    "Undo",
    "Redo",
    "SelectAll",
    "TaskView",
]

TRIGGER_TITLES = {
    "HotCorner": "Top screen corner",
    "DoubleRight": "Double right click",
    "DoubleLeft": "Double left click",
    "LeftRight": "Left + right click",
    "MiddleClick": "Middle wheel click",
    "SideBack": "Thumb Back button (4)",
    "SideForward": "Thumb Forward button (5)",
    "HoldLeft": "Hold left button",
    "HoldRight": "Hold right button",
    "HoldBoth": "Hold left + right buttons",
}

ACTION_TITLES = {
    "None": "No action",
    "Copy": "Copy selection",
    "Paste": "Paste from clipboard",
    "Snapshot": "Take screen snapshot",
    "Cut": "Cut selection",
    "Undo": "Undo last action",
    "Redo": "Redo last action",
    "SelectAll": "Select all",
    "TaskView": "Open Task View",
}

DEFAULT_BINDINGS = {
    "HotCorner": "TaskView",
    "DoubleRight": "Copy",
    "DoubleLeft": "Paste",
    "LeftRight": "Snapshot",
    "MiddleClick": "None",
    "SideBack": "None",
    "SideForward": "None",
}

# Alt + Shift stays fixed so a shortcut can never land on a Windows/GNOME system
# shortcut. Only the letter is chosen by the user, exactly like the Windows app.
DEFAULT_LETTERS = ["N", "C", "E", "B", "T", "S"]
RESERVED_LETTERS = {"P": "Windows uses Alt + Shift + P in File Explorer for the details pane."}
MAX_SLOTS = 25
SLOT_PREFIX = "slot-"


def allowed_letters():
    return [chr(c) for c in range(ord("A"), ord("Z") + 1) if chr(c) not in RESERVED_LETTERS]


def is_allowed_letter(letter):
    if not letter:
        return False
    c = letter.upper()
    return len(c) == 1 and "A" <= c <= "Z" and c not in RESERVED_LETTERS


def slot_number(slot_id):
    if not slot_id or not slot_id.startswith(SLOT_PREFIX):
        return 0
    try:
        n = int(slot_id[len(SLOT_PREFIX):])
    except ValueError:
        return 0
    return n if 1 <= n <= 1000 else 0


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ClickBind", "settings.txt")


class Settings:
    def __init__(self):
        self.active = True
        self.start_with_windows = True
        self.theme = "light"
        self.double_click_ms = 280
        self.chord_ms = 90
        self.bindings = dict(DEFAULT_BINDINGS)
        self.disabled = set()
        self.key_targets = {}
        self.key_letters = {}
        # The slots that exist, so added and deleted shortcuts survive a restart.
        self.slot_ids = [SLOT_PREFIX + str(n) for n in range(1, len(DEFAULT_LETTERS) + 1)]

    # -- bindings ---------------------------------------------------------
    def binding(self, trigger):
        return self.bindings.get(trigger, "None")

    def is_enabled(self, trigger):
        return self.binding(trigger) != "None" and trigger not in self.disabled

    def set_binding(self, trigger, action):
        if trigger not in TRIGGERS or action not in ACTIONS:
            return
        self.bindings[trigger] = action
        self.disabled.discard(trigger)

    # -- keyboard shortcuts ----------------------------------------------
    def slots(self):
        numbers = set()
        for slot_id in self.slot_ids:
            n = slot_number(slot_id)
            if n:
                numbers.add(n)
        if not numbers:
            numbers = set(range(1, len(DEFAULT_LETTERS) + 1))
        return sorted(numbers)[:MAX_SLOTS]

    def slot_id(self, number):
        return SLOT_PREFIX + str(number)

    def letter(self, slot_id):
        custom = self.key_letters.get(slot_id)
        if custom and is_allowed_letter(custom):
            return custom.upper()
        n = slot_number(slot_id)
        if 1 <= n <= len(DEFAULT_LETTERS):
            return DEFAULT_LETTERS[n - 1]
        return "A"

    def used_letters(self):
        return [self.letter(self.slot_id(n)) for n in self.slots()]

    def next_free_slot(self):
        used = set(self.slots())
        if len(used) >= MAX_SLOTS:
            return None
        for n in range(1, MAX_SLOTS + 2):
            if n not in used:
                return self.slot_id(n)
        return None

    def next_free_letter(self):
        used = set(self.used_letters())
        for letter in allowed_letters():
            if letter not in used:
                return letter
        return "A"

    def add_slot(self):
        slot_id = self.next_free_slot()
        if slot_id is None:
            return None
        used = set(self.used_letters())
        for letter in allowed_letters():
            if letter not in used:
                self.key_letters[slot_id] = letter
                break
        self.slot_ids.append(slot_id)
        return slot_id

    def remove_slot(self, slot_id):
        if slot_number(slot_id) == 0 or len(self.slots()) <= 1:
            return False
        if slot_id in self.slot_ids:
            self.slot_ids.remove(slot_id)
        self.key_letters.pop(slot_id, None)
        self.key_targets.pop(slot_id, None)
        return True

    def set_letter(self, slot_id, letter):
        """Change a slot's letter; if another slot uses it, the two swap."""
        if slot_number(slot_id) == 0 or not is_allowed_letter(letter):
            return False
        letter = letter.upper()
        previous = self.letter(slot_id)
        if letter == previous:
            return False
        for n in self.slots():
            other = self.slot_id(n)
            if other != slot_id and self.letter(other) == letter:
                self.key_letters[other] = previous
        self.key_letters[slot_id] = letter
        return True

    def set_target(self, slot_id, target):
        if slot_number(slot_id) == 0:
            return False
        target = (target or "").strip()
        if target:
            self.key_targets[slot_id] = target
        else:
            self.key_targets.pop(slot_id, None)
        return True

    # -- persistence ------------------------------------------------------
    def load(self, path=None):
        path = path or config_path()
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError:
            return self

        saw_slots = False
        for line in lines:
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()

            if key == "slots":
                saw_slots = True
                self.slot_ids = [part.strip() for part in value.split(",")
                                 if slot_number(part.strip())]
            elif key == "active":
                self.active = value == "true"
            elif key == "start_with_windows":
                self.start_with_windows = value == "true"
            elif key == "theme" and value in ("light", "dark", "system"):
                self.theme = value
            elif key == "double_click_ms":
                try:
                    self.double_click_ms = min(600, max(120, int(value)))
                except ValueError:
                    pass
            elif key == "chord_ms":
                try:
                    self.chord_ms = min(200, max(30, int(value)))
                except ValueError:
                    pass
            elif key.startswith("bind.") and value in ACTIONS:
                trigger = key[5:]
                if trigger in TRIGGERS:
                    self.bindings[trigger] = value
            elif key.startswith("off."):
                trigger = key[4:]
                if trigger in TRIGGERS:
                    self.disabled.add(trigger)
            elif key.startswith("key.") and value:
                slot_id = key[4:]
                if slot_number(slot_id):
                    self.key_targets[slot_id] = value
            elif key.startswith("letter.") and value:
                slot_id = key[7:]
                if slot_number(slot_id) and is_allowed_letter(value[0]):
                    self.key_letters[slot_id] = value[0].upper()

        # Files written before slots were stored: rebuild the list from what is there.
        if not saw_slots:
            derived = []
            for source in (self.key_letters, self.key_targets):
                for slot_id in source:
                    if slot_number(slot_id) and slot_id not in derived:
                        derived.append(slot_id)
            if derived:
                self.slot_ids = derived
        return self

    def save(self, path=None):
        path = path or config_path()
        lines = [
            "active=" + ("true" if self.active else "false"),
            "start_with_windows=" + ("true" if self.start_with_windows else "false"),
            "theme=" + (self.theme or "light"),
            "double_click_ms=" + str(self.double_click_ms),
            "chord_ms=" + str(self.chord_ms),
        ]
        for trigger in TRIGGERS:
            lines.append("bind.%s=%s" % (trigger, self.binding(trigger)))
            if trigger in self.disabled:
                lines.append("off.%s=true" % trigger)

        lines.append("slots=" + ",".join(self.slot_id(n) for n in self.slots()))

        for number in self.slots():
            slot_id = self.slot_id(number)
            target = self.key_targets.get(slot_id)
            if target:
                lines.append("key.%s=%s" % (slot_id, target))
            lines.append("letter.%s=%s" % (slot_id, self.letter(slot_id)))

        try:
            folder = os.path.dirname(path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            return True
        except OSError:
            return False

    def reset(self):
        self.active = True
        self.theme = "light"
        self.double_click_ms = 280
        self.chord_ms = 90
        self.bindings = dict(DEFAULT_BINDINGS)
        self.disabled = set()
        self.key_targets = {}
        self.key_letters = {}
        self.slot_ids = [SLOT_PREFIX + str(n) for n in range(1, len(DEFAULT_LETTERS) + 1)]