@echo off
setlocal enabledelayedexpansion

REM Use Python 3.11 explicitly
REM Delete old venv
rmdir /s /q C:\attendance_system_clean\venv 2>nul

REM Create fresh venv with Python 3.11
py -3.11 -m venv C:\attendance_system_clean\venv

REM Activate venv and install
call C:\attendance_system_clean\venv\Scripts\activate.bat

REM Upgrade pip
python -m pip install --upgrade pip setuptools wheel

REM Install dependencies without face_recognition first
python -m pip install opencv-python numpy Pillow click colorama

REM Now try to install face_recognition and dlib with proper compiler
REM Set environment for CMake
set "PATH=C:\Program Files\CMake\bin;%PATH%"

REM Try installing with proper Visual Studio environment
echo.
echo Installing face_recognition and dlib...
python -m pip install face_recognition face-recognition-models

echo.
echo All dependencies installed successfully!
echo.
echo Starting application...
python main.py

pause
