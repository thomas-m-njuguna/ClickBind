"""Global mouse gestures, hot corners and Alt + Shift + letter hotkeys on X11.

Uses the XRecord extension for passive mouse monitoring and XGrabKey for the
keyboard shortcuts. Requires python3-xlib and an X11 session; Wayland does not
allow this kind of global input monitoring.
"""

import select
import threading
import time

from Xlib import X, XK, display, error
from Xlib.ext import record
from Xlib.protocol import rq

import actions

# X11 button numbers.
LEFT = 1
MIDDLE = 2
RIGHT = 3
BACK = 8
FORWARD = 9
BUTTONS = (LEFT, MIDDLE, RIGHT, BACK, FORWARD)

HOLD_MS = 450
HOLD_SLOP = 8

TRIGGER_FOR_BUTTON = {
    BACK: "SideBack",
    FORWARD: "SideForward",
    MIDDLE: "MiddleClick",
}


def _active_window(conn):
    """The XID of the focused window, or 0 when it cannot be read."""
    try:
        root = conn.screen().root
        atom = conn.intern_atom("_NET_ACTIVE_WINDOW")
        prop = root.get_full_property(atom, X.AnyPropertyType)
        if prop and len(prop.value):
            return int(prop.value[0])
    except Exception:
        pass
    return 0


class _Buttons:
    """Thread-safe button state used by the record callback."""

    def __init__(self):
        self.lock = threading.Lock()
        self.down = dict((b, False) for b in BUTTONS)
        self.last_down = dict((b, 0.0) for b in BUTTONS)
        self.combo = False
        self.hold_timers = {}
        self.hold_origin = {}
        self.hold_both_timer = None
        self.hold_both_origin = None


class GestureListener:
    """Watches every button press and release and fires the bound gestures."""

    def __init__(self, settings, on_trigger):
        self.settings = settings
        self.on_trigger = on_trigger
        self.ignore_window = 0
        self._state = _Buttons()
        self._thread = None
        self._context = None
        self._running = False
        self._display = None
        self._active = 0
        self._active_at = 0.0

    # -- lifecycle --------------------------------------------------------
    def start(self):
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="clickbind-gestures", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        context = self._context
        if context is not None:
            try:
                self._display.record_disable_context(context)
                self._display.flush()
            except Exception:
                pass
        self._context = None
        self._thread = None
        self._cancel_all()

    # -- record loop ------------------------------------------------------
    def _run(self):
        local = display.Display()
        self._display = local
        try:
            context = local.record_create_context(
                0,
                [record.AllClients],
                [{
                    "core_requests": (0, 0),
                    "core_replies": (0, 0),
                    "ext_requests": (0, 0, 0, 0),
                    "ext_replies": (0, 0, 0, 0),
                    "delivered_events": (0, 0),
                    "device_events": (X.ButtonPress, X.ButtonRelease),
                    "errors": (0, 0),
                    "client_started": False,
                    "client_died": False,
                }],
            )
        except Exception:
            return
        self._context = context
        try:
            local.record_enable_context(context, self._callback)
        except Exception:
            pass
        finally:
            try:
                local.record_free_context(context)
            except Exception:
                pass
            self._context = None

    def _callback(self, reply):
        if reply.category != record.FromServer:
            return
        if reply.client_swallowed:
            return
        data = reply.data
        while data:
            try:
                event, data = rq.EventField(None).parse_binary_value(
                    data, self._display.display, None, None)
            except Exception:
                return
            if event.type == X.ButtonPress:
                self._press(event.detail, event.root_x, event.root_y)
            elif event.type == X.ButtonRelease:
                self._release(event.detail)

    # -- recognition ------------------------------------------------------
    def _own_window_focused(self):
        now = time.monotonic()
        if now - self._active_at > 0.4:
            self._active = _active_window(self._display)
            self._active_at = now
        return bool(self.ignore_window) and self._active == self.ignore_window

    def _enabled(self, trigger):
        return self.settings.active and self.settings.is_enabled(trigger)

    def _fire(self, trigger):
        if not self._enabled(trigger):
            return
        try:
            self.on_trigger(trigger)
        except Exception:
            pass

    def _press(self, button, x, y):
        if button not in BUTTONS:
            return
        if not self.settings.active:
            return
        if self._own_window_focused():
            return

        state = self._state
        with state.lock:
            now = time.monotonic() * 1000.0
            state.down[button] = True

            if button in (LEFT, RIGHT):
                self._arm_hold(button, x, y)
                if state.down[LEFT] and state.down[RIGHT] and self.settings.is_enabled("HoldBoth"):
                    self._arm_hold_both(x, y)
                else:
                    self._cancel_hold_both()

            if button in TRIGGER_FOR_BUTTON:
                self._fire(TRIGGER_FOR_BUTTON[button])
                return

            other = RIGHT if button == LEFT else LEFT
            if (state.down[other] and not state.combo
                    and self.settings.is_enabled("LeftRight")
                    and 0 <= now - state.last_down[other] <= self.settings.chord_ms):
                state.combo = True
                state.last_down[button] = 0
                state.last_down[other] = 0
                self._cancel_hold(button)
                self._cancel_hold(other)
                self._cancel_hold_both()
                self._fire("LeftRight")
                return

            trigger = "DoubleLeft" if button == LEFT else "DoubleRight"
            previous = state.last_down[button]
            if (self.settings.double_click_ms > 0 and previous
                    and now - previous <= self.settings.double_click_ms):
                if self.settings.is_enabled(trigger):
                    state.last_down[button] = 0
                    self._cancel_hold(button)
                    self._cancel_hold_both()
                    self._fire(trigger)
                    return
            state.last_down[button] = now

    def _release(self, button):
        if button not in BUTTONS:
            return
        state = self._state
        with state.lock:
            state.down[button] = False
            if button in (LEFT, RIGHT):
                state.combo = False
                self._cancel_hold(button)
                self._cancel_hold_both()

    # -- holds ------------------------------------------------------------
    def _arm_hold(self, button, x, y):
        state = self._state
        trigger = "HoldLeft" if button == LEFT else "HoldRight"
        if not self.settings.is_enabled(trigger):
            return
        if state.down[LEFT] and state.down[RIGHT] and self.settings.is_enabled("HoldBoth"):
            return

        self._cancel_hold(button)
        state.hold_origin[button] = (x, y)
        timer = threading.Timer(HOLD_MS / 1000.0, self._hold_fired, args=(button,))
        timer.daemon = True
        state.hold_timers[button] = timer
        timer.start()

    def _cancel_hold(self, button):
        state = self._state
        timer = state.hold_timers.pop(button, None)
        if timer is not None:
            timer.cancel()

    def _hold_fired(self, button):
        state = self._state
        with state.lock:
            if not state.down[button] or state.combo:
                return
            other = RIGHT if button == LEFT else LEFT
            if state.down[other]:
                return
            origin = state.hold_origin.get(button)
            if origin and not self._still_inside(origin):
                return
            trigger = "HoldLeft" if button == LEFT else "HoldRight"
            if self._enabled(trigger):
                self._fire(trigger)

    def _arm_hold_both(self, x, y):
        state = self._state
        self._cancel_hold_both()
        state.hold_both_origin = (x, y)
        timer = threading.Timer(HOLD_MS / 1000.0, self._hold_both_fired)
        timer.daemon = True
        state.hold_both_timer = timer
        timer.start()

    def _cancel_hold_both(self):
        state = self._state
        timer = state.hold_both_timer
        state.hold_both_timer = None
        if timer is not None:
            timer.cancel()

    def _hold_both_fired(self):
        state = self._state
        with state.lock:
            if not (state.down[LEFT] and state.down[RIGHT]) or state.combo:
                return
            origin = state.hold_both_origin
            if origin and not self._still_inside(origin):
                return
            if self._enabled("HoldBoth"):
                self._fire("HoldBoth")

    def _still_inside(self, origin):
        try:
            pointer = self._display.screen().root.query_pointer()
            return (abs(pointer.root_x - origin[0]) <= HOLD_SLOP
                    and abs(pointer.root_y - origin[1]) <= HOLD_SLOP)
        except Exception:
            return False

    def _cancel_all(self):
        state = self._state
        with state.lock:
            for button in BUTTONS:
                self._cancel_hold(button)
                state.down[button] = False
                state.last_down[button] = 0
            self._cancel_hold_both()
            state.combo = False


class HotkeyListener:
    """Registers Alt + Shift + <letter> for every assigned keyboard shortcut."""

    def __init__(self, settings, on_slot):
        self.settings = settings
        self.on_slot = on_slot
        self._thread = None
        self._running = False
        self._display = None
        self._root = None
        self._grabbed = []
        self._codes = {}
        self._reload = threading.Event()

    def start(self):
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="clickbind-hotkeys", daemon=True)
        self._thread.start()

    def refresh(self):
        self._reload.set()

    def stop(self):
        self._running = False
        self._reload.set()
        self._thread = None

    def _run(self):
        local = display.Display()
        self._display = local
        self._root = local.screen().root
        local.set_error_handler(lambda *args: None)
        self._register()
        while self._running:
            if self._reload.is_set():
                self._reload.clear()
                self._register()
            try:
                ready = select.select([local.fileno()], [], [], 0.2)[0]
            except (OSError, ValueError):
                break
            if not ready:
                continue
            while local.pending_events():
                event = local.next_event()
                if event.type == X.KeyPress:
                    slot = self._codes.get(event.detail)
                    if slot:
                        try:
                            self.on_slot(slot)
                        except Exception:
                            pass

    def _unregister(self):
        for code in self._grabbed:
            try:
                self._root.ungrab_key(code, X.AnyModifier)
            except Exception:
                pass
        self._grabbed = []
        self._codes = {}

    def _register(self):
        if self._root is None:
            return
        self._unregister()
        modifiers = X.Mod1Mask | X.ShiftMask  # Alt + Shift
        extras = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)

        for slot_id in [self.settings.slot_id(n) for n in self.settings.slots()]:
            if not self.settings.key_targets.get(slot_id):
                continue
            letter = self.settings.letter(slot_id)
            keysym = XK.string_to_keysym(letter.lower())
            code = self._display.keysym_to_keycode(keysym)
            if not code:
                continue
            for extra in extras:
                try:
                    self._root.grab_key(code, modifiers | extra, True,
                                        X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime)
                except error.BadAccess:
                    pass
            self._grabbed.append(code)
            self._codes[code] = slot_id
        try:
            self._display.flush()
        except Exception:
            pass


class CornerWatcher:
    """Runs the top screen corner shortcut when the pointer enters it."""

    ZONE = 6

    def __init__(self, settings, on_trigger):
        self.settings = settings
        self.on_trigger = on_trigger
        self._thread = None
        self._running = False
        self._in_left = False
        self._in_right = False
        self._last = 0.0

    def start(self):
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="clickbind-corners", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._thread = None

    def _run(self):
        local = display.Display()
        root = local.screen().root
        while self._running:
            if self.settings.active and self.settings.is_enabled("HotCorner"):
                try:
                    geometry = root.get_geometry()
                    pointer = root.query_pointer()
                    x, y = pointer.root_x, pointer.root_y
                    left = x <= self.ZONE and y <= self.ZONE
                    right = x >= geometry.width - self.ZONE - 1 and y <= self.ZONE
                    now = time.monotonic()

                    if left and not self._in_left:
                        self._in_left = True
                        self._fire(now)
                    elif not left:
                        self._in_left = False

                    if right and not self._in_right:
                        self._in_right = True
                        self._fire(now)
                    elif not right:
                        self._in_right = False
                except Exception:
                    pass
            time.sleep(0.15)

    def _fire(self, now):
        if now - self._last < 1.2:
            return
        self._last = now
        try:
            self.on_trigger("HotCorner")
        except Exception:
            pass


class X11Backend:
    """Owns the gesture, hotkey and hot-corner listeners."""

    def __init__(self, settings, on_trigger, on_slot):
        self.settings = settings
        self.gestures = GestureListener(settings, on_trigger)
        self.hotkeys = HotkeyListener(settings, on_slot)
        self.corners = CornerWatcher(settings, on_trigger)

    def start(self):
        self.gestures.start()
        self.hotkeys.start()
        self.corners.start()

    def stop(self):
        self.gestures.stop()
        self.hotkeys.stop()
        self.corners.stop()

    def set_own_window(self, xid):
        self.gestures.ignore_window = xid

    def refresh_hotkeys(self):
        self.hotkeys.refresh()


def perform_trigger(settings, trigger):
    action = settings.binding(trigger)
    if action and action != "None":
        actions.perform(action)
