"""Path resolution that works from source and from a frozen (PyInstaller) build.

Two kinds of files are deliberately kept apart:

* **resources** - read-only files shipped with Nyx (``web`` UI,
  ``.env.example``, ``ai_providers.example.json``). In a frozen build PyInstaller
  unpacks these into ``sys._MEIPASS``. They must never be written to.
* **config** - writable files holding the user's own keys (``.env``,
  ``ai_providers.json``). In a frozen build these live *next to the .exe* so
  they survive reinstalls and can be edited or backed up by the user.

This module has no third-party imports so it is safe to use from the very
first lines of ``main.py``.
"""

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle rather than the source tree."""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Root of the bundled, read-only resources."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    return Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    """Writable directory for user configuration.

    Source runs keep the historical behaviour (repo root). Frozen runs use the
    directory containing the executable, which works for both the one-folder
    and one-file builds.
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """Absolute path to a read-only file shipped with the application."""
    return app_root().joinpath(*parts)


def config_path(filename: str) -> Path:
    """Absolute path to a writable user configuration file."""
    return config_dir() / filename
