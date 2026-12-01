---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# Codebase Structure

**Analysis Date:** 2026-11-18

## Directory Layout

```
Aura-AI/
├── api/                           # FastAPI routers, session state & WebSocket endpoints
│   ├── config_api.py              # REST API: providers, transparency, screen grab, devices
│   ├── session_manager.py         # Stateful InterviewSession & audio/STT/LLM coordination
│   ├── utils.py                   # JSON serialization and WebSocket transmission helpers
│   └── websocket.py               # Main WebSocket router (/ws)
├── core/                          # Core foundational configuration, paths & prompts
│   ├── config.py                  # Pydantic Settings and startup diagnostics
│   ├── env_utils.py               # EnvManager for safe key updates in .env
│   ├── key_utils.py               # API key resolution and sanitization helpers
│   ├── paths.py                   # Path resolution for source and frozen PyInstaller builds
│   ├── prompts.py                 # System prompts, response directives & coaching templates
│   └── retry_utils.py             # HTTP 429 rate limit detection and backoff calculation
├── kernel/                        # Windows kernel driver & userland client for DKOM stealth
│   ├── HideProcess/               # Kernel driver source and build files
│   │   ├── CMakeLists.txt         # CMake build configuration for HideProcess.sys
│   │   ├── driver.c               # Kernel driver unlinking process from ActiveProcessLinks
│   │   └── Offset.h               # Header with dynamic EPROCESS offset calculation
│   ├── userland/                  # Client for sending process name via IOCTL
│   │   └── hide_client.cpp        # Userland CLI communicating with \\.\HideProcess
│   ├── build_driver.bat           # Automated compilation and driver service creation script
│   └── hide_process.bat           # Execution helper to hide process by name
├── services/                      # Core backend services (Audio, LLM, Vision, STT, Context)
│   ├── audio_capture.py           # WASAPI loopback & mic capture via pyaudiowpatch
│   ├── context_manager.py         # PersistentContextManager (profile, resume, JD, history)
│   ├── llm_service.py             # MultiLLMManager & LLMManager multi-provider client
│   ├── stt_service.py             # DeepgramManager real-time transcription service
│   └── vision_service.py          # VisionService & VisionManager screenshot analyzer
├── tests/                         # Automated test suites
│   ├── js/                        # Node.js frontend tests (Markdown, math rendering)
│   │   ├── fixtures/              # Markdown fixtures for testing math responses
│   │   ├── markdown-math.test.js  # KaTeX math rendering tests
│   │   └── math-renderer.test.js  # Delimiter extraction and streaming tests
│   └── python/                    # Python unittest suite
│       ├── test_answer_modes.py
│       ├── test_audio_and_transcript.py
│       ├── test_latency_budgets.py
│       ├── test_paths_and_performance.py
│       ├── test_production_config.py
│       ├── test_retry_utils.py
│       └── test_stealth_and_accuracy.py
├── web/                           # Frontend overlay application (HTML, CSS, JS)
│   ├── css/                       # Stylesheets (dark mode, typography, overlay layout)
│   │   ├── hotkeys.css            # Styles for hotkey cheat sheet and badges
│   │   ├── live-interview.css     # Live conversation stream, cards & indicator styles
│   │   ├── main.css               # Core onboarding UI and layout styles
│   │   └── markdown-styles.css    # Markdown typography, code blocks & KaTeX styles
│   ├── js/                        # ES6 client modules
│   │   ├── audio_handler.js       # Browser-side audio recording and worklet fallback
│   │   ├── audio_processor.js     # AudioWorklet processor implementation
│   │   ├── auto-capture.js        # Automated question change detection & capture
│   │   ├── config-manager.js      # Advanced configuration UI manager
│   │   ├── config.js              # Client configuration & console gate
│   │   ├── dev.js                 # Development mode helpers and shortcuts
│   │   ├── hotkeys.js             # Client hotkey badges and local bindings
│   │   ├── live-controls.js       # Live interview controls (transparency, layout)
│   │   ├── live-interview.js      # Main live interview UI controller & card rendering
│   │   ├── live-streaming.js      # Real-time streaming response controller
│   │   ├── main.js                # Frontend initialization & onboarding router
│   │   ├── markdown-processor.js  # Markdown to HTML converter with KaTeX math
│   │   ├── math-renderer.js       # KaTeX delimiter extraction and replacement
│   │   ├── mute-manager.js        # Microphone and universal mute states
│   │   ├── preset-manager.js      # AI preset selection (Primary, Secondary, Auto)
│   │   ├── provider-manager.js    # AI provider configuration & verification manager
│   │   ├── screenshot-service.js  # Screenshot queue, preview, and batch processing
│   │   ├── state-manager.js       # Centralized client reactive state manager
│   │   ├── streaming-markdown-demo.js # Interactive markdown demo
│   │   ├── streaming-markdown-parser.js # Stream token buffer for unclosed delimiters
│   │   └── websocket-handler.js   # WebSocket client connection with auto-reconnect
│   └── index.html                 # Main single-page application entry HTML
├── .planning/                     # GSD planning directory & codebase maps
│   └── codebase/                  # Generated codebase documentation
├── .env.example                   # Environment configuration template
├── ai_providers.example.json      # LLM provider configuration template
├── build_exe.bat                  # Standalone Windows executable build script
├── main.py                        # Main application entry point (Uvicorn + pywebview)
├── Nyx.spec                       # PyInstaller spec (directory bundle)
├── NyxOneFile.spec                # PyInstaller spec (single file bundle)
├── opencode.json                  # OpenCode AI configuration
├── package.json                   # Node.js dev tooling configuration
├── requirements.txt               # Python runtime dependencies
├── requirements-build.txt         # PyInstaller build dependencies
├── run.bat                        # Automated environment setup and launcher
├── runtime_hook_nyx.py            # Early runtime hook for PyInstaller
├── silent_run.vbs                 # VBS launcher to run without terminal window
└── window_manager.py              # Win32 desktop overlay manager, stealth & hotkeys
```

## Directory Purposes

**`api/`:**

- Purpose: Network boundary between frontend UI and backend services
- Contains: FastAPI router modules, WebSocket connection handling, session lifecycle
- Key files: `api/websocket.py` (bidirectional streaming), `api/session_manager.py` (interview orchestration), `api/config_api.py` (REST endpoints)

**`core/`:**

- Purpose: Application-wide foundations, configuration, and helpers
- Contains: Path resolution, Pydantic settings schema, system prompts, retry logic
- Key files: `core/config.py` (Settings), `core/paths.py` (PyInstaller path abstraction), `core/prompts.py` (AI prompt engineering)

**`services/`:**

- Purpose: Core operational logic for external AI, audio streaming, and context
- Contains: Native audio capture, Deepgram STT, OpenAI LLM client, Vision analyzer, Context manager
- Key files: `services/audio_capture.py` (WASAPI loopback), `services/llm_service.py` (MultiLLMManager), `services/vision_service.py` (VisionService)

**`kernel/`:**

- Purpose: Windows kernel-level process hiding driver and build tools
- Contains: C driver implementing DKOM unlinking of EPROCESS, C++ IOCTL client, build batch scripts
- Key files: `kernel/HideProcess/driver.c`, `kernel/userland/hide_client.cpp`, `kernel/build_driver.bat`

**`web/`:**

- Purpose: Single-page desktop overlay frontend
- Contains: HTML template, CSS styling, ES6 modular JavaScript
- Key files: `web/index.html` (UI structure), `web/js/main.js` (init), `web/js/live-interview.js` (session view), `web/js/markdown-processor.js` (rendering)

**`tests/`:**

- Purpose: Test automation suites for backend logic and frontend math parsing
- Contains: Python standard unittest test cases, JavaScript Node.js test cases and fixtures
- Key files: `tests/python/test_answer_modes.py`, `tests/python/test_retry_utils.py`, `tests/js/markdown-math.test.js`

## Key File Locations

**Entry Points:**

- `main.py`: Primary application entry point (starts server and GUI window)
- `run.bat`: Shell launcher for source execution
- `build_exe.bat`: Build entry point for compiling binary release
- `web/index.html`: Webview frontend entry point

**Configuration:**

- `.env`: Environment variables and credentials (ignored in git)
- `.env.example`: Template for environment variables
- `ai_providers.json`: AI provider endpoints and models (ignored in git)
- `ai_providers.example.json`: Template for AI provider configuration
- `core/config.py`: Python settings model
- `package.json`: Frontend test tooling dependencies

**Core Logic:**

- `window_manager.py`: Win32 window flags, display affinity, and global hotkeys
- `api/session_manager.py`: State machine coordinating STT, LLM, and client WebSocket
- `services/audio_capture.py`: Dual-channel WASAPI capture and resampling
- `services/llm_service.py`: Provider failover and key rotation logic
- `services/context_manager.py`: Candidate context and history maintenance
- `web/js/streaming-markdown-parser.js`: Streaming delimiter preservation

**Testing:**

- `tests/python/`: Python backend unit tests run via `unittest`
- `tests/js/`: Frontend tests run via `node --test`

## Naming Conventions

**Files:**

- Python files: `snake_case.py` (e.g., `window_manager.py`, `audio_capture.py`, `session_manager.py`)
- JavaScript files: Mixed kebab-case and snake_case (e.g., `markdown-processor.js`, `preset-manager.js`, `audio_handler.js`, `audio_processor.js`)
- CSS files: `kebab-case.css` (e.g., `live-interview.css`, `markdown-styles.css`)
- Batch scripts: `snake_case.bat` (e.g., `build_exe.bat`, `build_driver.bat`, `hide_process.bat`)
- Test files: Python prefixed with `test_*.py`; JavaScript suffixed with `*.test.js`

**Directories:**

- Top-level folders: lowercase single-word (`api`, `core`, `services`, `web`, `kernel`, `tests`)
- Subdirectories: lowercase or CamelCase for driver (`HideProcess`, `userland`, `fixtures`, `css`, `js`)

## Where to Add New Code

**New Feature (e.g., New AI Provider or Answer Mode):**

- Provider model definitions: Add to `ai_providers.example.json` and `ai_providers.json`
- Prompt modifications: Add to `core/prompts.py`
- Session coordination: Add handlers in `api/session_manager.py:handle_<event>`
- Frontend UI trigger: Add UI elements in `web/index.html` and binding in `web/js/live-interview.js` or `web/js/provider-manager.js`
- Tests: Add test cases to `tests/python/test_answer_modes.py`

**New API Endpoint:**

- Endpoints: Add route to `api/config_api.py` or new router in `api/`
- Request models: Add Pydantic `BaseModel` in `api/config_api.py`
- Register router: Ensure inclusion in `app.include_router(...)` in `main.py`

**New Win32 / Desktop Capability:**

- Add low-level ctypes declarations and functions in `window_manager.py`
- Expose global hotkey or REST endpoint in `api/config_api.py`

**Utilities:**

- General pure helpers: Add to `core/` (e.g., `core/key_utils.py`, `core/retry_utils.py`)
- Frontend utilities: Add to `web/js/` as ES module export

## Special Directories

**`.planning/`:**

- Purpose: GSD workflow planning documents, roadmaps, and codebase maps
- Generated: Semi-automated by GSD commands
- Committed: Yes

**`venv/`:**

- Purpose: Python virtual environment containing installed packages
- Generated: Yes (by `run.bat` or `python -m venv venv`)
- Committed: No (in `.gitignore`)

**`dist/` & `build/`:**

- Purpose: PyInstaller compilation artifacts and standalone executables
- Generated: Yes (by `build_exe.bat`)
- Committed: No (in `.gitignore`)

**`node_modules/`:**

- Purpose: Node.js development dependencies for JS testing (`katex`)
- Generated: Yes (by `npm install`)
- Committed: No (in `.gitignore`)

---

*Structure analysis: 2026-11-18*
