"""Global keyboard shortcuts for SF SpeedRun — one pynput listener that handles
push-to-talk (hold), hands-free (tap to toggle), and Escape (cancel).

CRASH GUARD (macOS 26 / Darwin 25): pynput's Listener enters keycode_context()
on its own background thread, which calls Text Services Manager APIs via
ctypes. HIToolbox now dispatch_assert's those calls onto the main queue, so a
listener started when the TIS cache is cold dies with SIGTRAP — this killed
the app every time Settings rebuilt the listener (crash reports 2026-07-16).
Two defenses:
  1. _install_tsm_guard() below builds the keycode context ONCE on the main
     thread at import and patches pynput to reuse it — no background TSM calls
     ever again. (Trade-off: a keyboard-layout switch mid-run isn't picked up.)
  2. The app never creates a second Listener: shortcuts change via rebind(),
     which just swaps the target keys on the running listener.
"""
import contextlib
import threading

from pynput import keyboard

_TSM_GUARD_DONE = False


def _install_tsm_guard():
    """Main thread only. Enter pynput's keycode_context here, keep it for the
    process lifetime, and hand every future caller the same cached context."""
    global _TSM_GUARD_DONE
    if _TSM_GUARD_DONE or threading.current_thread() is not threading.main_thread():
        return
    try:
        from pynput._util import darwin as _pynput_darwin
        from pynput.keyboard import _darwin as _pynput_kb

        cached = _pynput_darwin.keycode_context().__enter__()  # never exited: lives as long as the app

        @contextlib.contextmanager
        def _cached_context():
            yield cached

        _pynput_darwin.keycode_context = _cached_context
        _pynput_kb.keycode_context = _cached_context
        _TSM_GUARD_DONE = True
    except Exception:
        pass  # non-darwin or pynput internals moved: run un-guarded


_install_tsm_guard()


def resolve_key(name: str):
    """'alt_r' -> Key.alt_r; a single character -> KeyCode for that character.
    Raises ValueError with a user-fixable message for anything else."""
    if not name or not isinstance(name, str):
        raise ValueError("no key name given — use a pynput key name like 'alt_r' or 'f19'")
    special = getattr(keyboard.Key, name, None)
    if isinstance(special, keyboard.Key):
        return special
    if len(name) == 1:
        return keyboard.KeyCode.from_char(name)
    raise ValueError(
        f"unknown key {name!r} — use a pynput key name like 'alt_r', 'cmd_r', 'f19', "
        "or a single character"
    )


def _resolve_pair(ptt_key_name: str, handsfree_key_name: str | None):
    ptt = resolve_key(ptt_key_name)
    hf = resolve_key(handsfree_key_name) if handsfree_key_name else None
    if hf is not None and hf == ptt:
        raise ValueError("push-to-talk and hands-free must use different keys")
    return ptt, hf


class Hotkeys:
    """Fires callbacks for the three global shortcuts. All callbacks arrive on
    the pynput listener thread — the app is responsible for hopping to the
    main thread for any UI work.

      on_ptt_start / on_ptt_stop  — push-to-talk key down / up
      on_handsfree_toggle         — hands-free key tapped on its own
      on_cancel                   — Escape pressed

    The hands-free key only toggles on a *clean tap*: if any other key is
    pressed while it is down (e.g. right-Cmd used as a real modifier in ⌘C),
    the tap is 'tainted' and ignored — otherwise every right-Cmd shortcut
    would start a recording.

    The listener is created once and never replaced (see module docstring);
    change shortcuts with rebind() and gate delivery with set_enabled().
    """

    def __init__(
        self,
        ptt_key_name: str,
        handsfree_key_name: str | None,
        on_ptt_start,
        on_ptt_stop,
        on_handsfree_toggle,
        on_cancel,
    ):
        self._ptt_key, self._hf_key = _resolve_pair(ptt_key_name, handsfree_key_name)
        self._on_ptt_start = on_ptt_start
        self._on_ptt_stop = on_ptt_stop
        self._on_handsfree_toggle = on_handsfree_toggle
        self._on_cancel = on_cancel
        self._ptt_held = False
        self._hf_down = False
        self._hf_tainted = False
        self._listener = None
        self.enabled = True

    def start(self):
        self._listener = keyboard.Listener(on_press=self._press, on_release=self._release)
        self._listener.start()

    def stop(self):
        """Shutdown only — never restart after this (see module docstring)."""
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        self._ptt_held = False
        self._hf_down = False

    def rebind(self, ptt_key_name: str, handsfree_key_name: str | None):
        """Swap the shortcut keys on the live listener. Raises ValueError (and
        changes nothing) if a name doesn't resolve or the keys collide."""
        ptt, hf = _resolve_pair(ptt_key_name, handsfree_key_name)
        self._ptt_key, self._hf_key = ptt, hf
        self._ptt_held = False
        self._hf_down = False
        self._hf_tainted = False

    def set_enabled(self, enabled: bool):
        """Gate callback delivery without touching the listener (used while the
        Settings screen captures a new shortcut key)."""
        self.enabled = enabled
        if not enabled:
            self._ptt_held = False
            self._hf_down = False

    def _press(self, key):
        if not self.enabled:
            return
        if key == self._ptt_key:
            if not self._ptt_held:
                self._ptt_held = True
                self._on_ptt_start()
        elif self._hf_key is not None and key == self._hf_key:
            if not self._hf_down:
                self._hf_down = True
                self._hf_tainted = False
        else:
            if self._hf_down:
                self._hf_tainted = True  # used as a modifier, not a tap
            if key == keyboard.Key.esc:
                self._on_cancel()

    def _release(self, key):
        if not self.enabled:
            return
        if key == self._ptt_key:
            if self._ptt_held:
                self._ptt_held = False
                self._on_ptt_stop()
        elif self._hf_key is not None and key == self._hf_key:
            if self._hf_down:
                self._hf_down = False
                if not self._hf_tainted:
                    self._on_handsfree_toggle()


class HoldToTalk:
    """Original push-to-talk-only listener, kept for API compatibility."""

    def __init__(self, key_name: str, on_start, on_stop):
        self._impl = Hotkeys(key_name, None, on_start, on_stop, lambda: None, lambda: None)

    def start(self):
        self._impl.start()

    def stop(self):
        self._impl.stop()
