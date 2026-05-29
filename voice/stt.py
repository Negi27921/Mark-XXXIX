"""Speech-to-Text using faster-whisper (open source, no API key)."""
from __future__ import annotations

import logging
import wave
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _load_model(model_name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    log.info("Loading Whisper model: %s on %s (%s)", model_name, device, compute_type)
    return WhisperModel(model_name, device=device, compute_type=compute_type)


def transcribe_pcm(
    pcm_bytes: bytes,
    *,
    sample_rate: int = 16000,
    model_name: str = "base.en",
    device: str = "cpu",
    compute_type: str = "int8",
) -> Optional[str]:
    """
    Transcribe raw PCM16 audio bytes.
    Returns the transcript string, or None if silent/empty.
    """
    if not pcm_bytes or len(pcm_bytes) < 1024:
        return None

    model = _load_model(model_name, device, compute_type)

    # PCM16 → float32 numpy array
    audio_np = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

    if audio_np.max() < 0.01:  # essentially silent
        return None

    # Write to in-memory WAV for faster-whisper
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    buf.seek(0)

    segments, info = model.transcribe(
        buf,
        language="en",
        beam_size=3,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
    )

    text = " ".join(s.text.strip() for s in segments).strip()
    log.debug("STT (%.2fs): %r", info.duration, text)
    return text if text else None


async def transcribe_pcm_async(pcm_bytes: bytes, **kwargs) -> Optional[str]:
    """Async wrapper — runs in thread pool to avoid blocking event loop."""
    import asyncio
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: transcribe_pcm(pcm_bytes, **kwargs))
