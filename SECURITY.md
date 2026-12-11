# Security policy

## Reporting a vulnerability

Open a private security advisory on the repository, or contact the maintainers
directly. Do not open a public issue for a vulnerability that exposes user data
or API keys. Include the affected file, the reproduction, and the impact.

## Secrets

Nyx reads credentials from two files:

| File | Contents | Version control |
|---|---|---|
| `.env` | Deepgram key and runtime settings | Ignored |
| `ai_providers.json` | Provider keys and model lists | Ignored |

Templates (`.env.example`, `ai_providers.example.json`) contain placeholders
only. If a real key is ever committed, rotate it at the provider immediately;
removing the commit is not enough because the key remains in history.

## Local data

The application runs a local FastAPI server bound to `127.0.0.1` and stores
session state in memory. No telemetry is sent anywhere. Network traffic goes
only to the providers configured in `ai_providers.json` and to Deepgram.
