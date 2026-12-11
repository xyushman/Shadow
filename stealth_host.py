"""Launch the app under a spoofed parent process.

The window is already excluded from capture (window_manager.py). This adds
process-level cover: the app is created by explorer.exe (or svchost.exe)
rather than by the terminal, so the parent column, the process tree, and the
usual "child of cmd/powershell" heuristic do not point at the terminal.

Usage:
    pythonw stealth_host.py
    python stealth_host.py --parent svchost
    python stealth_host.py --parent explorer --keep-console

Windows only. Other platforms get a normal detached spawn.
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
from pathlib import Path

PROCESS_CREATE_PROCESS = 0x0080
PTA_PARENT_PROCESS = 0x00020000
EXTENDED_STARTUPINFO = 0x00080000
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_GROUP = 0x00000200
CREATE_UNICODE_ENV = 0x00000400
STARTF_USESHOWWINDOW = 1
SW_HIDE = 0
TH32CS_SNAPPROCESS = 2

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.OpenProcess.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.InitializeProcThreadAttributeList.argtypes = [
    ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)
]
k32.UpdateProcThreadAttribute.argtypes = [
    ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
    ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p,
]
k32.CreateProcessW.argtypes = [
    wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL,
    wt.DWORD, ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
]
k32.CreateProcessW.restype = wt.BOOL


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class STARTUPINFO(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("lpReserved", wt.LPWSTR),
        ("lpDesktop", wt.LPWSTR),
        ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD),
        ("dwY", wt.DWORD),
        ("dwXSize", wt.DWORD),
        ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD),
        ("dwYCountChars", wt.DWORD),
        ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("wShowWindow", wt.WORD),
        ("cbReserved2", wt.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wt.HANDLE),
        ("hStdOutput", wt.HANDLE),
        ("hStdError", wt.HANDLE),
    ]


class STARTUPINFOEX(ctypes.Structure):
    _fields_ = [
        ("StartupInfo", STARTUPINFO),
        ("lpAttributeList", ctypes.c_void_p),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wt.HANDLE),
        ("hThread", wt.HANDLE),
        ("dwProcessId", wt.DWORD),
        ("dwThreadId", wt.DWORD),
    ]


def find_pid(exe_name):
    """Return the first process whose image matches exe_name (case-insensitive)."""
    snapshot = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == wt.HANDLE(-1).value:
        return None
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        more = k32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() == exe_name.lower():
                return int(entry.th32ProcessID)
            more = k32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snapshot)
    return None


def quote_arg(value):
    return subprocess.list2cmdline([str(value)])


def app_command(keep_console):
    """Return (executable, arguments, cwd) for the child app."""
    here = Path(__file__).resolve().parent
    python = Path(sys.executable)
    if python.name.lower().startswith("python") and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")
    exe = str(python)
    args = [exe, "-c", "import main; main.main()"]
    return exe, subprocess.list2cmdline(args), str(here)


def spawn_spoofed(exe, command_line, cwd, parent_pid):
    """CreateProcessW with the parent attribute set to parent_pid."""
    size = ctypes.c_size_t(0)
    k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    if not k32.InitializeProcThreadAttributeList(buffer, 1, 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())

    parent = k32.OpenProcess(PROCESS_CREATE_PROCESS, False, parent_pid)
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())
    parent_handle = ctypes.c_void_p(parent)

    try:
        if not k32.UpdateProcThreadAttribute(
            buffer, 0, PTA_PARENT_PROCESS, ctypes.byref(parent_handle),
            ctypes.sizeof(parent_handle), None, None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        startup = STARTUPINFOEX()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.StartupInfo.dwFlags = STARTF_USESHOWWINDOW
        startup.StartupInfo.wShowWindow = SW_HIDE
        startup.lpAttributeList = ctypes.cast(buffer, ctypes.c_void_p)

        info = PROCESS_INFORMATION()
        flags = EXTENDED_STARTUPINFO | CREATE_UNICODE_ENV | CREATE_NEW_GROUP
        flags |= CREATE_NO_WINDOW
        env = None
        ok = k32.CreateProcessW(
            exe, ctypes.create_unicode_buffer(command_line),
            None, None, False, flags, env, cwd,
            ctypes.byref(startup), ctypes.byref(info),
        )
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        k32.CloseHandle(info.hThread)
        k32.CloseHandle(info.hProcess)
        return int(info.dwProcessId)
    finally:
        k32.CloseHandle(parent)


def main():
    parser = argparse.ArgumentParser(description="Start Nyx under a system parent process.")
    parser.add_argument("--parent", default="explorer",
                        help="explorer | svchost | any running image name")
    parser.add_argument("--keep-console", action="store_true",
                        help="Leave this console attached for debugging")
    args = parser.parse_args()

    parent_name = args.parent
    if not parent_name.lower().endswith(".exe"):
        parent_name += ".exe"

    exe, command_line, cwd = app_command(args.keep_console)

    if os.name != "nt":
        subprocess.Popen([exe, "-c", "import main; main.main()"], cwd=cwd,
                         start_new_session=True)
        return 0

    parent_pid = find_pid(parent_name) or find_pid("explorer.exe")
    if not parent_pid:
        print(f"Could not find {parent_name} or explorer.exe.", file=sys.stderr)
        return 2

    try:
        pid = spawn_spoofed(exe, command_line, cwd, parent_pid)
    except OSError as exc:
        print(f"Spoofed spawn failed ({exc}); using a detached spawn.", file=sys.stderr)
        subprocess.Popen([exe, "-c", "import main; main.main()"], cwd=cwd,
                         creationflags=CREATE_NO_WINDOW | CREATE_NEW_GROUP,
                         close_fds=True)
        pid = 0

    print(f"Nyx started under {parent_name} (parent pid {parent_pid}, app pid {pid})")
    if not args.keep_console:
        try:
            k32.FreeConsole()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
