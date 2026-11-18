---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# Coding Conventions

**Analysis Date:** 2026-11-18

## Naming Patterns

**Files:**

- Python modules: `snake_case.py` (e.g., `main.py`, `window_manager.py`, `audio_capture.py`, `session_manager.py`)
- Python test files: `test_<feature>.py` (e.g., `test_answer_modes.py`, `test_retry_utils.py`)
- JavaScript modules: Mixed `kebab-case.js` and `snake_case.js` (e.g., `markdown-processor.js`, `audio_handler.js`, `preset-manager.js`)
- JavaScript test files: `<feature>.test.js` (e.g., `markdown-math.test.js`, `math-renderer.test.js`)
- Configuration templates: `<name>.example.<ext>` (e.g., `.env.example`, `ai_providers.example.json`)

**Functions & Methods:**

- Python: `snake_case` (e.g., `find_free_port()`, `is_rate_limit_error()`, `handle_start_interview()`, `apply_capture_protection()`)
- Python private / internal helpers: `_snake_case` with leading underscore (e.g., `_process_command()`, `_rotate_key()`, `_env_setting()`, `_grab_screen_data_url()`)
- JavaScript: `camelCase` (e.g., `setupEventListeners()`, `handleWebSocketMessage()`, `extractMath()`, `renderAnswerCard()`)

**Variables & Constants:**

- Global constants & environment defaults: `SCREAMING_SNAKE_CASE` (e.g., `TARGET_RATE`, `BATCH_SAMPLES`, `WDA_EXCLUDEFROMCAPTURE`, `SESSION_TTL_SECONDS`)
- Local variables: `snake_case` in Python; `camelCase` in JavaScript
- Booleans: descriptive with auxiliary prefix (`is_healthy`, `has_maps`, `is_muted`, `canReadOutputFile`)

**Types & Classes:**

- Python classes: `PascalCase` (e.g., `Settings`, `GlobalCommandMonitor`, `InterviewSession`, `MultiLLMManager`, `PersistentContextManager`, `VisionService`)
- JavaScript classes / singleton objects: `PascalCase` (e.g., `StateManager`, `MarkdownProcessor`, `StreamingMarkdownParser`)

## Code Style

**Formatting:**

- Python: PEP 8 standard. 4-space indentation, 100-character line length guideline.
- JavaScript: 2-space or 4-space indentation, modern ES6+ syntax (`const`/`let`, arrow functions, template literals).

**Linting:**

- Python: Clean syntax enforced with standard `pycodestyle` / `flake8` compliance.
- JavaScript: Standard ES modules syntax with strict mode.

## Import Organization

**Python Order:**

1. Standard library imports (`os`, `sys`, `time`, `asyncio`, `socket`, `threading`, `tempfile`, `pathlib`)
2. Third-party library imports (`fastapi`, `uvicorn`, `webview`, `pydantic`, `pydantic_settings`, `openai`, `aiofiles`, `orjson`, `numpy`, `PIL`)
3. First-party internal application imports (`core.*`, `api.*`, `services.*`, `window_manager`)

*Note on import timing:* Files that resolve environment paths (`core.paths`) or auto-create configuration templates are imported before modules that read configuration at module load time (`core.config`, `window_manager`) (`main.py:14-25`).

**JavaScript Order:**

1. External or global dependencies (loaded via `<script>` tags in `web/index.html`: Prism, KaTeX)
2. Internal utility & configuration modules (`./config.js`, `./dev.js`)
3. Service and manager modules (`./state-manager.js`, `./websocket-handler.js`, `./markdown-processor.js`)

**Path Aliases:**

- Backend: Standard package relative and absolute imports (e.g., `from core.paths import config_path`, `from services.llm_service import MultiLLMManager`).
- Frontend: Web assets are served statically under `/static/` mapped to `web/` directory (`app.mount("/static", StaticFiles(...))` in `main.py:288`). Relative paths used in ES module imports (e.g., `import { stateManager } from './state-manager.js'`).

## Error Handling

**Python Patterns:**

- **Layered Graceful Degradation:** External operations (network, Win32 calls, driver checks) are wrapped in `try...except` blocks that return fallback values or boolean success flags rather than bubbling unhandled exceptions up to the event loop.
- **Rate Limit Parsing:** Dedicated parsing for HTTP 429 response codes and error message text with exponential backoff and jitter (`core/retry_utils.py:45-85`).
- **Safe Parsing Helpers:** Functions like `_env_setting()` never raise on missing or malformed inputs, logging a warning and returning safe defaults (`window_manager.py:33-48`).
- **Defensive API Responses:** WebSocket handlers catch per-message exceptions and dispatch an `"error"` message payload back to the client without terminating the connection (`api/websocket.py:44-53`).

**JavaScript Patterns:**

- **Defensive Window Checking:** Evaluated commands check for function existence before calling:
  ```javascript
  if (window.switchPreset) {
    window.switchPreset("primary");
  } else {
    console.warn("switchPreset not available");
  }
  ```
- **Math Fallback:** If KaTeX fails to parse an equation, `renderMathSegment()` renders an inline error element or returns the escaped source string without throwing (`tests/js/math-renderer.test.js:ok 3`).

## Logging

**Framework:**

- Python: Structured console logging using standard stdout/stderr with semantic emoji indicators:
  - `✅` Success / Completed
  - `⚠️` Warning / Fallback triggered
  - `❌` Critical failure / Error
  - `🚀` Service startup
  - `🛑` Shutdown / Stopped
  - `🧹` Cleanup operation
  - `🎮` Hotkey / Command event
  - `🔑` Key rotation
  - `🎵` Audio stream event
- JavaScript: Centralized logging via `web/js/config.js`.

**Patterns:**

- **Production Console Gating:** In production builds (`DEV_MODE=false`), `applyConsoleGate()` mutes `console.log`, `console.debug`, and `console.info` in the browser to prevent sensitive text or interview data from leaking into DevTools or memory inspection (`web/js/main.js:482`, `web/js/config.js:66`).

## Comments

**When to Comment:**

- Win32 API interactions, low-level bitmasks, and ctypes argument signatures are thoroughly documented with explanations of the underlying OS behavior (`window_manager.py:62-117`).
- Workarounds for frozen builds (PyInstaller `_MEIPASS` path differences) are documented at the top of relevant modules (`core/paths.py:1-14`).
- Stream parsing invariants (buffering incomplete delimiters) are documented in detail (`web/js/streaming-markdown-parser.js`).

**Docstrings:**

- Python functions and classes use Google/PEP 257 style docstrings explaining purpose, arguments, and return types.

## Function Design

**Size:**

- Single responsibility preferred. Complex workflows broken into pure helpers and orchestrators (e.g., `dedupe_screenshots()` in `services/vision_service.py` is an isolated pure function).

**Parameters:**

- Explicit typing annotations on Python function signatures (`typing.Dict`, `typing.List`, `typing.Optional`, `typing.Any`).

**Return Values:**

- Predictable returns: helper functions return `bool` for success/failure or typed dictionaries.

## Module Design

**Exports:**

- Python modules export classes and factory functions; package `__init__.py` or module top-level exports relevant symbols.
- JavaScript modules use explicit ES6 named exports (e.g., `export class MarkdownProcessor`, `export const stateManager = new StateManager()`).

---

*Convention analysis: 2026-11-18*
