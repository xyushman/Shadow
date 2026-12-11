@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "MODE=%~1"
if "%MODE%"=="" set "MODE=onedir"

:: Prefer the project venv so the build uses the same interpreter that runs the
:: app. Fall back to the Windows py launcher, then PATH. A bare `python` may be
:: an MSYS2 interpreter that cannot load the Windows-only dependencies.
set "PY_CMD=venv\Scripts\python.exe"
if not exist "%PY_CMD%" set "PY_CMD=py -3"
%PY_CMD% --version >nul 2>&1
if errorlevel 1 set "PY_CMD=python"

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
%PY_CMD% -m pip install -r requirements-build.txt
if errorlevel 1 goto :fail

echo [*] Building %MODE% with %SPEC%...
%PY_CMD% -m PyInstaller --clean --noconfirm "%SPEC%"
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
