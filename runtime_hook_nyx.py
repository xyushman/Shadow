"""PyInstaller runtime hook for Nyx.

Windowed (console-free) Windows builds start with ``sys.stdout``/``sys.stderr``
set to ``None``. The code base prints diagnostic messages in many places, which
would otherwise crash with ``AttributeError``. Redirect them to a log file next
to the executable instead. Normal console builds are unaffected.
"""

import sys
from pathlib import Path

if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
    try:
        log_file = Path(sys.executable).resolve().parent / "nyx.log"
        stream = open(log_file, "a", encoding="utf-8", errors="replace")
    except Exception:
        stream = None
    if stream is not None:
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
