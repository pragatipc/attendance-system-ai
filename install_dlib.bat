@echo off
setlocal enabledelayedexpansion

REM Get the Visual Studio 2022 BuildTools paths
for /f "tokens=*" %%i in ('where cl.exe 2^>nul') do set "MSVC_PATH=%%i"
if not defined MSVC_PATH (
    REM Try to find it in the standard location
    set "MSVC_PATH=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.44.35207\bin\HostX64\x64\"
)

REM Set environment variables for CMake and MSVC
set "PATH=C:\Program Files\CMake\bin;%MSVC_PATH%;%PATH%"
set "CMAKE_GENERATOR=Visual Studio 17 2022"
set "CMAKE_GENERATOR_PLATFORM=x64"

REM Change to project directory
cd /d C:\attendance_system_clean

REM Activate venv
call venv\Scripts\activate.bat

REM Install dlib
echo Installing dlib...
python -m pip install dlib --verbose

echo.
echo Installation complete!
pause
