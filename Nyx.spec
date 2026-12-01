# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the one-folder Nyx build (fastest startup).

Set NYX_BUILD_CONSOLE=1 to keep a console window for debugging. Release builds
are windowed; runtime_hook_nyx.py redirects prints to nyx.log next to the exe.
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
    [],
    exclude_binaries=True,
    name="Nyx",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=console,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Nyx",
)
