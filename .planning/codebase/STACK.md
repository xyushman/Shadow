---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# Technology Stack

**Analysis Date:** 2026-11-18

## Languages

**Primary:**

- Python 3.8+ (tested on Python 3.12 / 3.14) - Backend server, Win32 desktop management, AI streaming, audio capture, CLI scripts (`main.py`, `window_manager.py`, `core/*.py`, `services/*.py`, `api/*.py`)
- JavaScript (ES6+ Modules) - Desktop frontend overlay UI, audio processing, markdown and LaTeX math rendering (`web/js/*.js`)

**Secondary:**

- C (C99 / Windows Driver Kit) - Optional Windows kernel driver for DKOM process hiding (`kernel/HideProcess/driver.c`, `kernel/HideProcess/Offset.h`)
- C++ (C++17) - Windows userland client for interacting with the HideProcess kernel driver via IOCTL (`kernel/userland/hide_client.cpp`)
- HTML5 / CSS3 - UI markup and modern dark theme styles for the overlay application (`web/index.html`, `web/css/*.css`)
- Windows Batch / VBScript - Launcher automation, driver builds, and silent startup (`run.bat`, `build_exe.bat`, `silent_run.vbs`, `kernel/build_driver.bat`, `kernel/hide_process.bat`)

## Runtime

**Environment:**

- Python 3.8+ with `asyncio` event loop running in background thread (`main.py:338-440`)
- `pywebview` desktop browser wrapper utilizing WinForms / Microsoft Edge WebView2 on Windows (`main.py:443-510`)
- Node.js 18+ (development and test runner for frontend markdown and KaTeX tests, `package.json:7`)

**Package Manager:**

- Python: `pip` (virtual environment in `venv/`, requirements defined in `requirements.txt` and `requirements-build.txt`)
- Node: `npm` (`package.json`, `package-lock.json`)
- Lockfile: `package-lock.json` present; Python lockfile absent (version specifiers in `requirements.txt`)

## Frameworks

**Core:**

- FastAPI (0.100+) - High-performance asynchronous HTTP and WebSocket web framework (`api/websocket.py`, `api/config_api.py`, `main.py:281-294`)
- Uvicorn (standard) - ASGI web server running as an asyncio task (`main.py:296-335`)
- pywebview (winforms) - Cross-platform desktop GUI window wrapper binding native WebViews to Python (`main.py:443-510`)
- Pydantic & pydantic-settings - Data validation and environment settings management (`core/config.py:20-61`)

**Testing:**

- Python `unittest` - Standard library test framework for backend, async sessions, and config (`tests/python/`)
- Node.js Test Runner (`node --test`) - Built-in Node test runner for markdown, streaming parser, and KaTeX math rendering (`package.json:7`, `tests/js/`)

**Build/Dev:**

- PyInstaller (6.10+) - Bundles application into standalone Windows executable (onedir or onefile) (`Nyx.spec`, `NyxOneFile.spec`, `build_exe.bat`)
- CMake - Build system configuration for the kernel driver (`kernel/HideProcess/CMakeLists.txt`)

## Key Dependencies

**Critical:**

- `openai` (v1 SDK) - Unified async client for calling OpenAI-compatible LLM endpoints (Gemini, Cerebras, Groq, OpenRouter) (`services/llm_service.py:6`, `services/vision_service.py:9`)
- `deepgram-sdk` (3.*) - Speech-to-text live audio streaming client with speaker diarization (`services/stt_service.py:12`)
- `pyaudiowpatch` (0.2.12.9) - PyAudio fork providing Windows WASAPI loopback recording without virtual audio cables (`services/audio_capture.py:25`)
- `pywin32` / `ctypes` - Win32 API bindings for window display affinity, ghost click-through, clipboard access, DPI awareness (`window_manager.py:8-10`, `api/config_api.py:63`)
- `pynput` - Global system-wide keyboard hotkey listener (`window_manager.py:499`, `window_manager.py:1367`)
- `Pillow` (PIL) - Desktop screen capture (`ImageGrab`) for OCR, vision, and screen signature (`api/config_api.py:8`, `api/config_api.py:42-57`)

**Infrastructure:**

- `numpy` (>=1.26) - Real-time audio sample manipulation, linear interpolation resampling, and channel downmixing (`services/audio_capture.py:22`)
- `orjson` - Fast binary JSON serialization and deserialization (`main.py:35`, `api/utils.py:1`, `services/llm_service.py:1`)
- `aiofiles` - Asynchronous file I/O for reading configs and inter-process command files (`main.py:34`, `api/config_api.py:3`)
- `python-dotenv` - Parsing of `.env` files for configuration (`core/config.py:4`, `window_manager.py:15`)
- `katex` (0.19.0) - Math typesetting library loaded via CDN in `web/index.html` and pinned in `package.json` for JS tests
- `prismjs` (1.29.0) - Syntax highlighting loaded via CDN in `web/index.html:16-19`

## Configuration

**Environment:**

- Centralized in `.env` (seeded from `.env.example` automatically on startup via `main.py:22-31`)
- Parsed via `Pydantic` `BaseSettings` in `core/config.py:20` and `dotenv_values` in `window_manager.py:30`
- Key configurations:
  - `DEEPGRAM_API_KEY`: API key for real-time speech-to-text
  - `DEV_MODE`: Toggles debug logs, dev shortcuts, and disables capture protection
  - `STEALTH_MODE`: "invisible" (auto-hiding) or "blackout" (`WDA_EXCLUDEFROMCAPTURE`)
  - `STEALTH_PEEK_SECONDS`: Duration for temporary peek visibility
  - `SCROLL_SPEED_PX` / `SCROLL_INTERVAL_MS`: Global hotkey scroll speeds
  - `VISION_TIMEOUT_S`, `VISION_TOTAL_TIMEOUT_S`, `LLM_TIMEOUT_S`, `LLM_TOTAL_TIMEOUT_S`: Latency budgets

**Build:**

- `Nyx.spec` - PyInstaller spec for directory distribution
- `NyxOneFile.spec` - PyInstaller spec for single-file executable
- `runtime_hook_nyx.py` - Early PyInstaller runtime hook ensuring proper working directory and environment setup
- `kernel/HideProcess/CMakeLists.txt` - Driver compilation configuration

## Platform Requirements

**Development:**

- Windows 10/11 64-bit
- Python 3.8+ with virtualenv
- Node.js 18+ (for frontend tests)
- Microphone and speakers/headphones for WASAPI loopback
- Optional: Windows Driver Kit (WDK) and Visual Studio C++ compiler for kernel module compilation

**Production:**

- Windows 10/11 64-bit desktop environment
- Microsoft Edge WebView2 runtime (standard on Windows 10/11)
- Distribution formats: Standalone directory (`dist\Nyx\Nyx.exe`) or single executable (`dist\Nyx.exe`)

---

*Stack analysis: 2026-11-18*
