# AI Attendance System

A **deep-learning-powered face attendance system** built in Python using:

- **InsightFace (ArcFace / MobileNet)** — 512-dim face embeddings, accurate even with many registered students
- **ONNX Runtime** — fast CPU inference for the face detection + recognition models
- **OpenCV** — webcam capture and frame drawing
- **CustomTkinter** — modern dark-themed GUI with embedded live camera feed
- **SQLite** — stores student records and attendance logs

---

## Project Structurecd C:\attendance_system_clean
py -3.11 -m venv venv311
venv311\Scripts\activate.bat
pip install -r requirements.txt insightface onnxruntime customtkinter
python main.pycd C:\attendance_system_clean
py -3.11 -m venv venv311
venv311\Scripts\activate.bat
pip install -r requirements.txt insightface onnxruntime customtkinter
python main.pycd C:\attendance_system_clean
py -3.11 -m venv venv311
venv311\Scripts\activate.bat
pip install -r requirements.txt insightface onnxruntime customtkinter
python main.pycd C:\attendance_system_clean
py -3.11 -m venv venv311
venv311\Scripts\activate.bat
pip install -r requirements.txt insightface onnxruntime customtkinter
python main.pycd C:\attendance_system_clean
py -3.11 -m venv venv311
venv311\Scripts\activate.bat
pip install -r requirements.txt insightface onnxruntime customtkinter
python main.py

```
attendance_system_clean/
├── main.py              # Entry point — launches the GUI
├── database.py          # SQLite helpers (students + attendance tables)
├── recognition.py       # InsightFace registration & recognition engine
├── gui.py               # CustomTkinter dark UI with embedded camera feed
├── requirements.txt     # Python dependencies
├── run.bat              # One-click launcher (Windows)
├── README.md
├── dataset/             # Saved face preview images (auto-created)
├── database/            # SQLite DB file lives here (auto-created)
├── exports/             # CSV exports go here (auto-created)
└── venv311/             # Python 3.11 virtual environment
```

---

## Requirements

| Requirement | Version |
|-------------|---------|
| Python | **3.11** (required — use `py -3.11`) |
| insightface | 1.0+ |
| onnxruntime | 1.26+ |
| opencv-python | 4.8+ |
| customtkinter | 5.2+ |
| Pillow | 9.0+ |
| numpy | 1.24+ |

> **No CMake, no Visual Studio Build Tools, no dlib compilation needed.**
> InsightFace downloads its ONNX models automatically on first run (~14 MB).

---

## Setup & Run

### 1. Create the virtual environment (one time)

```bat
py -3.11 -m venv venv311
venv311\Scripts\pip install insightface onnxruntime opencv-python customtkinter pillow numpy
```

### 2. Run

**Double-click `run.bat`**, or from a terminal:

```bat
cd C:\attendance_system_clean
venv311\Scripts\python.exe main.py
```

The app opens a modern dark window. On **first launch** the InsightFace model
(~14 MB) is downloaded automatically — this takes a few seconds.

---

## UI Overview

The app has a **sidebar** with four pages:

### 📊 Dashboard
- Live stats cards — Total Students, Present Today, Absent Today
- Recent attendance table (auto-refreshes every 8 seconds)

### 👤 Register
- Type the student's **Full Name** and click **▶ Start Registration**
- The **live camera feed** appears inside the app window (no separate popup)
- **10 face embeddings** are collected automatically with a progress bar
- **Duplicate face detection** — if the same face is already registered (under any name), registration is blocked immediately with a warning after just 2 samples
- Confirm or discard the registration when complete

### 🔍 Recognize
- Click **▶ Start** — the live feed appears embedded in the app
- Recognised students are labelled in **green** with their name and confidence %
- Unknown faces are labelled in **blue**
- Attendance is marked automatically (once per student per day) after **4 consecutive matching frames**
- Click **⏹ Stop** to end the session

### 📋 Records
- **Students tab** — all registered students with ID and registration date
- **Attendance Log tab** — full history with student name, date, and time
- Click **↻ Refresh** to reload manually

### Sidebar actions
| Button | Action |
|--------|--------|
| 📤 Export CSV | Save full attendance log to `exports/*.csv` |
| 🗑️ Delete All | Wipe all students and attendance records (double-confirmed) |

---

## How Recognition Works

1. **Registration** — InsightFace detects the face in each frame and extracts a **512-dimensional ArcFace embedding**. 10 embeddings are collected and stored as a matrix in the database.
2. **Recognition** — Each detected face is compared to the **mean embedding** of every registered student using **cosine distance**. A match is accepted when `distance < 0.38` (≈ 62%+ similarity) for 4 consecutive frames.
3. **Duplicate check** — During registration, after 2 samples are collected, the partial mean embedding is compared against all existing students. If `distance < 0.42` any existing student matches, registration is rejected.

---

## Database Schema

File: `database/attendance.db` (SQLite, auto-created)

### `students`
| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER | PRIMARY KEY AUTOINCREMENT |
| name | TEXT | UNIQUE, NOT NULL |
| encoding | BLOB | Pickled float32 matrix (10 × 512) |
| created_at | TEXT | `YYYY-MM-DD HH:MM:SS` |

### `attendance`
| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER | PRIMARY KEY AUTOINCREMENT |
| student_id | INTEGER | FOREIGN KEY → students.id |
| date | TEXT | `YYYY-MM-DD` |
| time | TEXT | `HH:MM:SS` |
| | | `UNIQUE(student_id, date)` — one entry per student per day |

---

## Tips for Best Accuracy

- Use **even, well-lit** conditions during registration
- Face the camera **directly** — avoid angles during capture
- **Remove glasses** if recognition is unreliable; re-register with glasses on if you always wear them
- If a student is not being recognised, delete and re-register them in better lighting
- To fully reset the system use **🗑️ Delete All** from the sidebar, or manually delete `database/attendance.db`

---

## Tuning Parameters (`recognition.py`)

| Constant | Default | Effect |
|----------|---------|--------|
| `SAMPLES_PER_STUDENT` | `10` | More samples = more robust embedding |
| `COSINE_THRESHOLD` | `0.38` | Lower = stricter match required |
| `DUP_CHECK_THRESHOLD` | `0.42` | Duplicate detection sensitivity |
| `CONSECUTIVE_NEEDED` | `4` | Frames that must agree before marking attendance |
