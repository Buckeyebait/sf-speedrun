import glob
import os
import tempfile
import traceback
import wave

import numpy as np

from .recorder import TARGET_RATE


class Transcriber:
    """Thin wrapper around parakeet-mlx. Loading the model is slow (seconds);
    do it once, off the main thread, via load()."""

    def __init__(self, model_id: str, on_status=None):
        self.model_id = model_id
        self._model = None
        self._on_status = on_status or (lambda msg: None)
        # Direct in-memory transcription (see transcribe below). Flipped off
        # for the rest of the run if the internal API ever fails.
        self._array_path_ok = True

    def load(self):
        # If a previous run was quit/killed mid-transcription, its temp WAV
        # never got unlinked — sweep leftovers so "audio is never stored" holds
        # across crashes too.
        self._sweep_orphaned_audio()

        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        if self._model_is_cached():
            # Already downloaded (normal case after the first launch): never
            # contact Hugging Face to re-validate the cache. Must be set
            # before huggingface_hub (imported by parakeet_mlx) first loads.
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
        else:
            # First launch on a machine that has never fetched this model —
            # e.g. a standalone-distributed copy of the app. One real network
            # fetch (~2GB) is required; everything after this stays local.
            self._on_status("Downloading speech model — first launch only (~2GB)…")

        from parakeet_mlx import from_pretrained

        self._model = from_pretrained(self.model_id)

    def _model_is_cached(self) -> bool:
        try:
            from huggingface_hub import scan_cache_dir

            info = scan_cache_dir()
            return any(
                repo.repo_id == self.model_id and repo.size_on_disk > 0
                for repo in info.repos
            )
        except Exception:
            return False  # can't tell -> assume not cached, allow the download

    @staticmethod
    def _sweep_orphaned_audio():
        for path in glob.glob(os.path.join(tempfile.gettempdir(), "sfspeedrun-*.wav")):
            try:
                os.unlink(path)
            except OSError:
                pass

    @property
    def ready(self) -> bool:
        return self._model is not None

    def warmup(self):
        """Transcribe half a second of silence once, right after load. The
        first inference compiles Metal kernels (~2s+); doing it here means the
        user's first real dictation runs at full speed (~0.25s)."""
        if self._model is None:
            return
        try:
            self.transcribe(np.zeros(int(TARGET_RATE * 0.5), dtype=np.float32))
        except Exception:
            pass  # warmup is best-effort; real transcription will surface errors

    def transcribe(self, audio: np.ndarray) -> str:
        if self._model is None:
            raise RuntimeError("model not loaded yet")
        # Fast path: hand the in-memory audio straight to the model. The
        # library's transcribe(path) is just load_audio -> get_logmel ->
        # generate — and load_audio shells out to ffmpeg to decode a WAV we
        # would have just written from this very array (verified against
        # parakeet-mlx 0.5.2). Skipping it removes a disk write, a subprocess
        # spawn, and a redundant decode from every dictation.
        if self._array_path_ok:
            try:
                return self._transcribe_array(audio)
            except Exception:
                # Internal API moved or the model config is unexpected: log
                # once, then permanently fall back to the file path.
                traceback.print_exc()
                self._array_path_ok = False
        return self._transcribe_file(audio)

    def _transcribe_array(self, audio: np.ndarray) -> str:
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel

        if self._model.preprocessor_config.sample_rate != TARGET_RATE:
            raise RuntimeError("model sample rate != recorder rate — use file path")
        # float32, NOT bfloat16: load_audio ignores its dtype param and always
        # returns float32 — and get_logmel's view() trick reinterprets the
        # complex64 stft by the INPUT dtype, so anything but a 4-byte dtype
        # doubles the frequency bins and crashes the mel matmul (observed
        # on-device 2026-07-16: shapes (128,257) vs (514,51)).
        mel = get_logmel(mx.array(audio), self._model.preprocessor_config)
        return self._model.generate(mel)[0].text.strip()

    def _transcribe_file(self, audio: np.ndarray) -> str:
        path = self._write_wav(audio)
        try:
            result = self._model.transcribe(path)
            return result.text.strip()
        finally:
            os.unlink(path)

    @staticmethod
    def _write_wav(audio: np.ndarray) -> str:
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        # Recognizable prefix so orphaned files can be swept at next launch.
        fd, path = tempfile.mkstemp(prefix="sfspeedrun-", suffix=".wav")
        with os.fdopen(fd, "wb") as f, wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(TARGET_RATE)
            w.writeframes(pcm.tobytes())
        return path
