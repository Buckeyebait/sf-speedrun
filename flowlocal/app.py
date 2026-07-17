"""SF SpeedRun — menu-bar dictation service and application state machine.

Threading model (unchanged from the working prototype, and load-bearing):
  - MLX's Metal GPU stream is thread-local: the model is loaded AND every
    transcription runs on one persistent worker thread, fed by a queue.
    The queue also serializes jobs — no simultaneous transcriptions.
  - Hotkey callbacks arrive on the pynput listener thread.
  - Every AppKit change (icons, menu titles, windows) hops to the main
    thread via on_main().

Visible states: loading | ready | recording | transcribing | paused | error.
"""
import queue
import threading
import time
import traceback

import rumps
from AppKit import NSSound
from Foundation import NSOperationQueue

from . import corrections, paths, stats
from .cleanup import Cleaner
from .hotkey import Hotkeys
from .paste import can_post_events, paste_text, request_post_event_access, set_clipboard
from .recorder import TARGET_RATE, Recorder
from .settings import Settings
from .store import DictionaryValidationError, Store
from .transcriber import Transcriber

APP_NAME = paths.APP_NAME

ICONS = {
    "loading": "⏳",
    "ready": "🎤",
    "recording": "🔴",
    "transcribing": "✍️",
    "paused": "💤",
    "error": "⚠️",
}

MODE_PUSH = "push_to_talk"
MODE_HANDSFREE = "hands_free"


def on_main(fn):
    """AppKit UI updates must happen on the main thread."""
    NSOperationQueue.mainQueue().addOperationWithBlock_(fn)


class SFSpeedRunApp(rumps.App):
    def __init__(self):
        super().__init__(APP_NAME, title=ICONS["loading"], quit_button=f"Quit {APP_NAME}")
        self.settings = Settings()
        self.store = self._open_store()
        self._import_legacy_dictionary()

        self.cleaner = self._build_cleaner()
        self.recorder = Recorder()
        self.transcriber = Transcriber(self.settings["model"], on_status=self._set_status)

        # Pipeline state: loading | ready | recording | transcribing.
        # 'paused' and 'error' are flags layered on top for the visible state.
        self._state = "loading"
        self._state_lock = threading.Lock()
        self._paused = False
        self._error_message = ""
        self._load_failed = False
        self._active_mode = MODE_PUSH
        self._last_text = ""
        # Auto-stop for forgotten recordings: each recording gets a generation
        # number; the max-duration timer only stops ITS OWN generation.
        self._rec_gen = 0
        self._max_timer = None

        self._jobs = queue.Queue()
        self._window = None  # created lazily, main thread only
        self._suggest_panel = None  # created lazily, main thread only
        self._suggest_timers = []
        self._suggest_done_text = None  # pasted text already offered a suggestion

        self.status_item = rumps.MenuItem("Loading speech model…")
        self.open_item = rumps.MenuItem(f"Open {APP_NAME}", callback=self._menu_open)
        # No callback = greyed out. Hands-free and Paste Last start disabled
        # (model still loading, nothing dictated); _refresh_state_ui enables
        # them once they'd actually do something.
        self.handsfree_item = rumps.MenuItem("Start Hands-Free Dictation")
        self.paste_item = rumps.MenuItem("Paste Last Transcript")
        self.pause_item = rumps.MenuItem("Pause", callback=self._menu_pause)
        self.settings_item = rumps.MenuItem("Settings…", callback=self._menu_settings)
        self.menu = [
            self.status_item,
            None,
            self.open_item,
            self.handsfree_item,
            self.paste_item,
            self.pause_item,
            self.settings_item,
            None,
        ]

        self.hotkeys = None
        err = self.reload_hotkeys()
        if err:
            # Bad saved shortcut must not brick the app — surface it and run on.
            self._error_message = err
            self._set_status(f"Shortcut error: {err}")

        threading.Thread(target=self._worker_loop, daemon=True, name="sfspeedrun-worker").start()

        # Opening the .app should open the dashboard; the run loop isn't live
        # during __init__, so a one-shot timer does it right after startup.
        self._startup_timer = rumps.Timer(self._on_startup, 0.4)
        self._startup_timer.start()

    # -- construction helpers --------------------------------------------------

    def _open_store(self):
        try:
            return Store(paths.db_path())
        except Exception:
            traceback.print_exc()
            return None  # dictation still works without history

    def _import_legacy_dictionary(self):
        """One-time import of the legacy dictionary.json; SQLite is canonical after."""
        if self.store is None:
            return
        try:
            if self.store.get_meta("dictionary_imported") != "1":
                self.store.import_dictionary_json(paths.legacy_dictionary_path())
                self.store.set_meta("dictionary_imported", "1")
        except Exception:
            traceback.print_exc()

    def _build_cleaner(self) -> Cleaner:
        dictionary = {}
        if self.store is not None:
            try:
                dictionary = self.store.dictionary_as_dict()
            except Exception:
                traceback.print_exc()
        return Cleaner(self.settings.active_fillers, dictionary)

    # -- public surface used by the dashboard UI -------------------------------

    def rebuild_cleaner(self):
        """Called after dictionary or filler settings change. Swapping the
        reference is atomic, so the worker thread picks it up next job."""
        self.cleaner = self._build_cleaner()

    def reload_hotkeys(self) -> str | None:
        """Apply the shortcut settings to the global listener. The listener is
        created exactly once and then rebound in place — creating a second
        pynput Listener runs TSM calls on a fresh background thread, which
        SIGTRAPs on macOS 26 (see hotkey.py). Returns an error message if a
        shortcut cannot be resolved."""
        ptt = self.settings["hotkey"]
        handsfree = self.settings["handsfree_hotkey"] or None
        if self.hotkeys is None:
            try:
                self.hotkeys = Hotkeys(
                    ptt,
                    handsfree,
                    self._ptt_start,
                    self._ptt_stop,
                    self._handsfree_toggle,
                    self._cancel_recording,
                )
            except ValueError as e:
                return str(e)
            self.hotkeys.start()
            return None
        try:
            self.hotkeys.rebind(ptt, handsfree)
        except ValueError as e:
            return str(e)
        # Rebinding resets the held flag: if a PTT recording was mid-hold, its
        # key release would be dropped — finish that recording now.
        self._ptt_stop()
        return None

    def set_hotkeys_enabled(self, enabled: bool):
        """Settings uses this to mute global shortcuts while capturing a key."""
        if self.hotkeys is not None:
            self.hotkeys.set_enabled(enabled)

    def visible_state(self) -> str:
        with self._state_lock:
            state = self._state
        if state == "loading":
            return "error" if self._load_failed else "loading"
        if self._error_message and state == "ready":
            return "error"
        if self._paused and state == "ready":
            return "paused"
        return state if state != "ready" else "ready"

    def shortcut_summary(self) -> str:
        hf = self.settings["handsfree_hotkey"]
        s = f"Hold {self.settings['hotkey']} to talk"
        if hf:
            s += f" · tap {hf} for hands-free"
        return s

    def handsfree_active(self) -> bool:
        with self._state_lock:
            return self._state == "recording" and self._active_mode == MODE_HANDSFREE

    def toggle_handsfree(self):
        self._handsfree_toggle()

    def notify_history_changed(self):
        """UI deleted history entries — nothing to do beyond refresh, which the
        UI does itself; hook kept so the app could react later."""

    # -- worker thread: owns the model, loads it, runs all transcriptions ------

    def _worker_loop(self):
        try:
            self.transcriber.load()
            self._set_status("Warming up…")
            self.transcriber.warmup()  # pre-compile Metal kernels: first real
            # dictation then transcribes in ~0.25s instead of ~2.5s
        except Exception:
            traceback.print_exc()
            self._load_failed = True
            self._refresh_state_ui()
            self._set_status(f"Model failed to load — see ~/Library/Logs/{APP_NAME}.log")
            return
        with self._state_lock:
            self._state = "ready"
        self._refresh_state_ui()
        self._set_status(f"Ready — {self.shortcut_summary()}")

        while True:
            audio, mode = self._jobs.get()
            self._process(audio, mode)

    # -- dictation flow ---------------------------------------------------------

    def _ptt_start(self):
        self._begin_recording(MODE_PUSH)

    def _ptt_stop(self):
        # Ignore PTT release unless a push-to-talk recording is active —
        # otherwise tapping the PTT key would cut a hands-free session short.
        with self._state_lock:
            if self._state != "recording" or self._active_mode != MODE_PUSH:
                return
        self._finish_recording()

    def _handsfree_toggle(self):
        with self._state_lock:
            state, mode = self._state, self._active_mode
        if state == "recording":
            if mode == MODE_HANDSFREE:
                self._finish_recording()
            return  # PTT recording in progress — don't hijack it
        self._begin_recording(MODE_HANDSFREE)

    def _begin_recording(self, mode: str):
        with self._state_lock:
            # "transcribing" is allowed: the recorder and the GPU worker are
            # independent, and the jobs queue serializes transcriptions — so the
            # user can start dictating sentence B while sentence A is still
            # processing. Only an active recording (or pause/loading) blocks.
            if self._paused or self._state not in ("ready", "transcribing"):
                return
            self._state = "recording"
            self._active_mode = mode
            self._rec_gen += 1
            gen = self._rec_gen
        self._error_message = ""  # a new attempt clears the error badge
        try:
            self.recorder.start()
        except Exception:
            traceback.print_exc()
            with self._state_lock:
                self._state = "ready"
            self._error_message = "Microphone unavailable — check the Microphone permission"
            self._refresh_state_ui()
            self._play("Basso")
            return
        max_seconds = float(self.settings.get("max_seconds", 0) or 0)
        if max_seconds > 0:
            self._max_timer = threading.Timer(max_seconds, self._auto_stop, args=(gen,))
            self._max_timer.daemon = True
            self._max_timer.start()
        self._refresh_state_ui()
        self._play("Pop")

    def _auto_stop(self, gen: int):
        """Max recording length reached — finish (and transcribe) what we have.
        The generation check inside _finish_recording guarantees this can only
        ever stop the recording that armed this timer."""
        if self._finish_recording(expected_gen=gen):
            self._set_status("Max recording length reached — transcribing")

    def _finish_recording(self, expected_gen: int | None = None) -> bool:
        with self._state_lock:
            if self._state != "recording":
                return False
            if expected_gen is not None and self._rec_gen != expected_gen:
                return False
            self._state = "transcribing"
            mode = self._active_mode
        if self._max_timer is not None:
            self._max_timer.cancel()
        audio = self.recorder.stop()
        self._refresh_state_ui()
        self._jobs.put((audio, mode))  # handed to the worker thread that owns the GPU
        return True

    def _cancel_recording(self):
        """Escape: discard the current recording — no insert, no history."""
        with self._state_lock:
            if self._state != "recording":
                return
            self._state = "ready"
        if self._max_timer is not None:
            self._max_timer.cancel()
        self.recorder.stop()  # discard audio
        self._refresh_state_ui()
        self._set_status("Recording cancelled")

    def _process(self, audio, mode: str):
        try:
            if audio is None or not stats.qualifies(
                len(audio), self.settings["min_seconds"], TARGET_RATE
            ):
                return  # too short / empty: never counts toward statistics
            recording_seconds = len(audio) / TARGET_RATE
            started = time.monotonic()
            text = self.cleaner.clean(self.transcriber.transcribe(audio))
            processing_seconds = time.monotonic() - started
            if not text:
                return
            self._last_text = text
            if can_post_events():
                paste_text(text, self.settings["restore_clipboard"])
            else:
                # No Accessibility: ⌘V would silently do nothing. Leave the
                # text on the clipboard and say so instead of failing quietly.
                set_clipboard(text)
                self._set_status(
                    "Copied — press ⌘V. Grant Accessibility to paste automatically."
                )
            self._record_dictation(text, recording_seconds, processing_seconds, mode)
            if self.settings.get("suggest_corrections", True):
                self._schedule_correction_check(text)
        except Exception:
            traceback.print_exc()
            self._error_message = "Dictation failed — see the log for details"
            self._play("Basso")
        finally:
            with self._state_lock:
                # Only reset if no new recording started while we transcribed
                # (finishing job A must not clobber recording B's state) and no
                # further job is already queued behind this one.
                if self._state == "transcribing" and self._jobs.empty():
                    self._state = "ready"
            self._refresh_state_ui()

    def _record_dictation(self, text, recording_seconds, processing_seconds, mode):
        if self.store is None or not self.settings["save_history"]:
            return
        try:
            words = stats.word_count(text)
            self.store.add_dictation(
                transcript=text,
                word_count=words,
                recording_seconds=recording_seconds,
                wpm=stats.dictation_wpm(words, recording_seconds),
                processing_seconds=processing_seconds,
                mode=mode,
            )
        except Exception:
            traceback.print_exc()  # a broken DB must never break dictation
            return
        on_main(self._refresh_window_data)

    # -- correction -> dictionary suggestions -------------------------------------

    # Two passes so an edit made ANY time within ~12s of the paste is caught:
    # the 5s check gets fast corrections onto the screen quickly, the 12s check
    # picks up slower ones the first pass ran too early to see.
    CORRECTION_CHECK_DELAYS = (5.0, 12.0)

    def _schedule_correction_check(self, pasted_text: str):
        """Shortly after pasting, re-read the focused field: if the user fixed
        one word/phrase, offer to add it to the dictionary."""

        def arm():
            for t in self._suggest_timers:
                t.stop()
            self._suggest_timers = []
            self._suggest_done_text = None

            def fire(timer, text=pasted_text):
                timer.stop()
                if self._suggest_done_text == text:
                    return  # already offered for this dictation — don't re-nag
                threading.Thread(
                    target=self._correction_check, args=(text,), daemon=True
                ).start()

            for delay in self.CORRECTION_CHECK_DELAYS:
                t = rumps.Timer(fire, delay)
                t.start()
                self._suggest_timers.append(t)

        on_main(arm)

    def _correction_check(self, pasted_text: str):
        try:
            current = corrections.focused_text()
            if not current:
                return  # focus moved, field not readable, or permission missing
            suggestion = corrections.find_correction(pasted_text, current)
            if suggestion is None:
                return
            heard, replacement = suggestion
            if self.store is not None:
                existing = {k.casefold() for k in self.store.dictionary_as_dict()}
                if heard.casefold() in existing:
                    return
            def mark_and_show():
                # Written on the main thread, where the timers read it — the
                # later pass must not re-show this dictation's suggestion.
                self._suggest_done_text = pasted_text
                self._show_suggestion(heard, replacement)

            on_main(mark_and_show)
        except Exception:
            traceback.print_exc()  # suggestions must never break dictation

    def _show_suggestion(self, heard: str, replacement: str):
        try:
            if self._suggest_panel is None:
                from .ui.suggest import SuggestionPanel

                self._suggest_panel = SuggestionPanel(self._add_suggested_entry)
            self._suggest_panel.show(heard, replacement)
        except Exception:
            traceback.print_exc()

    def _add_suggested_entry(self, heard: str, replacement: str):
        if self.store is None:
            return
        try:
            self.store.add_entry(heard, replacement)
        except DictionaryValidationError:
            # Its message embeds the dictated phrase — never let that reach the
            # plaintext log. A duplicate/invalid suggestion is a no-op anyway.
            return
        except Exception:
            traceback.print_exc()
            return
        self.rebuild_cleaner()
        self._set_status(f"Dictionary: “{heard}” → “{replacement}”")
        self._refresh_window_data()

    # -- menu actions -----------------------------------------------------------

    def _menu_open(self, _):
        self._show_window("dashboard")

    def _menu_settings(self, _):
        self._show_window("settings")

    def _menu_handsfree(self, _):
        self.toggle_handsfree()

    def _menu_paste_last(self, _):
        if not self._last_text:
            return

        def do_paste(text=self._last_text):
            try:
                paste_text(text, self.settings["restore_clipboard"])
            except Exception:
                traceback.print_exc()

        # Off the main thread: paste_text sleeps ~0.55s, which would freeze the
        # UI; paste.py's internal lock serializes it against the worker's paste.
        threading.Thread(target=do_paste, daemon=True).start()

    def _menu_pause(self, sender):
        self._paused = not self._paused
        sender.title = "Resume" if self._paused else "Pause"
        self._refresh_state_ui()

    def copy_text(self, text: str):
        try:
            set_clipboard(text)
        except Exception:
            traceback.print_exc()

    # -- window -----------------------------------------------------------------

    def _on_startup(self, timer):
        timer.stop()
        self._show_window("dashboard")
        # macOS never prompts for Accessibility on its own — request it so
        # SF SpeedRun appears in Privacy & Security → Accessibility. Without
        # it, transcription works but auto-paste (⌘V) silently doesn't.
        if not can_post_events():
            request_post_event_access()
            self._set_status(
                "Enable SF SpeedRun under Privacy & Security → Accessibility for auto-paste"
            )

    def _show_window(self, section: str):
        def open_it():
            try:
                if self._window is None:
                    from .ui.window import MainWindowController

                    self._window = MainWindowController(self)
                self._window.show(section)
            except Exception:
                traceback.print_exc()  # a UI failure must not stop dictation

        on_main(open_it)

    def _refresh_window_data(self):
        if self._window is not None:
            self._window.refresh_data()

    # -- state / UI helpers -------------------------------------------------------

    def _refresh_state_ui(self):
        state = self.visible_state()
        with self._state_lock:
            pipeline_state, active_mode = self._state, self._active_mode
        # Hands-free is actionable when a toggle would do something: start a
        # recording (ready/transcribing, not paused) or stop its own session.
        handsfree_enabled = (
            not self._paused and pipeline_state in ("ready", "transcribing")
        ) or (pipeline_state == "recording" and active_mode == MODE_HANDSFREE)
        paste_enabled = bool(self._last_text)

        def apply():
            self.title = ICONS[state]
            self.handsfree_item.set_callback(
                self._menu_handsfree if handsfree_enabled else None
            )
            self.paste_item.set_callback(
                self._menu_paste_last if paste_enabled else None
            )
            self.handsfree_item.title = (
                "Stop Hands-Free Dictation" if self.handsfree_active()
                else "Start Hands-Free Dictation"
            )
            if state == "ready":
                self.status_item.title = f"Ready — {self.shortcut_summary()}"
            elif state == "recording":
                self.status_item.title = "Recording… (Esc cancels)"
            elif state == "transcribing":
                self.status_item.title = "Transcribing…"
            elif state == "paused":
                self.status_item.title = "Paused"
            elif state == "error":
                self.status_item.title = self._error_message or "Something went wrong"
            if self._window is not None:
                self._window.refresh_status(state)

        on_main(apply)

    def _set_status(self, value):
        on_main(lambda: setattr(self.status_item, "title", value))

    def _play(self, name):
        if self.settings["sounds"]:
            sound = NSSound.soundNamed_(name)
            if sound:
                sound.play()


# Backwards-compatible alias (old scripts imported FlowLocalApp).
FlowLocalApp = SFSpeedRunApp
