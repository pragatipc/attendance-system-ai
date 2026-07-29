"""
recognition.py
--------------
Face registration and recognition using InsightFace (ArcFace / MobileNet backbone).
512-dim embeddings with cosine similarity — accurate even with many registered users.
"""

import os
import cv2
import numpy as np
import threading

import database

DATASET_FOLDER = "dataset"
SAMPLES_PER_STUDENT  = 10         # face embeddings collected per student
COSINE_THRESHOLD     = 0.38       # recognition threshold (cosine distance; lower = stricter)
DUP_CHECK_THRESHOLD  = 0.42       # duplicate-face threshold during registration (slightly loose)
CONSECUTIVE_NEEDED   = 4          # consecutive matching frames before marking attendance

_face_app      = None
_face_app_lock = threading.Lock()


def get_face_app():
    """Lazy-load InsightFace model (thread-safe singleton)."""
    global _face_app
    with _face_app_lock:
        if _face_app is None:
            from insightface.app import FaceAnalysis
            _face_app = FaceAnalysis(
                name="buffalo_sc",
                providers=["CPUExecutionProvider"],
            )
            _face_app.prepare(ctx_id=0, det_size=(320, 320))
    return _face_app


# ─── file helpers ─────────────────────────────────────────────────────────────

def _ensure_dataset_folder():
    os.makedirs(DATASET_FOLDER, exist_ok=True)


def _safe_name(raw):
    return "".join(c for c in raw if c.isalnum() or c in (" ", "_", "-")).strip()


def get_student_image_path(name):
    return os.path.join(DATASET_FOLDER, f"{_safe_name(name)}.jpg")


def delete_student_image(name):
    path = get_student_image_path(name)
    try:
        if os.path.exists(path):
            os.remove(path)
            return True
    except Exception:
        pass
    return False


def clear_dataset_images():
    _ensure_dataset_folder()
    deleted = 0
    for entry in os.listdir(DATASET_FOLDER):
        if entry.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")):
            path = os.path.join(DATASET_FOLDER, entry)
            try:
                if os.path.isfile(path):
                    os.remove(path)
                    deleted += 1
            except Exception:
                pass
    return deleted


# ─── duplicate-face helper ────────────────────────────────────────────────────

def find_matching_student(embedding, threshold=None):
    """
    Compare *embedding* against every registered student's stored mean embedding.
    Returns (student_name, confidence_pct) if a match is found, else (None, 0).
    Uses DUP_CHECK_THRESHOLD by default (slightly looser than recognition threshold
    so we don't miss obvious duplicates during registration).
    """
    if threshold is None:
        threshold = DUP_CHECK_THRESHOLD

    students = database.get_all_students()
    if not students:
        return None, 0

    emb = np.asarray(embedding, dtype=np.float32)
    norm = np.linalg.norm(emb)
    if norm < 1e-6:
        return None, 0
    emb = emb / norm

    best_name, best_dist = None, 9.0
    for _, sname, stored in students:
        arr = np.asarray(stored, dtype=np.float32)
        mean_emb = arr.mean(axis=0) if arr.ndim > 1 else arr
        n = np.linalg.norm(mean_emb)
        if n < 1e-6:
            continue
        mean_emb = mean_emb / n
        dist = float(1.0 - np.dot(emb, mean_emb))
        if dist < best_dist:
            best_dist = dist
            best_name = sname

    if best_dist < threshold:
        confidence = int((1.0 - best_dist) * 100)
        return best_name, confidence
    return None, 0


# ─── registration ─────────────────────────────────────────────────────────────

def register_new_student(name, status_callback=None,
                         frame_callback=None, cancel_event=None):
    """
    Open webcam, collect SAMPLES_PER_STUDENT ArcFace embeddings, store in DB.

    frame_callback(frame_bgr) — called each frame so the GUI can show live preview.
    cancel_event              — threading.Event; set it to abort registration.
    Returns (student_id, message) or (None, error_message).
    """
    if not name or not name.strip():
        return None, "Student name cannot be empty."

    name = name.strip()
    _ensure_dataset_folder()

    def status(msg):
        if status_callback:
            status_callback(msg)

    try:
        app = get_face_app()
    except Exception as e:
        return None, f"Could not load face model: {e}"

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        return None, (
            "Cannot open webcam.\n"
            "• Make sure a camera is connected\n"
            "• No other app is using it\n"
            "• Camera permissions are granted"
        )

    embeddings    = []
    preview_save  = None
    cooldown      = 0
    frame_count   = 0
    max_frames    = 500
    dup_checked   = False          # only run the duplicate check once
    duplicate_of  = None           # set to student name if duplicate detected

    status(f"Look at the camera — collecting {SAMPLES_PER_STUDENT} samples…")

    try:
        while len(embeddings) < SAMPLES_PER_STUDENT and frame_count < max_frames:
            if cancel_event and cancel_event.is_set():
                break

            frame_count += 1
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            faces = app.get(rgb)

            display = frame.copy()

            # Progress bar (top strip)
            pct = len(embeddings) / SAMPLES_PER_STUDENT
            bar_w = int(display.shape[1] * pct)
            cv2.rectangle(display, (0, 0), (display.shape[1], 6), (40, 40, 40), cv2.FILLED)
            cv2.rectangle(display, (0, 0), (bar_w, 6), (0, 210, 90), cv2.FILLED)

            # Draw face boxes
            for face in faces:
                box = face.bbox.astype(int)
                cv2.rectangle(display, (box[0], box[1]), (box[2], box[3]), (0, 210, 90), 2)

            # HUD text
            cv2.rectangle(display, (0, display.shape[0]-50),
                          (display.shape[1], display.shape[0]), (20, 20, 20, 180), cv2.FILLED)
            cv2.putText(display,
                        f"Samples captured: {len(embeddings)} / {SAMPLES_PER_STUDENT}",
                        (10, display.shape[0]-28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 2)
            if not faces:
                cv2.putText(display, "No face detected — improve lighting",
                            (10, display.shape[0]-8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 100, 255), 1)
            elif cooldown > 0:
                cv2.putText(display, "Hold still…",
                            (10, display.shape[0]-8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 200, 0), 1)

            if frame_callback:
                frame_callback(display)
            else:
                cv2.imshow(f"Registering: {name}  — press Q to cancel", display)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            if cooldown > 0:
                cooldown -= 1
                continue

            if faces:
                face = max(faces,
                           key=lambda f: (f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1]))
                if face.embedding is not None:
                    embeddings.append(face.embedding.copy())
                    if preview_save is None:
                        preview_save = frame.copy()
                    cooldown = 15
                    status(f"Captured {len(embeddings)}/{SAMPLES_PER_STUDENT} — keep looking at camera")

                    # ── duplicate face check after 2 samples ──────────────────
                    if not dup_checked and len(embeddings) >= 2:
                        dup_checked = True
                        mean_so_far = np.array(embeddings, dtype=np.float32).mean(axis=0)
                        dup_name, dup_conf = find_matching_student(mean_so_far)
                        if dup_name is not None:
                            duplicate_of = (dup_name, dup_conf)
                            status(f"⚠ Face already registered as '{dup_name}' ({dup_conf}%)")
                            break   # abort capture loop
    finally:
        cap.release()
        if not frame_callback:
            cv2.destroyAllWindows()

    # ── duplicate face detected → abort ──────────────────────────────────────
    if duplicate_of is not None:
        dup_name, dup_conf = duplicate_of
        return None, f"DUPLICATE_FACE:{dup_name}:{dup_conf}"

    if len(embeddings) < SAMPLES_PER_STUDENT:
        return None, (
            f"Incomplete registration ({len(embeddings)}/{SAMPLES_PER_STUDENT} samples).\n"
            "Try: better lighting, face camera directly, remove glasses."
        )

    embedding_matrix = np.array(embeddings, dtype=np.float32)

    if preview_save is not None:
        try:
            cv2.imwrite(get_student_image_path(name), preview_save)
        except Exception:
            pass

    student_id = database.add_student(name, embedding_matrix)
    if student_id is None:
        return None, f"A student named '{name}' already exists."

    return student_id, f"'{name}' registered with {len(embeddings)} face samples."


# ─── recognition ──────────────────────────────────────────────────────────────

def run_recognition(stop_flag, on_recognized=None,
                    status_callback=None, frame_callback=None):
    """
    Real-time recognition using ArcFace cosine similarity.

    frame_callback(frame_bgr) — live preview for embedding in the GUI.
    stop_flag()               — callable; returns True when should stop.
    """
    def status(msg):
        if status_callback:
            status_callback(msg)

    students = database.get_all_students()
    if not students:
        status("No students registered. Please register first.")
        return

    try:
        app = get_face_app()
    except Exception as e:
        status(f"Model error: {e}")
        return

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        status("Cannot open webcam.")
        return

    # Pre-compute normalised mean embedding per student
    student_refs = []
    for sid, sname, stored in students:
        arr = np.asarray(stored, dtype=np.float32)
        mean_emb = arr.mean(axis=0) if arr.ndim > 1 else arr
        mean_emb = mean_emb / (np.linalg.norm(mean_emb) + 1e-6)
        student_refs.append((sid, sname, mean_emb))

    status(f"Recognition started — {len(students)} student(s) loaded.")
    already_marked = set()
    consecutive    = {}
    no_frame_count = 0

    try:
        while not stop_flag():
            ok, frame = cap.read()
            if not ok or frame is None:
                no_frame_count += 1
                if no_frame_count > 40:
                    status("Camera not responding. Stopping.")
                    break
                continue
            no_frame_count = 0

            rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            faces = app.get(rgb)

            if not faces:
                consecutive.clear()

            display = frame.copy()

            for face in faces:
                box = face.bbox.astype(int)
                if face.embedding is None:
                    continue

                emb = face.embedding / (np.linalg.norm(face.embedding) + 1e-6)

                # Find closest match
                best_id, best_name, best_dist = None, "Unknown", 9.0
                for sid, sname, ref in student_refs:
                    dist = float(1.0 - np.dot(emb, ref))   # cosine distance
                    if dist < best_dist:
                        best_dist = dist
                        best_id   = sid
                        best_name = sname

                recognized = best_dist < COSINE_THRESHOLD and best_id is not None

                if recognized:
                    consecutive[best_id] = consecutive.get(best_id, 0) + 1
                    if consecutive[best_id] >= CONSECUTIVE_NEEDED:
                        if best_id not in already_marked:
                            inserted = database.mark_attendance(best_id)
                            already_marked.add(best_id)
                            if inserted:
                                conf = int((1 - best_dist) * 100)
                                status(f"✓ Marked: {best_name}  ({conf}% confidence)")
                            else:
                                status(f"✓ {best_name} already marked today")
                            if on_recognized:
                                on_recognized(best_id, best_name)
                    color = (0, 210, 80)
                    conf_pct = int((1 - best_dist) * 100)
                    label = f"{best_name}  {conf_pct}%"
                else:
                    if best_id:
                        consecutive.pop(best_id, None)
                    color = (0, 80, 240)
                    label = "Unknown"

                # Draw bounding box + label
                cv2.rectangle(display, (box[0], box[1]), (box[2], box[3]), color, 2)
                lbl_y = max(box[1] - 10, 20)
                cv2.rectangle(display, (box[0], lbl_y-22), (box[0]+len(label)*11, lbl_y+4),
                              color, cv2.FILLED)
                cv2.putText(display, label, (box[0]+4, lbl_y),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)

            # HUD
            hud = f"Registered: {len(students)}   Marked today: {len(already_marked)}"
            cv2.rectangle(display, (0, 0), (len(hud)*10+20, 32), (20, 20, 20), cv2.FILLED)
            cv2.putText(display, hud, (10, 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)

            if frame_callback:
                frame_callback(display)
            else:
                cv2.imshow("AI Attendance — Recognition  (Q to stop)", display)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        cap.release()
        if not frame_callback:
            cv2.destroyAllWindows()
        status("Recognition stopped.")
