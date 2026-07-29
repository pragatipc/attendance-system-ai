"""
main.py — entry point for the AI Attendance System.
Usage: python main.py
"""

import os
import database
from gui import AttendanceApp


def ensure_folders():
    for folder in ("dataset", "database", "exports"):
        os.makedirs(folder, exist_ok=True)


def main():
    ensure_folders()
    database.init_db()
    app = AttendanceApp()
    app.mainloop()


if __name__ == "__main__":
    main()
