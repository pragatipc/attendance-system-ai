"""
database.py
-----------
Handles all SQLite database operations for the AI Attendance System.
Creates two tables:
    1. students   -> stores student id, name, and face encoding (BLOB)
    2. attendance -> stores attendance records (student_id, date, time)
The UNIQUE(student_id, date) constraint prevents duplicate entries
for the same student on the same day.
"""

import os
import sqlite3
import pickle
from datetime import datetime

# Folder + DB file paths
DB_FOLDER = "database"
DB_PATH = os.path.join(DB_FOLDER, "attendance.db")


def _ensure_folder():
    """Create the database folder if it doesn't exist."""
    if not os.path.exists(DB_FOLDER):
        os.makedirs(DB_FOLDER)


def get_connection():
    """Return a new SQLite connection (caller is responsible for closing)."""
    _ensure_folder()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables if they do not already exist."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS students (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                name      TEXT NOT NULL UNIQUE,
                encoding  BLOB NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                date       TEXT NOT NULL,
                time       TEXT NOT NULL,
                UNIQUE(student_id, date),
                FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def add_student(name, encoding):
    """
    Insert a new student.
    `encoding` must be a numpy array (128-dim) -> stored as a pickled BLOB.
    Returns the new student id, or None if the name already exists.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        blob = pickle.dumps(encoding)
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO students (name, encoding, created_at) VALUES (?, ?, ?)",
            (name, blob, created_at),
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        # Duplicate student name
        return None
    finally:
        conn.close()


def get_all_students():
    """
    Return a list of tuples: (id, name, encoding_array).
    Encodings are unpickled back into numpy arrays.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name, encoding FROM students")
        rows = cur.fetchall()
        students = []
        for sid, name, blob in rows:
            encoding = pickle.loads(blob)
            students.append((sid, name, encoding))
        return students
    finally:
        conn.close()


def mark_attendance(student_id):
    """
    Mark attendance for a student today.
    Returns True if a new record was inserted, False if already marked today.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%H:%M:%S")
        try:
            cur.execute(
                "INSERT INTO attendance (student_id, date, time) VALUES (?, ?, ?)",
                (student_id, date_str, time_str),
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            # UNIQUE(student_id, date) hit -> already marked today
            return False
    finally:
        conn.close()


def get_attendance_records():
    """
    Return all attendance rows joined with student names:
    (attendance_id, student_name, date, time)
    Ordered by date DESC, time DESC.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT a.id, s.name, a.date, a.time
            FROM attendance a
            JOIN students s ON s.id = a.student_id
            ORDER BY a.date DESC, a.time DESC
            """
        )
        return cur.fetchall()
    finally:
        conn.close()


def get_registered_students():
    """
    Return all registered students (not attendance records):
    (student_id, name, created_at, status)
    Ordered by created_at DESC.
    Status shows if they were marked present today.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT s.id, s.name, s.created_at
            FROM students s
            ORDER BY s.created_at DESC
            """
        )
        return cur.fetchall()
    finally:
        conn.close()


def clear_all_data():
    """
    Delete all students and attendance records.
    This clears the database completely for fresh start.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        # Delete all attendance records first (due to foreign key)
        cur.execute("DELETE FROM attendance")
        # Delete all students
        cur.execute("DELETE FROM students")
        # Reset AUTOINCREMENT counters so new inserts restart from 1
        cur.execute("DELETE FROM sqlite_sequence WHERE name IN ('students', 'attendance')")
        conn.commit()
        return True
    except Exception as e:
        print(f"Error clearing database: {e}")
        return False
    finally:
        conn.close()


def delete_student(student_id):
    """Delete one student and related attendance rows."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM attendance WHERE student_id = ?", (student_id,))
        cur.execute("DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
        return cur.rowcount > 0
    except Exception as e:
        print(f"Error deleting student {student_id}: {e}")
        return False
    finally:
        conn.close()
