"""Text-to-Speech using edge-tts (free, neural, 400+ voices — no API key needed)."""
from __future__ import annotations

import asyncio
import logging
from io import BytesIO

log = logging.getLogger(__name__)

# JARVIS voices (ordered by preference):
# en-GB-RyanNeural   — British male, authoritative, closest to JARVIS
# en-GB-ThomasNeural — British male, warm
# en-US-GuyNeural    — US male, confident
# en-IN-PrabhatNeural — Indian English male (great for BSE/NSE context)
JARVIS_VOICE = "en-GB-RyanNeural"


async def synthesize(
    text: str,
    voice: str = JARVIS_VOICE,
    rate: str = "+0%",
    pitch: str = "-5Hz",
) -> bytes:
    """
    Synthesize speech using edge-tts. Returns MP3 bytes.
    edge-tts uses Microsoft's neural TTS backend — completely free, no key required.
    """
    import edge_tts

    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    buf = BytesIO()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])

    audio_bytes = buf.getvalue()
    log.debug("TTS synthesized %d bytes for %d chars", len(audio_bytes), len(text))
    return audio_bytes


async def synthesize_chunked(text: str, **kwargs):
    """Async generator that yields MP3 chunks as they arrive (lower latency)."""
    import edge_tts

    voice = kwargs.get("voice", JARVIS_VOICE)
    rate = kwargs.get("rate", "+0%")
    pitch = kwargs.get("pitch", "-5Hz")

    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    async for chunk in communicate.stream():
        if chunk["type"] == "audio" and chunk["data"]:
            yield chunk["data"]


def split_for_tts(text: str, max_chars: int = 200) -> list[str]:
    """
    Split long text at sentence boundaries for lower-latency streaming.
    Each chunk is synthesized independently for faster first-audio delivery.
    """
    import re
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    chunks: list[str] = []
    current = ""

    for s in sentences:
        if len(current) + len(s) + 1 <= max_chars:
            current = (current + " " + s).strip()
        else:
            if current:
                chunks.append(current)
            current = s

    if current:
        chunks.append(current)

    return chunks or [text]
