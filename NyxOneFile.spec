# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a single-file Nyx.exe.

Slower to start than the one-folder build (the bundle is unpacked to a temporary
directory on every launch), but produces one redistributable file. User config
is still written next to the .exe, never into the temporary bundle.

Set NYX_BUILD_CONSOLE=1 to keep a console window for debugging.
"""

import os

console = os.environ.get("NYX_BUILD_CONSOLE", "0") == "1"

datas = [
    ("web", "web"),
    (".env.example", "."),
    ("ai_providers.example.json", "."),
]

hiddenimports = [
    "webview.platforms.winforms",
    "clr",
    "pythoncom",
    "pywintypes",
    "win32clipboard",
    "win32gui",
    "win32con",
    "pyaudiowpatch",
    "aiofiles",
    "orjson",
    "httpx",
    "requests",
    "openai",
    "deepgram",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.wsproto_impl",
    "PIL.ImageGrab",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "tkinter",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["runtime_hook_nyx.py"],
    excludes=["matplotlib", "pytest", "IPython", "numpy.testing"],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Nyx",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    onefile=True,
    console=console,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
