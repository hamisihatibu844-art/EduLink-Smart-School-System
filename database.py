"""
SUMETECH EduLink V4 — database bootstrap & seed data.

Run directly (`python database.py`) to create edulink.db and load
demo accounts/data. Safe to re-run: it wipes and rebuilds the schema.
"""

import sqlite3
import os
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "edulink.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def log_action(db, user_id, action, details=""):
    """Records an entry in the audit trail. Call, then db.commit() as usual."""
    db.execute(
        "INSERT INTO audit_log (user_id, action, details) VALUES (?, ?, ?)",
        (user_id, action, details),
    )


def init_db():
    conn = get_db()
    with open(SCHEMA_PATH, "r") as f:
        conn.executescript(f.read())
    conn.commit()
    conn.close()


def seed_demo_data():
    """Wipes existing data and loads a small realistic demo school."""
    conn = get_db()
    cur = conn.cursor()

    for table in ["audit_log", "notification_reads", "notifications", "timetable",
                  "fee_payments", "fees", "messages", "grades", "attendance",
                  "teacher_classes", "students", "users"]:
        cur.execute(f"DELETE FROM {table}")

    def add_user(username, password, role, full_name, email=None, phone=None):
        cur.execute(
            "INSERT INTO users (username, password_hash, role, full_name, email, phone) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), role, full_name, email, phone),
        )
        return cur.lastrowid

    # --- Accounts ---
    admin_id = add_user("admin", "Admin@2026", "admin", "Wewe (SUMETECH Owner)", "grace.mushi@sumetech.co.tz")
    school_admin_id = add_user("mkuu.shule", "Shule@123", "school_admin", "Mkuu wa Shule")

    teacher1_id = add_user("j.mollel", "Teach@123", "teacher", "Joseph Mollel", "j.mollel@edulink.sch")
    teacher2_id = add_user("a.kileo", "Teach@123", "teacher", "Anna Kileo", "a.kileo@edulink.sch")

    parent1_id = add_user("p.mwakalinga", "Parent@123", "parent", "Baraka Mwakalinga", phone="0712345001")
    parent2_id = add_user("p.shirima", "Parent@123", "parent", "Neema Shirima", phone="0712345002")
    parent3_id = add_user("p.komba", "Parent@123", "parent", "Elias Komba", phone="0712345003")

    student1_user = add_user("s.mwakalinga", "Student@123", "student", "Faraja Mwakalinga")
    student2_user = add_user("s.shirima", "Student@123", "student", "Winnie Shirima")
    student3_user = add_user("s.komba", "Student@123", "student", "Daniel Komba")

    # --- Class assignments ---
    cur.execute("INSERT INTO teacher_classes (teacher_user_id, class_name, subject) VALUES (?,?,?)",
                (teacher1_id, "Form 2A", "Mathematics"))
    cur.execute("INSERT INTO teacher_classes (teacher_user_id, class_name, subject) VALUES (?,?,?)",
                (teacher2_id, "Form 2A", "English"))

    # --- Students ---
    def add_student(user_id, full_name, class_name, parent_id, admission_no):
        cur.execute(
            "INSERT INTO students (user_id, full_name, class_name, parent_user_id, admission_no) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, full_name, class_name, parent_id, admission_no),
        )
        return cur.lastrowid

    st1 = add_student(student1_user, "Faraja Mwakalinga", "Form 2A", parent1_id, "EDU-2026-001")
    st2 = add_student(student2_user, "Winnie Shirima", "Form 2A", parent2_id, "EDU-2026-002")
    st3 = add_student(student3_user, "Daniel Komba", "Form 2A", parent3_id, "EDU-2026-003")

    other_class_students = [
        ("Amina Yusuf", "Darasa la 1", "EDU-2026-004"),
        ("Brian Massawe", "Darasa la 2", "EDU-2026-005"),
        ("Catherine Ngowi", "Darasa la 3", "EDU-2026-006"),
        ("David Mrema", "Darasa la 4", "EDU-2026-007"),
        ("Esther Kimaro", "Darasa la 5", "EDU-2026-008"),
        ("Frank Msigwa", "Darasa la 6", "EDU-2026-009"),
        ("Grace Temba", "Darasa la 7", "EDU-2026-010"),
        ("Hassan Juma", "Form 1", "EDU-2026-011"),
        ("Irene Paul", "Form 3", "EDU-2026-012"),
        ("Kelvin Nnko", "Form 4", "EDU-2026-013"),
    ]
    for name, class_name, adm_no in other_class_students:
        add_student(None, name, class_name, None, adm_no)

    # --- Attendance (last 5 school days) ---
    dates = ["2026-07-20", "2026-07-21", "2026-07-22", "2026-07-23", "2026-07-24"]
    statuses = {
        st1: ["present", "present", "late", "present", "present"],
        st2: ["present", "absent", "present", "present", "present"],
        st3: ["present", "present", "present", "absent", "present"],
    }
    for sid, seq in statuses.items():
        for d, status in zip(dates, seq):
            cur.execute(
                "INSERT INTO attendance (student_id, date, status, marked_by) VALUES (?,?,?,?)",
                (sid, d, status, teacher1_id),
            )

    # --- Grades ---
    grades = [
        (st1, "Mathematics", "Term 2", 78, "Good improvement"),
        (st1, "English", "Term 2", 65, "Needs more reading practice"),
        (st2, "Mathematics", "Term 2", 91, "Excellent"),
        (st2, "English", "Term 2", 84, "Very good"),
        (st3, "Mathematics", "Term 2", 55, "Needs support after school"),
        (st3, "English", "Term 2", 70, "Satisfactory"),
    ]
    for sid, subject, term, score, remarks in grades:
        cur.execute(
            "INSERT INTO grades (student_id, subject, term, score, remarks, recorded_by) "
            "VALUES (?,?,?,?,?,?)",
            (sid, subject, term, score, remarks, teacher1_id),
        )

    # --- Fees ---
    fees = [
        (st1, "Term 2", 450000, 450000),
        (st2, "Term 2", 450000, 200000),
        (st3, "Term 2", 450000, 0),
    ]
    for sid, term, due, paid in fees:
        cur.execute(
            "INSERT INTO fees (student_id, term, amount_due, amount_paid) VALUES (?,?,?,?)",
            (sid, term, due, paid),
        )
        fee_id = cur.lastrowid
        if paid > 0:
            cur.execute(
                "INSERT INTO fee_payments (fee_id, amount, recorded_by, note) VALUES (?,?,?,?)",
                (fee_id, paid, admin_id, "Initial payment on file"),
            )

    # --- A starter message ---
    cur.execute(
        "INSERT INTO messages (sender_id, recipient_id, body) VALUES (?,?,?)",
        (teacher1_id, parent1_id, "Habari Mzazi, Faraja amefanya vizuri wiki hii katika Hisabati."),
    )

    # --- Timetable ---
    timetable_rows = [
        ("Form 2A", "Mon", "08:00", "09:00", "Mathematics", teacher1_id),
        ("Form 2A", "Mon", "09:00", "10:00", "English", teacher2_id),
        ("Form 2A", "Tue", "08:00", "09:00", "English", teacher2_id),
        ("Form 2A", "Wed", "10:00", "11:00", "Mathematics", teacher1_id),
        ("Form 2A", "Thu", "08:00", "09:00", "Mathematics", teacher1_id),
    ]
    for row in timetable_rows:
        cur.execute(
            "INSERT INTO timetable (class_name, day_of_week, start_time, end_time, subject, teacher_user_id) "
            "VALUES (?,?,?,?,?,?)",
            row,
        )

    # --- Notifications ---
    cur.execute(
        "INSERT INTO notifications (title, body, audience, created_by) VALUES (?,?,?,?)",
        ("Mkutano wa wazazi", "Mkutano wa wazazi utafanyika Jumamosi ijayo saa tatu asubuhi.", "parent", admin_id),
    )
    cur.execute(
        "INSERT INTO notifications (title, body, audience, created_by) VALUES (?,?,?,?)",
        ("Matokeo ya Term 2 yamechapishwa", "Wazazi wanaweza kuona matokeo kwenye dashibodi zao.", "parent", admin_id),
    )

    conn.commit()
    conn.close()
    print("Demo data loaded: 1 admin, 2 teachers, 3 parents, 3 students.")


if __name__ == "__main__":
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    init_db()
    seed_demo_data()
    print(f"Database ready at {DB_PATH}")
