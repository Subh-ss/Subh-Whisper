"""Real-time audio streaming via PipeWire/ALSA and local faster-whisper engine."""

from __future__ import annotations

import shutil
import signal
import subprocess
import threading
from dataclasses import dataclass
from typing import Optional

import numpy as np
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2


@dataclass
class TranscriptionSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptionResult:
    text: str
    segments: list[TranscriptionSegment]
    language: str
    probability: float


class AudioRecorder:
    """Streams microphone input at 16 kHz mono s16 PCM into an in-memory buffer."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._pcm_buf = bytearray()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def start(self) -> None:
        """Start streaming microphone audio into memory."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return

            if shutil.which("pw-record"):
                cmd = [
                    "pw-record",
                    "--raw",
                    f"--rate={SAMPLE_RATE}",
                    "--channels=1",
                    "--format=s16",
                    "-",
                ]
            elif shutil.which("arecord"):
                cmd = [
                    "arecord",
                    "-t",
                    "raw",
                    "-f",
                    "S16_LE",
                    "-r",
                    str(SAMPLE_RATE),
                    "-c",
                    "1",
                    "-",
                ]
            else:
                raise RuntimeError("Neither pw-record nor arecord is installed.")

            self._pcm_buf.clear()
            self._stop_event.clear()
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self._reader_thread = threading.Thread(
                target=self._read_loop, args=(self._proc,), daemon=True
            )
            self._reader_thread.start()

    def _read_loop(self, proc: subprocess.Popen[bytes]) -> None:
        assert proc.stdout is not None
        while not self._stop_event.is_set():
            chunk = proc.stdout.read(3200)  # ~100 ms chunks
            if not chunk:
                break
            with self._lock:
                self._pcm_buf.extend(chunk)

    def snapshot_audio(self) -> np.ndarray:
        """Return a float32 copy of all PCM audio recorded so far."""
        with self._lock:
            usable = len(self._pcm_buf) - (len(self._pcm_buf) % BYTES_PER_SAMPLE)
            if usable <= 0:
                return np.empty(0, dtype=np.float32)
            raw = bytes(self._pcm_buf[:usable])
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    def sample_count(self) -> int:
        with self._lock:
            return len(self._pcm_buf) // BYTES_PER_SAMPLE

    def stop(self) -> np.ndarray:
        """Stop streaming and return the full captured float32 audio array."""
        with self._lock:
            proc = self._proc
            reader = self._reader_thread
            self._proc = None
            self._reader_thread = None

        self._stop_event.set()
        if proc is not None and proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.0)
        if proc is not None and proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        if reader is not None:
            reader.join(timeout=1.0)

        return self.snapshot_audio()


class WhisperEngine:
    """Caches faster-whisper models on CPU and runs local transcription."""

    def __init__(self) -> None:
        self._models: dict[str, WhisperModel] = {}
        self._lock = threading.Lock()

    def get_model(self, model_name: str) -> WhisperModel:
        with self._lock:
            model = self._models.get(model_name)
            if model is None:
                # Keep at most 2 models (e.g., fast live model + final accuracy model)
                if len(self._models) >= 2:
                    oldest_key = next(iter(self._models))
                    self._models.pop(oldest_key, None)
                model = WhisperModel(
                    model_name,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=2,
                )
                self._models[model_name] = model
            return model

    def transcribe_array(
        self,
        audio: np.ndarray,
        model_name: str,
        language: str,
        beam_size: int = 5,
    ) -> TranscriptionResult:
        """Transcribe a 16 kHz float32 mono numpy array."""
        if audio.size < SAMPLE_RATE // 4:
            return TranscriptionResult(
                text="",
                segments=[],
                language=language if language != "auto" else "",
                probability=0.0,
            )

        model = self.get_model(model_name)
        lang_arg = None if language == "auto" else language
        raw_segments, info = model.transcribe(
            audio,
            language=lang_arg,
            beam_size=beam_size,
            vad_filter=True,
        )
        segments = [
            TranscriptionSegment(start=float(s.start), end=float(s.end), text=s.text.strip())
            for s in raw_segments
            if s.text.strip()
        ]
        text = " ".join(s.text for s in segments).strip()
        detected_lang = info.language or (language if language != "auto" else "unknown")
        prob = float(getattr(info, "language_probability", 0.0) or 0.0)
        return TranscriptionResult(
            text=text,
            segments=segments,
            language=detected_lang,
            probability=prob,
        )
