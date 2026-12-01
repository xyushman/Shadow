---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# External Integrations

**Analysis Date:** 2026-11-18

## APIs & External Services

**Speech-to-Text (STT):**

- Deepgram Live Streaming API - Real-time audio transcription with speaker diarization
  - SDK/Client: `deepgram-sdk` (`services/stt_service.py:12`)
  - Endpoint: `wss://api.deepgram.com/v1/listen`
  - Model: Nova-2 / Nova-3 streaming websocket with `diarize=true`, `interim_results=true`, `smart_format=true`, `vad_events=true`
  - Auth: `DEEPGRAM_API_KEY` in `.env` (verified via `services/stt_service.py:17-48`)

**AI / LLM Providers (Text & Vision):**
All AI providers interface via the standard OpenAI-compatible async chat completion protocol using `openai.AsyncOpenAI` (`services/llm_service.py:44`, `services/vision_service.py:60`). Configured via `ai_providers.json` (seeded from `ai_providers.example.json`):

- **Google Gemini:**
  - Role: Default Primary text and vision provider
  - Base URL: `https://generativelanguage.googleapis.com/v1beta/openai/`
  - Models: `gemini-3.8-flash` (default text & vision), `gemini-4-argon`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-2.5-flash`
  - Vision Capacity: Up to 8 screenshots per batch
  - Auth: `apiKey` or `apiKeys` array in `ai_providers.json`

- **Cerebras AI:**
  - Role: Default Secondary text and vision provider (optimized for ultra-low latency)
  - Base URL: `https://api.cerebras.ai/v1`
  - Models: `gpt-oss-120b` (~3000 tok/s default text), `qwen-3.8-27b` (~1850 tok/s default vision)
  - Vision Capacity: Up to 2 screenshots per batch
  - Auth: `apiKey` or `apiKeys` array in `ai_providers.json`

- **Groq:**
  - Role: Optional low-latency text and vision fallback with independent rate limits
  - Base URL: `https://api.groq.com/openai/v1`
  - Models: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.6-27b` (vision)
  - Auth: `apiKey` or `apiKeys` array in `ai_providers.json`

- **OpenRouter:**
  - Role: Optional aggregator routing to Cerebras and Groq with fallback models
  - Base URL: `https://openrouter.ai/api/v1`
  - Models: `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`
  - Auth: `apiKey` or `apiKeys` array in `ai_providers.json`

## Data Storage

**Databases:**

- None. The application operates stateless on the server side across restarts. Session states are ephemeral in-memory dictionaries managed by `api/session_manager.py:27-34`.

**File Storage:**

- Local filesystem only:
  - Configuration files: `.env` and `ai_providers.json` located via `core/paths.py:50` (in repo root during development, or beside `Nyx.exe` in frozen builds)
  - Inter-process command bridge: Temporary file `shadow_command.json` located in system temp directory (`os.path.join(tempfile.gettempdir(), "shadow_command.json")` via `main.py:78` and `window_manager.py:341`)
  - Log file: `nyx.log` created beside `Nyx.exe` for startup diagnostics in packaged builds (`README.md:95`)

**Caching:**

- In-memory key cooldown cache: Rate limit cooldown timestamps stored per provider key index in `services/llm_service.py:41` and `services/vision_service.py:57`
- Screen signature caching: Grayscale 24x14 grid comparison to avoid redundant OCR triggers on identical frames (`api/config_api.py:54-57`)
- Screenshot hash deduplication: MD5 payload deduplication in `services/vision_service.py:16-30`

## Authentication & Identity

**Auth Provider:**

- Custom API key-based authentication for external services.
  - No user login / signup required for desktop application.
  - API keys for Deepgram and AI providers are stored locally on the user machine in `.env` and `ai_providers.json`.
  - Frontend sanitization: The endpoint `GET /api/ai-providers` sanitizes and strips all API keys before sending provider metadata to the frontend (`api/config_api.py:153-175`). Full keys are only exposed via the explicit `GET /api/ai-providers/full` endpoint used in Advanced Config.

## Monitoring & Observability

**Error Tracking:**

- Local logging only. No third-party error tracking (e.g. Sentry/Datadog) to preserve privacy and stealth.
- Console output with structured status emojis (`main.py`, `window_manager.py`, `services/*.py`).

**Logs:**

- Standard Python logging and standard output / standard error streams.
- Log level configurable via `LOG_LEVEL` in `.env` (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
- In production builds, console logging is gated in frontend JS via `applyConsoleGate()` (`web/js/main.js:482`, `web/js/config.js:66`).

## CI/CD & Deployment

**Hosting:**

- Desktop client application running locally on Windows 10/11.
- No cloud hosting required.

**CI Pipeline:**

- GitHub Actions / repository workflows (repository hosted at `https://github.com/xyushman/Shadow`).
- Build scripts:
  - `build_exe.bat` runs PyInstaller using `Nyx.spec` (onedir) or `NyxOneFile.spec` (onefile) (`build_exe.bat:1-55`).
  - `kernel/build_driver.bat` automates compilation of the Windows kernel driver and client using CMake and MSVC.

## Environment Configuration

**Required env vars:**

- `DEEPGRAM_API_KEY`: Required for live audio transcription. Pre-flight checks alert if missing or left as default placeholder (`core/config.py:84-90`).

**Optional / Operational env vars:**

- `LOG_LEVEL`: Logging verbosity (default `INFO`)
- `DEV_MODE`: Toggles developer tools and disables stealth protection (default `false`)
- `STEALTH_MODE`: "invisible" (default) or "blackout"
- `STEALTH_PEEK_SECONDS`: Duration for temporary peek display (default `10`)
- `SCREEN_SHARE_SCAN_INTERVAL_S`: Scan interval for meeting software indicators (default `2.0`)
- `SCROLL_SPEED_PX`: Pixels per scroll increment (default `200`)
- `SCROLL_INTERVAL_MS`: Scroll repeat interval (default `50`)
- `VISION_TIMEOUT_S`, `VISION_TOTAL_TIMEOUT_S`: Latency budgets for vision analysis (defaults `22.0`, `35.0`)
- `LLM_TIMEOUT_S`, `LLM_TOTAL_TIMEOUT_S`: Latency budgets for text answers (defaults `25.0`, `32.0`)
- `MAX_CONVERSATION_HISTORY`: Conversation turn limit (default `24`)

**Secrets location:**

- Stored exclusively in local files: `.env` and `ai_providers.json`. Both are ignored by Git (`.gitignore:1-4`).

## Webhooks & Callbacks

**Incoming:**

- WebSocket endpoint `/ws` receives client UI messages (`verify_deepgram`, `start_interview`, `transcript`, `ask_text`, `answer_feedback`, `audio_chunk`, `config_update`, `reset_session`) (`api/websocket.py:12-56`, `api/session_manager.py:40-420`).

**Outgoing:**

- None. The backend initiates outgoing HTTPS requests to LLM provider base URLs and WSS connections to Deepgram.

---

*Integration audit: 2026-11-18*
