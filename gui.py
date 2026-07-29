"""
gui.py
------
Modern dark-themed attendance system UI built with CustomTkinter.

Features:
  - Embedded live camera feed (no separate OpenCV window)
  - Dashboard with real-time stats cards
  - Register page with inline camera preview + progress
  - Recognition page with embedded live feed
  - Records page with tabbed Students / Attendance views
  - Export CSV, Delete all, dark sidebar navigation
"""

import os
import csv
import re
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime

import customtkinter as ctk
from PIL import Image
import cv2

import database
import recognition

# ─── theme ────────────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG_DARK   = "#0f0f1a"
BG_PANEL  = "#1a1a2e"
BG_CARD   = "#16213e"
BG_HOVER  = "#1f2f5a"
ACCENT    = "#00b4d8"
ACCENT2   = "#0077b6"
GREEN     = "#00c875"
RED       = "#e05260"
YELLOW    = "#f4a261"
TEXT_MAIN = "#e2e8f0"
TEXT_DIM  = "#718096"

EXPORTS_FOLDER = "exports"


# ─── reusable widgets ─────────────────────────────────────────────────────────

def _tree_style(name="AT"):
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(f"{name}.Treeview",
                    background=BG_CARD, foreground=TEXT_MAIN,
                    rowheight=44, fieldbackground=BG_CARD, borderwidth=0,
                    font=("Helvetica", 14))
    style.configure(f"{name}.Treeview.Heading",
                    background=BG_PANEL, foreground=ACCENT,
                    relief="flat", font=("Helvetica", 14, "bold"))
    style.map(f"{name}.Treeview",
              background=[("selected", BG_HOVER)],
              foreground=[("selected", TEXT_MAIN)])
    return name


class StatCard(ctk.CTkFrame):
    def __init__(self, master, title, value, icon, color, **kw):
        super().__init__(master, fg_color=BG_CARD, corner_radius=14, **kw)
        ctk.CTkLabel(self, text=icon, font=("Segoe UI Emoji", 32)).pack(pady=(18, 2))
        self._val = ctk.CTkLabel(self, text=str(value),
                                  font=("Helvetica", 32, "bold"), text_color=color)
        self._val.pack()
        ctk.CTkLabel(self, text=title, font=("Helvetica", 12),
                     text_color=TEXT_DIM).pack(pady=(4, 18))

    def set(self, v):
        self._val.configure(text=str(v))


class SidebarBtn(ctk.CTkButton):
    def __init__(self, master, icon, label, **kw):
        # Extract parameters from kw if provided, otherwise use defaults
        hover_color = kw.pop("hover_color", BG_HOVER)
        text_color = kw.pop("text_color", TEXT_MAIN)
        super().__init__(
            master,
            text=f"  {icon}   {label}",
            anchor="w",
            width=196,
            height=46,
            corner_radius=10,
            fg_color="transparent",
            hover_color=hover_color,
            text_color=text_color,
            font=("Helvetica", 13),
            **kw,
        )


# ─── main app window ──────────────────────────────────────────────────────────

class AttendanceApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("AI Attendance System")
        self.geometry("1340x800")
        self.minsize(1100, 680)
        self.configure(fg_color=BG_DARK)

        self._stop_recog  = threading.Event()
        self._cancel_reg  = threading.Event()
        self._recog_thread = None
        self._camera_on    = False

        # Frame queues — background threads drop frames here;
        # the main thread polls them at 30 fps via after().
        # maxsize=1 so we always show the *latest* frame, never lag.
        self._reg_q   = queue.Queue(maxsize=1)
        self._recog_q = queue.Queue(maxsize=1)

        self._build_sidebar()
        self._build_content()
        self._navigate("dashboard")

        # Start 30-fps frame-display loops (always running, idle when empty)
        self._pump_reg_frame()
        self._pump_recog_frame()

        # Auto-refresh stats every 8 s
        self._tick()

    # ═══════════════════════════ SIDEBAR ═════════════════════════════════════

    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, width=230, fg_color=BG_PANEL, corner_radius=0)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)

        # Logo
        ctk.CTkLabel(sb, text="🎓", font=("Segoe UI Emoji", 36)).pack(pady=(28, 0))
        ctk.CTkLabel(sb, text="AI Attendance",
                     font=("Helvetica", 17, "bold"), text_color=ACCENT).pack(pady=(4, 2))
        ctk.CTkLabel(sb, text="Face Recognition System",
                     font=("Helvetica", 10), text_color=TEXT_DIM).pack(pady=(0, 20))

        ctk.CTkFrame(sb, height=1, fg_color="#2a2a4a").pack(fill="x", padx=20, pady=8)

        # Nav
        self._nav_btns = {}
        nav = [
            ("dashboard", "📊", "Dashboard"),
            ("register",  "👤", "Register"),
            ("recognize", "🔍", "Recognize"),
            ("records",   "📋", "Records"),
        ]
        for key, icon, label in nav:
            btn = SidebarBtn(sb, icon, label,
                             command=lambda k=key: self._navigate(k))
            btn.pack(pady=3, padx=16)
            self._nav_btns[key] = btn

        ctk.CTkFrame(sb, height=1, fg_color="#2a2a4a").pack(fill="x", padx=20, pady=12)

        SidebarBtn(sb, "📤", "Export CSV",
                   hover_color=BG_HOVER,
                   command=self._on_export).pack(pady=3, padx=16)

        SidebarBtn(sb, "🗑️", "Delete All",
                   text_color=RED, hover_color="#3a1010",
                   command=self._on_delete_all).pack(pady=3, padx=16)

        # Status label at bottom
        self._status_var = tk.StringVar(value="Ready")
        ctk.CTkLabel(sb, textvariable=self._status_var,
                     font=("Helvetica", 10), text_color=TEXT_DIM,
                     wraplength=200).pack(side="bottom", pady=16, padx=8)

    # ═══════════════════════════ CONTENT AREA ════════════════════════════════

    def _build_content(self):
        self._content = ctk.CTkFrame(self, fg_color=BG_DARK, corner_radius=0)
        self._content.pack(side="left", fill="both", expand=True, padx=24, pady=24)

        self._pages = {}
        self._build_dashboard()
        self._build_register()
        self._build_recognize()
        self._build_records()

    # ── Dashboard ─────────────────────────────────────────────────────────────

    def _build_dashboard(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")
        self._pages["dashboard"] = page

        self._hdr(page, "📊  Dashboard")

        # Stats row
        row = ctk.CTkFrame(page, fg_color="transparent")
        row.pack(fill="x", pady=(0, 20))

        self._c_total  = StatCard(row, "Total Students",  0, "👥", ACCENT)
        self._c_today  = StatCard(row, "Present Today",   0, "✅", GREEN)
        self._c_absent = StatCard(row, "Absent Today",    0, "❌", RED)
        for c in (self._c_total, self._c_today, self._c_absent):
            c.pack(side="left", padx=(0, 14), fill="both", expand=True)

        # Recent activity
        self._hdr2(page, "Recent Attendance")
        tbl = ctk.CTkFrame(page, fg_color=BG_PANEL, corner_radius=12)
        tbl.pack(fill="both", expand=True)

        sn = _tree_style("DB")
        self._dash_tree = ttk.Treeview(
            tbl,
            columns=("name", "date", "time"),
            show="headings",
            style=f"{sn}.Treeview",
        )
        for col, txt, w in [("name","Student",300),("date","Date",200),("time","Time",160)]:
            self._dash_tree.heading(col, text=txt)
            self._dash_tree.column(col, width=w,
                                   anchor="w" if col == "name" else "center")

        vsb = ttk.Scrollbar(tbl, orient="vertical", command=self._dash_tree.yview)
        self._dash_tree.configure(yscroll=vsb.set)
        self._dash_tree.pack(side="left", fill="both", expand=True, padx=12, pady=12)
        vsb.pack(side="right", fill="y", pady=12)

    # ── Register ──────────────────────────────────────────────────────────────

    def _build_register(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")
        self._pages["register"] = page

        self._hdr(page, "👤  Register Student")

        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True)

        # Camera panel (left)
        cam_panel = ctk.CTkFrame(body, fg_color=BG_PANEL, corner_radius=14)
        cam_panel.pack(side="left", fill="both", expand=True, padx=(0, 14))

        self._hdr2(cam_panel, "Camera Preview", pad_y=(12, 6))

        self._reg_cam = ctk.CTkLabel(
            cam_panel, text="Camera preview will appear here",
            text_color=TEXT_DIM, width=520, height=390,
            fg_color=BG_CARD, corner_radius=8,
        )
        self._reg_cam.pack(padx=12, pady=(0, 8), fill="both", expand=True)

        self._reg_bar = ctk.CTkProgressBar(cam_panel, height=10, corner_radius=5,
                                            progress_color=GREEN, fg_color=BG_CARD)
        self._reg_bar.set(0)
        self._reg_bar.pack(fill="x", padx=12, pady=(0, 12))

        # Form panel (right)
        form = ctk.CTkFrame(body, fg_color=BG_PANEL, corner_radius=14, width=300)
        form.pack(side="right", fill="y")
        form.pack_propagate(False)

        self._hdr2(form, "Student Details", pad_y=(20, 12))

        ctk.CTkLabel(form, text="Full Name", font=("Helvetica", 12),
                     text_color=TEXT_DIM).pack(anchor="w", padx=20)
        self._name_entry = ctk.CTkEntry(
            form, placeholder_text="Enter student name",
            width=256, height=42, font=("Helvetica", 13),
        )
        self._name_entry.pack(padx=20, pady=(4, 16))

        ctk.CTkFrame(form, height=1, fg_color="#2a2a4a").pack(fill="x", padx=20, pady=8)

        tips = [
            ("💡", "Good lighting is essential"),
            ("👁️", "Face the camera directly"),
            ("🕶️", "Remove glasses if possible"),
            ("🔢", f"{recognition.SAMPLES_PER_STUDENT} samples are collected"),
            ("🧍", "Stay still during capture"),
        ]
        for icon, tip in tips:
            r = ctk.CTkFrame(form, fg_color="transparent")
            r.pack(fill="x", padx=20, pady=1)
            ctk.CTkLabel(r, text=icon, font=("Segoe UI Emoji", 13), width=24).pack(side="left")
            ctk.CTkLabel(r, text=tip, font=("Helvetica", 11),
                         text_color=TEXT_DIM, anchor="w").pack(side="left", padx=6)

        ctk.CTkFrame(form, height=1, fg_color="#2a2a4a").pack(fill="x", padx=20, pady=12)

        self._reg_msg = ctk.CTkLabel(form, text="", font=("Helvetica", 11),
                                      text_color=GREEN, wraplength=256)
        self._reg_msg.pack(padx=20, pady=4)

        self._reg_btn = ctk.CTkButton(
            form, text="▶  Start Registration",
            width=256, height=46, font=("Helvetica", 14, "bold"),
            fg_color=ACCENT2, hover_color=ACCENT,
            command=self._on_register,
        )
        self._reg_btn.pack(padx=20, pady=(0, 12))

        self._cancel_reg_btn = ctk.CTkButton(
            form, text="✕  Cancel",
            width=256, height=36, font=("Helvetica", 12),
            fg_color="transparent", border_width=1, border_color=RED,
            text_color=RED, hover_color="#3a1010",
            state="disabled", command=self._on_cancel_register,
        )
        self._cancel_reg_btn.pack(padx=20, pady=(0, 20))

    # ── Recognize ─────────────────────────────────────────────────────────────

    def _build_recognize(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")
        self._pages["recognize"] = page

        self._hdr(page, "🔍  Live Recognition")

        ctrl = ctk.CTkFrame(page, fg_color=BG_PANEL, corner_radius=12, height=68)
        ctrl.pack(fill="x", pady=(0, 14))
        ctrl.pack_propagate(False)

        self._start_btn = ctk.CTkButton(
            ctrl, text="▶  Start", width=150, height=42,
            font=("Helvetica", 13, "bold"),
            fg_color=GREEN, hover_color="#00a060",
            command=self._on_start,
        )
        self._start_btn.pack(side="left", padx=16, pady=13)

        self._stop_btn = ctk.CTkButton(
            ctrl, text="⏹  Stop", width=110, height=42,
            font=("Helvetica", 13, "bold"),
            fg_color=RED, hover_color="#b03040",
            state="disabled", command=self._on_stop,
        )
        self._stop_btn.pack(side="left", padx=6, pady=13)

        self._recog_lbl = ctk.CTkLabel(
            ctrl, text="Idle — press Start to begin",
            font=("Helvetica", 12), text_color=TEXT_DIM,
        )
        self._recog_lbl.pack(side="left", padx=16)

        # Camera feed
        cam_card = ctk.CTkFrame(page, fg_color=BG_PANEL, corner_radius=14)
        cam_card.pack(fill="both", expand=True)

        self._recog_cam = ctk.CTkLabel(
            cam_card, text="Recognition feed will appear here\nafter pressing Start",
            text_color=TEXT_DIM, fg_color=BG_CARD, corner_radius=8,
        )
        self._recog_cam.pack(fill="both", expand=True, padx=12, pady=12)

    # ── Records ───────────────────────────────────────────────────────────────

    def _build_records(self):
        page = ctk.CTkFrame(self._content, fg_color="transparent")
        self._pages["records"] = page

        hrow = ctk.CTkFrame(page, fg_color="transparent")
        hrow.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(hrow, text="📋  Records",
                     font=("Helvetica", 22, "bold"), text_color=TEXT_MAIN).pack(side="left")
        ctk.CTkButton(hrow, text="↻  Refresh", width=110, height=36,
                       font=("Helvetica", 12), fg_color=BG_CARD, hover_color=BG_HOVER,
                       command=self._refresh).pack(side="right")

        tabs = ctk.CTkTabview(
            page, fg_color=BG_PANEL,
            segmented_button_fg_color=BG_CARD,
            segmented_button_selected_color=ACCENT2,
            segmented_button_selected_hover_color=ACCENT,
            segmented_button_unselected_color=BG_CARD,
            segmented_button_unselected_hover_color=BG_HOVER,
            text_color=TEXT_MAIN,
        )
        tabs.pack(fill="both", expand=True)
        tabs.add("Students")
        tabs.add("Attendance Log")

        sn1 = _tree_style("ST")
        self._students_tree = self._make_tree(
            tabs.tab("Students"), sn1,
            [("id","ID",60), ("name","Name",320), ("registered","Registered On",260)],
        )

        sn2 = _tree_style("ATL")
        self._att_tree = self._make_tree(
            tabs.tab("Attendance Log"), sn2,
            [("id","#",60), ("name","Student",300), ("date","Date",180), ("time","Time",160)],
        )

    def _make_tree(self, parent, sn, cols):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=8, pady=8)
        tree = ttk.Treeview(f, columns=[c[0] for c in cols],
                             show="headings", style=f"{sn}.Treeview")
        for cid, txt, w in cols:
            tree.heading(cid, text=txt)
            tree.column(cid, width=w, anchor="w" if cid == "name" else "center")
        vsb = ttk.Scrollbar(f, orient="vertical", command=tree.yview)
        tree.configure(yscroll=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        return tree

    # ═══════════════════════════ HELPERS ══════════════════════════════════════

    def _hdr(self, parent, text):
        ctk.CTkLabel(parent, text=text,
                     font=("Helvetica", 22, "bold"), text_color=TEXT_MAIN
                     ).pack(anchor="w", pady=(0, 18))

    def _hdr2(self, parent, text, pad_y=(0, 8)):
        ctk.CTkLabel(parent, text=text,
                     font=("Helvetica", 14, "bold"), text_color=ACCENT
                     ).pack(anchor="w", padx=12, pady=pad_y)

    def _set_status(self, msg):
        self.after(0, lambda: self._status_var.set(msg))

    # ─── frame pump loops (run on main thread at ~30 fps) ─────────────────────

    def _pump_reg_frame(self):
        try:
            frame = self._reg_q.get_nowait()
            self._show_frame(self._reg_cam, frame, 520, 390)
        except queue.Empty:
            pass
        self.after(33, self._pump_reg_frame)

    def _pump_recog_frame(self):
        try:
            frame = self._recog_q.get_nowait()
            self._show_frame(self._recog_cam, frame, 700, 520)
        except queue.Empty:
            pass
        self.after(33, self._pump_recog_frame)

    def _show_frame(self, label: ctk.CTkLabel, frame_bgr, max_w=640, max_h=480):
        """Display an OpenCV BGR frame inside a CTkLabel."""
        try:
            h, w = frame_bgr.shape[:2]
            scale = min(max_w / w, max_h / h, 1.0)
            nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
            rgb   = cv2.cvtColor(cv2.resize(frame_bgr, (nw, nh)), cv2.COLOR_BGR2RGB)
            img   = Image.fromarray(rgb)
            photo = ctk.CTkImage(light_image=img, size=(nw, nh))
            label.configure(image=photo, text="")
            label._photo = photo        # keep reference alive
        except Exception:
            pass

    # ═══════════════════════════ NAVIGATION ══════════════════════════════════

    def _navigate(self, key):
        # Stop anything camera-related when leaving those pages
        if key not in ("recognize",) and self._camera_on:
            self._on_stop()
        if key not in ("register",):
            self._cancel_reg.set()

        for k, btn in self._nav_btns.items():
            btn.configure(fg_color=ACCENT2 if k == key else "transparent")

        for page in self._pages.values():
            page.pack_forget()

        self._pages[key].pack(fill="both", expand=True)

        if key in ("dashboard", "records"):
            self._refresh()

    # ═══════════════════════════ DATA ════════════════════════════════════════

    def _refresh(self):
        try:
            students   = database.get_registered_students()
            attendance = database.get_attendance_records()
            today      = datetime.now().strftime("%Y-%m-%d")
            today_cnt  = sum(1 for r in attendance if r[2] == today)

            self._c_total.set(len(students))
            self._c_today.set(today_cnt)
            self._c_absent.set(max(0, len(students) - today_cnt))

            # Dashboard recent
            for r in self._dash_tree.get_children():
                self._dash_tree.delete(r)
            for rec in attendance[:25]:
                self._dash_tree.insert("", "end", values=(rec[1], rec[2], rec[3]))

            # Students tab
            for r in self._students_tree.get_children():
                self._students_tree.delete(r)
            for rec in students:
                self._students_tree.insert("", "end", values=rec)

            # Attendance tab
            for r in self._att_tree.get_children():
                self._att_tree.delete(r)
            for rec in attendance:
                self._att_tree.insert("", "end", values=rec)

        except Exception as e:
            self._set_status(f"DB error: {e}")

    def _tick(self):
        self._refresh()
        self.after(8000, self._tick)

    # ═══════════════════════════ REGISTER ════════════════════════════════════

    def _on_register(self):
        name = self._name_entry.get().strip()
        if not name:
            messagebox.showwarning("Name required", "Please enter a student name.", parent=self)
            return

        self._cancel_reg.clear()
        self._reg_btn.configure(state="disabled", text="Registering…")
        self._cancel_reg_btn.configure(state="normal")
        self._reg_bar.set(0)
        self._reg_msg.configure(text="Starting camera…", text_color=ACCENT)

        def frame_cb(frame):
            # Drop latest frame into the queue (non-blocking, always fresh)
            f = frame.copy()
            try:
                self._reg_q.put_nowait(f)
            except queue.Full:
                try: self._reg_q.get_nowait()
                except queue.Empty: pass
                try: self._reg_q.put_nowait(f)
                except queue.Full: pass

        def status_cb(msg):
            self._set_status(msg)
            self.after(0, lambda: self._reg_msg.configure(text=msg, text_color=ACCENT))
            try:
                nums = re.findall(r"(\d+)/(\d+)", msg)
                if nums:
                    curr, total = int(nums[0][0]), int(nums[0][1])
                    self.after(0, lambda: self._reg_bar.set(curr / total))
            except Exception:
                pass

        def worker():
            try:
                sid, msg = recognition.register_new_student(
                    name,
                    status_callback=status_cb,
                    frame_callback=frame_cb,
                    cancel_event=self._cancel_reg,
                )
            except Exception as e:
                sid, msg = None, str(e)

            def finish():
                self._reg_btn.configure(state="normal", text="▶  Start Registration")
                self._cancel_reg_btn.configure(state="disabled")
                try:
                    self._reg_cam.configure(image=None,
                                             text="Camera preview will appear here")
                except Exception:
                    pass
                self._reg_cam._photo = None

                if sid is not None:
                    self._reg_bar.set(1.0)
                    self._reg_msg.configure(text=f"✓ {msg}", text_color=GREEN)
                    keep = messagebox.askyesno(
                        "Success", f"{msg}\n\nKeep this registration?", parent=self
                    )
                    if not keep:
                        database.delete_student(sid)
                        recognition.delete_student_image(name)
                        self._reg_msg.configure(text="Registration canceled.", text_color=YELLOW)
                        self._reg_bar.set(0)
                    else:
                        self._name_entry.delete(0, "end")
                    self._refresh()
                elif msg.startswith("DUPLICATE_FACE:"):
                    # Parse  DUPLICATE_FACE:<name>:<confidence>
                    parts = msg.split(":", 2)
                    dup_name = parts[1] if len(parts) > 1 else "someone"
                    dup_conf = parts[2] if len(parts) > 2 else "?"
                    display  = f"Already registered as  '{dup_name}'  ({dup_conf}% match)"
                    self._reg_bar.set(0)
                    self._reg_msg.configure(text=f"⚠  {display}", text_color=YELLOW)
                    messagebox.showwarning(
                        "Already Registered",
                        f"This face is already registered!\n\n"
                        f"Existing record: {dup_name}  ({dup_conf}% match)\n\n"
                        "If this is a different person, ask them to look more clearly\n"
                        "at the camera under better lighting.",
                        parent=self,
                    )
                else:
                    self._reg_bar.set(0)
                    self._reg_msg.configure(text=f"✗ {msg}", text_color=RED)
                    messagebox.showerror("Registration failed", msg, parent=self)

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _on_cancel_register(self):
        self._cancel_reg.set()
        self._reg_msg.configure(text="Canceling…", text_color=YELLOW)

    # ═══════════════════════════ RECOGNITION ════════════════════════════════

    def _on_start(self):
        if self._camera_on:
            return
        self._stop_recog.clear()
        self._camera_on = True
        self._start_btn.configure(state="disabled")
        self._stop_btn.configure(state="normal")
        self._recog_lbl.configure(text="Initializing model…", text_color=YELLOW)

        def frame_cb(frame):
            f = frame.copy()
            try:
                self._recog_q.put_nowait(f)
            except queue.Full:
                try: self._recog_q.get_nowait()
                except queue.Empty: pass
                try: self._recog_q.put_nowait(f)
                except queue.Full: pass

        def status_cb(msg):
            self._set_status(msg)
            self.after(0, lambda: self._recog_lbl.configure(text=msg,
                        text_color=GREEN if "✓" in msg else TEXT_MAIN))
            if any(k in msg for k in ("Marked", "marked", "already")):
                self.after(0, self._refresh)

        def worker():
            try:
                recognition.run_recognition(
                    stop_flag=self._stop_recog.is_set,
                    on_recognized=lambda *_: self.after(0, self._refresh),
                    status_callback=status_cb,
                    frame_callback=frame_cb,
                )
            except Exception as e:
                self._set_status(f"Recognition error: {e}")
            finally:
                def done():
                    self._camera_on = False
                    self._start_btn.configure(state="normal")
                    self._stop_btn.configure(state="disabled")
                    try:
                        self._recog_cam.configure(image=None,
                                                  text="Recognition feed will appear here\nafter pressing Start")
                    except Exception:
                        pass
                    self._recog_cam._photo = None
                    self._recog_lbl.configure(text="Stopped", text_color=TEXT_DIM)
                self.after(0, done)

        self._recog_thread = threading.Thread(target=worker, daemon=True)
        self._recog_thread.start()

    def _on_stop(self):
        self._stop_recog.set()

    # ═══════════════════════════ EXPORT ══════════════════════════════════════

    def _on_export(self):
        try:
            records = database.get_attendance_records()
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)
            return

        if not records:
            messagebox.showinfo("Export", "No attendance records to export.", parent=self)
            return

        os.makedirs(EXPORTS_FOLDER, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="Export Attendance CSV",
            defaultextension=".csv",
            initialdir=EXPORTS_FOLDER,
            initialfile=f"attendance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            parent=self,
        )
        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(["ID", "Student Name", "Date", "Time"])
                csv.writer(f).writerows(records)
            messagebox.showinfo("Exported",
                                f"Exported {len(records)} record(s) to:\n{path}", parent=self)
            self._set_status(f"Exported {len(records)} records.")
        except Exception as e:
            messagebox.showerror("Export failed", str(e), parent=self)

    # ═══════════════════════════ DELETE ALL ══════════════════════════════════

    def _on_delete_all(self):
        if not messagebox.askyesno(
            "Delete All",
            "Delete ALL students and attendance records?\n\nThis cannot be undone!",
            parent=self,
        ):
            return
        if not messagebox.askyesno("Confirm", "Absolutely sure?", parent=self):
            return
        try:
            database.clear_all_data()
            recognition.clear_dataset_images()
            self._refresh()
            self._set_status("All records deleted.")
            messagebox.showinfo("Done", "All records deleted.", parent=self)
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)
