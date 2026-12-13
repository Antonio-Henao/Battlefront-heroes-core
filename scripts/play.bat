@echo off
setlocal enabledelayedexpansion

REM ============================================================================
REM Battlefront Heroes Core — Local Preservation Launcher (Windows)
REM Usage:
REM   scripts\play.bat                  -> Start local RPC server + Adobe AIR
REM   scripts\play.bat --server-only    -> Start only the local RPC server
REM   scripts\play.bat --reset-save     -> Back up save.json and start fresh
REM   scripts\play.bat --skip-tutorial  -> Skip tutorial on a fresh save
REM ============================================================================

for %%I in ("%~dp0..") do set "PROJECT_DIR=%%~fI"

if exist "%PROJECT_DIR%\.env" (
  for /f "usebackq tokens=1,* delims==" %%A in ("%PROJECT_DIR%\.env") do (
    set "LINE=%%A"
    if not "!LINE!"=="" if not "!LINE:~0,1!"=="#" set "%%A=%%B"
  )
)

if "%HOST%"=="" set "HOST=127.0.0.1"
if "%PORT%"=="" set "PORT=8080"
if "%CLIENT_ASSETS_DIR%"=="" set "CLIENT_ASSETS_DIR=%PROJECT_DIR%\client_assets"
if "%APP_XML%"=="" set "APP_XML=META-INF\AIR\application.xml"
if "%SAVE_PATH%"=="" set "SAVE_PATH=%PROJECT_DIR%\data\save.json"
if "%BACKUP_DIR%"=="" set "BACKUP_DIR=%PROJECT_DIR%\data\backups"
if "%SKIP_TUTORIAL%"=="" set "SKIP_TUTORIAL=0"

set "RESET_SAVE=0"
set "SERVER_ONLY=0"

:parse_args
if "%~1"=="" goto after_args
if /I "%~1"=="--reset-save" set "RESET_SAVE=1"
if /I "%~1"=="--skip-tutorial" set "SKIP_TUTORIAL=1"
if /I "%~1"=="--server-only" set "SERVER_ONLY=1"
if /I "%~1"=="-h" goto show_help
if /I "%~1"=="--help" goto show_help
shift
goto parse_args

:show_help
echo Usage: scripts\play.bat [--server-only] [--reset-save] [--skip-tutorial]
echo Configure HOST, PORT, CLIENT_ASSETS_DIR, and AIR_ADL_PATH in .env (copy from .env.example).
exit /b 0

:after_args
where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3 not found in PATH. Install Python 3.10+ from python.org.
  exit /b 1
)

if "%RESET_SAVE%"=="1" (
  if exist "%SAVE_PATH%" (
    if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"
    copy /Y "%SAVE_PATH%" "%BACKUP_DIR%\save_reset_%RANDOM%.json" >nul
    del /F /Q "%SAVE_PATH%"
    echo [INFO] Previous save backed up to %BACKUP_DIR%.
  )
)

if "%SERVER_ONLY%"=="1" (
  echo [INFO] Starting local RPC server at http://%HOST%:%PORT%/rpc/
  python -u "%PROJECT_DIR%\rpc_codec.py" --serve --host %HOST% --port %PORT%
  exit /b %errorlevel%
)

if "%AIR_ADL_PATH%"=="" (
  echo [ERROR] AIR_ADL_PATH is not set. Configure it in .env or run with --server-only.
  exit /b 1
)
if not exist "%AIR_ADL_PATH%" (
  echo [ERROR] Adobe AIR adl.exe not found at: %AIR_ADL_PATH%
  exit /b 1
)
if not exist "%CLIENT_ASSETS_DIR%\%APP_XML%" (
  echo [ERROR] Client descriptor not found: %CLIENT_ASSETS_DIR%\%APP_XML%
  echo         Place your legally obtained client files in %CLIENT_ASSETS_DIR%.
  exit /b 1
)

if not exist "%PROJECT_DIR%\data" mkdir "%PROJECT_DIR%\data"
echo [INFO] Starting local RPC server at http://%HOST%:%PORT%/rpc/...
start "BFH_Local_RPC" /MIN cmd /c "python -u "%PROJECT_DIR%\rpc_codec.py" --serve --host %HOST% --port %PORT% > "%PROJECT_DIR%\data\server.log" 2>&1"
timeout /t 2 /nobreak >nul

echo [INFO] Launching Adobe AIR client...
pushd "%CLIENT_ASSETS_DIR%"
"%AIR_ADL_PATH%" -profile mobileDevice "%APP_XML%" .
popd

echo [INFO] Stopping local RPC server...
taskkill /FI "WINDOWTITLE eq BFH_Local_RPC*" /T /F >nul 2>&1
endlocal
