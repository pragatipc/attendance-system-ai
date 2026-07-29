@echo off
setlocal
cd /d "%~dp0"

if not exist venv311\Scripts\python.exe (
    echo Virtual environment not found. Please create it first with:
    echo py -3.11 -m venv venv311
    exit /b 1
)

call venv311\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

python -m PyInstaller --noconfirm --onefile --windowed --name "AI_Attendance_System" --collect-all insightface --collect-all cv2 main.py

if exist dist\AI_Attendance_System.exe (
    echo.
    echo Build complete.
    echo Executable: dist\AI_Attendance_System.exe
) else (
    echo Build failed. Check the output above.
    exit /b 1
)
