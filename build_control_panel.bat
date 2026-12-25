@echo off
setlocal
cd /d "%~dp0"

title HomeServer V1 - Latest EXE Builder

set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "BUILD_ROOT=%~dp0BuildOutput"
set "OUTPUT=%BUILD_ROOT%\dist"
set "WORK=%BUILD_ROOT%\build"
set "SPEC=%BUILD_ROOT%\specs"

echo ========================================
echo   HomeServer V1 - Latest EXE Build
echo ========================================
echo.

if not exist "%PYTHON%" (
    echo ERROR: Virtual environment Python not found.
    pause
    exit /b 1
)

echo Checking dependencies...

"%PYTHON%" -c "import PyInstaller, fastapi, uvicorn, cryptography, send2trash"
if errorlevel 1 (
    echo ERROR: Required packages are missing.
    echo Run: .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

echo Checking project files...

for %%F in (
    control_panel.py
    server_fastapi.py
    config.py
    files\transfer_service.py
    files\storage.py
    web\FileTransfer.html
) do (
    if not exist "%%F" (
        echo ERROR: Missing %%F
        pause
        exit /b 1
    )
)

if not exist "HTTPS-Certificate-Manager\https_certificate\https_integration.py" (
    echo ERROR: HTTPS Certificate Manager missing.
    pause
    exit /b 1
)

echo Checking application imports...

"%PYTHON%" -c "import server_fastapi; import files.transfer_service; print('Application imports PASS.')"
if errorlevel 1 (
    echo ERROR: Application import check failed.
    pause
    exit /b 1
)

if not exist "%OUTPUT%" mkdir "%OUTPUT%"
if not exist "%WORK%" mkdir "%WORK%"
if not exist "%SPEC%" mkdir "%SPEC%"

echo.
echo Building latest Control Panel EXE...
echo Output: %OUTPUT%
echo.

"%PYTHON%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name HomeServer_ControlPanel ^
    --distpath "%OUTPUT%" ^
    --workpath "%WORK%\HomeServer_ControlPanel" ^
    --specpath "%SPEC%" ^
    --paths "%~dp0HTTPS-Certificate-Manager" ^
    --hidden-import server_fastapi ^
    --hidden-import files.transfer_service ^
    --hidden-import files.storage ^
    --hidden-import send2trash ^
    --hidden-import https_certificate ^
    --hidden-import https_certificate.https_integration ^
    --hidden-import https_certificate.certificate_manager ^
    --hidden-import https_certificate.certificate_web ^
    --hidden-import uvicorn.logging ^
    --hidden-import uvicorn.loops.auto ^
    --hidden-import uvicorn.protocols.http.auto ^
    --collect-all fastapi ^
    --collect-all uvicorn ^
    --collect-all cryptography ^
    --collect-all send2trash ^
    --add-data "%~dp0web;web" ^
    --add-data "%~dp0web;HTTPS-Certificate-Manager\web" ^
    control_panel.py

if errorlevel 1 (
    echo.
    echo BUILD FAILED.
    pause
    exit /b 1
)

if not exist "%OUTPUT%\HomeServer_ControlPanel.exe" (
    echo ERROR: EXE was not created.
    pause
    exit /b 1
)

echo.
echo ========================================
echo   BUILD COMPLETED SUCCESSFULLY
echo ========================================
echo.
echo EXE:
echo %OUTPUT%\HomeServer_ControlPanel.exe
echo.
pause
