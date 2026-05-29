"""Voice Activity Detection using Silero VAD (open source, 1.7M params)."""
from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 512   # 32ms at 16kHz — Silero requires 512 or 1536


@lru_cache(maxsize=1)
def _load_vad():
    import torch
    model, utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad",
        model="silero_vad",
        force_reload=False,
        trust_repo=True,
    )
    log.info("Silero VAD loaded")
    return model, utils


class VADBuffer:
    """
    Accumulates PCM16 audio, runs Silero VAD on each chunk.
    Signals 'end of speech' after configured silence.
    """

    def __init__(
        self,
        confidence_threshold: float = 0.6,
        silence_timeout_ms: int = 700,
        sample_rate: int = SAMPLE_RATE,
    ):
        self.threshold = confidence_threshold
        self.silence_samples = int(sample_rate * silence_timeout_ms / 1000)
        self.sample_rate = sample_rate

        self._buffer: bytes = b""
        self._speech_buffer: bytes = b""
        self._silent_samples: int = 0
        self._in_speech: bool = False

    def feed(self, pcm_chunk: bytes) -> tuple[bool, bytes | None]:
        """
        Feed a PCM16 chunk. Returns (is_speech_active, complete_utterance | None).
        complete_utterance is non-None when a full speech segment has ended.
        """
        import torch

        self._buffer += pcm_chunk

        utterance: bytes | None = None
        in_speech = False

        while len(self._buffer) >= CHUNK_SAMPLES * 2:  # *2 for int16 bytes
            chunk = self._buffer[: CHUNK_SAMPLES * 2]
            self._buffer = self._buffer[CHUNK_SAMPLES * 2 :]

            audio_np = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
            audio_t = torch.from_numpy(audio_np)

            try:
                model, _ = _load_vad()
                confidence = model(audio_t, self.sample_rate).item()
            except Exception:
                confidence = 0.0

            if confidence >= self.threshold:
                self._in_speech = True
                self._silent_samples = 0
                self._speech_buffer += chunk
                in_speech = True
            elif self._in_speech:
                self._speech_buffer += chunk
                self._silent_samples += CHUNK_SAMPLES

                if self._silent_samples >= self.silence_samples:
                    # Speech ended — return the accumulated utterance
                    utterance = self._speech_buffer
                    self._speech_buffer = b""
                    self._silent_samples = 0
                    self._in_speech = False

        return in_speech or self._in_speech, utterance

    def flush(self) -> bytes | None:
        """Force-flush current buffer (e.g. on disconnect)."""
        if self._speech_buffer:
            result = self._speech_buffer
            self._speech_buffer = b""
            self._in_speech = False
            self._silent_samples = 0
            return result
        return None

    def reset(self):
        self._buffer = b""
        self._speech_buffer = b""
        self._silent_samples = 0
        self._in_speech = False
