# Nyx

Nyx is a desktop study companion for students. It listens to a live class or a
recorded lecture, writes the transcript as you go, and turns any question the
speaker asks into a structured answer on a second pane. When the material is on
screen instead of in the air - a slide, a problem set, a diagram - you capture it
and Nyx explains it, step by step, in your language of choice.

It runs as a small always-on-top overlay beside your notes. No second monitor,
no switching tabs, no lost thread while you are still writing.

The primary target is **Windows 10/11**. A macOS port is in progress on the
[`macos`](https://github.com/xyushman/Shadow/tree/macos) branch.

[![Windows 10/11](https://img.shields.io/badge/Windows-10%2F11-0078D6?style=flat&logo=windows&logoColor=white)](#requirements)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9+-3776AB?style=flat&logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](#license)

## Why students use it

- **A lecture moves once.** Miss a definition while writing the previous one and
  the rest of the hour is guesswork. Nyx keeps the whole hour, in order, with the
  speaker separated from you.
- **Questions arrive mid-thought.** "What is a race condition?" is answered about
  a second after the speaker stops, so the explanation lands while the lecture is
  still on that topic.
- **Slides and problem sets are visual.** A screenshot of the exercise is read
  like a tutor would read it: restate the task, give the method, give the code or
  the steps, name the complexity.
- **Study time is not screen time.** The overlay can be excluded from your own
  recordings and screen shares, so a session recording shows the lecture, not the
  notes app.

## What it does

- **Live transcription.** Deepgram streaming speech-to-text, one continuous
  session. The lecturer's voice and yours are labelled separately, so the
  transcript reads as a dialogue rather than a wall of text.
- **One card per utterance.** A sentence boundary is not a question. The answer
  fires on a real pause (Deepgram `UtteranceEnd`), so a three-sentence question
  becomes one prompt and one answer, not three half-answers.
- **Fast answers.** Warm questions are answered in roughly 0.6-1.6 s; the first
  one in a session takes a little longer while the provider chain settles.
- **Screenshot explainer.** Capture up to four screenshots, queue them, and
  process them as a batch. The content type (code, diagram, math, schema, plain
  text) is detected and the explanation adapts.
- **Study modes.** A session can be set up for a live class, coding practice,
  spoken practice, system design, a mixed review, or an adaptive mix that follows
  whatever the material turns into.
- **Multi-provider AI.** Gemini, Cerebras, Groq and OpenRouter, with a primary
  and secondary model, automatic failover, per-provider key rotation, and
  per-model cooldowns. A provider that is out of credit or holding a dead key is
  parked instead of retried on every question.
- **Prompt-free audio.** On Windows, Nyx reads the microphone and the system
  audio (WASAPI loopback) directly, so there is no browser permission dialog and
  no "sharing your screen" badge. Browser capture is used only when native
  devices are unavailable.
- **Overlay window.** Transparent, always-on-top, adjustable opacity, optional
  click-through "ghost" mode, and global hotkeys so the overlay never needs
  focus.
- **Private by default.** The window can be excluded from screen capture
  (`WDA_EXCLUDEFROMCAPTURE`) and hidden from the taskbar and Alt+Tab
  (`WS_EX_TOOLWINDOW`).
- **Bring your own keys.** Every supported provider has a free tier. Nyx has no
  subscription, no account, and no server of its own.

## Study modes

| Mode | What it is for |
|---|---|
| Live Class | Following a lecture or a tutorial in real time. Notes build as the speaker talks. |
| Adaptive Practice | Material that changes shape - a lecture that turns into a coding exercise. |
| Coding Practice | Algorithm and implementation problems, answered with code first and complexity after. |
| Spoken Practice | Explaining concepts out loud, competency and situational questions. |
| System Design | Architecture, scale, and trade-offs, argued step by step. |
| Mixed Review | Coding, spoken, and design practice in one session. |

Each mode changes the prompt: a coding answer leads with code, a spoken answer
leads with a short structure you can say out loud, a design answer leads with the
requirements and the first bottleneck.

## Requirements

| Requirement | Details |
|---|---|
| Operating system | Windows 10 or 11 (fully supported). macOS is a work-in-progress port on the [`macos`](https://github.com/xyushman/Shadow/tree/macos) branch. |
| Python | 3.9 or newer. On Windows, enable **Add Python to PATH** during installation. |
| Microphone | Any input device (built-in, headset, or USB). |
| Internet | Required for speech-to-text and LLM provider calls. |
| API keys | Deepgram plus at least one LLM provider. All free. |

## Installation

### Option A: Automated launcher (recommended)

Double-click `run.bat`. It checks for Python, creates the virtual environment,
installs or updates dependencies, and starts the app.

### Option B: Manual setup

```bash
git clone https://github.com/xyushman/Shadow
cd Shadow

python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt
```

### Option C: Silent launch

Double-click `silent_run.vbs` to start the app with no visible terminal window.

### Option D: Windows `.exe` (no Python install needed on target machines)

Build from a developer machine:

```bat
build_exe.bat
```

This produces `dist\Nyx\Nyx.exe` (one folder, fastest startup). For a single
redistributable file use `build_exe.bat onefile`, which produces `dist\Nyx.exe`
(slower startup, since the bundle is unpacked on each launch). Add `debug` as the
second argument, e.g. `build_exe.bat onedir debug`, to keep a console window while
diagnosing a build.

The build script installs `requirements-build.txt` into `venv` and creates the
bundle from `Nyx.spec` / `NyxOneFile.spec`. Copy the whole output folder (or the
single `.exe`) to the target machine. On first launch Nyx creates `.env` and
`ai_providers.json` **next to the `.exe`** from the bundled templates; edit those
two files there to add your keys. They stay outside the bundle, so an update never
overwrites them. Release builds have no console window - check `nyx.log` beside
the `.exe` for startup diagnostics.

## Using Nyx

1. Run the app (`run.bat`, `python main.py`, or `silent_run.vbs`).
2. Complete onboarding: your name, the course or role you are studying for, and
   the AI models you want to use.
3. The pre-flight check validates the microphone, the backend, Deepgram, and each
   configured provider. Fix anything red, then start the session.
4. During the session the overlay stays on top of whatever you are reading.

### The live workspace

The session view has two panes:

- **Transcript (left).** The speaker's words accumulate into one card per
  utterance and close when they stop. Interim text appears while they are still
  talking, so you can read along.
- **Answers (right).** The latest answer is shown large; `All` keeps the full
  history. A composer at the bottom takes a typed or pasted question at any time
  (`Alt + C`), and the answer appears beside the transcript.

The status pill shows `Listening`, `Thinking`, `Paused`, or `Ready`.

### Screenshot explainer

1. Press `Alt + S` to capture the screen (up to four shots queue up).
2. Press `Alt + P` to process the queue.
3. Nyx reads the image: it restates the problem, explains the approach, and for a
   coding task returns code first, then complexity.

Vision mode (`Alt + V`) mutes the microphone; it is not required in order to take
a screenshot. A screenshot can be analysed in any live session.

### Hotkeys

All hotkeys are global: they work while the overlay is unfocused, including
inside a full-screen lecture window or a slide deck. They are registered with
`RegisterHotKey`, so Nyx installs no keyboard hook.

| Category | Hotkey | Action |
|---|---|---|
| Window | `Alt + Shift + S` | Enter stealth mode (hide the overlay) |
| | `Alt + Z` | Show / hide the overlay (peek) |
| | `Alt + X` | Toggle ghost mode (click-through) |
| | `Alt + 1 / 2 / 3` | Opacity 40% / 70% / 100% |
| | `Alt + I` / `Alt + J` | Move window up / down |
| | `Alt + Left` / `Alt + Right` | Move window left / right |
| Scrolling | `Alt + Up` / `Alt + Down` | Scroll up / down (hold for continuous) |
| Capture | `Alt + S` | Capture a screenshot |
| | `Alt + P` | Process the screenshot queue |
| | `Alt + R` | Clear the screenshot queue |
| | `Alt + V` | Toggle vision mode (mutes the microphone) |
| | `Alt + T` | Switch vision model |
| Answering | `Alt + A` | Toggle automatic answering |
| | `Alt + C` | Ask the clipboard / a typed question |
| | `Alt + M` | Mute the microphone input to Nyx |
| | `Alt + U` | Universal mute (pause listening) |
| | `Alt + D` | Toggle concise / detailed answers |
| | `Alt + G` / `Alt + B` | Mark the last answer helpful / missed |
| Models | `Alt + Q` / `Alt + W` | Switch to primary / secondary model |
| | `Alt + E` | Auto-select the best available model |
| Session | `Alt + O` | Reset the session |

## Configuration

### `.env`

Copy `.env.example` to `.env` and fill in your values. The file is git-ignored.

| Key | Purpose |
|---|---|
| `DEEPGRAM_API_KEY` | Speech-to-text. Required. |
| `LLM_MAX_TOKENS` | Answer length cap. 900 is spoken-length; raise it for essay answers. |
| `TRANSCRIPT_SETTLE_MS` | Safety window after the last transcript segment. `UtteranceEnd` normally fires first. |
| `LIVE_ANSWER_BUDGET_S` | Whole provider chain for a spoken question. |
| `VISION_MAX_TOKENS` | Screenshot answer cap. Lower it if a provider rejects the request on credit. |
| `STEALTH_MODE` | `invisible` (default) hides the overlay from your own recordings; `blackout` is the older capture-exclusion mode. |

### `ai_providers.json`

This file lists providers, keys, models, and which model is the default. Copy
`ai_providers.example.json` to `ai_providers.json` and edit it. It is git-ignored
because it holds real keys.

```json
[
  {
    "name": "Gemini",
    "baseURL": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "apiKeys": ["KEY_1", "KEY_2"],
    "models": [{ "modelName": "gemini-3.8-flash" }],
    "visionModels": [{ "modelName": "gemini-3.8-flash" }],
    "supportsVision": true,
    "defaultModel": "gemini-3.8-flash",
    "defaultVisionModel": "gemini-3.8-flash",
    "maxImages": 4
  }
]
```

- `apiKeys` is a rotation pool. Rate-limited keys cool down and are skipped; a
  key that is rejected outright parks the whole provider for five minutes.
- Any OpenAI-compatible endpoint works. Groq, Cerebras, and OpenRouter are
  pre-wired in the example file.
- `maxImages` caps the screenshot batch per model. Smaller models accept fewer
  images.

You can also edit both files from **Advanced Config** inside the app, which
validates a key before saving it and reports the reason when it fails (invalid
key, no credit, timeout).

## How it works

```
microphone ----\
                >-- native WASAPI capture -- stereo split --> Deepgram (nova-3)
system audio ---/        (or browser capture)                      |
                                                                   v
                                                     speaker-labelled transcript
                                                                   |
                                              UtteranceEnd -> settle window
                                                                   v
                                                    prompt builder -> provider chain
                                                                   |
                                                          streaming answer (right pane)
```

- **Audio.** `services/audio_capture.py` opens the default microphone and the
  default output device as a loopback, resamples both to 48 kHz, and interleaves
  them into one stereo stream (mic on channel 0, system on channel 1). Deepgram
  multichannel then gives each voice its own channel, which is what makes
  speaker labelling exact instead of a diarization guess.
- **Speech-to-text.** `services/stt_service.py` streams to Deepgram with
  `endpointing=300` and `utterance_end_ms=1000`, and reconnects with exponential
  backoff on a dropped socket.
- **Answering.** `api/session_manager.py` accumulates final segments per
  utterance, answers on `UtteranceEnd` (with a sentence-level timer as a fallback
  if the event is lost), and streams the reply over the WebSocket.
- **Providers.** `services/llm_service.py` walks the primary model, its alternate
  models, then the secondary preset, with key rotation and per-model cooldowns.
  `services/vision_service.py` does the same for screenshots.
- **UI.** A pywebview window over a FastAPI backend serves the HTML/CSS/JS in
  `web/`. `window_manager.py` owns capture exclusion, always-on-top, ghost mode,
  and the global hotkeys.

### Project layout

```
main.py                 entry point: pywebview window, FastAPI app, service boot
api/                    WebSocket session, config API, per-session state
core/                   settings, prompts, paths, retry helpers, key resolution
services/               audio capture, STT, LLM, vision, context
web/                    the overlay UI (HTML, CSS, ES modules)
tests/python/           backend unit tests (pytest)
tests/js/               UI unit tests (node --test)
```

## Testing

```bash
# backend
venv\Scripts\python -m pytest -q
venv\Scripts\python -m ruff check .

# UI
npm test
```

`tests/python` covers the answer trigger, transcript accumulation, provider
fallbacks and cooldowns, audio mixing, path resolution, and the startup checks.
`tests/js` covers the transcript and answer rendering, the state machine, and the
message handlers.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| No transcript at all | Deepgram rejected the socket or the key. Check `nyx.log` / the console for `HTTP 400` or `401`. A bad transcription parameter is rejected the same way as a bad key. |
| Transcript works, no answer | The utterance was not recognised as a question. A bare statement ("So, today we cover trees") waits for the rest; use the answer-now button in the header to answer the buffered text. |
| Answers are slow on the first question | The primary model is rate limited and the chain is walking fallbacks. The model that worked is remembered, so later questions are fast. |
| "Rate limit reached" | Every key for that model is cooling down. Add a key, switch preset (`Alt + Q` / `Alt + W`), or wait for the cooldown. |
| Provider test fails with "invalid API key" | The key is wrong or revoked. The panel now names the reason instead of a generic failure. |
| Provider test fails with "no credit" | The account is out of balance. OpenRouter, for example, needs credit even for cheap models. |
| Screenshot returns "vision analysis failed" | Every configured vision model was rejected. Check the vision model in Advanced Config; the console names each provider and reason. |
| Overlay does not appear in a recording | That is the point. Set `STEALTH_MODE=blackout` if you want the older capture-exclusion behaviour instead. |
| No audio device found | `pyaudiowpatch` needs a working default input and output. Plug in the headset before starting the session; the app lists the devices it opened in the console. |

## Privacy and responsible use

- **Everything runs locally.** The overlay, the transcript, and the notes stay on
  your machine. The only outbound traffic is to the speech-to-text and AI
  providers you configured, using your own keys.
- **Nothing is uploaded to a Nyx server.** There is no Nyx server.
- **It is a study aid.** Use it to keep up with a lecture, to unpack a problem
  set, or to check your own explanation. Do not use it to misrepresent what you
  know: your institution's rules on exams and graded work still apply, and a
  transcript you did not write is not a substitute for understanding the
  material.

## Documentation

| Document | Description |
|---|---|
| [PROCTORING_STEALTH_GUIDE.md](PROCTORING_STEALTH_GUIDE.md) | Capture protection and detection notes |
| [SECURITY.md](SECURITY.md) | Vulnerability reporting and secret handling |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup and pull request rules |
| [FEATURE_LIST.md](FEATURE_LIST.md) | Detailed feature inventory |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports and pull requests are
welcome; run `pytest`, `ruff`, and `npm test` before opening one.

## License

MIT. See [LICENSE](LICENSE).





