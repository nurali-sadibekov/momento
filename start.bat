@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "APP_NAME=Momento"
set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHON_LAUNCHER="
set "PYTHON_ARGS="

rem Prefer an existing project environment only when it can run Tk.
if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PYTHON_LAUNCHER=%VENV_PYTHON%"
)

rem Prefer the standard Windows Python launcher over MSYS/Git Python.
if not defined PYTHON_LAUNCHER (
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -c "import tkinter" >nul 2>nul
        if not errorlevel 1 (
            set "PYTHON_LAUNCHER=py"
            set "PYTHON_ARGS=-3"
        )
    )
)

rem Fall back to python.exe on PATH, but reject interpreters without Tk.
if not defined PYTHON_LAUNCHER (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import tkinter" >nul 2>nul
        if not errorlevel 1 set "PYTHON_LAUNCHER=python"
    )
)

if not defined PYTHON_LAUNCHER (
    echo [%APP_NAME%] A Python installation with Tcl/Tk was not found.
    echo Install Python 3.10 or newer from python.org and include Tcl/Tk.
    echo Download: https://www.python.org/downloads/windows/
    goto :fail
)

if not exist "%VENV_PYTHON%" (
    echo [%APP_NAME%] Creating the local Python environment...
    "%PYTHON_LAUNCHER%" %PYTHON_ARGS% -m venv "%~dp0.venv"
    if errorlevel 1 (
        echo [%APP_NAME%] Could not create .venv. Check that Python 3.10 or newer is installed.
        goto :fail
    )
)

if not exist "%VENV_PYTHON%" (
    echo [%APP_NAME%] The virtual environment Python was not created.
    goto :fail
)

"%VENV_PYTHON%" -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    echo [%APP_NAME%] The Python environment cannot load Tcl/Tk.
    echo Install Python from python.org with Tcl/Tk support, remove .venv, and run this file again.
    goto :fail
)

"%VENV_PYTHON%" -c "import PIL, numpy, customtkinter" >nul 2>nul
if errorlevel 1 (
    echo [%APP_NAME%] Installing Momento and its Python dependencies...
    "%VENV_PYTHON%" -m pip install --disable-pip-version-check -e "%~dp0.[ffmpeg]"
    if errorlevel 1 (
        echo [%APP_NAME%] Dependency installation failed.
        echo Check your internet connection and try again. FFmpeg can also be installed separately.
        goto :fail
    )
)

echo [%APP_NAME%] Starting...
"%VENV_PYTHON%" -m momento
if errorlevel 1 (
    echo.
    echo [%APP_NAME%] The application exited with an error.
    goto :fail
)
exit /b 0

:fail
echo.
pause
exit /b 1

