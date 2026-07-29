@echo off
REM Set up Visual Studio environment and install dependencies
setlocal enabledelayedexpansion

REM Add CMake to PATH
set "PATH=C:\Program Files\CMake\bin;%PATH%"

REM Set up Visual Studio environment
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\Common7\Tools\VsDevCmd.bat" -arch=x64

REM Navigate to project directory
cd /d "C:\Users\ASUS\Desktop\attendance_system (1) (1)\attendance_system"

REM Activate venv and install requirements
call venv\Scripts\activate.bat
python -m pip install -r requirements.txt

pause
