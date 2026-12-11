@echo off
setlocal enabledelayedexpansion

:: ====================================================
:: Nyx Application Launcher
:: ====================================================
:: This batch file will:
:: 1. Check if Python is installed
:: 2. Recreate the virtual environment if it is missing or broken
:: 3. Install dependencies when requirements.txt changes
:: 4. Launch the Nyx application
:: ====================================================

cd /d "%~dp0"

echo.
echo ====================================================
echo           NYX APPLICATION LAUNCHER
echo ====================================================
echo.

:: Prefer the Windows py launcher. A bare `python` on PATH may be a
:: MSYS2/Cygwin interpreter, which creates a POSIX venv (venv/bin) that
:: Windows Python cannot use.
set "PY_CMD=py -3"
%PY_CMD% --version >nul 2>&1
if errorlevel 1 (
    set "PY_CMD=python"
)

echo [1/5] Checking Python installation...
%PY_CMD% --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH!
    echo Please install Python 3.9+ from https://python.org
    echo Make sure to check "Add Python to PATH" during installation
    exit /b 1
)

:: Get Python version for display
for /f "tokens=2" %%i in ('%PY_CMD% --version 2^>^&1') do set "PYTHON_VERSION=%%i"
echo    Found Python %PYTHON_VERSION%
%PY_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.9 or newer is required.
    echo Please upgrade Python from https://python.org
    exit /b 1
)
echo.

:: A valid Windows venv always contains Scripts\python.exe. A venv created by
:: MSYS2/Cygwin contains bin\python instead, so check the Windows path and
:: recreate the environment when it is absent.
set "VENV_PY=venv\Scripts\python.exe"
echo [2/5] Checking virtual environment...
if not exist "%VENV_PY%" (
    echo    Virtual environment missing or broken, recreating...
    %PY_CMD% -m venv venv --clear
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment!
        echo Make sure you have the 'venv' module available
        exit /b 1
    )
    if not exist "%VENV_PY%" (
        echo ERROR: The interpreter created a non-Windows virtual environment.
        echo Install Python from https://python.org and ensure `py -3` works.
        exit /b 1
    )
    set "NEW_VENV=1"
    echo    Virtual environment created successfully
) else (
    echo    Virtual environment found
)
echo.

echo [3/5] Checking virtual environment interpreter...
"%VENV_PY%" --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: %VENV_PY% is not runnable. Delete the venv folder and retry.
    exit /b 1
)
echo    Virtual environment ready
echo.

:: Install dependencies only when requirements.txt changed since the last
:: successful install (a copy is kept in the venv). A normal launch then needs
:: no network: pip used to run on every start, and with no internet its pip
:: self-upgrade retried for 2+ minutes before Nyx could open.
echo [4/5] Checking dependencies...
set "REQ_STAMP=venv\requirements.installed.txt"
if defined NEW_VENV (
    echo    Upgrading pip...
    "%VENV_PY%" -m pip install --upgrade pip --quiet --timeout 60
    if errorlevel 1 (
        echo WARNING: Failed to upgrade pip, continuing anyway...
    )
)
fc /b requirements.txt "%REQ_STAMP%" >nul 2>&1
if errorlevel 1 (
    echo    Installing requirements from requirements.txt...
    "%VENV_PY%" -m pip install -r requirements.txt --quiet --timeout 60 --disable-pip-version-check
    if errorlevel 1 (
        echo ERROR: Failed to install dependencies!
        echo Please check requirements.txt and your internet connection
        exit /b 1
    )
    copy /y requirements.txt "%REQ_STAMP%" >nul
    echo    Dependencies installed successfully
) else (
    echo    Dependencies up to date
)
echo.

:: The app auto-creates .env from .env.example on first launch. Remind the
:: user to fill in real keys so live transcription and AI answers work.
if not exist ".env" (
    echo NOTE: .env will be created from .env.example on first launch.
    echo Remember to add a real DEEPGRAM_API_KEY and provider keys.
    echo.
)

:: Launch the application with the venv interpreter directly. Activating the
:: venv is unnecessary and can silently fall back to a system Python.
echo [5/5] Starting Nyx application...
echo    Launching main.py...
echo.
echo ====================================================
echo           APPLICATION STARTING...
echo ====================================================
echo.
echo Press Ctrl+C to stop the application
echo.

"%VENV_PY%" main.py
set "APP_EXIT=%errorlevel%"

:: Handle application exit
echo.
echo ====================================================
echo           APPLICATION STOPPED
echo ====================================================
echo.

if not "%APP_EXIT%"=="0" (
    echo Application exited with an error code: %APP_EXIT%
    echo Check the output above for error details
) else (
    echo Application exited normally
)

echo.
exit /b %APP_EXIT%
