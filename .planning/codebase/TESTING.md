---
last_mapped_commit: eeba6104bfdf3ccaec4237daa1456b2c21cbc23f
last_mapped_at: 2026-11-18
---
# Testing Patterns

**Analysis Date:** 2026-11-18

## Test Framework

**Python Runner:**

- Standard Library `unittest`
- Config: None required (standard discovery)

**JavaScript Runner:**

- Built-in Node.js Test Runner (`node --test`)
- Config: Configured in `package.json` under `"scripts": { "test": "node --test \"tests/js/*.test.js\"" }`

**Assertion Libraries:**

- Python: `unittest.TestCase` assertions (`assertEqual`, `assertTrue`, `assertFalse`, `assertIn`, etc.)
- JavaScript: Node.js built-in `node:assert/strict` (`assert.equal`, `assert.ok`, `assert.match`)

**Run Commands:**

```bash

# Run all Python backend unit tests (using the virtualenv Python)

.\venv\Scripts\python.exe -m unittest discover -s tests/python

# Run a specific Python test module

.\venv\Scripts\python.exe -m unittest tests.python.test_retry_utils

# Run all JavaScript frontend tests

npm test

# Run a specific JavaScript test file

node --test tests/js/markdown-math.test.js
```

## Test File Organization

**Location:**

- Unit tests are kept in a separate top-level `tests/` directory with language-specific subdirectories:
  - `tests/python/`: Python backend unit tests
  - `tests/js/`: JavaScript frontend unit tests
  - `tests/js/fixtures/`: Test data fixtures (e.g., sample math responses)

**Naming:**

- Python test modules: `tests/python/test_<module_name>.py`
- JavaScript test modules: `tests/js/<module_name>.test.js`

**Structure:**

```
tests/
├── js/
│   ├── fixtures/
│   │   └── issue-6-math-response.md
│   ├── markdown-math.test.js
│   └── math-renderer.test.js
└── python/
    ├── test_answer_modes.py
    ├── test_audio_and_transcript.py
    ├── test_latency_budgets.py
    ├── test_paths_and_performance.py
    ├── test_production_config.py
    ├── test_retry_utils.py
    └── test_stealth_and_accuracy.py
```

## Test Structure

**Python Suite Organization:**

```python
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

class RetryUtilsTests(unittest.TestCase):
    def setUp(self):
        # Setup test preconditions
        pass

    def tearDown(self):
        # Clean up mocks and state
        pass

    def test_is_rate_limit_error_detection(self):
        exc = Exception("Rate limit reached: 429 Too Many Requests")
        self.assertTrue(is_rate_limit_error(exc))
```

**JavaScript Suite Organization:**

```javascript
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { extractMath, renderMathSegment } from '../../web/js/math-renderer.js';

describe('MarkdownProcessor math', () => {
    it('block equation renders, no raw $$ left', () => {
        const input = 'Equation: $$x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$$';
        const result = processor.render(input);
        assert.ok(!result.includes('$$'));
        assert.match(result, /katex-display/);
    });
});
```

## Mocking

**Framework:**

- Python: Standard library `unittest.mock` (`patch`, `MagicMock`, `AsyncMock`)
- JavaScript: Self-contained pure function testing; global mocks (`globalThis.katex = ...`) where needed

**Patterns:**

```python

# Mocking async WebSocket connections

class DummyWebSocket:
    def __init__(self):
        self.sent = []

    async def send_text(self, data: str):
        self.sent.append(data)

# Mocking external OpenAI client in tests

@patch("openai.AsyncOpenAI")
def test_llm_call(mock_openai):
    mock_instance = MagicMock()
    mock_openai.return_value = mock_instance
    mock_instance.chat.completions.create = AsyncMock(return_value=fake_response)
```

**What to Mock:**

- Network requests to external AI APIs (Deepgram, Gemini, Cerebras, Groq, OpenRouter)
- Hardware audio devices (PyAudio, WASAPI loopback)
- Screen capture methods (`ImageGrab.grab`)
- Native Win32 window handles (`HWND`, `ctypes.windll.user32`)

**What NOT to Mock:**

- Pure helper functions (`core/retry_utils.py`, `core/key_utils.py`, `core/paths.py`)
- Resampling calculations and downmixing logic (`services/audio_capture.py:_LinearResampler`)
- Token streaming state machines (`web/js/streaming-markdown-parser.js`)
- Markdown/Math delimiter parsers (`web/js/math-renderer.js`)

## Fixtures and Factories

**Test Data:**

- Markdown response fixtures: `tests/js/fixtures/issue-6-math-response.md` contains real-world LLM output with inline and display math equations, tables, and fenced code blocks.
- Session factory helpers: `tests/python/test_answer_modes.py` includes a `make_session(session_id)` helper that wires up a test `InterviewSession` with a `DummyWebSocket`.

## Coverage

**Requirements:**

- No strict coverage threshold enforced in CI, but high coverage maintained for critical core logic:
  - 100% test pass rate across all 56 Python tests and 69 JavaScript tests.
  - Zero tolerance for regressions in math rendering, streaming parser token buffering, path resolution, and rate-limit backoff.

**View Coverage:**

```bash

# Python test coverage

.\venv\Scripts\python.exe -m coverage run -m unittest discover -s tests/python
.\venv\Scripts\python.exe -m coverage report
```

## Test Types

**Unit Tests:**

- Pure functions and algorithmic parsers (`test_retry_utils.py`, `test_paths_and_performance.py`, `math-renderer.test.js`).
- State verification of `Settings` defaults and `.env` parsing (`test_production_config.py`).
- Audio buffer linear interpolation and downmixing (`test_audio_and_transcript.py`).

**Integration Tests:**

- Stateful session flows: `test_answer_modes.py` tests WebSocket message handling, silence detection, question extraction, response style selection, and answer feedback recording.
- Latency budget enforcement: `test_latency_budgets.py` verifies timeout chain math and token caps.

**E2E Tests:**

- Not automated via headless browser to avoid desktop Win32 capture interference. Verified manually or through pre-flight diagnostic checks (`print_startup_diagnostics()`).

## Common Patterns

**Async Testing (Python):**

```python
def test_async_handler(self):
    session, ws = make_session("test_session")
    asyncio.run(session.handle_ask_text({"text": "Explain REST"}))
    self.assertTrue(any("ai_stream" in msg for msg in ws.sent))
```

**Stream Chunk Testing (JavaScript):**

```javascript
it('fixture streamed in small chunks never shows a broken equation', () => {
    const parser = new StreamingMarkdownParser();
    for (let i = 0; i < fixtureText.length; i += 5) {
        const chunk = fixtureText.slice(i, i + 5);
        const html = parser.push(chunk);
        // Verify no orphaned delimiter spans exist in the intermediate DOM
        assert.ok(!html.includes('data-broken-math'));
    }
});
```

---

*Testing analysis: 2026-11-18*
