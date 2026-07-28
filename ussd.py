"""
SUMETECH EduLink — USSD handler for feature phones (no internet needed).

This speaks the request/response format used by Africa's Talking' USSD
gateway (the most common aggregator for East Africa), which is also very
close to what Beem Africa and most local telecom APIs expect:

    POST /ussd
        sessionId=...
        serviceCode=*384*XX#
        phoneNumber=+255712345001
        text=1*1            (the digits the caller has typed so far, '*'-joined)

    Response body (plain text):
        "CON <menu text>"   -> session continues, waiting for more input
        "END <final text>"  -> session ends, this is the last screen shown

IMPORTANT — this file alone does NOT put your school on a real USSD code.
To go live you still need to:
  1. Create an account with an aggregator (Africa's Talking, Beem Africa, etc.)
  2. Rent/apply for a short code (e.g. *384*88#) — this costs money monthly
  3. Deploy this Flask app somewhere with a public HTTPS URL (Render,
     PythonAnywhere, a VPS, etc. — NOT your personal computer)
  4. Point the aggregator's USSD callback URL at https://yourdomain/ussd

Until then, you can still test the menu logic locally using the
`simulate()` function at the bottom of this file — run:
    python ussd.py
"""

from database import get_db

MAIN_MENU = (
    "CON Karibu SUMETECH EduLink\n"
    "1. Mahudhurio\n"
    "2. Matokeo\n"
    "3. Ada\n"
    "0. Toka"
)


def normalize_phone(phone):
    """Keeps only digits and compares the last 9 (drops +255 / 0 / 255 prefixes)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits[-9:] if len(digits) >= 9 else digits


def find_parent_by_phone(db, phone_number):
    target = normalize_phone(phone_number)
    parents = db.execute("SELECT * FROM users WHERE role = 'parent' AND phone IS NOT NULL").fetchall()
    for p in parents:
        if normalize_phone(p["phone"]) == target:
            return p
    return None


def build_child_menu(children):
    lines = ["CON Chagua mtoto:"]
    for i, c in enumerate(children, start=1):
        lines.append(f"{i}. {c['full_name']}")
    return "\n".join(lines)


def handle_ussd(text, phone_number):
    """Returns the full 'CON ...' or 'END ...' response string."""
    db = get_db()

    if text == "":
        db.close()
        return MAIN_MENU

    if text == "0":
        db.close()
        return "END Kwaheri."

    parent = find_parent_by_phone(db, phone_number)
    if not parent:
        db.close()
        return "END Namba yako haijasajiliwa kwenye EduLink. Wasiliana na shule yako."

    children = db.execute(
        "SELECT * FROM students WHERE parent_user_id = ? ORDER BY full_name", (parent["id"],)
    ).fetchall()
    if not children:
        db.close()
        return "END Hakuna mwanafunzi aliyeunganishwa na namba hii. Wasiliana na shule."

    parts = text.split("*")
    choice = parts[0]
    if choice not in ("1", "2", "3"):
        db.close()
        return "END Chaguo batili. Jaribu tena."

    # Pick which child, if the parent has more than one
    if len(children) > 1:
        if len(parts) == 1:
            db.close()
            return build_child_menu(children)
        try:
            child = children[int(parts[1]) - 1]
        except (ValueError, IndexError):
            db.close()
            return "END Chaguo la mtoto si sahihi."
    else:
        child = children[0]

    if choice == "1":
        rows = db.execute(
            "SELECT * FROM attendance WHERE student_id = ? ORDER BY date DESC LIMIT 5", (child["id"],)
        ).fetchall()
        db.close()
        if not rows:
            return f"END Hakuna taarifa za mahudhurio kwa {child['full_name']}."
        body = "\n".join(f"{r['date']}: {r['status']}" for r in rows)
        return f"END Mahudhurio ya {child['full_name']}:\n{body}"

    if choice == "2":
        rows = db.execute(
            "SELECT * FROM grades WHERE student_id = ? ORDER BY term DESC, subject LIMIT 6", (child["id"],)
        ).fetchall()
        db.close()
        if not rows:
            return f"END Hakuna matokeo kwa {child['full_name']} bado."
        body = "\n".join(f"{r['subject']}: {r['score']}" for r in rows)
        return f"END Matokeo ya {child['full_name']}:\n{body}"

    if choice == "3":
        row = db.execute(
            "SELECT * FROM fees WHERE student_id = ? ORDER BY term DESC LIMIT 1", (child["id"],)
        ).fetchone()
        db.close()
        if not row:
            return f"END Hakuna taarifa za ada kwa {child['full_name']}."
        balance = row["amount_due"] - row["amount_paid"]
        status = "Malipo yamekamilika" if balance <= 0 else f"Deni TSh {balance:,.0f}"
        return f"END Ada ya {child['full_name']} ({row['term']}): {status}"

    db.close()
    return "END Hitilafu. Jaribu tena."


def simulate():
    """Quick local test — walks a fake session without needing a real gateway."""
    phone = input("Weka namba ya simu ya mzazi (mfano 0712345001): ").strip()
    text = ""
    while True:
        response = handle_ussd(text, phone)
        print("\n" + response + "\n")
        if response.startswith("END"):
            break
        digit = input("Andika chaguo lako: ").strip()
        text = digit if text == "" else f"{text}*{digit}"


if __name__ == "__main__":
    simulate()
