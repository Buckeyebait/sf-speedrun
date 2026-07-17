"""Settings section: shortcuts, cleanup behavior, thresholds, history controls.

Toggles apply instantly; text fields apply on their Save/Apply button so a
half-typed shortcut never gets installed. Everything persists to settings.json
in the SF SpeedRun Application Support directory.
"""
import objc
from AppKit import (
    NSAlert,
    NSButton,
    NSColor,
    NSEvent,
    NSEventMaskFlagsChanged,
    NSEventMaskKeyDown,
    NSMakeRect,
    NSObject,
    NSTextField,
)

from .widgets import FlippedView, make_label

# Virtual keycode -> pynput key name, for the Set… capture. Regular character
# keys fall through to charactersIgnoringModifiers.
KEYCODE_NAMES = {
    54: "cmd_r", 55: "cmd", 56: "shift", 60: "shift_r",
    58: "alt_l", 61: "alt_r", 59: "ctrl_l", 62: "ctrl_r",
    49: "space", 48: "tab", 36: "enter", 51: "backspace",
    122: "f1", 120: "f2", 99: "f3", 118: "f4", 96: "f5", 97: "f6",
    98: "f7", 100: "f8", 101: "f9", 109: "f10", 103: "f11", 111: "f12",
    105: "f13", 107: "f14", 113: "f15", 106: "f16", 64: "f17", 79: "f18", 80: "f19",
}
KEYCODE_ESC = 53
# For flagsChanged events: which modifier flag says "this was a press".
MODIFIER_FLAGS = {
    54: 1 << 20, 55: 1 << 20,   # command
    56: 1 << 17, 60: 1 << 17,   # shift
    58: 1 << 19, 61: 1 << 19,   # option
    59: 1 << 18, 62: 1 << 18,   # control
}

MARGIN = 24
LABEL_W = 210
FIELD_X = MARGIN + LABEL_W + 10


class SettingsSection(NSObject):
    def __new__(cls, app, window_controller, frame):
        return cls.alloc().initWithApp_controller_frame_(app, window_controller, frame)

    def initWithApp_controller_frame_(self, app, controller, frame):
        self = objc.super(SettingsSection, self).init()
        if self is None:
            return None
        self.app = app
        self.controller = controller
        x, y, w, h = frame
        self.view = FlippedView.alloc().initWithFrame_(NSMakeRect(x, y, w, h))

        y_pos = 12
        self._capture = None  # active KeyCapture, if any

        # -- shortcuts -------------------------------------------------------------
        y_pos = self._heading("Shortcuts", y_pos)
        self.ptt_field = self._text_row(
            "Push-to-talk (hold)", y_pos, str(app.settings["hotkey"])
        )
        self._button("Set…", "capturePtt:", FIELD_X + 170, y_pos, 60)
        y_pos += 34
        self.hf_field = self._text_row(
            "Hands-free (tap to toggle)", y_pos, str(app.settings["handsfree_hotkey"] or "")
        )
        self._button("Set…", "captureHf:", FIELD_X + 170, y_pos, 60)
        y_pos += 34
        hint = make_label(
            "Click Set… and press the key you want (Esc cancels). Leave hands-free "
            "blank to disable it. Esc always cancels a recording.",
            (FIELD_X, y_pos, w - FIELD_X - MARGIN, 30),
            size=10.5, color=NSColor.tertiaryLabelColor(), wraps=True,
        )
        self.view.addSubview_(hint)
        y_pos += 32
        self._button("Apply Shortcuts", "applyShortcuts:", FIELD_X, y_pos, 130)
        self.shortcut_feedback = make_label(
            "", (FIELD_X + 140, y_pos + 5, 260, 16), size=11.0,
            color=NSColor.secondaryLabelColor(),
        )
        self.view.addSubview_(self.shortcut_feedback)
        y_pos += 40

        # -- behavior toggles -------------------------------------------------------
        y_pos = self._heading("Behavior", y_pos)
        self.checks = {}
        for key, title in [
            ("remove_fillers", "Remove filler words (um, uh, …)"),
            ("sounds", "Interaction sounds"),
            ("restore_clipboard", "Restore previous clipboard after pasting"),
            ("save_history", "Save transcript history (needed for the dashboard)"),
            ("suggest_corrections", "Suggest dictionary entries when I correct a dictation"),
        ]:
            cb = NSButton.alloc().initWithFrame_(NSMakeRect(MARGIN, y_pos, w - 2 * MARGIN, 20))
            cb.setButtonType_(3)  # switch / checkbox
            cb.setTitle_(title)
            cb.setState_(1 if app.settings[key] else 0)
            cb.setTarget_(self)
            cb.setAction_("toggleChanged:")
            self.view.addSubview_(cb)
            self.checks[key] = cb
            y_pos += 26
        y_pos += 10

        # -- numbers -----------------------------------------------------------------
        y_pos = self._heading("Thresholds", y_pos)
        self.min_field = self._text_row(
            "Minimum recording (seconds)", y_pos, f"{app.settings['min_seconds']}"
        )
        y_pos += 34
        self.max_field = self._text_row(
            "Maximum recording (seconds)", y_pos, f"{app.settings['max_seconds']:g}"
        )
        y_pos += 34
        self.wpm_field = self._text_row(
            "Typing baseline (WPM)", y_pos, f"{app.settings['typing_wpm']:g}"
        )
        y_pos += 34
        self._button("Save Thresholds", "applyNumbers:", FIELD_X, y_pos, 130)
        self.threshold_feedback = make_label(
            "", (FIELD_X + 140, y_pos + 5, 260, 16), size=11.0,
            color=NSColor.secondaryLabelColor(),
        )
        self.view.addSubview_(self.threshold_feedback)
        y_pos += 42

        # -- data --------------------------------------------------------------------
        y_pos = self._heading("Your data", y_pos)
        note = make_label(
            "Transcription runs entirely on this Mac. Audio is deleted immediately after "
            "transcription and is never stored or uploaded. History, dictionary, and "
            "settings live in ~/Library/Application Support/SF SpeedRun.\n"
            "Launch at login: System Settings → General → Login Items → add SF SpeedRun.app.",
            (MARGIN, y_pos, w - 2 * MARGIN, 46), size=11.0,
            color=NSColor.secondaryLabelColor(), wraps=True,
        )
        self.view.addSubview_(note)
        y_pos += 52
        self._button("Delete All History…", "deleteHistory:", MARGIN, y_pos, 160)
        return self

    # -- layout helpers -----------------------------------------------------------

    @objc.python_method
    def _heading(self, text, y_pos):
        self.view.addSubview_(
            make_label(text.upper(), (MARGIN, y_pos, 300, 14), size=10.5, weight="semibold",
                       color=NSColor.secondaryLabelColor())
        )
        return y_pos + 22

    @objc.python_method
    def _text_row(self, label, y_pos, value):
        self.view.addSubview_(make_label(label, (MARGIN, y_pos + 3, LABEL_W, 18), size=12.0))
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(FIELD_X, y_pos, 160, 24))
        field.setStringValue_(value)
        self.view.addSubview_(field)
        return field

    @objc.python_method
    def _button(self, title, action, x, y_pos, width):
        btn = NSButton.alloc().initWithFrame_(NSMakeRect(x, y_pos, width, 26))
        btn.setTitle_(title)
        btn.setBezelStyle_(1)
        btn.setTarget_(self)
        btn.setAction_(action)
        self.view.addSubview_(btn)
        return btn

    @objc.python_method
    def refresh(self):
        self._end_capture()  # navigating away/back cancels a pending capture
        s = self.app.settings
        self.ptt_field.setStringValue_(str(s["hotkey"]))
        self.hf_field.setStringValue_(str(s["handsfree_hotkey"] or ""))
        self.min_field.setStringValue_(f"{s['min_seconds']}")
        self.max_field.setStringValue_(f"{s['max_seconds']:g}")
        self.wpm_field.setStringValue_(f"{s['typing_wpm']:g}")
        for key, cb in self.checks.items():
            cb.setState_(1 if s[key] else 0)

    # -- actions ---------------------------------------------------------------------

    def capturePtt_(self, sender):
        self._start_capture(self.ptt_field, "push-to-talk")

    def captureHf_(self, sender):
        self._start_capture(self.hf_field, "hands-free")

    @objc.python_method
    def _start_capture(self, field, which):
        """Capture the next keypress with an AppKit local event monitor.
        Deliberately NOT a pynput listener: creating one after startup runs
        Text Services Manager calls on a background thread, which crashes the
        whole app with SIGTRAP on macOS 26 (see hotkey.py). A local monitor
        runs on the main thread and only sees events while our window is key —
        exactly the situation after clicking Set…."""
        self._end_capture()
        # Mute global shortcuts so pressing the new key doesn't also start a
        # recording mid-capture.
        self.app.set_hotkeys_enabled(False)
        self.shortcut_feedback.setTextColor_(NSColor.secondaryLabelColor())
        self.shortcut_feedback.setStringValue_(f"Press the {which} key… (Esc cancels)")

        def handler(event):  # main thread
            code = event.keyCode()
            if code == KEYCODE_ESC:
                self._finish_capture(None, field)
                return None  # swallow
            if event.type() == 12:  # NSEventTypeFlagsChanged
                flag = MODIFIER_FLAGS.get(code)
                if flag is None:
                    return None  # fn/caps etc. — not usable, keep waiting
                if not (event.modifierFlags() & flag):
                    return None  # modifier release — the press already handled it
                self._finish_capture(KEYCODE_NAMES.get(code), field)
                return None
            name = KEYCODE_NAMES.get(code)
            if name is None:
                chars = str(event.charactersIgnoringModifiers() or "")
                name = chars.lower() if len(chars) == 1 and chars.isprintable() else None
            if name is None:
                self.shortcut_feedback.setStringValue_(
                    "Couldn't read that key — try a different one (Esc cancels)"
                )
                return None
            self._finish_capture(name, field)
            return None  # swallow the keystroke

        self._capture = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
            NSEventMaskKeyDown | NSEventMaskFlagsChanged, handler
        )

    @objc.python_method
    def _finish_capture(self, name, field):
        self._end_capture()
        if name:
            field.setStringValue_(name)
            self.shortcut_feedback.setStringValue_(
                f"Got “{name}” — click Apply Shortcuts to save."
            )
        else:
            self.shortcut_feedback.setStringValue_("Capture cancelled.")

    @objc.python_method
    def _end_capture(self):
        if self._capture is not None:
            NSEvent.removeMonitor_(self._capture)
            self._capture = None
        self.app.set_hotkeys_enabled(True)

    def applyShortcuts_(self, sender):
        s = self.app.settings
        old_ptt, old_hf = s["hotkey"], s["handsfree_hotkey"]
        new_ptt = str(self.ptt_field.stringValue()).strip() or old_ptt
        new_hf = str(self.hf_field.stringValue()).strip()
        if new_hf and new_hf == new_ptt:
            self._alert(
                "Shortcut conflict",
                f"Push-to-talk and hands-free are both set to “{new_ptt}”. "
                "Pick two different keys, or clear the hands-free field.",
            )
            return
        s.set("hotkey", new_ptt)
        s.set("handsfree_hotkey", new_hf)
        err = self.app.reload_hotkeys()
        if err:
            s.set("hotkey", old_ptt)
            s.set("handsfree_hotkey", old_hf)
            self.app.reload_hotkeys()
            self._alert("Shortcut not applied", err.capitalize() + ".")
            self.refresh()
            return
        self.controller.refresh_header()
        self.app._refresh_state_ui()
        self._defocus()
        self.shortcut_feedback.setTextColor_(NSColor.systemGreenColor())
        self.shortcut_feedback.setStringValue_(
            f"Applied ✓  hold {new_ptt}" + (f" · tap {new_hf}" if new_hf else "")
        )

    def applyNumbers_(self, sender):
        s = self.app.settings
        try:
            min_seconds = float(str(self.min_field.stringValue()).replace(",", "."))
            max_seconds = float(str(self.max_field.stringValue()).replace(",", "."))
            typing_wpm = float(str(self.wpm_field.stringValue()).replace(",", "."))
            if min_seconds < 0 or typing_wpm <= 0:
                raise ValueError
            if max_seconds <= min_seconds:
                raise ValueError
        except ValueError:
            self._alert(
                "Invalid number",
                "Minimum recording must be ≥ 0, maximum must be above the minimum, "
                "and the typing baseline must be above 0.",
            )
            self.refresh()
            return
        s.set("min_seconds", min_seconds)
        s.set("max_seconds", max_seconds)
        s.set("typing_wpm", typing_wpm)
        self._defocus()  # move the cursor out of the text box — editing is done
        self.threshold_feedback.setTextColor_(NSColor.systemGreenColor())
        self.threshold_feedback.setStringValue_(
            f"Saved ✓  {min_seconds:g}–{max_seconds:g}s · baseline {typing_wpm:g} WPM"
        )

    @objc.python_method
    def _defocus(self):
        """Drop keyboard focus from whichever text field has it, so the blinking
        cursor doesn't linger in the box after the value is saved."""
        window = self.view.window()
        if window is not None:
            window.makeFirstResponder_(None)

    def toggleChanged_(self, sender):
        for key, cb in self.checks.items():
            if cb is sender:
                self.app.settings.set(key, bool(sender.state()))
                if key == "remove_fillers":
                    self.app.rebuild_cleaner()
                return

    def deleteHistory_(self, sender):
        if self.app.store is None:
            return
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Delete all dictation history?")
        alert.setInformativeText_(
            "This permanently removes every stored transcript and resets the dashboard "
            "statistics. Your dictionary and settings are kept."
        )
        alert.addButtonWithTitle_("Delete All History")
        alert.addButtonWithTitle_("Cancel")
        if alert.runModal() != 1000:  # first button
            return
        try:
            self.app.store.delete_all_history()
        except Exception:
            import traceback

            traceback.print_exc()
        self.controller.refresh_data()

    @objc.python_method
    def _alert(self, title, message):
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(message)
        alert.addButtonWithTitle_("OK")
        alert.runModal()
