"""Mark-XXXIX — JARVIS config."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── Identity ─────────────────────────────────────────────────────────────
    jarvis_name: str = "JARVIS"
    jarvis_version: str = "Mark-XXXIX"

    # ── One Piece API ─────────────────────────────────────────────────────────
    one_piece_api_url: str = "https://onepiece-labs.vercel.app"

    # ── LLM ──────────────────────────────────────────────────────────────────
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # ── STT ───────────────────────────────────────────────────────────────────
    # faster-whisper: tiny.en | base.en | small.en | medium.en | large-v3-turbo
    whisper_model: str = "base.en"
    whisper_device: str = "cpu"          # cpu | cuda
    whisper_compute_type: str = "int8"   # int8 | float16 | float32

    # ── TTS ───────────────────────────────────────────────────────────────────
    # edge-tts: https://github.com/rany2/edge-tts (free, neural, 400+ voices)
    tts_voice: str = "en-GB-RyanNeural"   # British English — closest to JARVIS
    tts_rate: str = "+0%"
    tts_volume: str = "+0%"
    tts_pitch: str = "-5Hz"

    # ── Server ────────────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8765
    cors_origins: list[str] = ["*"]
    log_level: str = "info"

    # ── VAD ───────────────────────────────────────────────────────────────────
    vad_confidence: float = 0.6
    silence_timeout_ms: int = 700        # ms of silence before STT fires

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
