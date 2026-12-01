---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# Codebase Concerns

**Analysis Date:** 2026-11-18

## Tech Debt

**File-Based IPC Bridge for Global Hotkeys:**

- Issue: Low-level keyboard hooks in `window_manager.py:341` write commands to a JSON file in the OS temporary directory (`shadow_command.json`), which is polled every 200ms by `GlobalCommandMonitor` in `main.py:117-155` to execute JavaScript via `window.evaluate_js()`.
- Files: `main.py:74-278`, `window_manager.py:340-355`
- Impact: Introduces disk I/O latency (up to 200ms delay), potential file locking collisions, and relies on polling rather than native IPC pipes or thread-safe message queues.
- Fix approach: Replace temp file polling with an in-process thread-safe `asyncio.Queue` or native Win32 window message (`PostMessage`/`WM_USER`) dispatched directly to the main thread's event loop.

**Monolithic Core Modules:**

- Issue: `window_manager.py` (1708 lines) and `web/js/live-interview.js` (1637 lines) contain multiple disparate responsibilities in single files.
- Files: `window_manager.py`, `web/js/live-interview.js`
- Impact: High cognitive load for maintenance, elevated risk of regressions, and difficult unit testing.
- Fix approach: Decompose `window_manager.py` into distinct modules: `stealth_protection.py`, `hotkey_listener.py`, and `screen_share_detector.py`. Refactor `live-interview.js` into sub-controllers for UI cards, stream management, and event listeners.

## Known Bugs

**System Python Missing Dependencies:**

- Symptoms: Running `python main.py` directly without activating `venv` crashes immediately with `ModuleNotFoundError: No module named 'fastapi'`.
- Files: `main.py`, `run.bat`
- Trigger: Launching the Python entry point outside the virtual environment (`.\venv\Scripts\python.exe`).
- Workaround: Always launch via `run.bat` or explicitly use `.\venv\Scripts\python.exe`.

**Blackout Rectangle in Screen Shares:**

- Symptoms: When configured with `STEALTH_MODE=blackout`, meeting software (Zoom, Teams, OBS) captures a solid black rectangle where the window sits rather than rendering content underneath.
- Files: `window_manager.py:67`, `core/config.py:48`
- Trigger: Applications capturing using older Desktop Duplication or GDI APIs that enforce `WDA_EXCLUDEFROMCAPTURE` by blanking pixels.
- Workaround: Use default `STEALTH_MODE=invisible`, which removes the window completely from the desktop and uses `Alt+Z` to peek without creating a persistent black box.

## Security Considerations

**Kernel Driver DKOM Safety & PatchGuard:**

- Risk: Direct Kernel Object Manipulation (DKOM) in `kernel/HideProcess/driver.c` modifies the `ActiveProcessLinks` circular doubly linked list in `EPROCESS` structures. Windows PatchGuard (Kernel Patch Protection) periodically verifies process lists and will trigger a Blue Screen of Death (BSOD `CRITICAL_STRUCTURE_CORRUPTION`) if modifications are detected.
- Files: `kernel/HideProcess/driver.c:85-150`, `kernel/HideProcess/Offset.h`
- Current mitigation: Driver is optional and off by default; instructions warn that Driver Signature Enforcement must be disabled.
- Recommendations: Avoid DKOM on modern Windows 11 production systems. Rely on userland stealth (`WS_EX_TOOLWINDOW`, title scrubbing, invisible mode) instead of kernel-level unlinking.

**Proctoring Hook Detection:**

- Risk: Advanced online assessment (OA) proctoring software (e.g., Safe Exam Browser, Proctorio, Mettl) monitors low-level keyboard hooks (`SetWindowsHookEx` / `WH_KEYBOARD_LL`). The `pynput` library installs global keyboard hooks that can be flagged by anti-cheat heuristics.
- Files: `window_manager.py:499`, `window_manager.py:1367`
- Current mitigation: The application runs without taking window focus (`SW_SHOWNOACTIVATE`).
- Recommendations: Document proctoring risk; investigate raw input (`WM_INPUT`) or RegisterHotKey API as lower-profile alternatives to `WH_KEYBOARD_LL`.

## Performance Bottlenecks

**Screen Share Indicator Enumeration:**

- Problem: `window_manager.py:check_for_screen_sharing_indicators()` invokes `EnumWindows` to iterate over every top-level window and check title strings against a list of 40+ patterns every 2 seconds.
- Files: `window_manager.py:123-205`, `window_manager.py:52`
- Cause: Synchronous enumeration on the hotkey thread. On busy developer machines with hundreds of windows, this causes noticeable periodic CPU spikes.
- Improvement path: Throttle scan interval via `SCREEN_SHARE_SCAN_INTERVAL_S` (already configurable) or switch to event-based WinEvent hooks (`EVENT_OBJECT_CREATE`/`EVENT_OBJECT_DESTROY`).

**Full-Screen GDI Screen Grab:**

- Problem: Full-screen captures using `Pillow` `ImageGrab.grab()` can take 50-150ms on 4K multi-monitor setups.
- Files: `api/config_api.py:42-57`
- Cause: Synchronous GDI bitblt execution.
- Improvement path: Offloaded via `asyncio.to_thread`; future optimization could leverage Windows Graphics Capture API (DirectX) for sub-10ms capture times.

## Fragile Areas

**pywebview `evaluate_js` Coupling:**

- Files: `main.py:192-235`, `web/js/*.js`
- Why fragile: Hotkey actions rely on global functions bound to the browser's `window` object (e.g. `window.toggleVisionMode`, `window.switchPreset`). If a frontend module fails to initialize or renames a global function, hotkeys fail silently without a backend traceback.
- Safe modification: When editing frontend JavaScript, verify all functions checked in `GlobalCommandMonitor._process_command` remain exposed on `window`.
- Test coverage: Tested indirectly; no automated E2E browser test currently asserts `window.*` globals exist.

**Deepgram Diarization Role Assignment:**

- Files: `api/session_manager.py:47`, `api/session_manager.py:230-260`
- Why fragile: Deepgram assigns integer speaker IDs (`speaker: 0`, `speaker: 1`) arbitrarily based on who speaks first. The backend maps the first detected voice to "Interviewer" and second to "Candidate". If the candidate introduces themselves first, roles become permanently inverted for the session.
- Safe modification: Include a manual "Swap Speakers" toggle or identify candidate voice using the dedicated microphone channel vs the loopback system channel.

## Scaling Limits

**Free-Tier LLM Rate Limits:**

- Current capacity: Gemini (15 RPM / 1M TPM on free tier), Cerebras (30 RPM), Groq (30 RPM).
- Limit: During fast-paced interviews with rapid back-and-forth speech and screenshot processing, requests can exceed per-minute limits.
- Scaling path: Multi-key rotation is implemented (`apiKeys: [...]` in `ai_providers.json`). Users should configure 2-3 keys per provider to maintain uninterrupted service.

## Dependencies at Risk

**`pyaudiowpatch`:**

- Risk: Community fork of PyAudio providing WASAPI loopback support. Infrequently maintained.
- Impact: Python 3.13+ C-API changes or Windows 11 WASAPI updates could cause installation or runtime failures.
- Migration plan: If abandoned, migrate to native `sounddevice` with WASAPI loopback support or custom CFFI bindings.

## Missing Critical Features

**Persistent Window Geometry:**

- Problem: Window position, dimensions, opacity, and theme reset to default values upon application restart.
- Blocks: Users must manually reposition and adjust overlay on every launch (tracked as Priority 1 in `FEATURE_LIST.md:12`).

**Rebindable Hotkeys:**

- Problem: Global hotkeys are hardcoded to `Alt+...` combinations (`Alt+Z`, `Alt+S`, `Alt+M`), which frequently clash with IDE or operating system shortcuts.
- Blocks: Clashes with user keyboard workflows (tracked as Priority 2 in `FEATURE_LIST.md:13`).

## Test Coverage Gaps

**Kernel Driver & Native Win32 Hooks:**

- What's not tested: `kernel/HideProcess/driver.c` and low-level `SetWindowDisplayAffinity` Win32 calls in `window_manager.py`.
- Files: `kernel/HideProcess/driver.c`, `window_manager.py`
- Risk: Driver BSOD or stealth degradation on untested Windows build versions.
- Priority: Medium (requires dedicated Windows VM hardware test harness).

---

*Concerns audit: 2026-11-18*
