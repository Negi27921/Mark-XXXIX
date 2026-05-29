"""
Mark-XXXIX — JARVIS Voice AI Backend
=====================================
FastAPI WebSocket server.

Protocol (binary + JSON):
  Browser → Server:
    Binary frames: raw PCM16, 16kHz mono chunks (any size)
    JSON frames:   {"type": "start"}  — begin session
                   {"type": "stop"}   — flush and end utterance
                   {"type": "config", "voice": "...", "api_url": "..."}

  Server → Browser:
    {"type": "state",      "state": "idle|listening|processing|speaking"}
    {"type": "transcript", "text": "...", "final": true|false}
    {"type": "response",   "text": "...", "nav": "page"|null}
    {"type": "audio",      "data": "<base64 mp3>", "chunk": 0, "final": false}
    {"type": "error",      "message": "..."}
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from agent.graph import ask_jarvis
from settings import get_settings
from voice.stt import transcribe_pcm_async
from voice.tts import synthesize_chunked, split_for_tts
from voice.vad import VADBuffer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
log = logging.getLogger("jarvis")

app = FastAPI(title="Mark-XXXIX JARVIS", version="1.0.0")
settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health ─────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "operational", "system": "Mark-XXXIX", "codename": "JARVIS"}


@app.get("/voices")
async def list_voices():
    """List available edge-tts voices."""
    import edge_tts
    voices = await edge_tts.list_voices()
    return [
        {"name": v["ShortName"], "locale": v["Locale"], "gender": v["Gender"]}
        for v in voices
        if v["Locale"].startswith("en")
    ]


# ── WebSocket session ──────────────────────────────────────────────────────────

class JarvisSession:
    """One WebSocket connection = one JARVIS session."""

    def __init__(self, ws: WebSocket, session_id: str):
        self.ws = ws
        self.sid = session_id
        self.history: list[dict] = []
        self.vad = VADBuffer(
            confidence_threshold=settings.vad_confidence,
            silence_timeout_ms=settings.silence_timeout_ms,
        )
        self._processing = False

    async def send(self, payload: dict):
        await self.ws.send_text(json.dumps(payload))

    async def set_state(self, state: str):
        await self.send({"type": "state", "state": state})

    async def handle_utterance(self, pcm_bytes: bytes):
        if self._processing:
            return
        self._processing = True
        try:
            await self.set_state("processing")

            # STT
            transcript = await transcribe_pcm_async(
                pcm_bytes,
                model_name=settings.whisper_model,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
            )

            if not transcript:
                await self.set_state("idle")
                return

            log.info("[%s] STT: %r", self.sid[:8], transcript)
            await self.send({"type": "transcript", "text": transcript, "final": True})

            # LangGraph
            response_text, nav_action = await ask_jarvis(transcript, self.history)
            log.info("[%s] Response: %r (nav=%s)", self.sid[:8], response_text[:80], nav_action)

            # Update history
            self.history.append({"role": "user", "content": transcript})
            self.history.append({"role": "assistant", "content": response_text})
            if len(self.history) > 20:
                self.history = self.history[-20:]

            await self.send({"type": "response", "text": response_text, "nav": nav_action})
            await self.set_state("speaking")

            # TTS streaming — split into sentences for low latency
            sentences = split_for_tts(response_text)
            chunk_idx = 0
            total_chunks = len(sentences)

            for i, sentence in enumerate(sentences):
                async for audio_chunk in synthesize_chunked(
                    sentence,
                    voice=settings.tts_voice,
                    rate=settings.tts_rate,
                    pitch=settings.tts_pitch,
                ):
                    await self.send({
                        "type": "audio",
                        "data": base64.b64encode(audio_chunk).decode(),
                        "chunk": chunk_idx,
                        "final": (i == total_chunks - 1),
                    })
                    chunk_idx += 1

            await self.set_state("idle")

        except Exception as e:
            log.exception("[%s] Error processing utterance: %s", self.sid[:8], e)
            await self.send({"type": "error", "message": str(e)})
            await self.set_state("idle")
        finally:
            self._processing = False

    async def run(self):
        await self.set_state("idle")
        await self.send({
            "type": "greeting",
            "text": f"Good day, sir. {settings.jarvis_name} online. How may I assist?",
            "version": settings.jarvis_version,
        })

        try:
            while True:
                msg = await self.ws.receive()

                if msg["type"] == "websocket.disconnect":
                    break

                # Binary audio frame
                if msg.get("bytes"):
                    pcm_chunk = msg["bytes"]
                    is_active, utterance = self.vad.feed(pcm_chunk)

                    if not is_active and not self._processing:
                        await self.set_state("idle")
                    elif is_active and not self._processing:
                        await self.set_state("listening")

                    if utterance:
                        asyncio.create_task(self.handle_utterance(utterance))

                # JSON control frames
                elif msg.get("text"):
                    data: dict = json.loads(msg["text"])

                    if data.get("type") == "stop":
                        # Force-flush VAD
                        utterance = self.vad.flush()
                        if utterance:
                            asyncio.create_task(self.handle_utterance(utterance))

                    elif data.get("type") == "text":
                        # Text-only mode (no mic): treat as direct query
                        text = data.get("text", "").strip()
                        if text:
                            await self.send({"type": "transcript", "text": text, "final": True})
                            pcm_dummy = b"\x00" * 0  # skip STT
                            asyncio.create_task(self._handle_text_query(text))

                    elif data.get("type") == "config":
                        # Runtime config override
                        if "voice" in data:
                            settings.tts_voice = data["voice"]

        except WebSocketDisconnect:
            log.info("[%s] Client disconnected", self.sid[:8])
        except Exception as e:
            log.exception("[%s] Session error: %s", self.sid[:8], e)

    async def _handle_text_query(self, text: str):
        """Handle text-only query (no STT needed)."""
        if self._processing:
            return
        self._processing = True
        try:
            await self.set_state("processing")

            response_text, nav_action = await ask_jarvis(text, self.history)

            self.history.append({"role": "user", "content": text})
            self.history.append({"role": "assistant", "content": response_text})
            if len(self.history) > 20:
                self.history = self.history[-20:]

            await self.send({"type": "response", "text": response_text, "nav": nav_action})
            await self.set_state("speaking")

            for sentence in split_for_tts(response_text):
                async for audio_chunk in synthesize_chunked(
                    sentence, voice=settings.tts_voice,
                    rate=settings.tts_rate, pitch=settings.tts_pitch,
                ):
                    await self.send({
                        "type": "audio",
                        "data": base64.b64encode(audio_chunk).decode(),
                        "chunk": 0,
                        "final": False,
                    })

            await self.set_state("idle")
        except Exception as e:
            log.exception("Text query error: %s", e)
            await self.send({"type": "error", "message": str(e)})
            await self.set_state("idle")
        finally:
            self._processing = False


@app.websocket("/ws")
async def jarvis_ws(ws: WebSocket):
    await ws.accept()
    session = JarvisSession(ws, str(uuid.uuid4()))
    log.info("New session: %s from %s", session.sid[:8], ws.client)
    await session.run()


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        reload=False,
    )
