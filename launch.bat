@echo off
REM Simple startup script for the attendance system
REM Uses simplified recognition (no dlib/face_recognition required)

cd /d C:\attendance_system_clean

REM Activate venv
call venv\Scripts\activate.bat

REM Install basic dependencies only
echo Installing basic dependencies...
python -m pip install -q opencv-python numpy Pillow click colorama

REM Run the application
echo.
echo Starting Attendance System...
python main.py

pause
