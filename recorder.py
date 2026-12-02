"""Real-time Windows microphone streaming via sounddevice and local faster-whisper engine."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Optional

import ctranslate2
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000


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
    """Streams 16 kHz mono int16 PCM microphone input into memory using PortAudio."""

    def __init__(self) -> None:
        self._stream: Optional[sd.InputStream] = None
        self._chunks: list[np.ndarray] = []
        self._sample_total = 0
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._stream is not None and self._stream.active

    def start(self) -> None:
        with self._lock:
            if self._stream is not None and self._stream.active:
                return
            self._chunks.clear()
            self._sample_total = 0

            def callback(indata: np.ndarray, frames: int, _time_info, _status) -> None:
                with self._lock:
                    self._chunks.append(indata[:, 0].copy())
                    self._sample_total += frames

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=1600,
                callback=callback,
            )
            self._stream.start()

    def sample_count(self) -> int:
        with self._lock:
            return self._sample_total

    def snapshot_audio(self) -> np.ndarray:
        with self._lock:
            if not self._chunks:
                return np.empty(0, dtype=np.float32)
            joined = np.concatenate(self._chunks)
        return joined.astype(np.float32) / 32768.0

    def stop(self) -> np.ndarray:
        with self._lock:
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        return self.snapshot_audio()


class WhisperEngine:
    """Caches faster-whisper models (auto GPU/CUDA with automatic 2-thread CPU fallback)."""

    def __init__(self) -> None:
        self._models: dict[str, WhisperModel] = {}
        self._lock = threading.Lock()
        self._force_cpu = False

    @property
    def has_cuda(self) -> bool:
        if self._force_cpu:
            return False
        try:
            return ctranslate2.get_cuda_device_count() > 0
        except Exception:
            return False

    def _device_config(self) -> tuple[str, str, int]:
        if self.has_cuda:
            return "cuda", "float16", 0
        return "cpu", "int8", 2

    def _load_model(self, model_name: str, force_cpu: bool = False) -> WhisperModel:
        device, compute_type, threads = (
            ("cpu", "int8", 2) if force_cpu else self._device_config()
        )
        kwargs: dict[str, object] = {
            "device": device,
            "compute_type": compute_type,
        }
        if threads > 0:
            kwargs["cpu_threads"] = threads
        try:
            return WhisperModel(model_name, **kwargs)
        except Exception:
            if device == "cuda":
                self._force_cpu = True
                return WhisperModel(
                    model_name, device="cpu", compute_type="int8", cpu_threads=2
                )
            raise

    def get_model(self, model_name: str) -> WhisperModel:
        with self._lock:
            model = self._models.get(model_name)
            if model is None:
                if len(self._models) >= 2:
                    oldest_key = next(iter(self._models))
                    self._models.pop(oldest_key, None)
                model = self._load_model(model_name, force_cpu=self._force_cpu)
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

        lang_arg = None if language == "auto" else language
        model = self.get_model(model_name)
        try:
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
        except Exception:
            if not self.has_cuda:
                raise
            # CUDA DLLs missing or runtime error: fall back permanently to CPU
            self._force_cpu = True
            with self._lock:
                self._models.pop(model_name, None)
            model = self.get_model(model_name)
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
