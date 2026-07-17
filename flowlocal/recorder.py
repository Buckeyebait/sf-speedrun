import threading

import numpy as np
import sounddevice as sd

TARGET_RATE = 16000


class Recorder:
    """Captures mono audio from the default input device; returns float32 @ 16 kHz."""

    def __init__(self):
        self._frames = []
        self._stream = None
        self._device_rate = TARGET_RATE
        self._cached_rate = None  # device sample rate from the last successful open
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if self._stream is not None:
                return
            self._frames = []
            # Record at the device's native rate; not all mics support 16 kHz
            # directly. Querying the device costs time on every keypress, so
            # reuse the last known rate and only re-query if opening fails
            # (e.g. the default input device changed to one with another rate).
            try:
                if self._cached_rate is None:
                    self._cached_rate = self._query_rate()
                self._stream = self._open_stream(self._cached_rate)
            except Exception:
                self._cached_rate = self._query_rate()
                self._stream = self._open_stream(self._cached_rate)
            self._device_rate = self._cached_rate
            self._stream.start()

    def _query_rate(self) -> int:
        return int(sd.query_devices(kind="input")["default_samplerate"])

    def _open_stream(self, rate: int) -> sd.InputStream:
        return sd.InputStream(
            samplerate=rate,
            channels=1,
            dtype="float32",
            callback=self._on_audio,
        )

    def _on_audio(self, indata, frames, time_info, status):
        self._frames.append(indata.copy())

    def stop(self) -> np.ndarray | None:
        with self._lock:
            if self._stream is None:
                return None
            self._stream.stop()
            self._stream.close()
            self._stream = None
            if not self._frames:
                return None
            audio = np.concatenate(self._frames)[:, 0]
            self._frames = []

        if self._device_rate != TARGET_RATE:
            n_out = int(len(audio) * TARGET_RATE / self._device_rate)
            x_in = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
            x_out = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
            audio = np.interp(x_out, x_in, audio).astype(np.float32)
        return audio

    def duration_of(self, audio: np.ndarray) -> float:
        return len(audio) / TARGET_RATE
