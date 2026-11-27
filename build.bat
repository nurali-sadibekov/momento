@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem Usage: build.bat [version]      e.g. build.bat v0.0.1   or   build.bat 0.1
rem Output: dist\Momento-Setup.exe

set "APP_NAME=Momento"
set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
rem Scratch files live in a temp folder that is deleted at the end.
set "WORK=%TEMP%\momento-build-%RANDOM%%RANDOM%"
set "STAGING=%WORK%\app"

set "VERSION=%~1"
if not defined VERSION set /p "VERSION=Version (e.g. v0.0.1 or 0.1): "
if not defined VERSION (
    echo [%APP_NAME%] A version is required.
    goto :fail
)
rem Any text is fine, except characters Windows does not allow in file names.
echo %VERSION%| findstr /r /c:"[\\/:*?<>|]" >nul
if not errorlevel 1 (
    echo [%APP_NAME%] The version cannot contain these characters: \ / : * ? less-than greater-than pipe
    goto :fail
)
set "EXE_NAME=%APP_NAME%-%VERSION%"

rem Find Inno Setup first so a missing installer tool fails fast, before the long build.
set "ISCC="
for %%P in ("%ProgramFiles%\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
    if exist %%P set "ISCC=%%~P"
)
if not defined ISCC for /f "delims=" %%I in ('where ISCC 2^>nul') do set "ISCC=%%I"
if not defined ISCC (
    echo [%APP_NAME%] Inno Setup is required to create Momento-Setup.exe.
    echo Install it with:  winget install JRSoftware.InnoSetup
    echo Then run build.bat again.
    goto :fail
)

rem Reuse the project environment from start.bat, or create it.
if not exist "%VENV_PYTHON%" (
    echo [%APP_NAME%] Creating the local Python environment...
    where py >nul 2>nul
    if not errorlevel 1 (py -3 -m venv "%~dp0.venv") else (python -m venv "%~dp0.venv")
    if errorlevel 1 (
        echo [%APP_NAME%] Could not create .venv. Install Python 3.10 or newer with Tcl/Tk.
        goto :fail
    )
)

echo [%APP_NAME%] Installing build dependencies...
"%VENV_PYTHON%" -m pip install --disable-pip-version-check -q -r "%~dp0requirements.txt" pyinstaller
if errorlevel 1 (
    echo [%APP_NAME%] Dependency installation failed. Check your internet connection.
    goto :fail
)

echo [%APP_NAME%] Building the application...
"%VENV_PYTHON%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "%EXE_NAME%" ^
    --distpath "%STAGING%" --workpath "%WORK%\work" --specpath "%WORK%" ^
    --add-data "%~dp0momento\assets\fonts;momento/assets/fonts" ^
    --collect-all customtkinter ^
    --collect-all imageio_ffmpeg ^
    "%~dp0run_momento.py"
if errorlevel 1 (
    echo [%APP_NAME%] The build failed.
    goto :fail
)

echo [%APP_NAME%] Creating the installer...
"%ISCC%" /Q "/DAppVersion=%VERSION%" "/DSourceExe=%STAGING%\%EXE_NAME%.exe" "/DOutputDir=%~dp0dist" "%~dp0installer.iss"
if errorlevel 1 (
    echo [%APP_NAME%] The installer could not be created.
    goto :fail
)

rmdir /s /q "%WORK%" 2>nul
echo.
echo [%APP_NAME%] Installer: %~dp0dist\Momento-Setup.exe
exit /b 0

:fail
if defined WORK rmdir /s /q "%WORK%" 2>nul
echo.
pause
exit /b 1
