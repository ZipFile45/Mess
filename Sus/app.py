import json
import mimetypes
import os
import random
import re
import sqlite3
import uuid
from collections import defaultdict
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Dict, List

from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename


app = Flask(__name__)
app.config["SECRET_KEY"] = "dev"
# Используем threading вместо eventlet для совместимости с Python 3.12+
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "chat.db"
UPLOAD_FOLDER = BASE_DIR / "uploads"
UPLOAD_FOLDER.mkdir(exist_ok=True)

MAX_MESSAGES = 100
CODE_TTL_SECONDS = 5 * 60
CODE_LENGTH = 5
PLACEHOLDER_LAST_NAME = "Клиент"
PLACEHOLDER_INITIALS = "К.К."


def normalize_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = re.sub(r"[^\d]", "", phone)
    if digits.startswith("8") and len(digits) == 11:
        digits = "7" + digits[1:]
    if digits.startswith("00"):
        digits = digits[2:]
    return digits


def generate_numeric_code(length: int = CODE_LENGTH) -> str:
    start = 10 ** (length - 1)
    end = (10**length) - 1
    return str(random.randint(start, end))

WEEK_SCHEDULE_TEMPLATE = [
    ("mon", "Понедельник"),
    ("tue", "Вторник"),
    ("wed", "Среда"),
    ("thu", "Четверг"),
    ("fri", "Пятница"),
    ("sat", "Суббота"),
    ("sun", "Воскресенье"),
]


def default_week_schedule():
    schedule = {}
    for key, label in WEEK_SCHEDULE_TEMPLATE:
        schedule[key] = {
            "label": label,
            "work_start": "09:00",
            "work_end": "18:00",
            "break_start": "13:00",
            "break_end": "14:00",
        }
    return schedule


def normalize_schedule(raw_schedule: Dict | None) -> Dict:
    schedule = default_week_schedule()
    if not isinstance(raw_schedule, dict):
        return schedule
    for key, label in WEEK_SCHEDULE_TEMPLATE:
        day = raw_schedule.get(key, {})
        schedule[key].update(
            {
                "label": label,
                "work_start": day.get("work_start", ""),
                "work_end": day.get("work_end", ""),
                "break_start": day.get("break_start", ""),
                "break_end": day.get("break_end", ""),
            }
        )
    return schedule


def summarize_schedule(schedule: Dict) -> str:
    lines = []
    for key, label in WEEK_SCHEDULE_TEMPLATE:
        day = schedule.get(key, {})
        work_start = day.get("work_start", "")
        work_end = day.get("work_end", "")
        break_start = day.get("break_start", "")
        break_end = day.get("break_end", "")
        if work_start and work_end:
            work_range = f"{work_start}–{work_end}"
        else:
            work_range = "выходной"
        if break_start and break_end:
            work_range = f"{work_range} (обед {break_start}–{break_end})"
        lines.append(f"{label}: {work_range}")
    return "\n".join(lines)


def parse_schedule_form(form) -> Dict:
    schedule = default_week_schedule()
    for key, label in WEEK_SCHEDULE_TEMPLATE:
        schedule[key] = {
            "label": label,
            "work_start": (form.get(f"{key}_work_start") or "").strip(),
            "work_end": (form.get(f"{key}_work_end") or "").strip(),
            "break_start": (form.get(f"{key}_break_start") or "").strip(),
            "break_end": (form.get(f"{key}_break_end") or "").strip(),
        }
    return schedule

ALLOWED_EXTENSIONS = {
    "png",
    "jpg",
    "jpeg",
    "gif",
    "webp",
    "bmp",
    "mp4",
    "mov",
    "mkv",
    "avi",
    "mp3",
    "wav",
    "ogg",
    "m4a",
    "aac",
    "webm",
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "txt",
    "zip",
    "rar",
}

ALLOWED_AVATAR_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB

ROLE_CLIENT = "client"
ROLE_STAFF = "staff"
ADMIN_EMAIL = "admin@blago.ru"
ADMIN_PASSWORD = "BlagoSecure123!"

DEFAULT_ORG_PROFILE = {
    "name": 'ООО "УК Благоустройство"',
    "logo": "logo-placeholder.svg",
    "phone": "+7 (812) 400-40-40",
    "work_phone": "+7 (812) 400-40-41",
    "email": "help@blago.ru",
    "hours_week": default_week_schedule(),
    "hours": "",
    "address": "Санкт-Петербург, ул. Лесная, 8",
    "extra_info": "",
    "auto_messages": {
        "greeting": "Здравствуйте! Управляющая компания \"Благоустройство\" на связи.",
        "notice": "Ответим на обращение в течение рабочего дня.",
    },
    "staff": [],
}
DEFAULT_ORG_PROFILE["hours"] = summarize_schedule(DEFAULT_ORG_PROFILE["hours_week"])


def _default_dialog_meta():
    return {
        "preview": "Сообщений нет",
        "time": "",
        "unread": 0,
        "category": "Новые",
    }


client_messages: Dict[int, List[Dict]] = defaultdict(list)
dialog_state: Dict[int, Dict[str, str]] = defaultdict(_default_dialog_meta)


def init_org_profile() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS org_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL,
                logo TEXT NOT NULL,
                phone TEXT NOT NULL,
                work_phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL,
                hours TEXT NOT NULL,
                hours_json TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL,
                extra_info TEXT NOT NULL DEFAULT '',
                greeting TEXT NOT NULL,
                notice TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        exists = conn.execute("SELECT id FROM org_profile WHERE id = 1").fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO org_profile
                (id, name, logo, phone, work_phone, email, hours, hours_json, address, extra_info, greeting, notice, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_ORG_PROFILE["name"],
                    DEFAULT_ORG_PROFILE["logo"],
                    DEFAULT_ORG_PROFILE["phone"],
                    DEFAULT_ORG_PROFILE["work_phone"],
                    DEFAULT_ORG_PROFILE["email"],
                    DEFAULT_ORG_PROFILE["hours"],
                    json.dumps(DEFAULT_ORG_PROFILE["hours_week"], ensure_ascii=False),
                    DEFAULT_ORG_PROFILE["address"],
                    DEFAULT_ORG_PROFILE["extra_info"],
                    DEFAULT_ORG_PROFILE["auto_messages"]["greeting"],
                    DEFAULT_ORG_PROFILE["auto_messages"]["notice"],
                    datetime.now(UTC).isoformat(),
                ),
            )
    ensure_column("org_profile", "work_phone", "TEXT DEFAULT ''")
    ensure_column("org_profile", "hours_json", "TEXT DEFAULT ''")
    ensure_column("org_profile", "extra_info", "TEXT DEFAULT ''")
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE org_profile
            SET work_phone = CASE WHEN work_phone IS NULL OR work_phone = '' THEN phone ELSE work_phone END
            WHERE id = 1
            """
        )
        row = conn.execute("SELECT hours_json FROM org_profile WHERE id = 1").fetchone()
        if row and not row["hours_json"]:
            conn.execute(
                """
                UPDATE org_profile
                SET hours_json = ?, hours = ?
                WHERE id = 1
                """,
                (
                    json.dumps(DEFAULT_ORG_PROFILE["hours_week"], ensure_ascii=False),
                    DEFAULT_ORG_PROFILE["hours"],
                ),
            )


def load_org_profile() -> Dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM org_profile WHERE id = 1").fetchone()
    if not row:
        return deepcopy(DEFAULT_ORG_PROFILE)
    work_phone = row["work_phone"] if "work_phone" in row.keys() else ""
    extra_info = row["extra_info"] if "extra_info" in row.keys() else ""
    hours_json = row["hours_json"] if "hours_json" in row.keys() else ""
    schedule = default_week_schedule()
    if hours_json:
        try:
            schedule = normalize_schedule(json.loads(hours_json))
        except (json.JSONDecodeError, TypeError):
            schedule = default_week_schedule()
    profile = {
        "name": row["name"],
        "logo": row["logo"],
        "phone": row["phone"],
        "work_phone": work_phone or row["phone"],
        "email": row["email"],
        "hours": row["hours"],
        "address": row["address"],
        "extra_info": extra_info,
        "hours_week": schedule,
        "auto_messages": {
            "greeting": row["greeting"],
            "notice": row["notice"],
        },
    }
    return profile


def update_org_profile(data: Dict) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE org_profile
            SET name = ?, logo = ?, phone = ?, work_phone = ?, email = ?, hours = ?, hours_json = ?,
                address = ?, extra_info = ?, greeting = ?, notice = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                data["name"],
                data["logo"],
                data["phone"],
                data["work_phone"],
                data["email"],
                data["hours"],
                data["hours_json"],
                data["address"],
                data["extra_info"],
                data["greeting"],
                data["notice"],
                datetime.now(UTC).isoformat(),
            ),
        )


def ensure_column(table: str, column: str, definition: str) -> None:
    with get_connection() as conn:
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        if any(row["name"] == column for row in info):
            return
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_staff_table() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )


def seed_org_admin() -> None:
    password_hash = generate_password_hash(ADMIN_PASSWORD)
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM staff WHERE email = ?", (ADMIN_EMAIL,)
        ).fetchone()
        if existing:
            return
        conn.execute(
            """
            INSERT INTO staff (email, password_hash, full_name, role, is_admin, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                ADMIN_EMAIL,
                password_hash,
                DEFAULT_ORG_PROFILE["name"],
                "Администратор",
                1,
                datetime.now(UTC).isoformat(),
            ),
        )


def fetch_staff():
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, email, full_name, role, is_admin, avatar, created_at
            FROM staff
            ORDER BY created_at DESC
            """
        ).fetchall()


def generate_staff_login(full_name: str) -> str:
    base = re.sub(r"\s+", ".", full_name.strip().lower()) or "staff"
    base = re.sub(r"[^0-9a-zA-Z._-]+", "", base) or "staff"
    candidate = f"{base}@staff"
    with get_connection() as conn:
        suffix = 1
        login = candidate
        while conn.execute(
            "SELECT id FROM staff WHERE email = ?", (login,)
        ).fetchone():
            login = f"{base}{suffix}@staff"
            suffix += 1
    return login


def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def account_number_exists(account_number: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM users WHERE account_number = ?", (account_number,)
        ).fetchone()
    return row is not None


def generate_account_number() -> str:
    while True:
        candidate = f"{random.randint(10**9, (10**10)-1)}"
        if not account_number_exists(candidate):
            return candidate


def build_placeholder_email(account_number: str) -> str:
    return f"{account_number}@placeholder.local"


def load_user_by_phone(phone: str | None):
    normalized = normalize_phone(phone)
    if not normalized:
        return None
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, account_number, last_name, initials, email, phone, address, avatar, created_at
            FROM users
            WHERE phone = ?
            """,
            (normalized,),
        ).fetchone()


def email_in_use(email: str, exclude_id: int | None = None) -> bool:
    if not email:
        return False
    query = "SELECT id FROM users WHERE email = ?"
    params = [email]
    if exclude_id:
        query += " AND id != ?"
        params.append(exclude_id)
    with get_connection() as conn:
        row = conn.execute(query, tuple(params)).fetchone()
    return row is not None


def init_verification_table():
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS verification_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact TEXT NOT NULL,
                kind TEXT NOT NULL,
                code TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def store_verification_code(contact: str, kind: str, ttl_seconds: int = CODE_TTL_SECONDS) -> str:
    contact_value = contact.strip()
    code = generate_numeric_code()
    expires_at = (datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat()
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM verification_codes WHERE contact = ? AND kind = ?",
            (contact_value, kind),
        )
        conn.execute(
            """
            INSERT INTO verification_codes (contact, kind, code, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (contact_value, kind, code, expires_at, datetime.now(UTC).isoformat()),
        )
    return code


def verify_verification_code(contact: str, kind: str, code: str) -> bool:
    contact_value = contact.strip()
    now_iso = datetime.now(UTC).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, code, expires_at
            FROM verification_codes
            WHERE contact = ? AND kind = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (contact_value, kind),
        ).fetchone()
        if not row:
            return False
        if row["code"] != code or row["expires_at"] < now_iso:
            return False
        conn.execute("DELETE FROM verification_codes WHERE id = ?", (row["id"],))
    return True


def normalize_existing_phones() -> None:
    with get_connection() as conn:
        rows = conn.execute("SELECT id, phone FROM users").fetchall()
        for row in rows:
            normalized = normalize_phone(row["phone"])
            if normalized and normalized != row["phone"]:
                conn.execute(
                    "UPDATE users SET phone = ? WHERE id = ?",
                    (normalized, row["id"]),
                )


def init_db():
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_number TEXT UNIQUE NOT NULL,
                last_name TEXT NOT NULL,
                initials TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
    ensure_column("users", "phone", "TEXT DEFAULT ''")
    ensure_column("users", "address", "TEXT DEFAULT ''")
    ensure_column("users", "avatar", "TEXT DEFAULT ''")
    ensure_column("users", "phone_verified", "INTEGER DEFAULT 0")
    ensure_column("users", "email_verified", "INTEGER DEFAULT 0")
    normalize_existing_phones()
    init_staff_table()
    ensure_column("staff", "avatar", "TEXT DEFAULT ''")
    init_org_profile()
    seed_org_admin()
    init_verification_table()


def get_client_room(client_id: int) -> str:
    return f"client_{client_id}"


def fetch_client_by_id(client_id: int):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT
                id,
                account_number,
                last_name,
                initials,
                email,
                phone,
                address,
                avatar,
                created_at,
                phone_verified,
                email_verified
            FROM users WHERE id = ?
            """,
            (client_id,),
        ).fetchone()


def mark_dialog_viewed(client_id: int) -> None:
    meta = dialog_state[client_id]
    meta["unread"] = 0
    category = meta.get("category")
    if category == "Новые":
        meta["category"] = "В работе"
    elif not category:
        meta["category"] = "В работе"


def update_dialog_meta(client_id: int, message: Dict) -> None:
    meta = dialog_state[client_id]
    preview = message.get("body") or message.get("file", {}).get("name")
    meta["preview"] = preview or "Вложение"
    meta["time"] = message["timestamp"]
    if message.get("sender_role") == ROLE_CLIENT:
        meta["unread"] += 1
    else:
        meta["unread"] = max(meta["unread"] - 1, 0)


def append_message(
    client_id: int,
    author: str | None,
    body: str,
    sender_role: str,
    message_type: str = "text",
    file_payload: Dict | None = None,
) -> Dict:
    client_id = int(client_id)
    sender_id = (
        session.get("staff_id")
        if sender_role == ROLE_STAFF
        else session.get("user_id")
    )
    if sender_role == ROLE_STAFF:
        author = get_org_short_name()
    elif not author:
        author = session.get("display_name", "")
    message = {
        "client_id": client_id,
        "author": author,
        "body": body,
        "type": message_type,
        "file": file_payload,
        "timestamp": datetime.now(UTC).strftime("%H:%M:%S"),
        "sender_role": sender_role,
        "status": "delivered",
        "sender_id": sender_id,
    }
    bucket = client_messages[client_id]
    bucket.append(message)
    if len(bucket) > MAX_MESSAGES:
        client_messages[client_id] = bucket[-MAX_MESSAGES:]
    update_dialog_meta(client_id, message)
    return message


def emit_dialog_update(client_id: int) -> None:
    row = fetch_client_by_id(client_id)
    if not row:
        return
    payload = build_dialog_entry(row)
    socketio.emit("dialog_update", payload)


def format_display_name(row):
    return f"{row['account_number']}: {row['last_name']} {row['initials']}"


def load_user_by_email(email):
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()


def load_staff_by_id(staff_id: int):
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM staff WHERE id = ?", (staff_id,)
        ).fetchone()


def load_staff_by_email(email):
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM staff WHERE email = ?", (email,)
        ).fetchone()


def fetch_clients():
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, account_number, last_name, initials, email, phone, address, avatar, created_at
            FROM users
            ORDER BY created_at DESC
            """
        ).fetchall()


def build_client_profile(row):
    keys = row.keys() if hasattr(row, "keys") else []
    get_value = lambda key, default="": row[key] if key in keys else default
    avatar_value = get_value("avatar")
    avatar_url = build_avatar_url(avatar_value)
    return {
        "id": get_value("id"),
        "account": format_display_name(row),
        "account_number": get_value("account_number"),
        "phone": get_value("phone"),
        "email": get_value("email"),
        "address": get_value("address"),
        "last_name": get_value("last_name"),
        "initials": get_value("initials"),
        "avatar_url": avatar_url,
        "email_verified": bool(get_value("email_verified", 0)),
        "phone_verified": bool(get_value("phone_verified", 0)),
        "history": [],
        "notes": [],
    }


def build_dialog_entry(row):
    client_id = row["id"]
    meta = dialog_state[client_id]
    avatar_value = row["avatar"] if "avatar" in row.keys() else None
    avatar_url = build_avatar_url(avatar_value)
    return {
        "id": client_id,
        "account": format_display_name(row),
        "preview": meta["preview"],
        "time": meta["time"],
        "unread": meta["unread"],
        "avatar_url": avatar_url,
    }


def build_admin_panel():
    clients = fetch_clients()
    unread = sum(1 for meta in dialog_state.values() if meta["unread"] > 0)
    total_dialogs = len(clients)
    sent_today = sum(len(client_messages.get(row["id"], [])) for row in clients)
    chart_values = [len(client_messages.get(row["id"], [])) for row in clients[:7]] or [0]
    return {
        "metrics": {
            "open": unread,
            "in_progress": total_dialogs,
            "closed_today": max(sent_today - unread, 0),
            "sla": f"{100 if total_dialogs == 0 else max(60, 100 - unread)}%",
        },
        "chart": chart_values,
        "logs": [],
    }


def build_org_profile():
    profile = load_org_profile()
    logo_value = profile.get("logo")
    if logo_value and not logo_value.startswith(("http://", "https://", "/")):
        profile["logo"] = url_for("static", filename=logo_value)
    staff_rows = fetch_staff()
    profile["staff"] = [
        {"name": row["full_name"], "role": row["role"]}
        for row in staff_rows[:4]
        if not row["is_admin"]
    ]
    profile["short_name"] = compute_org_short_name(profile.get("name"))
    profile["avatar_letter"] = (profile["name"].strip()[:1] or "У").upper()
    return profile


def compute_org_short_name(name: str | None) -> str:
    short = name or "УК"
    if "«" in short and "»" in short:
        short = short.split("«", 1)[-1].split("»", 1)[0]
    return short.strip() or (name or "УК")


def get_org_short_name() -> str:
    profile = load_org_profile()
    return compute_org_short_name(profile.get("name"))


def build_ui_seed(role: str, client_id: int | None, org_profile: Dict) -> Dict:
    clients = fetch_clients()
    dialogs = [build_dialog_entry(row) for row in clients]
    profiles = {row["id"]: build_client_profile(row) for row in clients}
    admin_panel = build_admin_panel()

    seed = {
        "role": role,
        "clients": dialogs if role == ROLE_STAFF else [],
        "clientProfiles": profiles if role == ROLE_STAFF else {},
        "clientProfile": profiles.get(client_id) if client_id else None,
        "orgProfile": org_profile,
        "admin": admin_panel,
        "currentClientId": client_id,
    }

    if role == ROLE_STAFF and dialogs:
        current_id = client_id or dialogs[0]["id"]
        seed["currentClientId"] = current_id
        seed["clientProfile"] = profiles.get(current_id)

    return seed


def password_is_strong(password: str) -> bool:
    if len(password) < 8:
        return False
    if not re.search(r"[A-ZА-ЯЁ]", password):
        return False
    if not re.search(r"[a-zа-яё]", password):
        return False
    if not re.search(r"\d", password):
        return False
    return True


def set_user_session(user_row):
    session.clear()
    session["role"] = ROLE_CLIENT
    session["user_id"] = user_row["id"]
    session["display_name"] = format_display_name(user_row)


def set_staff_session(staff_row):
    session.clear()
    session["role"] = ROLE_STAFF
    session["staff_id"] = staff_row["id"]
    session["display_name"] = staff_row["full_name"]
    session["is_admin"] = bool(staff_row["is_admin"])
    session["current_client_id"] = None


def get_avatar_letter(display_name: str) -> str:
    if not display_name:
        return "Ч"
    parts = display_name.split(":")
    target = parts[-1].strip() if len(parts) > 1 else display_name.strip()
    return (target[0] if target else "Ч").upper()


init_db()

def infer_kind(mime: str) -> str:
    if not mime:
        return "file"
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "file"


def allowed_file(filename: str) -> bool:
    if "." not in filename:
        return False
    return filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def allowed_avatar_file(filename: str) -> bool:
    if "." not in filename:
        return False
    return filename.rsplit(".", 1)[1].lower() in ALLOWED_AVATAR_EXTENSIONS


def measure_file_size(file_storage) -> int:
    current = file_storage.stream.tell()
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(current if current else 0, os.SEEK_SET)
    return size


def save_avatar_file(file_storage):
    if not file_storage or not file_storage.filename:
        return None, None
    if not allowed_avatar_file(file_storage.filename):
        return None, "Допустимы изображения форматов JPG, PNG, WebP или GIF"
    size = measure_file_size(file_storage)
    if size > MAX_AVATAR_BYTES:
        return None, "Размер файла не должен превышать 2 МБ"
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    stored_name = f"avatar_{uuid.uuid4().hex}.{ext}"
    filepath = UPLOAD_FOLDER / stored_name
    file_storage.stream.seek(0)
    file_storage.save(filepath)
    return stored_name, None


def delete_uploaded_file(filename: str | None) -> None:
    if not filename:
        return
    path = UPLOAD_FOLDER / filename
    if path.exists():
        path.unlink(missing_ok=True)


def build_avatar_url(filename: str | None) -> str:
    if not filename:
        return ""
    return url_for("uploaded_file", filename=filename)


@app.route("/")
def index():
    role = session.get("role")
    org_profile = build_org_profile()
    user_profile = {}
    if role == ROLE_CLIENT:
        user_id = session.get("user_id")
        if not user_id:
            return redirect(url_for("login"))
        display_name = session.get("display_name", "")
        client_row = fetch_client_by_id(user_id)
        if client_row:
            user_profile = build_client_profile(client_row)
        ui_seed = build_ui_seed(role, user_id, org_profile)
        current_user_id = user_id
    elif role == ROLE_STAFF:
        staff_id = session.get("staff_id")
        if not staff_id:
            return redirect(url_for("staff_login"))
        display_name = session.get("display_name", "")
        ui_seed = build_ui_seed(
            role, session.get("current_client_id"), org_profile
        )
        staff_row = load_staff_by_id(staff_id)
        if staff_row:
            user_profile = {
                "full_name": staff_row["full_name"],
                "email": staff_row["email"],
                "avatar_url": build_avatar_url(staff_row["avatar"]),
            }
        current_user_id = staff_id
    else:
        return redirect(url_for("login"))

    avatar_letter = (
        get_avatar_letter(display_name)
        if role == ROLE_CLIENT
        else (display_name[:1].upper() if display_name else "У")
    )

    return render_template(
        "index.html",
        display_name=display_name,
        user_id=current_user_id,
        avatar_letter=avatar_letter,
        role=role,
        is_admin=session.get("is_admin", False),
        org_profile=org_profile,
        user_profile=user_profile,
        ui_seed=ui_seed,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("role") == ROLE_CLIENT:
        return redirect(url_for("index"))

    error = None
    info = None
    phone_value = ""

    if request.method == "POST":
        action = request.form.get("action") or "send_code"
        raw_phone = request.form.get("phone") or ""
        phone_value = raw_phone
        normalized_phone = normalize_phone(raw_phone)
        user_row = load_user_by_phone(normalized_phone)

        if action == "send_code":
            if not normalized_phone:
                error = "Укажите номер телефона"
            elif len(normalized_phone) < 10:
                error = "Укажите корректный номер телефона"
            elif not user_row:
                error = "Аккаунт с таким телефоном не найден"
            else:
                code = store_verification_code(normalized_phone, "phone_login")
                info = f"Код отправлен. Для теста: {code}"
        elif action == "confirm":
            code = (request.form.get("code") or "").strip()
            if not normalized_phone or not code:
                error = "Введите телефон и код"
            elif len(normalized_phone) < 10:
                error = "Укажите корректный номер телефона"
            elif not user_row:
                error = "Аккаунт не найден"
            elif not verify_verification_code(normalized_phone, "phone_login", code):
                error = "Неверный или просроченный код"
            else:
                set_user_session(
                    {
                        "id": user_row["id"],
                        "account_number": user_row["account_number"],
                        "last_name": user_row["last_name"],
                        "initials": user_row["initials"],
                    }
                )
                return redirect(url_for("index"))

    return render_template("login.html", error=error, info=info, phone=phone_value)


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("role") == ROLE_CLIENT:
        return redirect(url_for("index"))

    error = None
    info = None
    phone_value = ""
    account_number_value = ""
    last_name_value = ""
    initials_value = ""

    if request.method == "POST":
        action = request.form.get("action") or "send_code"
        raw_phone = request.form.get("phone") or ""
        phone_value = raw_phone
        normalized_phone = normalize_phone(raw_phone)
        account_number = (request.form.get("account_number") or "").strip()
        last_name = (request.form.get("last_name") or "").strip()
        initials = (request.form.get("initials") or "").strip()
        account_number_value = account_number
        last_name_value = last_name
        initials_value = initials
        password = request.form.get("password") or ""

        if action == "send_code":
            if not normalized_phone:
                error = "Укажите номер телефона"
            elif len(normalized_phone) < 10:
                error = "Укажите корректный номер телефона"
            elif not account_number.isdigit():
                error = "Лицевой счёт должен содержать только цифры"
            elif account_number_exists(account_number):
                error = "Такой лицевой счёт уже зарегистрирован"
            elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё-]{2,}", last_name):
                error = "Фамилия должна содержать только буквы"
            elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё]\.[A-Za-zА-Яа-яЁё]\.", initials):
                error = "Инициалы в формате И.И."
            elif not password_is_strong(password):
                error = "Пароль не соответствует требованиям"
            elif load_user_by_phone(normalized_phone):
                error = "Аккаунт с таким телефоном уже существует"
            else:
                code = store_verification_code(normalized_phone, "phone_register")
                info = f"Код отправлен. Для теста: {code}"
        elif action == "confirm":
            code = (request.form.get("code") or "").strip()
            if not normalized_phone or not code:
                error = "Введите телефон и код"
            elif len(normalized_phone) < 10:
                error = "Укажите корректный номер телефона"
            elif not account_number.isdigit():
                error = "Лицевой счёт должен содержать только цифры"
            elif account_number_exists(account_number):
                error = "Такой лицевой счёт уже зарегистрирован"
            elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё-]{2,}", last_name):
                error = "Фамилия должна содержать только буквы"
            elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё]\.[A-Za-zА-Яа-яЁё]\.", initials):
                error = "Инициалы в формате И.И."
            elif not password_is_strong(password):
                error = (
                    "Пароль должен содержать минимум 8 символов, заглавную, строчную буквы и цифру"
                )
            elif load_user_by_phone(normalized_phone):
                error = "Аккаунт уже создан"
            elif not verify_verification_code(normalized_phone, "phone_register", code):
                error = "Неверный или просроченный код"
            else:
                password_hash = generate_password_hash(password)
                with get_connection() as conn:
                    cursor = conn.execute(
                        """
                        INSERT INTO users (
                            account_number,
                            last_name,
                            initials,
                            email,
                            phone,
                            address,
                            password_hash,
                            created_at,
                            phone_verified,
                            email_verified
                        )
                        VALUES (?, ?, ?, ?, ?, '', ?, ?, 1, 0)
                        """,
                        (
                            account_number,
                            last_name,
                            initials,
                            build_placeholder_email(account_number),
                            normalized_phone,
                            password_hash,
                            datetime.now(UTC).isoformat(),
                        ),
                    )
                    user_id = cursor.lastrowid
                new_user = fetch_client_by_id(user_id)
                set_user_session(new_user)
                return redirect(url_for("index"))

    return render_template(
        "register.html",
        error=error,
        info=info,
        phone=phone_value,
        account_number=account_number_value,
        last_name=last_name_value,
        initials=initials_value,
    )


@app.route("/staff/login", methods=["GET", "POST"])
def staff_login():
    if session.get("role") == ROLE_STAFF:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        staff = load_staff_by_email(email)
        if not staff or not check_password_hash(staff["password_hash"], password):
            return render_template(
                "staff_login.html", error="Неверный логин или пароль"
            )
        set_staff_session(staff)
        return redirect(url_for("index"))

    return render_template("staff_login.html")


@app.route("/staff/register", methods=["GET", "POST"])
def staff_register():
    if session.get("role") != ROLE_STAFF or not session.get("is_admin"):
        abort(403)

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        role_title = (request.form.get("role") or "Сотрудник").strip() or "Сотрудник"
        password = request.form.get("password") or ""

        if not full_name or not email or not password_is_strong(password):
            return render_template(
                "staff_register.html", error="Проверьте корректность полей"
            )

        password_hash = generate_password_hash(password)
        try:
            with get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO staff (email, password_hash, full_name, role, is_admin, created_at)
                    VALUES (?, ?, ?, ?, 0, ?)
                    """,
                    (
                        email,
                        password_hash,
                        full_name,
                        role_title,
                        datetime.now(UTC).isoformat(),
                    ),
                )
        except sqlite3.IntegrityError:
            return render_template(
                "staff_register.html", error="Такой пользователь уже существует"
            )

        return render_template(
            "staff_register.html",
            success=f"Сотрудник {full_name} добавлен",
        )

    return render_template("staff_register.html")


@app.route("/admin/panel", methods=["GET", "POST"])
def admin_panel():
    if session.get("role") != ROLE_STAFF or not session.get("is_admin"):
        abort(403)

    success = None
    error = None

    if request.method == "POST":
        action = request.form.get("action")
        if action == "org":
            schedule = parse_schedule_form(request.form)
            data = {
                "name": (request.form.get("org_name") or "").strip() or DEFAULT_ORG_PROFILE["name"],
                "logo": (request.form.get("org_logo") or "").strip() or DEFAULT_ORG_PROFILE["logo"],
                "phone": (request.form.get("org_phone") or "").strip() or DEFAULT_ORG_PROFILE["phone"],
                "work_phone": (request.form.get("org_work_phone") or "").strip() or DEFAULT_ORG_PROFILE["work_phone"],
                "email": (request.form.get("org_email") or "").strip() or DEFAULT_ORG_PROFILE["email"],
                "hours": summarize_schedule(schedule),
                "hours_json": json.dumps(schedule, ensure_ascii=False),
                "address": (request.form.get("org_address") or "").strip() or DEFAULT_ORG_PROFILE["address"],
                "extra_info": (request.form.get("org_extra_info") or "").strip(),
                "greeting": (request.form.get("org_greeting") or "").strip() or DEFAULT_ORG_PROFILE["auto_messages"]["greeting"],
                "notice": (request.form.get("org_notice") or "").strip() or DEFAULT_ORG_PROFILE["auto_messages"]["notice"],
            }
            data["extra_info"] = data["extra_info"] or DEFAULT_ORG_PROFILE["extra_info"]
            update_org_profile(data)
            success = "Профиль компании обновлён"
        elif action == "staff":
            full_name = (request.form.get("full_name") or "").strip()
            position = (request.form.get("position") or "").strip() or "Сотрудник"
            password = request.form.get("password") or ""
            if not full_name or not password_is_strong(password):
                error = "Заполните все поля и задайте надёжный пароль"
            else:
                login = generate_staff_login(full_name)
                password_hash = generate_password_hash(password)
                with get_connection() as conn:
                    conn.execute(
                        """
                        INSERT INTO staff (email, password_hash, full_name, role, is_admin, created_at)
                        VALUES (?, ?, ?, ?, 0, ?)
                        """,
                        (
                            login,
                            password_hash,
                            full_name,
                            position,
                            datetime.now(UTC).isoformat(),
                        ),
                    )
                success = f"Сотрудник {full_name} добавлен. Логин для входа: {login}"
        elif action == "delete_staff":
            staff_id = request.form.get("staff_id", type=int)
            if not staff_id:
                error = "Не выбран сотрудник"
            elif staff_id == session.get("staff_id"):
                error = "Нельзя удалить свой аккаунт"
            else:
                with get_connection() as conn:
                    row = conn.execute(
                        "SELECT id, avatar, is_admin FROM staff WHERE id = ?",
                        (staff_id,),
                    ).fetchone()
                if not row:
                    error = "Сотрудник не найден"
                elif row["is_admin"]:
                    error = "Нельзя удалить аккаунт администратора"
                else:
                    if row["avatar"]:
                        delete_uploaded_file(row["avatar"])
                    with get_connection() as conn:
                        conn.execute("DELETE FROM staff WHERE id = ?", (staff_id,))
                    success = "Сотрудник удалён"

    org_profile = build_org_profile()
    staff_list = fetch_staff()

    return render_template(
        "admin_panel.html",
        org=org_profile,
        staff_list=staff_list,
        success=success,
        error=error,
        admin_login=ADMIN_EMAIL,
        admin_password=ADMIN_PASSWORD,
        week_schedule=WEEK_SCHEDULE_TEMPLATE,
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def delete_client_account(user_id: int) -> None:
    client_messages.pop(user_id, None)
    dialog_state.pop(user_id, None)
    with get_connection() as conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if session.get("role") != ROLE_CLIENT:
        return redirect(url_for("login"))

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    row = fetch_client_by_id(user_id)
    if not row:
        return redirect(url_for("logout"))

    profile_error = None
    profile_success = None
    email_error = None
    email_success = None
    pending_email = session.get("pending_email", "")

    if request.method == "POST":
        action = request.form.get("action") or "profile"
        if action == "profile":
            last_name = (request.form.get("last_name") or "").strip()
            initials = (request.form.get("initials") or "").strip()
            address = (request.form.get("address") or "").strip()
            avatar_file = request.files.get("avatar")
            new_avatar = row["avatar"]

            if not re.fullmatch(r"[A-Za-zА-Яа-яЁё-]{2,}", last_name):
                profile_error = "Фамилия должна содержать только буквы"
            elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё]\.[A-Za-zА-Яа-яЁё]\.", initials):
                profile_error = "Инициалы в формате И.И."

            if not profile_error and avatar_file and avatar_file.filename:
                stored_name, file_error = save_avatar_file(avatar_file)
                if file_error:
                    profile_error = file_error
                else:
                    if row["avatar"]:
                        delete_uploaded_file(row["avatar"])
                    new_avatar = stored_name

            if not profile_error:
                with get_connection() as conn:
                    conn.execute(
                        """
                        UPDATE users
                        SET last_name = ?, initials = ?, address = ?, avatar = ?
                        WHERE id = ?
                        """,
                        (last_name, initials, address, new_avatar, user_id),
                    )
                row = fetch_client_by_id(user_id)
                session["display_name"] = format_display_name(row)
                profile_success = "Изменения сохранены"

        elif action == "request_email_code":
            new_email = (request.form.get("email") or "").strip().lower()
            if not new_email:
                email_error = "Укажите почту"
            elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", new_email):
                email_error = "Некорректный формат почты"
            elif email_in_use(new_email, exclude_id=user_id):
                email_error = "Такая почта уже используется"
            else:
                contact = f"{user_id}:{new_email}"
                code = store_verification_code(contact, "email_update")
                session["pending_email"] = new_email
                pending_email = new_email
                email_success = f"Код подтверждения отправлен. Для теста: {code}"

        elif action == "confirm_email":
            code = (request.form.get("email_code") or "").strip()
            target_email = session.get("pending_email") or (request.form.get("email") or "").strip().lower()
            if not target_email:
                email_error = "Сначала запросите код подтверждения"
            elif not code:
                email_error = "Введите код подтверждения"
            elif not verify_verification_code(f"{user_id}:{target_email}", "email_update", code):
                email_error = "Неверный или просроченный код"
            else:
                with get_connection() as conn:
                    conn.execute(
                        """
                        UPDATE users
                        SET email = ?, email_verified = 1
                        WHERE id = ?
                        """,
                        (target_email, user_id),
                    )
                session.pop("pending_email", None)
                email_success = "Почта подтверждена"
                row = fetch_client_by_id(user_id)

        elif action == "delete_account":
            delete_client_account(user_id)
            session.clear()
            return redirect(url_for("register"))

    user_profile = build_client_profile(row)
    return render_template(
        "settings.html",
        user=user_profile,
        display_name=session.get("display_name", ""),
        avatar_letter=get_avatar_letter(session.get("display_name", "")),
        profile_error=profile_error,
        profile_success=profile_success,
        email_error=email_error,
        email_success=email_success,
        pending_email=pending_email,
    )


@app.route("/staff/settings", methods=["GET", "POST"])
def staff_settings():
    if session.get("role") != ROLE_STAFF:
        return redirect(url_for("staff_login"))

    staff_id = session.get("staff_id")
    if not staff_id:
        return redirect(url_for("staff_login"))

    row = load_staff_by_id(staff_id)
    if not row:
        return redirect(url_for("logout"))

    error = None
    success = None

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        avatar_file = request.files.get("avatar")
        new_avatar = row["avatar"]

        if not full_name:
            error = "Укажите ФИО"

        if not error and avatar_file and avatar_file.filename:
            stored_name, file_error = save_avatar_file(avatar_file)
            if file_error:
                error = file_error
            else:
                if row["avatar"]:
                    delete_uploaded_file(row["avatar"])
                new_avatar = stored_name

        if not error:
            with get_connection() as conn:
                conn.execute(
                    """
                    UPDATE staff
                    SET full_name = ?, avatar = ?
                    WHERE id = ?
                    """,
                    (full_name, new_avatar, staff_id),
                )
            session["display_name"] = full_name
            row = load_staff_by_id(staff_id)
            success = "Изменения сохранены"

    avatar_url = build_avatar_url(row["avatar"])
    return render_template(
        "staff_settings.html",
        user=row,
        avatar_url=avatar_url,
        display_name=session.get("display_name", ""),
        avatar_letter=get_avatar_letter(session.get("display_name", "")),
        error=error,
        success=success,
    )


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    if not session.get("role"):
        return redirect(url_for("login"))
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.route("/api/upload", methods=["POST"])
def upload_file():
    role = session.get("role")
    client_id = None
    if role == ROLE_CLIENT:
        client_id = session.get("user_id")
    elif role == ROLE_STAFF:
        client_id = request.form.get("client_id", type=int)
    if not client_id:
        return {"error": "Выберите клиента"}, 400
    if not fetch_client_by_id(client_id):
        return {"error": "Клиент не найден"}, 404

    file = request.files.get("file")
    if not file or file.filename == "":
        return {"error": "Файл не выбран"}, 400

    if not allowed_file(file.filename):
        return {"error": "Недопустимый тип файла"}, 400

    original_name = file.filename
    stored_name = f"{uuid.uuid4().hex}_{secure_filename(original_name)}"
    filepath = UPLOAD_FOLDER / stored_name
    file.save(filepath)

    mime = file.mimetype or mimetypes.guess_type(original_name)[0] or ""
    kind = infer_kind(mime)

    file_info = {
        "name": original_name,
        "url": url_for("uploaded_file", filename=stored_name),
        "mime": mime,
        "size": filepath.stat().st_size,
    }

    author = session.get("display_name", "")
    if role == ROLE_STAFF:
        author = get_org_short_name()

    message = append_message(
        client_id=client_id,
        author=author,
        body="",
        sender_role=role,
        message_type=kind,
        file_payload=file_info,
    )
    socketio.emit("new_message", message, room=get_client_room(client_id))
    emit_dialog_update(client_id)
    return {"ok": True}


@app.route("/api/profile", methods=["GET", "POST"])
def api_profile():
    if session.get("role") != ROLE_CLIENT:
        abort(403)
    user_id = session.get("user_id")
    if not user_id:
        abort(403)

    if request.method == "GET":
        row = fetch_client_by_id(user_id)
        if not row:
            abort(404)
        return {
            "account": format_display_name(row),
            "account_number": row["account_number"],
            "last_name": row["last_name"],
            "initials": row["initials"],
            "phone": row["phone"],
            "address": row["address"],
            "email": row["email"],
        }

    row = fetch_client_by_id(user_id)
    if not row:
        abort(404)

    payload = request.get_json(force=True, silent=True) or {}
    last_name = (payload.get("last_name") or "").strip()
    initials = (payload.get("initials") or "").strip()
    phone = (payload.get("phone") or "").strip()
    address = (payload.get("address") or "").strip()

    error = None
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё-]{2,}", last_name):
        error = "Фамилия должна содержать только буквы"
    elif not re.fullmatch(r"[A-Za-zА-Яа-яЁё]\\.[A-Za-zА-Яа-яЁё]\\.", initials):
        error = "Инициалы в формате И.И."
    elif not phone:
        error = "Укажите телефон"

    if error:
        return {"error": error}, 400

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE users
            SET last_name = ?, initials = ?, phone = ?, address = ?
            WHERE id = ?
            """,
            (last_name, initials, phone, address, user_id),
        )

    updated_row = dict(row)
    updated_row["last_name"] = last_name
    updated_row["initials"] = initials
    session["display_name"] = format_display_name(updated_row)

    return {"ok": True}


@socketio.on("connect")
def handle_connect(auth=None):
    role = session.get("role")
    if role == ROLE_CLIENT:
        client_id = session.get("user_id")
        if not client_id:
            return False
        join_room(get_client_room(client_id))
        emit(
            "chat_history",
            {"client_id": client_id, "messages": client_messages.get(client_id, [])},
        )
    elif role == ROLE_STAFF:
        emit(
            "staff_ready",
            {"dialogs": [build_dialog_entry(row) for row in fetch_clients()]},
        )
    else:
        return False


@socketio.on("request_history")
def handle_request_history(data):
    if session.get("role") != ROLE_STAFF:
        return
    client_id = data.get("client_id")
    if not client_id:
        return
    try:
        client_id = int(client_id)
    except (TypeError, ValueError):
        return
    if not fetch_client_by_id(client_id):
        return
    join_room(get_client_room(client_id))
    mark_dialog_viewed(client_id)
    session["current_client_id"] = client_id
    emit(
        "chat_history",
        {"client_id": client_id, "messages": client_messages.get(client_id, [])},
    )
    emit_dialog_update(client_id)


@socketio.on("send_message")
def handle_send_message(data):
    role = session.get("role")
    body = (data.get("body") or "").strip()
    if not role or not body:
        return

    if role == ROLE_CLIENT:
        client_id = session.get("user_id")
    elif role == ROLE_STAFF:
        client_id = data.get("client_id")
    else:
        client_id = None

    if not client_id:
        return

    try:
        client_id = int(client_id)
    except (TypeError, ValueError):
        return

    if not fetch_client_by_id(client_id):
        return

    author = session.get("display_name", "")
    if role == ROLE_STAFF:
        author = get_org_short_name()

    message = append_message(
        client_id=client_id,
        author=author,
        body=body,
        sender_role=role,
    )
    socketio.emit("new_message", message, room=get_client_room(client_id))
    emit_dialog_update(client_id)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    socketio.run(app, host="0.0.0.0", port=port)

