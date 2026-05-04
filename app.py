import atexit
import csv
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import face_recognition
import numpy as np
import io
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, url_for


# ------------------------------
# Configuration
# ------------------------------
IMAGES_FOLDER = "images"
UNKNOWN_FACES_FOLDER = "unknown_faces"
ATTENDANCE_CSV = "attendance.csv"
EXPECTED_CLASS_SIZE = 58
FACE_DISTANCE_THRESHOLD = 0.45  # Smaller is stricter
FRAME_RESIZE_SCALE = 0.5  # Lower value = faster processing
# Edit these slots to match the real class timetable.
PERIOD_SCHEDULE = [
    (1, "09:00 AM", "09:40 AM"),
    (2, "09:45 AM", "10:25 AM"),
    (3, "10:30 AM", "11:10 AM"),
    (4, "11:15 AM", "11:55 AM"),
    # Lunch break: 12:00 PM to 1:00 PM
    (5, "01:00 PM", "01:40 PM"),
    (6, "01:45 PM", "02:25 PM"),
    (7, "02:30 PM", "03:15 PM"),
    (8, "03:20 PM", "04:00 PM"),
]
PERIOD_COUNT = len(PERIOD_SCHEDULE)


# ------------------------------
# Utility helpers
# ------------------------------
def _today_str():
    """Return current date in YYYY-MM-DD format."""
    return datetime.now().strftime("%Y-%m-%d")


def _now_str():
    """Return current timestamp in HH:MM:SS format."""
    return datetime.now().strftime("%H:%M:%S")


def _period_headers():
    """Return CSV headers for period attendance columns."""
    return [f"Period{i}" for i in range(1, PERIOD_COUNT + 1)]


def _all_headers():
    """Return complete CSV header row."""
    return ["Name", "Date"] + _period_headers()


def _ensure_folder(path):
    """Create folder if missing."""
    Path(path).mkdir(parents=True, exist_ok=True)


def _read_attendance_rows(csv_path):
    """Read all attendance rows from CSV into a list of dictionaries."""
    if not os.path.exists(csv_path):
        return []

    with open(csv_path, mode="r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        return list(reader)


def _write_attendance_rows(csv_path, rows):
    """Write attendance rows back to CSV file."""
    with open(csv_path, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=_all_headers(), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _find_row_index(rows, name, date_str):
    """Return row index for a student's date-specific attendance entry."""
    for index, row in enumerate(rows):
        if row.get("Name") == name and row.get("Date") == date_str:
            return index
    return None


def _build_default_row(name, date_str):
    """Create a blank row for a student on a given day."""
    row = {"Name": name, "Date": date_str}
    for period_col in _period_headers():
        row[period_col] = ""
    return row


def _count_present_for_period(period):
    """Return present count for the selected period for today."""
    period_col = f"Period{period}"
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    total = 0
    for row in rows:
        if row.get("Date") == _today_str() and row.get(period_col) == "Present":
            total += 1
    return total


def _today_attendance_rows(student_names):
    """Return today's rows sorted by student name for dashboard table."""
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    today = _today_str()
    filtered = [row for row in rows if row.get("Date") == today and row.get("Name") in student_names]
    filtered.sort(key=lambda row: row.get("Name", "").lower())
    return filtered


def _time_to_minutes(time_text):
    """Convert 24-hour or 12-hour time text to minutes since midnight."""
    clean_text = time_text.strip()
    for fmt in ("%H:%M", "%I:%M %p"):
        try:
            parsed = datetime.strptime(clean_text, fmt)
            return parsed.hour * 60 + parsed.minute
        except ValueError:
            continue
    raise ValueError(f"Unsupported time format: {time_text}")


def _date_range_list(start_date, end_date):
    """Return list of date strings YYYY-MM-DD from start_date to end_date inclusive."""
    dates = []
    cur = start_date
    while cur <= end_date:
        dates.append(cur.strftime("%Y-%m-%d"))
        cur = cur + timedelta(days=1)
    return dates


def _periods_for_hour_window(now=None, window_minutes=60):
    """Return list of period numbers whose start time falls within the last window_minutes."""
    now = now or datetime.now()
    now_minutes = now.hour * 60 + now.minute
    window_start = now_minutes - window_minutes
    periods = []
    for period, start_text, end_text in PERIOD_SCHEDULE:
        try:
            start_minutes = _time_to_minutes(start_text)
        except ValueError:
            continue
        if window_start <= start_minutes <= now_minutes:
            periods.append(period)
    return periods


def _collect_attendance_summary(dates, periods):
    """Return list of dicts: {Name, present, total, percent} for KNOWN_NAMES over dates and periods."""
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    rows_by_key = {(r.get("Name"), r.get("Date")): r for r in rows}
    summary = []
    for name in KNOWN_NAMES:
        present = 0
        total = 0
        for date_str in dates:
            key = (name, date_str)
            row = rows_by_key.get(key)
            for p in periods:
                total += 1
                if row and row.get(f"Period{p}") == "Present":
                    present += 1
        percent = (present / total * 100.0) if total > 0 else 0.0
        summary.append({"Name": name, "Present": present, "Total": total, "Percentage": round(percent, 2)})
    return summary


def _collect_attendance_summary_by_period(dates, periods):
    """Return list of dicts with period-wise breakdown: {Name, Period1: present/total, Period2: ...}."""
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    rows_by_key = {(r.get("Name"), r.get("Date")): r for r in rows}
    summary = []
    
    for name in KNOWN_NAMES:
        row_data = {"Name": name}
        
        for period in periods:
            present = 0
            total = 0
            for date_str in dates:
                key = (name, date_str)
                row = rows_by_key.get(key)
                total += 1
                if row and row.get(f"Period{period}") == "Present":
                    present += 1
            row_data[f"Period{period}"] = f"{present}/{total}"
        
        summary.append(row_data)
    
    return summary


def _generate_hourly_report(date_str, period_num):
    """Generate hourly report for a specific period on a given date.
    
    Returns list of dicts: {Name, Status} for that specific period.
    """
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    period_col = f"Period{period_num}"
    report = []
    
    for name in KNOWN_NAMES:
        # Find this student's record for the given date
        status = "Absent"  # Default
        for row in rows:
            if row.get("Name") == name and row.get("Date") == date_str:
                cell_value = row.get(period_col, "").strip()
                if cell_value == "Present":
                    status = "Present"
                elif cell_value == "Absent":
                    status = "Absent"
                break
        
        report.append({"Name": name, "Status": status})
    
    return report


def _generate_daily_report(date_str):
    """Generate daily report showing all students' status across all periods for a given date.
    
    Returns list of dicts with Name and Period1-Period8 status columns.
    """
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    rows_by_name = {r.get("Name"): r for r in rows if r.get("Date") == date_str}
    report = []
    
    for name in KNOWN_NAMES:
        row_data = {"Name": name}
        row = rows_by_name.get(name)
        
        for period_num in range(1, PERIOD_COUNT + 1):
            period_col = f"Period{period_num}"
            if row:
                status = row.get(period_col, "").strip()
                if status == "Present":
                    row_data[period_col] = "Present"
                elif status == "Absent":
                    row_data[period_col] = "Absent"
                else:
                    row_data[period_col] = "Not Marked"
            else:
                row_data[period_col] = "Not Marked"
        
        report.append(row_data)
    
    return report


def _generate_weekly_summary(end_date_str):
    """Generate weekly summary report for 7 days ending on end_date.
    
    Returns dict with overall stats and per-student summary.
    """
    end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    start_date = end_date - timedelta(days=6)
    dates = _date_range_list(start_date, end_date)
    periods = [p for p, _, _ in PERIOD_SCHEDULE]
    
    rows = _read_attendance_rows(ATTENDANCE_CSV)
    rows_by_key = {(r.get("Name"), r.get("Date")): r for r in rows}
    
    summary = []
    total_present_all = 0
    total_classes_all = 0
    
    for name in KNOWN_NAMES:
        present = 0
        total = 0
        
        for date_str in dates:
            key = (name, date_str)
            row = rows_by_key.get(key)
            for p in periods:
                total += 1
                if row and row.get(f"Period{p}") == "Present":
                    present += 1
        
        attendance_pct = (present / total * 100.0) if total > 0 else 0.0
        summary.append({
            "Name": name,
            "Present": present,
            "Absent": total - present,
            "Total": total,
            "Percentage": round(attendance_pct, 2)
        })
        
        total_present_all += present
        total_classes_all += total
    
    class_avg = (total_present_all / total_classes_all * 100.0) if total_classes_all > 0 else 0.0
    
    return {
        "period_start": start_date.strftime("%Y-%m-%d"),
        "period_end": end_date.strftime("%Y-%m-%d"),
        "students": summary,
        "class_average_percentage": round(class_avg, 2),
        "total_present": total_present_all,
        "total_classes": total_classes_all
    }


def _current_period_from_clock(now=None):
    """Return the active period number for the current time, or None outside class hours."""
    current_time = now or datetime.now()
    current_minutes = current_time.hour * 60 + current_time.minute

    for period, start_text, end_text in PERIOD_SCHEDULE:
        start_minutes = _time_to_minutes(start_text)
        end_minutes = _time_to_minutes(end_text)
        if start_minutes <= current_minutes < end_minutes:
            return period

    return None


# ------------------------------
# Required functions
# ------------------------------
def load_images_from_folder(folder_path):
    """
    Load student images from folder.

    Expected format:
    images/
      StudentA.jpg
      StudentB.png

    File name (without extension) is treated as student name/ID.
    """
    if not os.path.exists(folder_path):
        raise FileNotFoundError(
            f"Image folder '{folder_path}' not found. Create it and add student images."
        )

    images = []
    names = []
    valid_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

    for file_name in sorted(os.listdir(folder_path)):
        file_path = os.path.join(folder_path, file_name)
        if not os.path.isfile(file_path):
            continue

        ext = os.path.splitext(file_name)[1].lower()
        if ext not in valid_extensions:
            continue

        image = cv2.imread(file_path)
        if image is None:
            print(f"[WARN] Could not read image: {file_name}")
            continue

        student_name = os.path.splitext(file_name)[0].strip()
        if not student_name:
            print(f"[WARN] Empty student name from file: {file_name}")
            continue

        images.append(image)
        names.append(student_name)

    if not images:
        raise ValueError("No valid images found in images folder.")

    print(f"[INFO] Loaded {len(images)} student images.")
    if len(images) != EXPECTED_CLASS_SIZE:
        print(
            f"[WARN] Expected {EXPECTED_CLASS_SIZE} students, but found {len(images)} images."
        )

    return images, names


def encode_faces(images, names):
    """Encode faces from loaded images using the first face in each image."""
    known_encodings = []
    valid_names = []

    for image, name in zip(images, names):
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        encodings = face_recognition.face_encodings(rgb_image)

        if not encodings:
            print(f"[WARN] No face found in image for '{name}'. Skipping.")
            continue

        known_encodings.append(encodings[0])
        valid_names.append(name)

    if not known_encodings:
        raise ValueError("No encodable faces found. Check your student images.")

    print(f"[INFO] Encoded {len(known_encodings)} faces successfully.")
    return known_encodings, valid_names


def initialize_attendance_file(csv_path, student_names):
    """Ensure attendance CSV exists and has date-wise rows for all students."""
    date_str = _today_str()

    if not os.path.exists(csv_path):
        with open(csv_path, mode="w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=_all_headers())
            writer.writeheader()

    rows = _read_attendance_rows(csv_path)
    for name in student_names:
        if _find_row_index(rows, name, date_str) is None:
            rows.append(_build_default_row(name, date_str))

    _write_attendance_rows(csv_path, rows)
    print(f"[INFO] Attendance file initialized for date: {date_str}")


def mark_attendance(name, period, csv_path=ATTENDANCE_CSV):
    """Mark selected student as Present for one period, without duplicate overwrite."""
    if not (1 <= period <= PERIOD_COUNT):
        raise ValueError(f"Period must be between 1 and {PERIOD_COUNT}.")

    date_str = _today_str()
    period_col = f"Period{period}"
    rows = _read_attendance_rows(csv_path)
    row_index = _find_row_index(rows, name, date_str)

    if row_index is None:
        rows.append(_build_default_row(name, date_str))
        row_index = len(rows) - 1

    if rows[row_index].get(period_col, "") == "Present":
        return False

    rows[row_index][period_col] = "Present"
    _write_attendance_rows(csv_path, rows)
    return True


# ------------------------------
# Attendance workflow helpers
# ------------------------------
def _initialize_period_absent_for_today(student_names, period, csv_path=ATTENDANCE_CSV):
    """Set period status to Absent by default for all students not already marked Present."""
    date_str = _today_str()
    period_col = f"Period{period}"
    rows = _read_attendance_rows(csv_path)

    for name in student_names:
        if _find_row_index(rows, name, date_str) is None:
            rows.append(_build_default_row(name, date_str))

    for row in rows:
        if row.get("Date") != date_str:
            continue
        if row.get("Name") not in student_names:
            continue
        if row.get(period_col, "") != "Present":
            row[period_col] = "Absent"

    _write_attendance_rows(csv_path, rows)


def _save_unknown_face(frame, bbox):
    """Save unknown face crop for later review."""
    _ensure_folder(UNKNOWN_FACES_FOLDER)
    x, y, w, h = bbox
    x = max(0, x)
    y = max(0, y)
    face_crop = frame[y : y + h, x : x + w]

    if face_crop.size == 0:
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    file_path = os.path.join(UNKNOWN_FACES_FOLDER, f"unknown_{timestamp}.jpg")
    cv2.imwrite(file_path, face_crop)


def recognize_faces_from_webcam(
    known_encodings,
    known_names,
    period,
    confidence_threshold=FACE_DISTANCE_THRESHOLD,
    save_unknown=True,
):
    """
    Legacy function kept for compatibility.
    In website mode, recognition runs in a background camera thread.
    """
    del known_encodings, known_names, period, confidence_threshold, save_unknown
    raise RuntimeError("Use website mode. Start attendance from the dashboard UI.")


class AttendanceEngine:
    """Background camera and recognition engine for Flask routes."""

    def __init__(self, known_encodings, known_names):
        self.known_encodings = known_encodings
        self.known_names = known_names
        self.face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )

        self.state_lock = threading.Lock()
        self.frame_lock = threading.Lock()

        self.running = False
        self.current_period = None
        self.marked_in_session = set()
        self.recent_recognitions = {}
        self.last_unknown_save_time = 0.0

    def start_period(self, period):
        """Start attendance for selected period."""
        if not (1 <= period <= PERIOD_COUNT):
            return False, f"Period must be between 1 and {PERIOD_COUNT}."

        _initialize_period_absent_for_today(self.known_names, period, ATTENDANCE_CSV)

        with self.state_lock:
            self.running = True
            self.current_period = period
            self.marked_in_session = set()
            self.recent_recognitions = {}

        return True, f"Attendance started for Period {period}."

    def stop_period(self):
        """Stop attendance marking."""
        with self.state_lock:
            self.running = False
            self.current_period = None
            self.marked_in_session = set()
        return True, "Attendance stopped."

    def sync_period_from_clock(self):
        """Start, switch, or stop attendance based on the current timetable."""
        active_period = _current_period_from_clock()

        with self.state_lock:
            current_period = self.current_period
            running = self.running

        if active_period is None:
            if running or current_period is not None:
                self.stop_period()
            return False, "No active period right now."

        if not running or current_period != active_period:
            return self.start_period(active_period)

        return True, f"Attendance already running for Period {active_period}."

    def stream_frames(self):
        """Yield MJPEG frames while a browser tab is connected."""
        cap = None
        try:
            while True:
                self.sync_period_from_clock()

                if cap is None or not cap.isOpened():
                    cap = cv2.VideoCapture(0)
                    if not cap.isOpened():
                        time.sleep(1.0)
                        continue

                ret, frame = cap.read()
                if not ret:
                    time.sleep(0.05)
                    continue

                processed = self._process_frame(frame)
                ok, jpeg = cv2.imencode(".jpg", processed)
                if ok:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
                    )
        finally:
            if cap is not None and cap.isOpened():
                cap.release()

    def shutdown(self):
        """No background camera worker to stop in stream-on-demand mode."""
        return None

    def get_status(self):
        """Return dashboard-friendly status payload."""
        with self.state_lock:
            running = self.running
            period = self.current_period
            recognized = [
                name
                for name, ts in self.recent_recognitions.items()
                if time.time() - ts < 15.0
            ]

        present_count = _count_present_for_period(period) if period else 0
        return {
            "running": running,
            "period": period,
            "date": _today_str(),
            "time": _now_str(),
            "total_students": len(self.known_names),
            "present_count": present_count,
            "recognized_recent": sorted(recognized),
        }

    def _process_frame(self, frame):
        """Apply detection/recognition and draw overlays."""
        with self.state_lock:
            running = self.running
            period = self.current_period

        if not running or period is None:
            cv2.putText(
                frame,
                "Idle: Select a period to begin automatic detection",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 190, 255),
                2,
            )
            cv2.putText(
                frame,
                f"Date: {_today_str()} | Time: {_now_str()}",
                (20, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (255, 255, 255),
                2,
            )
            return frame

        small_frame = cv2.resize(frame, (0, 0), fx=FRAME_RESIZE_SCALE, fy=FRAME_RESIZE_SCALE)
        gray_small = cv2.cvtColor(small_frame, cv2.COLOR_BGR2GRAY)
        rgb_small = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)

        faces = self.face_cascade.detectMultiScale(
            gray_small,
            scaleFactor=1.2,
            minNeighbors=5,
            minSize=(40, 40),
        )

        for (x, y, w, h) in faces:
            top, right, bottom, left = y, x + w, y + h, x
            encodings = face_recognition.face_encodings(rgb_small, [(top, right, bottom, left)])
            if not encodings:
                continue

            face_encoding = encodings[0]
            distances = face_recognition.face_distance(self.known_encodings, face_encoding)

            name_to_show = "Unknown"
            color = (0, 0, 255)

            if len(distances) > 0:
                best_index = int(np.argmin(distances))
                best_distance = distances[best_index]

                if best_distance <= FACE_DISTANCE_THRESHOLD:
                    recognized_name = self.known_names[best_index]
                    confidence = 1.0 - float(best_distance)
                    name_to_show = f"{recognized_name} ({confidence:.2f})"
                    color = (0, 200, 0)

                    with self.state_lock:
                        already_marked = recognized_name in self.marked_in_session

                    if not already_marked:
                        was_updated = mark_attendance(recognized_name, period)
                        if was_updated:
                            print(f"[MARKED] {recognized_name} -> Period{period} at {_now_str()}")

                        with self.state_lock:
                            self.marked_in_session.add(recognized_name)
                            self.recent_recognitions[recognized_name] = time.time()
                else:
                    now = time.time()
                    if now - self.last_unknown_save_time > 2.0:
                        scale = 1.0 / FRAME_RESIZE_SCALE
                        ox, oy = int(x * scale), int(y * scale)
                        ow, oh = int(w * scale), int(h * scale)
                        _save_unknown_face(frame, (ox, oy, ow, oh))
                        self.last_unknown_save_time = now

            scale = 1.0 / FRAME_RESIZE_SCALE
            ox, oy = int(x * scale), int(y * scale)
            ow, oh = int(w * scale), int(h * scale)

            cv2.rectangle(frame, (ox, oy), (ox + ow, oy + oh), color, 2)
            cv2.putText(
                frame,
                name_to_show,
                (ox, max(oy - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                color,
                2,
            )

        cv2.putText(
            frame,
            f"Date: {_today_str()} | Period: {period} | Present: {_count_present_for_period(period)}",
            (20, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 0),
            2,
        )
        return frame


# ------------------------------
# Flask app setup
# ------------------------------
app = Flask(__name__)
app.secret_key = "attendance-system-secret"

ENGINE = None
KNOWN_NAMES = []
INIT_ERROR = None


def _initialize_system():
    """Load encodings, prepare attendance file, and start camera worker."""
    global ENGINE, KNOWN_NAMES, INIT_ERROR
    try:
        images, names = load_images_from_folder(IMAGES_FOLDER)
        known_encodings, known_names = encode_faces(images, names)
        initialize_attendance_file(ATTENDANCE_CSV, known_names)

        KNOWN_NAMES = known_names
        ENGINE = AttendanceEngine(known_encodings, known_names)
        ENGINE.sync_period_from_clock()
        print("[INFO] Web attendance system initialized.")
    except Exception as exc:
        INIT_ERROR = str(exc)
        print(f"[FATAL] Initialization failed: {exc}")


@app.route("/")
def index():
    """Dashboard page with controls, live feed, and attendance table."""
    status = {
        "running": False,
        "period": None,
        "date": _today_str(),
        "time": _now_str(),
        "total_students": len(KNOWN_NAMES),
        "present_count": 0,
        "recognized_recent": [],
    }

    if ENGINE is not None:
        status = ENGINE.get_status()

    rows = _today_attendance_rows(KNOWN_NAMES)
    return render_template(
        "index.html",
        headers=_all_headers(),
        rows=rows,
        period_count=PERIOD_COUNT,
        period_schedule=PERIOD_SCHEDULE,
        status=status,
        init_error=INIT_ERROR,
    )


@app.route("/start", methods=["POST"])
def start_attendance():
    """Start attendance for selected period from dashboard form or API call."""
    if ENGINE is None:
        return jsonify({"ok": False, "message": INIT_ERROR or "System not initialized."}), 500

    raw_period = request.form.get("period") or (request.get_json(silent=True) or {}).get("period")
    if raw_period is None or not str(raw_period).isdigit():
        return jsonify({"ok": False, "message": "Invalid period."}), 400

    period = int(raw_period)
    ok, message = ENGINE.start_period(period)

    if request.is_json:
        return jsonify({"ok": ok, "message": message, "status": ENGINE.get_status()})

    return redirect(url_for("index"))


@app.route("/stop", methods=["POST"])
def stop_attendance():
    """Stop active attendance session."""
    if ENGINE is None:
        return jsonify({"ok": False, "message": INIT_ERROR or "System not initialized."}), 500

    ok, message = ENGINE.stop_period()

    if request.is_json:
        return jsonify({"ok": ok, "message": message, "status": ENGINE.get_status()})

    return redirect(url_for("index"))


@app.route("/api/status")
def api_status():
    """Return live status for frontend polling."""
    if ENGINE is None:
        return jsonify({
            "ok": False,
            "running": False,
            "period": None,
            "error": INIT_ERROR or "System not initialized.",
        })

    payload = ENGINE.get_status()
    payload["ok"] = True
    return jsonify(payload)


@app.route("/video_feed")
def video_feed():
    """MJPEG stream endpoint for browser live video panel."""
    if ENGINE is None:
        return jsonify({"ok": False, "message": INIT_ERROR or "System not initialized."}), 500

    return Response(ENGINE.stream_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/download/attendance")
def download_attendance():
    """Download attendance CSV file directly from the dashboard."""
    if not os.path.exists(ATTENDANCE_CSV):
        return jsonify({"ok": False, "message": "Attendance file not found."}), 404

    return send_file(
        ATTENDANCE_CSV,
        as_attachment=True,
        download_name=f"attendance_{_today_str()}.csv",
        mimetype="text/csv",
    )


@app.route("/report/hourly")
def report_hourly():
    """Generate hourly report for a specific period on a given date.
    
    Query params:
      date: YYYY-MM-DD (default: today)
      period: 1-8 (default: all periods)
    """
    date_text = request.args.get("date")
    period_text = request.args.get("period")
    
    target_date = _today_str() if not date_text else date_text
    
    # Validate date format
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    
    buf = io.StringIO()
    writer = csv.writer(buf)
    
    if period_text and period_text.isdigit():
        # Single period report
        period_num = int(period_text)
        if not (1 <= period_num <= PERIOD_COUNT):
            return jsonify({"error": f"Period must be between 1 and {PERIOD_COUNT}"}), 400
        
        period_info = PERIOD_SCHEDULE[period_num - 1]
        start_time = period_info[1]
        end_time = period_info[2]
        
        report_data = _generate_hourly_report(target_date, period_num)
        
        writer.writerow([f"HOURLY ATTENDANCE REPORT - Period {period_num}"])
        writer.writerow([f"Date: {target_date}"])
        writer.writerow([f"Time: {start_time} - {end_time}"])
        writer.writerow([])
        writer.writerow(["Student Name", "Status"])
        
        present_count = 0
        absent_count = 0
        for record in report_data:
            writer.writerow([record["Name"], record["Status"]])
            if record["Status"] == "Present":
                present_count += 1
            else:
                absent_count += 1
        
        writer.writerow([])
        writer.writerow(["Summary"])
        writer.writerow(["Present", present_count])
        writer.writerow(["Absent", absent_count])
        writer.writerow(["Total", present_count + absent_count])
        
        filename = f"hourly_report_period{period_num}_{target_date}.csv"
    else:
        # All periods for the day
        writer.writerow([f"HOURLY ATTENDANCE REPORT - ALL PERIODS"])
        writer.writerow([f"Date: {target_date}"])
        writer.writerow([])
        
        for period_num in range(1, PERIOD_COUNT + 1):
            period_info = PERIOD_SCHEDULE[period_num - 1]
            start_time = period_info[1]
            end_time = period_info[2]
            
            report_data = _generate_hourly_report(target_date, period_num)
            
            writer.writerow([f"Period {period_num} ({start_time} - {end_time})"])
            writer.writerow(["Student Name", "Status"])
            
            present_count = sum(1 for r in report_data if r["Status"] == "Present")
            absent_count = sum(1 for r in report_data if r["Status"] == "Absent")
            
            for record in report_data:
                writer.writerow([record["Name"], record["Status"]])
            
            writer.writerow(["Present", present_count, "Absent", absent_count])
            writer.writerow([])
        
        filename = f"hourly_report_all_periods_{target_date}.csv"
    
    buf.seek(0)
    csv_bytes = buf.getvalue().encode("utf-8")
    return Response(csv_bytes, mimetype="text/csv", 
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.route("/report/daily")
def report_daily():
    """Generate daily report showing present/absent for all students across all periods.
    
    Query params:
      date: YYYY-MM-DD (default: today)
    """
    date_text = request.args.get("date")
    target_date = _today_str() if not date_text else date_text
    
    # Validate date format
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    
    report_data = _generate_daily_report(target_date)
    
    buf = io.StringIO()
    writer = csv.writer(buf)
    
    writer.writerow([f"DAILY ATTENDANCE REPORT"])
    writer.writerow([f"Date: {target_date}"])
    writer.writerow([])
    
    # Header row with periods
    headers = ["Student Name"]
    for period_num in range(1, PERIOD_COUNT + 1):
        period_info = PERIOD_SCHEDULE[period_num - 1]
        headers.append(f"Period {period_num}\n({period_info[1]}-{period_info[2]})")
    
    writer.writerow(headers)
    
    # Student rows
    for record in report_data:
        row = [record["Name"]]
        for period_num in range(1, PERIOD_COUNT + 1):
            period_col = f"Period{period_num}"
            row.append(record.get(period_col, "Not Marked"))
        writer.writerow(row)
    
    # Calculate summary
    writer.writerow([])
    writer.writerow(["SUMMARY"])
    
    for period_num in range(1, PERIOD_COUNT + 1):
        period_col = f"Period{period_num}"
        present_count = sum(1 for r in report_data if r.get(period_col) == "Present")
        absent_count = sum(1 for r in report_data if r.get(period_col) == "Absent")
        not_marked_count = sum(1 for r in report_data if r.get(period_col) == "Not Marked")
        
        writer.writerow([f"Period {period_num}", f"Present: {present_count}, Absent: {absent_count}, Not Marked: {not_marked_count}"])
    
    buf.seek(0)
    csv_bytes = buf.getvalue().encode("utf-8")
    filename = f"daily_report_{target_date}.csv"
    return Response(csv_bytes, mimetype="text/csv", 
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.route("/report/weekly")
def report_weekly():
    """Generate weekly summary report.
    
    Query params:
      end_date: YYYY-MM-DD (default: today, shows 7 days ending on this date)
    """
    date_text = request.args.get("end_date")
    end_date = _today_str() if not date_text else date_text
    
    # Validate date format
    try:
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    
    report_data = _generate_weekly_summary(end_date)
    
    buf = io.StringIO()
    writer = csv.writer(buf)
    
    writer.writerow([f"WEEKLY ATTENDANCE SUMMARY"])
    writer.writerow([f"Period: {report_data['period_start']} to {report_data['period_end']}"])
    writer.writerow([])
    
    writer.writerow(["Student Name", "Present", "Absent", "Total Classes", "Attendance %"])
    
    for student in report_data["students"]:
        writer.writerow([
            student["Name"],
            student["Present"],
            student["Absent"],
            student["Total"],
            f"{student['Percentage']}%"
        ])
    
    writer.writerow([])
    writer.writerow(["CLASS STATISTICS"])
    writer.writerow(["Total Students", len(report_data["students"])])
    writer.writerow(["Total Classes (all periods)", report_data["total_classes"]])
    writer.writerow(["Overall Present", report_data["total_present"]])
    writer.writerow(["Overall Absent", report_data["total_classes"] - report_data["total_present"]])
    writer.writerow(["Class Average Attendance %", f"{report_data['class_average_percentage']}%"])
    
    buf.seek(0)
    csv_bytes = buf.getvalue().encode("utf-8")
    filename = f"weekly_report_{report_data['period_start']}_to_{report_data['period_end']}.csv"
    return Response(csv_bytes, mimetype="text/csv", 
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.route("/report")
def report():
    """Generate attendance report CSV.

    Query params:
      scope: hourly|daily|weekly (default daily)
      date: YYYY-MM-DD (optional; for daily/hourly)
    """
    scope = (request.args.get("scope") or "daily").lower()
    date_text = request.args.get("date")

    # determine date range
    today = datetime.now().date()
    if scope == "hourly":
        # hourly shows all periods for a single day
        target_date = today if not date_text else datetime.strptime(date_text, "%Y-%m-%d").date()
        periods = [p for p, _, _ in PERIOD_SCHEDULE]
        dates = [target_date.strftime("%Y-%m-%d")]
    elif scope == "weekly":
        end_date = today if not date_text else datetime.strptime(date_text, "%Y-%m-%d").date()
        start_date = end_date - timedelta(days=6)
        dates = _date_range_list(start_date, end_date)
        periods = [p for p, _, _ in PERIOD_SCHEDULE]
    else:  # daily
        target_date = today if not date_text else datetime.strptime(date_text, "%Y-%m-%d").date()
        dates = [target_date.strftime("%Y-%m-%d")]
        periods = [p for p, _, _ in PERIOD_SCHEDULE]

    # prepare CSV based on scope
    buf = io.StringIO()
    writer = csv.writer(buf)
    
    if scope == "hourly" or scope == "weekly":
        # Hourly and weekly reports with period-wise breakdown
        summary = _collect_attendance_summary_by_period(dates, periods)
        headers = ["Name"] + [f"Period{p}" for p in periods]
        writer.writerow(headers)
        for row in summary:
            row_values = [row["Name"]] + [row[f"Period{p}"] for p in periods]
            writer.writerow(row_values)
    else:
        # Daily report with overall attendance
        summary = _collect_attendance_summary(dates, periods)
        writer.writerow(["Name", "Present", "Total", "Percentage"]) 
        for row in summary:
            writer.writerow([row["Name"], row["Present"], row["Total"], f'{row["Percentage"]}%'])
        
        # overall class average
        totals_present = sum(r["Present"] for r in summary)
        totals_total = sum(r["Total"] for r in summary)
        avg = (totals_present / totals_total * 100.0) if totals_total > 0 else 0.0
        writer.writerow([])
        writer.writerow(["Class Average", "", "", f"{round(avg,2)}%"])

    buf.seek(0)
    csv_bytes = buf.getvalue().encode("utf-8")
    filename = f"report_{scope}_{dates[0]}.csv" if scope != "weekly" else f"report_week_{dates[0]}_to_{dates[-1]}.csv"
    return Response(csv_bytes, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


@atexit.register
def _shutdown_engine():
    if ENGINE is not None:
        ENGINE.shutdown()


if __name__ == "__main__":
    _initialize_system()
    port = int(os.getenv("PORT", "5050"))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
