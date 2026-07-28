"""
SUMETECH EduLink V4 — main application.

Run:
    pip install -r requirements.txt
    python database.py      # creates edulink.db with demo data
    python app.py            # starts the server on http://localhost:5000
"""

import os
import shutil
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, send_file, Response
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db, log_action, DB_PATH
from ussd import handle_ussd

app = Flask(__name__)
app.secret_key = "change-this-secret-key-before-deploying"  # TODO: set via environment variable in production

CLASS_LEVELS = ["Darasa la 1", "Darasa la 2", "Darasa la 3", "Darasa la 4", "Darasa la 5",
                 "Darasa la 6", "Darasa la 7", "Form 1", "Form 2A", "Form 3", "Form 4", "Wamehitimu"]
ROLE_LABELS = {"admin": "SUMETECH Admin", "school_admin": "Mkuu wa Shule", "teacher": "Mwalimu",
                "parent": "Mzazi", "student": "Mwanafunzi"}


# ---------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login", next=request.path))
            if session.get("role") not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def current_user(db):
    uid = session.get("user_id")
    if not uid:
        return None
    return db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


@app.context_processor
def inject_user():
    db = get_db()
    user = current_user(db)
    unread = 0
    unread_notifications = 0
    if user:
        unread = db.execute(
            "SELECT COUNT(*) c FROM messages WHERE recipient_id = ? AND is_read = 0",
            (user["id"],),
        ).fetchone()["c"]
        unread_notifications = db.execute(
            """SELECT COUNT(*) c FROM notifications n
               WHERE NOT EXISTS (SELECT 1 FROM notification_reads r
                                  WHERE r.notification_id = n.id AND r.user_id = ?)
                 AND (n.audience = 'all' OR n.audience = ? OR n.created_by = ?
                      OR (n.audience = 'single' AND n.target_student_id IN (
                            SELECT id FROM students WHERE user_id = ? OR parent_user_id = ?)))""",
            (user["id"], user["role"], user["id"], user["id"], user["id"]),
        ).fetchone()["c"]
    db.close()
    return {"current_user": user, "unread_count": unread, "unread_notifications": unread_notifications,
            "ROLE_LABELS": ROLE_LABELS}


# ---------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------

@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        db.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["full_name"] = user["full_name"]

            db2 = get_db()
            log_action(db2, user["id"], "login", f"{user['username']} logged in")
            db2.commit()
            db2.close()

            next_url = request.args.get("next")
            return redirect(next_url or url_for("dashboard"))

        flash("Username au password si sahihi.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    role = session.get("role")
    if role == "school_admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for(f"{role}_dashboard"))


# ---------------------------------------------------------------
# ADMIN
# ---------------------------------------------------------------

@app.route("/admin")
@roles_required("admin", "school_admin")
def admin_dashboard():
    db = get_db()
    counts = {
        "students": db.execute("SELECT COUNT(*) c FROM students").fetchone()["c"],
        "teachers": db.execute("SELECT COUNT(*) c FROM users WHERE role='teacher'").fetchone()["c"],
        "parents": db.execute("SELECT COUNT(*) c FROM users WHERE role='parent'").fetchone()["c"],
        "outstanding_fees": db.execute(
            "SELECT COALESCE(SUM(amount_due - amount_paid), 0) c FROM fees"
        ).fetchone()["c"],
    }

    today = datetime.now().strftime("%Y-%m-%d")
    today_total = db.execute("SELECT COUNT(*) c FROM attendance WHERE date = ?", (today,)).fetchone()["c"]
    today_present = db.execute(
        "SELECT COUNT(*) c FROM attendance WHERE date = ? AND status = 'present'", (today,)
    ).fetchone()["c"]
    today_attendance_rate = round((today_present / today_total) * 100, 1) if today_total else None

    total_due = db.execute("SELECT COALESCE(SUM(amount_due),0) c FROM fees").fetchone()["c"]
    total_paid = db.execute("SELECT COALESCE(SUM(amount_paid),0) c FROM fees").fetchone()["c"]
    collection_pct = round((total_paid / total_due) * 100) if total_due else 0
    debtor_count = db.execute(
        "SELECT COUNT(*) c FROM fees WHERE amount_due - amount_paid > 0"
    ).fetchone()["c"]

    # Students needing attention: 2+ absences in the last 14 days, OR a grade average below 50.
    needing_attention = db.execute(
        """SELECT s.id, s.full_name, s.class_name,
                  COUNT(DISTINCT CASE WHEN a.status = 'absent' AND a.date >= date('now', '-14 day') THEN a.id END) AS recent_absences,
                  AVG(g.score) AS avg_score
           FROM students s
           LEFT JOIN attendance a ON a.student_id = s.id
           LEFT JOIN grades g ON g.student_id = s.id
           GROUP BY s.id
           HAVING recent_absences >= 2 OR avg_score < 50
           ORDER BY recent_absences DESC"""
    ).fetchall()

    users = db.execute("SELECT * FROM users ORDER BY role, full_name").fetchall()
    db.close()
    return render_template("admin_dashboard.html", counts=counts, users=users,
                            today_attendance_rate=today_attendance_rate,
                            needing_attention=needing_attention,
                            collection_pct=collection_pct, debtor_count=debtor_count,
                            is_owner=(session["role"] == "admin"))


@app.route("/admin/users/add", methods=["POST"])
@roles_required("admin")
def admin_add_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role")
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip()

    if not (username and password and role and full_name):
        flash("Jaza taarifa zote muhimu.", "error")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password_hash, role, full_name, email) VALUES (?,?,?,?,?)",
            (username, generate_password_hash(password), role, full_name, email),
        )
        log_action(db, session["user_id"], "add_user", f"Added {role} {full_name} ({username})")
        db.commit()
        flash(f"Mtumiaji {full_name} ameongezwa.", "success")
    except Exception:
        flash("Jina la mtumiaji (username) tayari limetumika.", "error")
    db.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/fees")
@roles_required("admin", "school_admin")
def admin_fees():
    db = get_db()
    fees = db.execute(
        """SELECT fees.*, students.full_name, students.class_name
           FROM fees JOIN students ON students.id = fees.student_id
           ORDER BY students.class_name, students.full_name"""
    ).fetchall()
    debtor_count = sum(1 for f in fees if f["amount_due"] - f["amount_paid"] > 0)
    db.close()
    return render_template("admin_fees.html", fees=fees, debtor_count=debtor_count)


@app.route("/admin/fees/<int:fee_id>/pay", methods=["POST"])
@roles_required("admin", "school_admin")
def admin_record_payment(fee_id):
    amount = request.form.get("amount", type=float)
    if not amount or amount <= 0:
        flash("Weka kiasi sahihi cha malipo.", "error")
        return redirect(url_for("admin_fees"))

    db = get_db()
    db.execute(
        "INSERT INTO fee_payments (fee_id, amount, recorded_by) VALUES (?,?,?)",
        (fee_id, amount, session["user_id"]),
    )
    db.execute("UPDATE fees SET amount_paid = amount_paid + ?, updated_at = datetime('now') WHERE id = ?",
               (amount, fee_id))
    log_action(db, session["user_id"], "record_payment", f"Recorded TSh {amount:,.0f} for fee #{fee_id}")
    db.commit()
    db.close()
    flash("Malipo yamerekodiwa.", "success")
    return redirect(url_for("admin_fees"))


@app.route("/admin/fees/remind", methods=["POST"])
@roles_required("admin", "school_admin")
def admin_remind_debtors():
    db = get_db()
    debtors = db.execute(
        """SELECT fees.*, students.id AS student_id, students.full_name
           FROM fees JOIN students ON students.id = fees.student_id
           WHERE fees.amount_due - fees.amount_paid > 0"""
    ).fetchall()
    for f in debtors:
        balance = f["amount_due"] - f["amount_paid"]
        db.execute(
            """INSERT INTO notifications (title, body, audience, target_student_id, created_by)
               VALUES (?,?,?,?,?)""",
            ("Kumbusho la ada", f"Kuna bakaa ya TSh {balance:,.0f} kwa {f['term']}. Tafadhali kamilisha malipo.",
             "single", f["student_id"], session["user_id"]),
        )
    log_action(db, session["user_id"], "remind_debtors", f"Sent {len(debtors)} fee reminders")
    db.commit()
    db.close()
    flash(f"Kumbusho limetumwa kwa wazazi {len(debtors)}.", "success")
    return redirect(url_for("admin_fees"))


# ---------------------------------------------------------------
# STUDENTS (enroll, promote to next class)
# ---------------------------------------------------------------

@app.route("/students")
@roles_required("admin", "school_admin")
def students_list():
    db = get_db()
    students_by_class = {}
    for cls in CLASS_LEVELS:
        rows = db.execute(
            """SELECT s.*, u.full_name AS parent_name FROM students s
               LEFT JOIN users u ON u.id = s.parent_user_id
               WHERE s.class_name = ? ORDER BY s.full_name""",
            (cls,),
        ).fetchall()
        if rows:
            students_by_class[cls] = rows
    parents = db.execute("SELECT id, full_name FROM users WHERE role = 'parent' ORDER BY full_name").fetchall()
    db.close()
    return render_template("students.html", students_by_class=students_by_class,
                            class_levels=[c for c in CLASS_LEVELS if c != "Wamehitimu"], parents=parents)


@app.route("/students/enroll", methods=["POST"])
@roles_required("admin", "school_admin")
def students_enroll():
    name = request.form.get("full_name", "").strip()
    class_name = request.form.get("class_name")
    parent_id = request.form.get("parent_user_id") or None

    if not (name and class_name):
        flash("Jaza jina na darasa la mwanafunzi.", "error")
        return redirect(url_for("students_list"))

    db = get_db()
    count = db.execute("SELECT COUNT(*) c FROM students").fetchone()["c"]
    admission_no = f"EDU-2026-{count + 1:03d}"
    db.execute(
        "INSERT INTO students (full_name, class_name, parent_user_id, admission_no) VALUES (?,?,?,?)",
        (name, class_name, parent_id, admission_no),
    )
    log_action(db, session["user_id"], "enroll_student", f"{name} -> {class_name}")
    db.commit()
    db.close()
    flash(f"{name} amesajiliwa kwenye {class_name}.", "success")
    return redirect(url_for("students_list"))


@app.route("/students/promote", methods=["POST"])
@roles_required("admin", "school_admin")
def students_promote():
    db = get_db()
    students = db.execute("SELECT * FROM students").fetchall()
    for s in students:
        if s["class_name"] in CLASS_LEVELS:
            idx = CLASS_LEVELS.index(s["class_name"])
            if idx < len(CLASS_LEVELS) - 1:
                db.execute("UPDATE students SET class_name = ? WHERE id = ?",
                           (CLASS_LEVELS[idx + 1], s["id"]))
    log_action(db, session["user_id"], "promote_students", "Advanced all students one class level")
    db.commit()
    db.close()
    flash("Wanafunzi wote wamehamishwa darasa linalofuata.", "success")
    return redirect(url_for("students_list"))


# ---------------------------------------------------------------
# TEACHER
# ---------------------------------------------------------------

@app.route("/teacher")
@roles_required("teacher")
def teacher_dashboard():
    db = get_db()
    classes = db.execute(
        "SELECT DISTINCT class_name FROM teacher_classes WHERE teacher_user_id = ?",
        (session["user_id"],),
    ).fetchall()
    db.close()
    return render_template("teacher_dashboard.html", classes=classes)


@app.route("/teacher/class/<class_name>/attendance", methods=["GET", "POST"])
@roles_required("teacher")
def teacher_attendance(class_name):
    db = get_db()
    students = db.execute(
        "SELECT * FROM students WHERE class_name = ? ORDER BY full_name", (class_name,)
    ).fetchall()

    if request.method == "POST":
        date = request.form.get("date")
        for student in students:
            status = request.form.get(f"status_{student['id']}")
            if status:
                db.execute(
                    """INSERT INTO attendance (student_id, date, status, marked_by)
                       VALUES (?,?,?,?)
                       ON CONFLICT(student_id, date) DO UPDATE SET status=excluded.status, marked_by=excluded.marked_by""",
                    (student["id"], date, status, session["user_id"]),
                )
        log_action(db, session["user_id"], "mark_attendance", f"{class_name} on {date}")
        db.commit()
        flash(f"Mahudhurio ya {date} yamehifadhiwa.", "success")
        db.close()
        return redirect(url_for("teacher_attendance", class_name=class_name))

    db.close()
    return render_template("teacher_attendance.html", class_name=class_name, students=students)


@app.route("/teacher/class/<class_name>/grades", methods=["GET", "POST"])
@roles_required("teacher")
def teacher_grades(class_name):
    db = get_db()
    students = db.execute(
        "SELECT * FROM students WHERE class_name = ? ORDER BY full_name", (class_name,)
    ).fetchall()

    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        term = request.form.get("term", "").strip()
        for student in students:
            score = request.form.get(f"score_{student['id']}")
            remarks = request.form.get(f"remarks_{student['id']}", "")
            if score:
                db.execute(
                    """INSERT INTO grades (student_id, subject, term, score, remarks, recorded_by)
                       VALUES (?,?,?,?,?,?)
                       ON CONFLICT(student_id, subject, term)
                       DO UPDATE SET score=excluded.score, remarks=excluded.remarks,
                                     recorded_by=excluded.recorded_by, updated_at=datetime('now')""",
                    (student["id"], subject, term, float(score), remarks, session["user_id"]),
                )
        log_action(db, session["user_id"], "enter_grades", f"{subject} / {term} for {class_name}")
        db.commit()
        flash(f"Alama za {subject} ({term}) zimehifadhiwa.", "success")
        db.close()
        return redirect(url_for("teacher_grades", class_name=class_name))

    db.close()
    return render_template("teacher_grades.html", class_name=class_name, students=students)


# ---------------------------------------------------------------
# PARENT
# ---------------------------------------------------------------

@app.route("/parent")
@roles_required("parent")
def parent_dashboard():
    db = get_db()
    children = db.execute(
        "SELECT * FROM students WHERE parent_user_id = ? ORDER BY full_name",
        (session["user_id"],),
    ).fetchall()

    children_data = []
    for child in children:
        attendance = db.execute(
            "SELECT * FROM attendance WHERE student_id = ? ORDER BY date DESC LIMIT 10",
            (child["id"],),
        ).fetchall()
        grades = db.execute(
            "SELECT * FROM grades WHERE student_id = ? ORDER BY term DESC, subject",
            (child["id"],),
        ).fetchall()
        fees = db.execute(
            "SELECT * FROM fees WHERE student_id = ? ORDER BY term DESC", (child["id"],)
        ).fetchall()
        children_data.append({"student": child, "attendance": attendance, "grades": grades, "fees": fees})

    db.close()
    return render_template("parent_dashboard.html", children_data=children_data)


# ---------------------------------------------------------------
# STUDENT
# ---------------------------------------------------------------

@app.route("/student")
@roles_required("student")
def student_dashboard():
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session["user_id"],)
    ).fetchone()

    attendance, grades, fees = [], [], []
    if student:
        attendance = db.execute(
            "SELECT * FROM attendance WHERE student_id = ? ORDER BY date DESC LIMIT 15",
            (student["id"],),
        ).fetchall()
        grades = db.execute(
            "SELECT * FROM grades WHERE student_id = ? ORDER BY term DESC, subject",
            (student["id"],),
        ).fetchall()
        fees = db.execute(
            "SELECT * FROM fees WHERE student_id = ? ORDER BY term DESC", (student["id"],)
        ).fetchall()

    db.close()
    return render_template("student_dashboard.html", student=student, attendance=attendance,
                            grades=grades, fees=fees)


# ---------------------------------------------------------------
# Shared helpers: student access control + ranking
# ---------------------------------------------------------------

def can_view_student(db, student):
    """True if the logged-in user is allowed to see this student's records."""
    role = session.get("role")
    uid = session.get("user_id")
    if role in ("admin", "teacher"):
        return True
    if role == "parent":
        return student["parent_user_id"] == uid
    if role == "student":
        return student["user_id"] == uid
    return False


def class_ranking(db, class_name, term):
    """Returns [{student_id, full_name, average, rank}] sorted best-first for a class/term."""
    rows = db.execute(
        """SELECT s.id AS student_id, s.full_name, AVG(g.score) AS average
           FROM students s
           JOIN grades g ON g.student_id = s.id AND g.term = ?
           WHERE s.class_name = ?
           GROUP BY s.id
           ORDER BY average DESC""",
        (term, class_name),
    ).fetchall()
    ranked = []
    for i, row in enumerate(rows, start=1):
        ranked.append({"student_id": row["student_id"], "full_name": row["full_name"],
                        "average": row["average"], "rank": i, "out_of": len(rows)})
    return ranked


# ---------------------------------------------------------------
# STUDENT PROFILE + REPORT CARD (admin, teacher, own parent, own student)
# ---------------------------------------------------------------

@app.route("/students/<int:student_id>")
@login_required
def student_profile(student_id):
    db = get_db()
    student = db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if not student or not can_view_student(db, student):
        db.close()
        abort(403)

    attendance = db.execute(
        "SELECT * FROM attendance WHERE student_id = ? ORDER BY date DESC LIMIT 20", (student_id,)
    ).fetchall()
    grades = db.execute(
        "SELECT * FROM grades WHERE student_id = ? ORDER BY term DESC, subject", (student_id,)
    ).fetchall()
    fees = db.execute(
        "SELECT * FROM fees WHERE student_id = ? ORDER BY term DESC", (student_id,)
    ).fetchall()

    total = db.execute("SELECT COUNT(*) c FROM attendance WHERE student_id = ?", (student_id,)).fetchone()["c"]
    present = db.execute(
        "SELECT COUNT(*) c FROM attendance WHERE student_id = ? AND status='present'", (student_id,)
    ).fetchone()["c"]
    attendance_rate = round((present / total) * 100, 1) if total else None

    db.close()
    return render_template("student_profile.html", student=student, attendance=attendance,
                            grades=grades, fees=fees, attendance_rate=attendance_rate)


@app.route("/students/<int:student_id>/report/<term>")
@login_required
def report_card(student_id, term):
    db = get_db()
    student = db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if not student or not can_view_student(db, student):
        db.close()
        abort(403)

    grades = db.execute(
        "SELECT * FROM grades WHERE student_id = ? AND term = ? ORDER BY subject", (student_id, term)
    ).fetchall()
    ranking = class_ranking(db, student["class_name"], term)
    my_rank = next((r for r in ranking if r["student_id"] == student_id), None)

    db.close()
    return render_template("report_card.html", student=student, term=term, grades=grades, my_rank=my_rank)


# ---------------------------------------------------------------
# SEARCH (admin, teacher)
# ---------------------------------------------------------------

@app.route("/search")
@roles_required("admin", "teacher")
def search_students():
    q = request.args.get("q", "").strip()
    results = []
    if q:
        db = get_db()
        results = db.execute(
            "SELECT * FROM students WHERE full_name LIKE ? OR admission_no LIKE ? ORDER BY full_name",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
        db.close()
    return render_template("search.html", q=q, results=results)


# ---------------------------------------------------------------
# TIMETABLE (everyone views; admin manages)
# ---------------------------------------------------------------

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


@app.route("/timetable")
@app.route("/timetable/<class_name>")
@login_required
def timetable_view(class_name=None):
    db = get_db()
    role = session["role"]

    if class_name is None:
        if role == "student":
            student = db.execute("SELECT * FROM students WHERE user_id = ?", (session["user_id"],)).fetchone()
            class_name = student["class_name"] if student else None
        elif role == "parent":
            child = db.execute("SELECT * FROM students WHERE parent_user_id = ? LIMIT 1", (session["user_id"],)).fetchone()
            class_name = child["class_name"] if child else None

    classes = [r["class_name"] for r in db.execute("SELECT DISTINCT class_name FROM students").fetchall()]

    rows = []
    if class_name:
        rows = db.execute(
            """SELECT t.*, u.full_name AS teacher_name FROM timetable t
               LEFT JOIN users u ON u.id = t.teacher_user_id
               WHERE t.class_name = ? ORDER BY t.start_time""",
            (class_name,),
        ).fetchall()

    grid = {day: [] for day in DAYS}
    for r in rows:
        grid[r["day_of_week"]].append(r)

    db.close()
    return render_template("timetable.html", classes=classes, class_name=class_name, grid=grid, days=DAYS)


@app.route("/timetable/<class_name>/add", methods=["POST"])
@roles_required("admin")
def timetable_add(class_name):
    day = request.form.get("day_of_week")
    start = request.form.get("start_time")
    end = request.form.get("end_time")
    subject = request.form.get("subject", "").strip()
    teacher_id = request.form.get("teacher_user_id") or None

    if not (day and start and end and subject):
        flash("Jaza taarifa zote za ratiba.", "error")
        return redirect(url_for("timetable_view", class_name=class_name))

    db = get_db()
    db.execute(
        "INSERT INTO timetable (class_name, day_of_week, start_time, end_time, subject, teacher_user_id) "
        "VALUES (?,?,?,?,?,?)",
        (class_name, day, start, end, subject, teacher_id),
    )
    log_action(db, session["user_id"], "add_timetable", f"{class_name} {day} {start}-{end} {subject}")
    db.commit()
    db.close()
    flash("Kipindi kimeongezwa kwenye ratiba.", "success")
    return redirect(url_for("timetable_view", class_name=class_name))


# ---------------------------------------------------------------
# NOTIFICATIONS (school-wide announcements)
# ---------------------------------------------------------------

@app.route("/notifications")
@login_required
def notifications_list():
    db = get_db()
    uid = session["user_id"]
    role = session["role"]
    rows = db.execute(
        """SELECT n.*, u.full_name AS author, s.full_name AS target_name,
                  EXISTS(SELECT 1 FROM notification_reads r WHERE r.notification_id = n.id AND r.user_id = ?) AS is_read
           FROM notifications n
           LEFT JOIN users u ON u.id = n.created_by
           LEFT JOIN students s ON s.id = n.target_student_id
           WHERE n.audience = 'all' OR n.audience = ? OR n.created_by = ?
              OR (n.audience = 'single' AND n.target_student_id IN (
                    SELECT id FROM students WHERE user_id = ? OR parent_user_id = ?))
           ORDER BY n.created_at DESC""",
        (uid, role, uid, uid, uid),
    ).fetchall()

    for r in rows:
        db.execute(
            "INSERT OR IGNORE INTO notification_reads (notification_id, user_id) VALUES (?, ?)",
            (r["id"], uid),
        )
    db.commit()

    students_by_class = {}
    if role in ("admin", "school_admin", "teacher"):
        for cls in CLASS_LEVELS:
            cls_students = db.execute(
                "SELECT id, full_name FROM students WHERE class_name = ? ORDER BY full_name", (cls,)
            ).fetchall()
            if cls_students:
                students_by_class[cls] = cls_students

    db.close()
    return render_template("notifications.html", notifications=rows, students_by_class=students_by_class)


@app.route("/notifications/add", methods=["POST"])
@roles_required("admin", "school_admin", "teacher")
def notifications_add():
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    audience = request.form.get("audience", "all")
    target_student_id = None

    if audience == "single":
        target_student_id = request.form.get("target_student_id", type=int)
        if not target_student_id:
            flash("Chagua mwanafunzi husika.", "error")
            return redirect(url_for("notifications_list"))

    if not (title and body):
        flash("Jaza kichwa na maudhui ya tangazo.", "error")
        return redirect(url_for("notifications_list"))

    db = get_db()
    db.execute(
        "INSERT INTO notifications (title, body, audience, target_student_id, created_by) VALUES (?,?,?,?,?)",
        (title, body, audience, target_student_id, session["user_id"]),
    )
    log_action(db, session["user_id"], "add_notification", f"{title} -> {audience}")
    db.commit()
    db.close()
    msg = "Tangazo limetumwa kwa mwanafunzi huyo na mzazi wake." if audience == "single" else "Tangazo limetumwa."
    flash(msg, "success")
    return redirect(url_for("notifications_list"))


# ---------------------------------------------------------------
# ADMIN: audit log + backup
# ---------------------------------------------------------------

@app.route("/admin/audit")
@roles_required("admin")
def admin_audit():
    db = get_db()
    logs = db.execute(
        """SELECT a.*, u.full_name, u.role FROM audit_log a
           LEFT JOIN users u ON u.id = a.user_id
           ORDER BY a.created_at DESC LIMIT 200"""
    ).fetchall()
    db.close()
    return render_template("admin_audit.html", logs=logs)


@app.route("/admin/backup")
@roles_required("admin")
def admin_backup():
    db = get_db()
    log_action(db, session["user_id"], "backup", "Downloaded a database backup")
    db.commit()
    db.close()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"edulink_backup_{timestamp}.db"
    backup_path = os.path.join(os.path.dirname(DB_PATH), backup_name)
    shutil.copyfile(DB_PATH, backup_path)
    return send_file(backup_path, as_attachment=True, download_name=backup_name)


# ---------------------------------------------------------------
# MESSAGES (shared across all roles)
# ---------------------------------------------------------------

@app.route("/messages")
@login_required
def messages_inbox():
    db = get_db()
    uid = session["user_id"]
    threads = db.execute(
        """SELECT u.id, u.full_name, u.role,
                  MAX(m.created_at) last_at
           FROM messages m
           JOIN users u ON u.id = CASE WHEN m.sender_id = ? THEN m.recipient_id ELSE m.sender_id END
           WHERE m.sender_id = ? OR m.recipient_id = ?
           GROUP BY u.id
           ORDER BY last_at DESC""",
        (uid, uid, uid),
    ).fetchall()
    db.execute("UPDATE messages SET is_read = 1 WHERE recipient_id = ?", (uid,))
    db.commit()

    contacts = db.execute("SELECT id, full_name, role FROM users WHERE id != ? ORDER BY full_name", (uid,)).fetchall()
    db.close()
    return render_template("messages_inbox.html", threads=threads, contacts=contacts)


@app.route("/messages/<int:other_id>", methods=["GET", "POST"])
@login_required
def messages_thread(other_id):
    db = get_db()
    uid = session["user_id"]
    other = db.execute("SELECT * FROM users WHERE id = ?", (other_id,)).fetchone()
    if not other:
        db.close()
        abort(404)

    if request.method == "POST":
        body = request.form.get("body", "").strip()
        if body:
            db.execute(
                "INSERT INTO messages (sender_id, recipient_id, body) VALUES (?,?,?)",
                (uid, other_id, body),
            )
            db.commit()
        db.close()
        return redirect(url_for("messages_thread", other_id=other_id))

    chat = db.execute(
        """SELECT * FROM messages
           WHERE (sender_id = ? AND recipient_id = ?) OR (sender_id = ? AND recipient_id = ?)
           ORDER BY created_at ASC""",
        (uid, other_id, other_id, uid),
    ).fetchall()
    db.execute("UPDATE messages SET is_read = 1 WHERE recipient_id = ? AND sender_id = ?", (uid, other_id))
    db.commit()
    db.close()
    return render_template("messages_thread.html", other=other, chat=chat)


# ---------------------------------------------------------------
# USSD (feature phones — no login, identified by phone number)
# ---------------------------------------------------------------

@app.route("/ussd", methods=["POST"])
def ussd():
    """Callback URL for a USSD aggregator (e.g. Africa's Talking).
    Point *384*XX# at https://yourdomain.tld/ussd once you have a short code."""
    phone_number = request.values.get("phoneNumber", "")
    text = request.values.get("text", "")
    reply = handle_ussd(text, phone_number)
    return Response(reply, mimetype="text/plain")


# ---------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------

@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, message="Huna ruhusa ya kuona ukurasa huu."), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="Ukurasa haujapatikana."), 404


if __name__ == "__main__":
    app.run(debug=True)
