---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
<!-- refreshed: 2026-11-18 -->

# Architecture

**Analysis Date:** 2026-11-18

## System Overview

```text
┌──────────────────────────────────────────────────────────────────────────────────┐
│                             Desktop & Native OS Layer                            │
├───────────────────────────────┬──────────────────────────────────┬───────────────┤
│    Pywebview Desktop Window   │    Win32 Window Manager          │ Pynput Global │
│       (`main.py:443-510`)     │   (`window_manager.py:1-1708`)   │ Hotkey Hook   │
│   (Per-Monitor DPI V2 Aware)  │ (WDA_EXCLUDEFROMCAPTURE, Ghost)  │ (Background)  │
└───────────────┬───────────────┴─────────────────┬────────────────┴───────┬───────┘
                │                                 │                        │
                ▼                                 ▼                        │
┌──────────────────────────────────────────────────────────────────┐       │
│                        Frontend UI (Webview)                     │       │
│                   `web/index.html`, `web/js/*.js`                │       │
│  - Onboarding (Profile, Resume, JD, AI Provider Setup)           │       │
│  - Live Interview Overlay, Conversation Stream, History          │       │
│  - Markdown & KaTeX Math Renderer (`markdown-processor.js`)     │       │
└───────────────▲─────────────────────────────────┬────────────────┘       │
                │ HTTP REST / WebSocket (/ws)     │                        │
                ▼                                 ▼                        │
┌──────────────────────────────────────────────────────────────────┐       │
│                   Backend Asynchronous Engine                    │       │
│                     (`main.py`, `api/`, `core/`)                 │       │
│  - FastAPI / Uvicorn Server on loopback port (`127.0.0.1:8002+`) │       │
│  - Session Manager & State Machine (`api/session_manager.py`)    │       │
│  - Global Command Monitor (`main.py:74-278` via temp file IPC)   │<──────┘
└───────────────┬─────────────────────────────────┬────────────────┘
                │                                 │
                ▼                                 ▼
┌──────────────────────────────────┐   ┌──────────────────────────────────┐
│      Audio & Hardware Capture    │   │       AI Provider Services       │
│   (`services/audio_capture.py`)  │   │ (`services/llm_service.py`,      │
│  - WASAPI Default Microphone     │   │  `services/vision_service.py`,   │
│  - WASAPI Loopback System Audio  │   │  `services/stt_service.py`)      │
│  - Linear Resampling to 48kHz    │   │  - Deepgram STT (Websocket)      │
│  - Downmixing & Gain Scaling     │   │  - OpenAI Client (Gemini,        │
└──────────────────────────────────┘   │    Cerebras, Groq, OpenRouter)   │
                                       │  - Key Rotation & Fallback Chain │
                                       └──────────────────────────────────┘
```

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| Main Entry Point | Starts asyncio thread, initializes DPI awareness, creates pywebview window, runs app lifecycle | `main.py` |
| Window Manager | Controls Win32 display affinity (`WDA_EXCLUDEFROMCAPTURE`), stealth modes, ghost clicks, opacity, window positioning, and global hotkeys | `window_manager.py` |
| WebSocket Router | Handles bidirectional real-time communication between UI and backend | `api/websocket.py` |
| Config & System API | Exposes REST endpoints for configuration, provider keys, screen grab, clipboard, and audio device enumeration | `api/config_api.py` |
| Session Manager | Manages interview session lifecycle, state flags, speaker diarization tracking, and silence triggers | `api/session_manager.py` |
| Native Audio Capture | Captures microphone and system audio via WASAPI loopback, resamples, and streams to STT | `services/audio_capture.py` |
| STT Service | Connects to Deepgram streaming API, streams PCM audio, emits live transcript events with diarization | `services/stt_service.py` |
| LLM Service | Manages multi-provider LLM failover, API key round-robin rotation, streaming generation, and cooldowns | `services/llm_service.py` |
| Vision Service | Captures, deduplicates, and analyzes queued screenshots with content detection and fallback models | `services/vision_service.py` |
| Context Manager | Stores unlimited resume, job description, candidate profile, and rolling conversation history | `services/context_manager.py` |
| Prompt Engine | Assembles system prompts, response styles (concise vs detailed), and interview coaching guidelines | `core/prompts.py` |
| Path Resolver | Determines resource and configuration file paths across source and frozen PyInstaller bundles | `core/paths.py` |
| Retry & Rate Limit Utils | Detects 429 rate limit exceptions and calculates exponential backoff cooldowns | `core/retry_utils.py` |
| Optional Kernel Driver | Direct Kernel Object Manipulation (DKOM) driver to unlink application process from ActiveProcessLinks | `kernel/HideProcess/driver.c` |
| UI State & Preset Managers | Manages browser-side state, provider configurations, and preset selection | `web/js/state-manager.js`, `web/js/preset-manager.js` |
| Markdown & Math Renderer | Converts streamed AI markdown into HTML with KaTeX LaTeX math support without breaking stream chunks | `web/js/markdown-processor.js`, `web/js/math-renderer.js` |

## Pattern Overview

**Overall:** Asynchronous Hybrid Client-Server Desktop Application with Layered Fallback and Event-Driven Streaming.

**Key Characteristics:**

- **Decoupled GUI and Server:** The pywebview GUI runs on the main thread to satisfy native Windows GUI loop requirements, while the FastAPI/Uvicorn server and background workers execute concurrently in an `asyncio` event loop on a dedicated daemon thread.
- **IPC Bridge via Temp File:** Global hotkeys triggered by low-level Win32 hooks in background threads dispatch commands into the running WebView via a transient command file (`shadow_command.json`) monitored by `GlobalCommandMonitor`, executing JavaScript using `evaluate_js`.
- **Resilient Multi-Provider Fallback:** LLM and Vision requests execute across an ordered hierarchy: Primary Provider Keys -> Secondary Provider Keys -> Alternative Fallback Models, with per-key cooldown tracking on HTTP 429 rate limits.
- **Hardware-Level Non-Intrusive Capture:** Native WASAPI loopback audio capture eliminates browser permission prompts and screen share warnings entirely.

## Layers

**1. OS & Window Management Layer:**

- Purpose: Direct Win32 interaction for stealth, overlay management, and hotkeys
- Location: `window_manager.py`, `kernel/`
- Contains: `ctypes` bindings to `user32.dll` and `shcore.dll`, pynput hotkey listeners, DKOM kernel C code
- Depends on: Windows OS APIs
- Used by: `main.py`, `api/config_api.py`

**2. Transport & API Layer:**

- Purpose: Bridge between frontend UI and backend services
- Location: `api/websocket.py`, `api/config_api.py`, `api/session_manager.py`, `api/utils.py`
- Contains: FastAPI router definitions, WebSocket event dispatcher, REST endpoints
- Depends on: `services/`, `core/`
- Used by: `web/js/*.js`

**3. Application & AI Services Layer:**

- Purpose: Core intelligence, audio capture, speech transcription, and vision analysis
- Location: `services/*.py`
- Contains: `MultiLLMManager`, `DeepgramManager`, `VisionService`, `NativeAudioCapture`, `PersistentContextManager`
- Depends on: `core/`, third-party SDKs (`openai`, `deepgram-sdk`, `pyaudiowpatch`, `Pillow`)
- Used by: `api/session_manager.py`, `api/config_api.py`

**4. Core Foundation Layer:**

- Purpose: Shared configuration, path resolution, prompts, and utility functions
- Location: `core/*.py`
- Contains: `Settings`, `resource_path`, `config_path`, prompt builders, retry parsers
- Depends on: Standard library, `pydantic-settings`, `python-dotenv`
- Used by: All backend modules

**5. Presentation Layer:**

- Purpose: User interface, onboarding wizard, live conversation stream, and settings UI
- Location: `web/`
- Contains: Vanilla ES6 modules, CSS stylesheets, HTML templates, KaTeX, Prism.js
- Depends on: FastAPI static file server, WebSocket connection to `/ws`
- Used by: End user via pywebview or browser

## Data Flow

### Primary Request Path (Live Voice Transcription to AI Answer)

1. **Audio Capture:** WASAPI input and loopback capture PCM audio in `services/audio_capture.py:145-200`. Audio is resampled to 48kHz, mixed, and fed to `DeepgramManager`.
2. **Transcription Streaming:** `services/stt_service.py:150-250` streams audio to Deepgram via WSS and receives transcript chunks with speaker tags.
3. **Session Processing:** Transcripts arrive at `api/session_manager.py:230-310`. When an interviewer question completes (detected by silence timer or punctuation), `generate_answer()` is triggered.
4. **Prompt Assembly:** `services/context_manager.py:80-140` and `core/prompts.py:65-200` inject candidate profile, unlimited resume/JD, and recent exchange history.
5. **LLM Streaming:** `services/llm_service.py:280-450` calls the active provider via `openai.AsyncOpenAI` and streams tokens through WebSocket `/ws` via `api/utils.py:send_json("ai_stream", ...)`.
6. **UI Rendering:** `web/js/live-interview.js` receives chunks, invokes `web/js/streaming-markdown-parser.js` and `web/js/markdown-processor.js`, renders math via `KaTeX`, and updates the conversation stream.

### Secondary Flow 1: Vision Screenshot Analysis

1. User presses `Alt+S` or clicks capture button.
2. `web/js/screenshot-service.js` triggers `GET /api/capture-screen`.
3. `api/config_api.py:322-330` invokes `Pillow` `ImageGrab.grab()` in a worker thread, returning a base64 JPEG data URL.
4. User presses `Alt+P` to process queue. Images are deduplicated via MD5 hash (`services/vision_service.py:16-30`).
5. Vision model is invoked with system prompts tailored to detect code, diagrams, math, or MCQs.
6. Result streams back to the conversation feed as a specialized vision card.

### Secondary Flow 2: Global Hotkey Command IPC

1. Low-level keyboard hook in `window_manager.py` captures hotkey (e.g., `Alt+Z` for peek).
2. For commands requiring UI action (e.g., `Alt+M` for mic mute or `Alt+V` for vision), `window_manager.py:341` writes JSON to `tempfile.gettempdir()/shadow_command.json`.
3. `main.py:GlobalCommandMonitor` detects file modification asynchronously within 200ms.
4. `GlobalCommandMonitor._process_command` maps the command and calls `webview.windows[0].evaluate_js(...)`.
5. The command file is unlinked.

**State Management:**

- Application state is held in `InterviewSession.state` (`api/session_manager.py:27-34`) and mirrored to client-side `StateManager` (`web/js/state-manager.js`).
- Persistent candidate context (resume, JD, target company) is managed in `PersistentContextManager` (`services/context_manager.py:19-41`).

## Key Abstractions

**`MultiLLMManager`:**

- Purpose: High-level orchestrator for multiple LLM providers with primary/secondary switching, automatic failover, and key rotation.
- Location: `services/llm_service.py:320-713`
- Pattern: Strategy & Facade Pattern.

**`LLMManager` / `VisionManager`:**

- Purpose: Provider-specific client managing individual OpenAI client instances, model IDs, rate limit cooldowns, and round-robin key arrays.
- Location: `services/llm_service.py:17-318`, `services/vision_service.py:33-345`
- Pattern: Adapter Pattern wrapping heterogeneous OpenAI-compatible endpoints.

**`WindowManager`:**

- Purpose: Singleton Win32 window controller handling window handles (`HWND`), styles (`WS_EX_TOOLWINDOW`, `WS_EX_LAYERED`, `WS_EX_TRANSPARENT`), display affinity (`WDA_EXCLUDEFROMCAPTURE`), and stealth timers.
- Location: `window_manager.py:275-1708`
- Pattern: Singleton Facade over Win32 API.

**`StreamingMarkdownParser` / `MarkdownProcessor`:**

- Purpose: Incremental markdown and LaTeX math stream parser that buffers unclosed delimiters (`$$`, `**`, `[`) to prevent visual flash or broken DOM nodes during live token streaming.
- Location: `web/js/streaming-markdown-parser.js`, `web/js/markdown-processor.js`
- Pattern: Incremental State Machine / Tokenizer.

## Entry Points

**`main.py` (`main()`):**

- Location: `main.py:543`
- Triggers: Application startup via `run.bat`, `python main.py`, or PyInstaller executable `Nyx.exe`.
- Responsibilities: Seeds configuration, enables Per-Monitor DPI awareness V2, launches `AsyncioServiceThread`, launches FastAPI on free port, creates pywebview window, starts GUI event loop.

**`build_exe.bat`:**

- Location: `build_exe.bat:1`
- Triggers: Developer build command.
- Responsibilities: Builds standalone Windows executable using PyInstaller.

## Architectural Constraints

- **Threading:** pywebview requires the main OS thread for its native message pump (WinForms/WebView2). All asyncio services, network I/O, audio streaming, and WebSocket connections must run in the secondary thread's asyncio loop (`AsyncioServiceThread`).
- **Global State:** The backend operates with in-memory session singletons (`session_manager` in `api/session_manager.py`, `window_manager` in `window_manager.py`, `settings` in `core/config.py`).
- **Windows Platform Coupling:** Several features (`WDA_EXCLUDEFROMCAPTURE`, WASAPI loopback, `pyaudiowpatch`, `pynput` hooks, `win32clipboard`, kernel DKOM driver) are tightly bound to the Windows Win32 API and driver subsystem.

## Anti-Patterns

### Anti-Pattern 1: Reading `.env` via `os.environ` Directly

**What happens:** Code attempting `os.getenv("VARIABLE")` without calling `load_dotenv()` will fail to read variables defined in `.env`.
**Why it's wrong:** Neither `pydantic-settings` nor `dotenv_values` automatically exports parsed `.env` variables to `os.environ`.
**Do this instead:** Import `settings` from `core/config.py` or use `core/paths.py:config_path` with `dotenv_values` as seen in `window_manager.py:30` and `core/config.py:65-70`.

### Anti-Pattern 2: Hardcoding Repo Paths for Bundled Resources

**What happens:** Referencing `./web` or `./ai_providers.json` breaks when packaged as a PyInstaller executable (`sys._MEIPASS` vs executable directory).
**Why it's wrong:** In PyInstaller, read-only assets live in a temporary extract folder while user configs must live adjacent to the executable.
**Do this instead:** Always use `core.paths.resource_path(...)` for read-only bundled assets and `core.paths.config_path(...)` for writable user configurations.

## Error Handling

**Strategy:** Fail-soft and layered degradation. Network timeouts, rate limits, or missing keys on one provider must never crash the UI or interrupt an active interview.

**Patterns:**

- **Rate Limit Cooldown:** 429 errors trigger monotonic timestamps in `_key_cooldowns` (`services/llm_service.py:88-92`), causing the orchestrator to automatically advance to the next key or provider without thrashing.
- **WebSocket Reconnection:** Automatic heartbeat and backoff reconnection in `web/js/websocket-handler.js`.
- **Audio Fallback:** If native WASAPI capture fails to initialize, the UI falls back to browser-based `getUserMedia` audio capture.

## Cross-Cutting Concerns

**Logging:** Centralized log level control (`LOG_LEVEL` in `.env`). Emoji-prefixed console logs for operational visibility (`✅`, `⚠️`, `❌`, `🎮`, `🔑`). Production console suppression via `applyConsoleGate()` in `web/js/main.js`.
**Security & Stealth:** Display affinity mask `WDA_EXCLUDEFROMCAPTURE` prevents screen capture; `WS_EX_TOOLWINDOW` scrubs taskbar visibility; title string scrubbed to prevent window title scanners from discovering "Nyx".
**Performance & Latency:** Latency budgets (`VISION_TOTAL_TIMEOUT_S`, `LLM_TOTAL_TIMEOUT_S`) strictly enforced to ensure the backend responds before client timeouts.

---

*Architecture analysis: 2026-11-18*
