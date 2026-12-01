@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "MODE=%~1"
if "%MODE%"=="" set "MODE=onedir"
set "PYTHON=venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

if /i "%MODE%"=="onedir" (
    set "SPEC=Nyx.spec"
    set "OUT=dist\Nyx\Nyx.exe"
) else if /i "%MODE%"=="onefile" (
    set "SPEC=NyxOneFile.spec"
    set "OUT=dist\Nyx.exe"
) else (
    echo Usage: build_exe.bat [onedir^|onefile] [debug]
    echo   onedir   - one folder with Nyx.exe and its dependencies ^(recommended^)
    echo   onefile  - a single Nyx.exe file ^(slower startup^)
    echo   debug    - optional second argument; keeps a console window
    exit /b 1
)

if /i "%~2"=="debug" set "NYX_BUILD_CONSOLE=1"

echo [*] Installing build tools...
"%PYTHON%" -m pip install -r requirements-build.txt
if errorlevel 1 goto :fail

echo [*] Building %MODE% with %SPEC%...
"%PYTHON%" -m PyInstaller --clean --noconfirm "%SPEC%"
if errorlevel 1 goto :fail

echo.
echo [OK] Build finished: %CD%\!OUT!
echo      Put .env and ai_providers.json next to that .exe; Nyx creates them
echo      from the bundled templates on first launch if they are missing.
echo      Windowed builds write diagnostics to nyx.log beside the .exe.
exit /b 0

:fail
echo.
echo [ERROR] Build failed. Re-run with "debug" as the second argument to keep
echo         the console window and see the PyInstaller output.
exit /b 1
