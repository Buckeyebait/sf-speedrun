import threading
import time

from AppKit import NSPasteboard, NSPasteboardTypeString
from pynput.keyboard import Controller, Key

_keyboard = Controller()
# paste_text can be called from the transcription worker AND from menu actions;
# interleaving two clipboard-swap sequences would cross-paste or lose clipboard
# content, so the whole sequence is serialized.
_paste_lock = threading.Lock()


def can_post_events() -> bool:
    """True when macOS lets this process send keystrokes (Accessibility).
    Without it, the ⌘V below silently does nothing — the single most common
    'it transcribed but never pasted' cause."""
    try:
        from Quartz import CGPreflightPostEventAccess

        return bool(CGPreflightPostEventAccess())
    except Exception:
        return True  # API missing (old macOS): assume yes and let ⌘V try


def request_post_event_access() -> bool:
    """Ask macOS for Accessibility. Registers SF SpeedRun in the Privacy &
    Security → Accessibility list and shows the system prompt — macOS never
    prompts for this one on its own (unlike Microphone / Input Monitoring)."""
    try:
        from Quartz import CGRequestPostEventAccess

        return bool(CGRequestPostEventAccess())
    except Exception:
        return True


# The community-standard "this is a secret, don't record it" pasteboard type.
# Clipboard managers (Maccy, Raycast, Paste, Alfred, 1Password, …) honor it and
# skip anything carrying it — the same marker password managers use.
_CONCEALED_TYPE = "org.nspasteboard.ConcealedType"


def get_clipboard() -> str | None:
    return NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)


def set_clipboard(text: str, conceal: bool = False):
    pb = NSPasteboard.generalPasteboard()
    if conceal:
        # Declaring the concealed type alongside the string tells clipboard
        # managers not to capture the dictated text into their history — so a
        # transcript can't leak into on-disk clipboard history the app doesn't
        # control. Restoring the user's prior clipboard afterward wouldn't undo
        # such a capture, so prevention is the only real fix.
        pb.clearContents()
        pb.declareTypes_owner_([NSPasteboardTypeString, _CONCEALED_TYPE], None)
        pb.setString_forType_(text, NSPasteboardTypeString)
        pb.setString_forType_(text, _CONCEALED_TYPE)
    else:
        pb.clearContents()
        pb.setString_forType_(text, NSPasteboardTypeString)


# Deferred clipboard restore. Restoring must wait ~0.4s so the frontmost app
# reads the transcript before the clipboard is yanked back — but sleeping that
# out inline sat on the transcription worker's critical path, adding half a
# second to every dictation's felt latency. Instead the restore runs on a
# timer. State is guarded by _paste_lock:
#   _pending_restore    the user's real clipboard text awaiting restore
#   _restore_timer      the scheduled restore, cancellable by a newer paste
#   _restore_not_before earliest monotonic time a restore may run — a timer
#                       that was already mid-fire when a newer paste came in
#                       sees this and yields to the newer paste's timer
_RESTORE_DELAY = 0.45
_pending_restore: str | None = None
_restore_timer: threading.Timer | None = None
_restore_not_before = 0.0


def _do_restore():
    global _pending_restore, _restore_timer
    with _paste_lock:
        if time.monotonic() < _restore_not_before:
            return  # a newer paste rescheduled the restore — let its timer run
        if _pending_restore is not None:
            try:
                set_clipboard(_pending_restore)
            finally:
                _pending_restore = None
                _restore_timer = None


def paste_text(text: str, restore_clipboard: bool = True):
    """Put text on the clipboard, send Cmd+V to the frontmost app, and restore
    the previous text clipboard shortly after (off this thread). The dictated
    text is marked concealed so clipboard-history tools don't snapshot it.
    Non-text clipboard content (images, files) is not preserved."""
    global _pending_restore, _restore_timer, _restore_not_before
    with _paste_lock:
        if _restore_timer is not None:
            # A restore from the previous paste is still pending: the clipboard
            # currently holds OUR transcript, so the user's real clipboard is
            # _pending_restore, not what's on the pasteboard now.
            _restore_timer.cancel()
            _restore_timer = None
            previous = _pending_restore
            _pending_restore = None
        else:
            previous = get_clipboard() if restore_clipboard else None
        if not restore_clipboard:
            previous = None
        try:
            set_clipboard(text, conceal=True)
            time.sleep(0.05)  # brief settle so ⌘V lands after the pasteboard write
            with _keyboard.pressed(Key.cmd):
                _keyboard.press("v")
                _keyboard.release("v")
        finally:
            # Always schedule the restore — even if the keystroke send raised —
            # so the transcript is never left sitting on the clipboard. (When
            # restore is off the transcript intentionally stays, and it's
            # marked concealed above, so history tools still skip it.)
            if previous is not None:
                _pending_restore = previous
                _restore_not_before = time.monotonic() + _RESTORE_DELAY - 0.05
                _restore_timer = threading.Timer(_RESTORE_DELAY, _do_restore)
                _restore_timer.daemon = True
                _restore_timer.start()
