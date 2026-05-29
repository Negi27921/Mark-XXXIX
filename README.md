# Mark-XXXIX — JARVIS

> Voice AI backend for the One Piece Quant dashboard. Real-time voice intelligence for Indian equity markets.

## Architecture

```
Browser Mic
    │ PCM16 binary stream
    ▼
WebSocket /ws  ←─────────────────────────── FastAPI (this service)
    │
    ▼
Silero VAD           ← Open source, 1.7M params, CPU-only
    │ full utterance
    ▼
faster-whisper STT   ← Open source Whisper, base.en model
    │ transcript
    ▼
LangGraph Agent      ← Gemini Flash 2.0 + ReAct + tools
    │ ├─ get_market_overview()     → calls One Piece /api/market/*
    │ ├─ screen_stocks()           → calls One Piece /api/screener/*
    │ ├─ get_portfolio_status()    → calls One Piece /api/portfolio/*
    │ ├─ get_risk_status()         → calls One Piece /api/risk/*
    │ ├─ get_stock_quote()         → calls One Piece /api/market/quote
    │ └─ get_latest_earnings()     → calls One Piece /api/earnings/*
    │ response text + [NAV:page]
    ▼
edge-tts TTS         ← Microsoft Neural TTS, free, en-GB-RyanNeural
    │ MP3 chunks (streaming)
    ▼
Browser Speaker
```

## Quick Start

```bash
git clone https://github.com/Negi27921/Mark-XXXIX.git
cd Mark-XXXIX
cp .env.example .env   # fill in GEMINI_API_KEY
pip install -r requirements.txt
python main.py
# → WebSocket available at ws://localhost:8765/ws
```

## Environment Variables

| Variable | Required | Default | Notes |
|----------|----------|---------|-------|
| `GEMINI_API_KEY` | Yes* | — | Google Gemini Flash |
| `GROQ_API_KEY` | Yes* | — | Groq Llama 3.3 70B (fallback) |
| `ONE_PIECE_API_URL` | No | `https://onepiece-labs.vercel.app` | One Piece API base |
| `WHISPER_MODEL` | No | `base.en` | `tiny.en` \| `base.en` \| `small.en` \| `large-v3-turbo` |
| `TTS_VOICE` | No | `en-GB-RyanNeural` | Any edge-tts voice |
| `PORT` | No | `8765` | Server port |

\* At least one LLM key required.

## WebSocket Protocol

**Browser → Server:**
- Binary frames: raw PCM16, 16kHz mono
- `{"type": "text", "text": "..."}` — text-only query (no mic)
- `{"type": "stop"}` — force-flush VAD buffer

**Server → Browser:**
- `{"type": "state", "state": "idle|listening|processing|speaking"}`
- `{"type": "transcript", "text": "...", "final": true}`
- `{"type": "response", "text": "...", "nav": "page|null"}`
- `{"type": "audio", "data": "<base64 mp3>", "chunk": 0, "final": false}`

## Deploy on Render

1. Connect this repo to Render
2. Service type: **Docker**
3. Add env vars: `GEMINI_API_KEY`, `GROQ_API_KEY`
4. Plan: **Starter** ($7/mo) — free tier sleeps and kills WebSocket connections

## Voice Models

| Model | Size | WER | Speed (CPU) | Use case |
|-------|------|-----|-------------|---------|
| `tiny.en` | 75MB | ~10% | ~0.3s | Ultra-fast, noisy |
| `base.en` | 145MB | ~7% | ~0.5s | **Recommended** |
| `small.en` | 461MB | ~5% | ~1.2s | Better accuracy |
| `large-v3-turbo` | 809MB | ~4% | ~3s | Best quality |
