from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import sqlite3
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator
from pathlib import Path

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from seed_data import COURSES

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("success-scholar-api")

APP_NAME = "Success Scholar API"
BASE_DIR = Path(__file__).resolve().parent
SQLITE_DB_PATH = Path(os.getenv("SQLITE_DB_PATH", "data/success_scholar.db")).expanduser()
if not SQLITE_DB_PATH.is_absolute():
    SQLITE_DB_PATH = (BASE_DIR / SQLITE_DB_PATH).resolve()
SCHEMA_PATH = BASE_DIR / "schema.sql"
JWT_SECRET = os.getenv("JWT_SECRET", "DEV-ONLY-change-this-secret-before-deployment")
JWT_ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "90"))
CORS_ORIGINS = [
    item.strip()
    for item in os.getenv(
        "CORS_ORIGINS",
        "http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:8000"
    ).split(",")
    if item.strip()
]

if JWT_SECRET.startswith("DEV-ONLY"):
    logger.warning("JWT_SECRET is using the development value. Set a unique secret in .env before deployment.")

app = FastAPI(
    title=APP_NAME,
    version="1.0.0",
    description="Authentication, course progress, quiz grading, rewards and notification preferences for Success Scholar."
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

security = HTTPBearer(auto_error=False)
# ---------------------------------------------------------------------------
# SQLite connection handling
# ---------------------------------------------------------------------------

def open_database() -> sqlite3.Connection:
    """Open one SQLite connection per request with foreign keys and WAL enabled."""
    SQLITE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(SQLITE_DB_PATH),
        timeout=15,
        detect_types=sqlite3.PARSE_DECLTYPES,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = open_database()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database() -> None:
    """Create the SQLite database and tables from schema.sql if they do not exist."""
    if not SCHEMA_PATH.exists():
        raise RuntimeError(f"SQLite schema file is missing: {SCHEMA_PATH}")
    conn = open_database()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def utc_now_naive() -> datetime:
    # SQLite timestamps in this project are stored as UTC strings.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def cursor_dict(conn):
    return conn.cursor()


def get_course_or_404(cur, course_id: str) -> dict[str, Any]:
    cur.execute("SELECT * FROM courses WHERE course_id = ? AND is_active = 1", (course_id,))
    course = cur.fetchone()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    return course


def get_enrollment_or_404(cur, user_id: int, course_id: str) -> dict[str, Any]:
    cur.execute(
        """
        SELECT ce.*, c.course_name, c.total_weeks
        FROM course_enrollments ce
        JOIN courses c ON c.course_id = ce.course_id
        WHERE ce.user_id = ? AND ce.course_id = ?
        """,
        (user_id, course_id),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="You are not enrolled in this course.")
    return row


# ---------------------------------------------------------------------------
# Passwords and access tokens
# ---------------------------------------------------------------------------

PBKDF2_ROUNDS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ROUNDS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds_text, salt_text, digest_text = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(rounds_text)
        salt = base64.b64decode(salt_text.encode("ascii"))
        expected = base64.b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: int, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=TOKEN_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.") from exc

    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            "SELECT user_id, full_name, email, active_course_id, is_active FROM users WHERE user_id = ?",
            (user_id,),
        )
        user = cur.fetchone()
        cur.close()

    if not user or not user["is_active"]:
        raise HTTPException(status_code=401, detail="This account is unavailable.")
    return user


# ---------------------------------------------------------------------------
# Validation models
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=190)
    password: str = Field(min_length=10, max_length=128)
    referral_code: str | None = Field(default=None, max_length=24)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=190)
    password: str = Field(min_length=1, max_length=128)


class ActiveCourseRequest(BaseModel):
    course_id: str = Field(min_length=2, max_length=50)


class QuizSubmission(BaseModel):
    # The order matches the ordered questions returned by GET /weeks/{week_number}.
    answers: list[int] = Field(min_length=1, max_length=10)


class NotificationPreferenceRequest(BaseModel):
    enabled: bool


class CareerApplicationRequest(BaseModel):
    jobId: str = Field(min_length=1, max_length=80)
    jobTitle: str = Field(min_length=2, max_length=180)
    fullName: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=190)
    phone: str = Field(min_length=7, max_length=30)
    experience: str = Field(min_length=1, max_length=60)
    portfolioUrl: str | None = Field(default=None, max_length=500)
    coverNote: str | None = Field(default=None, max_length=5000)


class PartnershipEnquiryRequest(BaseModel):
    fullName: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=190)
    countryCode: str = Field(min_length=1, max_length=8)
    phone: str = Field(min_length=7, max_length=30)
    enquiryType: str = Field(min_length=2, max_length=100)
    enquiryOther: str | None = Field(default=None, max_length=180)
    organisation: str = Field(min_length=2, max_length=180)
    designation: str = Field(min_length=2, max_length=120)
    training: str = Field(min_length=2, max_length=120)
    trainingOther: str | None = Field(default=None, max_length=180)
    description: str | None = Field(default=None, max_length=5000)


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Curriculum seed data
# ---------------------------------------------------------------------------

def default_questions(course_id: str, week: int, topic: str, quick: str) -> list[dict[str, Any]]:
    if course_id == "communication" and week == 3:
        return [
            {
                "question": "What is the best description of active listening?",
                "options": [
                    "Thinking about your reply while someone speaks",
                    "Giving full attention and showing you understand",
                    "Agreeing with everything the speaker says",
                    "Changing the topic quickly",
                ],
                "correct_option": 1,
            },
            {
                "question": "What did Kabir do before responding to Riya?",
                "options": [
                    "Interrupted to share his own idea",
                    "Looked at another group member",
                    "Allowed Riya to finish speaking",
                    "Started preparing the slides",
                ],
                "correct_option": 2,
            },
            {
                "question": "Why did Kabir summarise Riya’s idea?",
                "options": [
                    "To check that he had understood her correctly",
                    "To make the presentation longer",
                    "To avoid asking any questions",
                    "To change her suggestion",
                ],
                "correct_option": 0,
            },
            {
                "question": "Which action is an example of thoughtful listening?",
                "options": [
                    "Interrupting with a different topic",
                    "Asking a clear follow-up question",
                    "Looking away while the person speaks",
                    "Guessing what the speaker means",
                ],
                "correct_option": 1,
            },
            {
                "question": "How can active listening help a conversation?",
                "options": [
                    "It makes the conversation shorter every time",
                    "It helps reduce confusion and makes people feel heard",
                    "It means one person does all the talking",
                    "It avoids the need to understand details",
                ],
                "correct_option": 1,
            },
        ]

    return [
        {
            "question": "What is the main focus of this week’s lesson?",
            "options": [
                topic,
                "Memorising unrelated facts",
                "Finishing as quickly as possible",
                "Avoiding practice",
            ],
            "correct_option": 0,
        },
        {
            "question": "What should you do before beginning the task?",
            "options": [
                "Skip the instructions",
                "Read carefully and identify the task purpose",
                "Copy someone else’s response",
                "Choose an answer at random",
            ],
            "correct_option": 1,
        },
        {
            "question": "What is a helpful step before giving your response?",
            "options": [
                "Interrupt immediately",
                "Organise your thoughts",
                "Change the subject",
                "Ignore the situation",
            ],
            "correct_option": 1,
        },
        {
            "question": "What should you do after completing the task?",
            "options": [
                "Review your response and identify one improvement",
                "Forget what you wrote",
                "Avoid checking the main point",
                "Start a different task immediately",
            ],
            "correct_option": 0,
        },
        {
            "question": "Which quick practice is part of this week?",
            "options": [
                quick,
                "A long mathematics test",
                "An unrelated science experiment",
                "A spelling list from another course",
            ],
            "correct_option": 0,
        },
    ]


def default_lesson(course_id: str, week: int, topic: str, quick: str) -> list[str]:
    if course_id == "communication" and week == 3:
        return [
            "During a group project, Riya shared an idea for a class presentation. Kabir wanted to respond straight away, but first he gave Riya his full attention and allowed her to finish speaking without interrupting.",
            "After she finished, Kabir summarised the main point in his own words: “You are suggesting that we begin with a short story and then explain the topic.” Riya confirmed that he had understood her idea. Kabir then asked one clear follow-up question to understand a detail.",
            "Active listening means focusing on the speaker, noticing the message, and responding thoughtfully. It helps people feel heard, reduces confusion, and makes conversations more useful.",
        ]
    return [
        f"This week’s lesson focuses on {topic.lower()}. The goal is to understand the skill and use it in a simple, everyday situation. Read the task carefully before you begin, and identify what the situation is asking you to do.",
        "A helpful approach is to pause, organise your thoughts, and choose a response that is clear, respectful, and relevant. Think about the other person or the purpose of the task. A good response should match the situation rather than use the same words every time.",
        f"After completing the task, review your response. Check whether it addresses the main point and notice one thing you could improve next time. Your quick practice for this week is: {quick}.",
    ]


def seed_catalog_and_assignments(conn) -> None:
    cur = conn.cursor()
    try:
        for course_id, course_info in COURSES.items():
            cur.execute(
                """
                INSERT INTO courses (course_id, course_name, duration_months, total_weeks, is_active)
                VALUES (?, ?, 12, 52, 1)
                ON CONFLICT(course_id) DO UPDATE SET
                  course_name = excluded.course_name,
                  duration_months = excluded.duration_months,
                  total_weeks = excluded.total_weeks,
                  is_active = 1
                """,
                (course_id, course_info["name"]),
            )

            week_number = 0
            for month_index, month_topics in enumerate(course_info["topics"]):
                for local_index, topic in enumerate(month_topics):
                    week_number += 1
                    quick = course_info["quick"][month_index][local_index]
                    lesson = default_lesson(course_id, week_number, topic, quick)
                    title = "A listening moment" if course_id == "communication" and week_number == 3 else f"Understanding {topic}"

                    cur.execute(
                        """
                        INSERT OR IGNORE INTO weekly_assignments
                          (course_id, week_number, title, topic, quick_activity, lesson_content_json)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (course_id, week_number, title, topic, quick, json.dumps(lesson, ensure_ascii=False)),
                    )
                    cur.execute(
                        "SELECT assignment_id FROM weekly_assignments WHERE course_id = ? AND week_number = ?",
                        (course_id, week_number),
                    )
                    assignment = cur.fetchone()
                    assignment_id = assignment[0]

                    for position, question in enumerate(default_questions(course_id, week_number, topic, quick), start=1):
                        cur.execute(
                            """
                            INSERT OR IGNORE INTO quiz_questions
                              (assignment_id, position, question_text, options_json, correct_option)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                assignment_id,
                                position,
                                question["question"],
                                json.dumps(question["options"], ensure_ascii=False),
                                question["correct_option"],
                            ),
                        )
        conn.commit()
    finally:
        cur.close()


# ---------------------------------------------------------------------------
# Course progress helpers
# ---------------------------------------------------------------------------

def get_progress_map(cur, enrollment_id: int) -> dict[int, dict[str, Any]]:
    cur.execute(
        """
        SELECT wa.week_number, wp.last_score, wp.best_score, wp.attempts, wp.completed_at
        FROM weekly_progress wp
        JOIN weekly_assignments wa ON wa.assignment_id = wp.assignment_id
        WHERE wp.enrollment_id = ?
        """,
        (enrollment_id,),
    )
    # sqlite3.Row supports key lookup but not dict-style .get(); normalize
    # each progress record here because downstream summaries use .get().
    return {int(row["week_number"]): dict(row) for row in cur.fetchall()}


def week_snapshot(week_number: int, enrollment: dict[str, Any], progress: dict[int, dict[str, Any]]) -> dict[str, Any]:
    row = progress.get(week_number, {})
    best_score = row.get("best_score")
    last_score = row.get("last_score")
    passed = best_score is not None and float(best_score) >= 80
    previous_passed = week_number == 1 or (
        (progress.get(week_number - 1, {}).get("best_score") is not None)
        and float(progress[week_number - 1]["best_score"]) >= 80
    )
    enrolled_at = enrollment["enrolled_at"]
    if isinstance(enrolled_at, str):
        enrolled_at = datetime.fromisoformat(enrolled_at.replace("Z", "+00:00"))
    if enrolled_at.tzinfo is not None:
        enrolled_at = enrolled_at.astimezone(timezone.utc).replace(tzinfo=None)
    release_at = enrolled_at + timedelta(days=(week_number - 1) * 7)
    now = utc_now_naive()
    available = not passed and previous_passed and now >= release_at
    upcoming = not passed and previous_passed and now < release_at
    locked = not passed and not available and not upcoming

    if passed:
        state = "completed"
    elif available:
        state = "available" if last_score is None else "retry"
    elif upcoming:
        state = "upcoming"
    else:
        state = "locked"

    return {
        "week_number": week_number,
        "status": state,
        "available": available,
        "passed": passed,
        "last_score": float(last_score) if last_score is not None else None,
        "best_score": float(best_score) if best_score is not None else None,
        "attempts": int(row.get("attempts") or 0),
        "release_at": release_at.isoformat() + "Z",
    }


def course_summary(cur, enrollment: dict[str, Any]) -> dict[str, Any]:
    progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
    total_weeks = int(enrollment["total_weeks"])
    completed = sum(
        1 for item in progress.values()
        if item.get("best_score") is not None and float(item["best_score"]) >= 80
    )
    next_week = next((week for week in range(1, total_weeks + 1)
                      if not ((progress.get(week, {}).get("best_score") is not None)
                              and float(progress[week]["best_score"]) >= 80)), None)
    return {
        "course_id": enrollment["course_id"],
        "course_name": enrollment["course_name"],
        "total_weeks": total_weeks,
        "completed_weeks": completed,
        "completion_percent": round(completed * 100 / total_weeks) if total_weeks else 0,
        "coins": int(enrollment["coins"]),
        "next_week": next_week,
    }


# ---------------------------------------------------------------------------
# Startup and health
# ---------------------------------------------------------------------------

@app.on_event("startup")
def startup_seed_content() -> None:
    try:
        initialize_database()
        with db_session() as conn:
            seed_catalog_and_assignments(conn)
        logger.info("Course catalogue and weekly seed content are ready.")
    except Exception:
        logger.exception("SQLite startup failed. Check schema.sql and SQLITE_DB_PATH permissions.")
        raise


@app.get("/")
def root():
    return {"name": APP_NAME, "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
def health():
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute("SELECT 'SQLite' AS database_name, CURRENT_TIMESTAMP AS server_time")
        result = cur.fetchone()
        cur.close()
    return {"status": "ok", "database": result["database_name"], "server_time_utc": str(result["server_time"])}


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterRequest):
    full_name = payload.full_name.strip()
    email = payload.email.strip().lower()
    referral_code = payload.referral_code.strip().upper() if payload.referral_code else None

    if len(full_name) < 2 or not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid name and email address.")

    password_hash = hash_password(payload.password)

    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute("SELECT user_id FROM users WHERE email = ?", (email,))
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        referrer_id = None
        if referral_code:
            cur.execute("SELECT user_id FROM referral_codes WHERE code = ?", (referral_code,))
            referral = cur.fetchone()
            if not referral:
                raise HTTPException(status_code=400, detail="Referral code is not valid.")
            referrer_id = int(referral["user_id"])

        cur.execute(
            """
            INSERT INTO users (full_name, email, password_hash, is_active)
            VALUES (?, ?, ?, 1)
            """,
            (full_name, email, password_hash),
        )
        user_id = int(cur.lastrowid)

        cur.execute("SELECT course_id FROM courses WHERE is_active = 1 ORDER BY course_id")
        course_ids = [row["course_id"] for row in cur.fetchall()]
        for course_id in course_ids:
            cur.execute(
                "INSERT INTO course_enrollments (user_id, course_id, enrolled_at, coins) VALUES (?, ?, CURRENT_TIMESTAMP, 0)",
                (user_id, course_id),
            )
        active_course = "communication" if "communication" in course_ids else (course_ids[0] if course_ids else None)
        cur.execute("UPDATE users SET active_course_id = ? WHERE user_id = ?", (active_course, user_id))
        cur.execute(
            "INSERT INTO notification_preferences (user_id, enabled) VALUES (?, 0)",
            (user_id,),
        )
        code = secrets.token_urlsafe(6).replace("-", "").replace("_", "").upper()[:10]
        cur.execute("INSERT INTO referral_codes (user_id, code) VALUES (?, ?)", (user_id, code))
        if referrer_id and referrer_id != user_id:
            cur.execute(
                """
                INSERT INTO referrals (referrer_user_id, referred_user_id, referral_code, status)
                VALUES (?, ?, ?, 'registered')
                """,
                (referrer_id, user_id, referral_code),
            )
        cur.close()

    token = create_access_token(user_id, email)
    return {
        "message": "Account created.",
        "access_token": token,
        "token_type": "bearer",
        "expires_in_seconds": TOKEN_MINUTES * 60,
        "user": {"user_id": user_id, "full_name": full_name, "email": email},
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    email = payload.email.strip().lower()
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            "SELECT user_id, full_name, email, password_hash, is_active FROM users WHERE email = ?",
            (email,),
        )
        user = cur.fetchone()
        cur.close()

    if not user or not user["is_active"] or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")

    return {
        "access_token": create_access_token(int(user["user_id"]), user["email"]),
        "token_type": "bearer",
        "expires_in_seconds": TOKEN_MINUTES * 60,
        "user": {
            "user_id": int(user["user_id"]),
            "full_name": user["full_name"],
            "email": user["email"],
        },
    }


@app.get("/api/auth/me")
def who_am_i(user: dict[str, Any] = Depends(current_user)):
    return {
        "user_id": int(user["user_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "active_course_id": user["active_course_id"],
    }


# ---------------------------------------------------------------------------
# Dashboard and enrolled courses
# ---------------------------------------------------------------------------

@app.get("/api/me/dashboard")
def get_dashboard(user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            SELECT ce.*, c.course_name, c.total_weeks
            FROM course_enrollments ce
            JOIN courses c ON c.course_id = ce.course_id
            WHERE ce.user_id = ?
            ORDER BY ce.enrollment_id
            """,
            (user["user_id"],),
        )
        enrollments = cur.fetchall()
        summaries = [course_summary(cur, row) for row in enrollments]
        cur.execute("SELECT enabled FROM notification_preferences WHERE user_id = ?", (user["user_id"],))
        preference = cur.fetchone()
        cur.close()

    return {
        "user": {
            "user_id": int(user["user_id"]),
            "full_name": user["full_name"],
            "email": user["email"],
        },
        "active_course_id": user["active_course_id"],
        "courses": summaries,
        "notifications_enabled": bool(preference["enabled"]) if preference else False,
    }


@app.put("/api/me/active-course")
def set_active_course(payload: ActiveCourseRequest, user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        get_enrollment_or_404(cur, int(user["user_id"]), payload.course_id)
        cur.execute("UPDATE users SET active_course_id = ? WHERE user_id = ?", (payload.course_id, user["user_id"]))
        cur.close()
    return {"active_course_id": payload.course_id}


@app.get("/api/courses")
def list_courses(user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            SELECT ce.*, c.course_name, c.total_weeks
            FROM course_enrollments ce
            JOIN courses c ON c.course_id = ce.course_id
            WHERE ce.user_id = ?
            ORDER BY ce.enrollment_id
            """,
            (user["user_id"],),
        )
        rows = cur.fetchall()
        result = [course_summary(cur, row) for row in rows]
        cur.close()
    return {"courses": result}


@app.get("/api/courses/{course_id}/weeks")
def list_course_weeks(course_id: str, user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        get_course_or_404(cur, course_id)
        enrollment = get_enrollment_or_404(cur, int(user["user_id"]), course_id)
        progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
        cur.execute(
            "SELECT week_number, title, topic, quick_activity FROM weekly_assignments WHERE course_id = ? ORDER BY week_number",
            (course_id,),
        )
        assignments = cur.fetchall()
        cur.close()

    weeks = []
    for assignment in assignments:
        number = int(assignment["week_number"])
        weeks.append({
            **assignment,
            **week_snapshot(number, enrollment, progress),
        })
    completed = sum(1 for item in weeks if item["passed"])
    return {
        "course_id": course_id,
        "completed_weeks": completed,
        "total_weeks": len(weeks),
        "completion_percent": round(completed * 100 / len(weeks)) if weeks else 0,
        "weeks": weeks,
    }


@app.get("/api/courses/{course_id}/weeks/{week_number}")
def get_week_assignment(course_id: str, week_number: int, user: dict[str, Any] = Depends(current_user)):
    if not 1 <= week_number <= 52:
        raise HTTPException(status_code=404, detail="Week not found.")

    with db_session() as conn:
        cur = cursor_dict(conn)
        get_course_or_404(cur, course_id)
        enrollment = get_enrollment_or_404(cur, int(user["user_id"]), course_id)
        progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
        snapshot = week_snapshot(week_number, enrollment, progress)
        if not snapshot["available"] and not snapshot["passed"]:
            raise HTTPException(status_code=403, detail=f"This week is not available yet. Current status: {snapshot['status']}.")

        cur.execute(
            """
            SELECT assignment_id, week_number, title, topic, quick_activity, lesson_content_json
            FROM weekly_assignments
            WHERE course_id = ? AND week_number = ?
            """,
            (course_id, week_number),
        )
        assignment = cur.fetchone()
        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment content has not been added yet.")

        cur.execute(
            """
            SELECT question_id, position, question_text, options_json
            FROM quiz_questions
            WHERE assignment_id = ?
            ORDER BY position
            """,
            (assignment["assignment_id"],),
        )
        questions = cur.fetchall()
        cur.close()

    return {
        "course_id": course_id,
        "assignment": {
            "week_number": int(assignment["week_number"]),
            "title": assignment["title"],
            "topic": assignment["topic"],
            "quick_activity": assignment["quick_activity"],
            "lesson": json.loads(assignment["lesson_content_json"]),
        },
        "status": snapshot,
        "questions": [
            {
                "question_id": int(q["question_id"]),
                "position": int(q["position"]),
                "question": q["question_text"],
                "options": json.loads(q["options_json"]),
            }
            for q in questions
        ],
    }


@app.post("/api/courses/{course_id}/weeks/{week_number}/submit")
def submit_week_quiz(
    course_id: str,
    week_number: int,
    payload: QuizSubmission,
    user: dict[str, Any] = Depends(current_user),
):
    if not 1 <= week_number <= 52:
        raise HTTPException(status_code=404, detail="Week not found.")

    with db_session() as conn:
        cur = cursor_dict(conn)
        get_course_or_404(cur, course_id)
        enrollment = get_enrollment_or_404(cur, int(user["user_id"]), course_id)
        progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
        snapshot = week_snapshot(week_number, enrollment, progress)
        if not snapshot["available"]:
            raise HTTPException(status_code=403, detail="This assignment is not currently available for submission.")

        cur.execute(
            """
            SELECT assignment_id FROM weekly_assignments
            WHERE course_id = ? AND week_number = ?
            """,
            (course_id, week_number),
        )
        assignment = cur.fetchone()
        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment was not found.")
        assignment_id = int(assignment["assignment_id"])

        cur.execute(
            """
            SELECT question_id, options_json, correct_option
            FROM quiz_questions
            WHERE assignment_id = ?
            ORDER BY position
            """,
            (assignment_id,),
        )
        questions = cur.fetchall()
        if not questions:
            raise HTTPException(status_code=409, detail="This assignment does not have quiz questions yet.")
        if len(payload.answers) != len(questions):
            raise HTTPException(status_code=422, detail=f"Answer all {len(questions)} questions.")

        correct = 0
        answer_records = []
        for question, selected in zip(questions, payload.answers):
            options = json.loads(question["options_json"])
            if selected < 0 or selected >= len(options):
                raise HTTPException(status_code=422, detail="An answer choice is outside the valid range.")
            is_correct = selected == int(question["correct_option"])
            correct += int(is_correct)
            answer_records.append({
                "question_id": int(question["question_id"]),
                "selected_option": selected,
                "correct": is_correct,
            })

        total = len(questions)
        score = round(correct * 100 / total)
        passed = score >= 80

        cur.execute(
            """
            INSERT INTO quiz_attempts
              (user_id, enrollment_id, assignment_id, score, correct_answers, total_questions, passed, answers_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["user_id"], enrollment["enrollment_id"], assignment_id,
                score, correct, total, int(passed), json.dumps(answer_records),
            ),
        )

        old = progress.get(week_number, {})
        previous_best = float(old.get("best_score") or 0)
        best_score = max(previous_best, score)
        attempts = int(old.get("attempts") or 0) + 1
        completed_at = old.get("completed_at")
        if best_score >= 80 and completed_at is None:
            completed_at = utc_now_naive()

        cur.execute(
            """
            INSERT INTO weekly_progress
              (user_id, enrollment_id, assignment_id, last_score, best_score, attempts, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(enrollment_id, assignment_id) DO UPDATE SET
              last_score = excluded.last_score,
              best_score = excluded.best_score,
              attempts = excluded.attempts,
              completed_at = excluded.completed_at,
              updated_at = CURRENT_TIMESTAMP
            """,
            (
                user["user_id"], enrollment["enrollment_id"], assignment_id,
                score, best_score, attempts, completed_at,
            ),
        )
        cur.close()

    return {
        "week_number": week_number,
        "score": score,
        "correct_answers": correct,
        "total_questions": total,
        "passed": passed,
        "best_score": best_score,
        "message": "Week completed. The next week can unlock when its release date arrives." if passed else "You need 80% or higher. Review the lesson and try again.",
    }


# ---------------------------------------------------------------------------
# Rewards and coin wallet
# ---------------------------------------------------------------------------

@app.get("/api/courses/{course_id}/rewards")
def get_rewards(course_id: str, user: dict[str, Any] = Depends(current_user)):
    milestones = [12, 24, 36, 48]
    with db_session() as conn:
        cur = cursor_dict(conn)
        get_course_or_404(cur, course_id)
        enrollment = get_enrollment_or_404(cur, int(user["user_id"]), course_id)
        progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
        cur.execute(
            "SELECT milestone_week, coins, claimed_at FROM reward_claims WHERE enrollment_id = ?",
            (enrollment["enrollment_id"],),
        )
        claims = {int(row["milestone_week"]): row for row in cur.fetchall()}
        cur.close()

    items = []
    for milestone in milestones:
        week = progress.get(milestone, {})
        best_score = week.get("best_score")
        ready = best_score is not None and float(best_score) >= 80 and milestone not in claims
        items.append({
            "milestone_week": milestone,
            "coins": 200,
            "passed": best_score is not None and float(best_score) >= 80,
            "claimed": milestone in claims,
            "ready_to_claim": ready,
            "claimed_at": (
                str(claims[milestone]["claimed_at"]).replace(" ", "T") + "Z"
                if milestone in claims and claims[milestone]["claimed_at"] else None
            ),
        })
    return {"coins_balance": int(enrollment["coins"]), "milestones": items}


@app.post("/api/courses/{course_id}/rewards/{milestone_week}/claim")
def claim_reward(course_id: str, milestone_week: int, user: dict[str, Any] = Depends(current_user)):
    if milestone_week not in {12, 24, 36, 48}:
        raise HTTPException(status_code=400, detail="This is not a valid reward milestone.")

    with db_session() as conn:
        cur = cursor_dict(conn)
        get_course_or_404(cur, course_id)
        enrollment = get_enrollment_or_404(cur, int(user["user_id"]), course_id)
        progress = get_progress_map(cur, int(enrollment["enrollment_id"]))
        milestone = progress.get(milestone_week, {})
        if milestone.get("best_score") is None or float(milestone["best_score"]) < 80:
            raise HTTPException(status_code=403, detail="Pass this milestone week with 80% or higher before claiming.")

        cur.execute(
            """
            SELECT claim_id FROM reward_claims
            WHERE enrollment_id = ? AND milestone_week = ?
            """,
            (enrollment["enrollment_id"], milestone_week),
        )
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="This milestone reward has already been claimed.")

        cur.execute(
            """
            INSERT INTO reward_claims (user_id, enrollment_id, milestone_week, coins)
            VALUES (?, ?, ?, 200)
            """,
            (user["user_id"], enrollment["enrollment_id"], milestone_week),
        )
        cur.execute(
            "UPDATE course_enrollments SET coins = coins + 200 WHERE enrollment_id = ?",
            (enrollment["enrollment_id"],),
        )
        new_balance = int(enrollment["coins"]) + 200
        cur.close()

    return {"message": "Reward claimed.", "milestone_week": milestone_week, "coins_added": 200, "coins_balance": new_balance}


# ---------------------------------------------------------------------------
# Notification preference and attempt history
# ---------------------------------------------------------------------------

@app.get("/api/me/notifications")
def get_notification_preference(user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute("SELECT enabled FROM notification_preferences WHERE user_id = ?", (user["user_id"],))
        row = cur.fetchone()
        cur.close()
    return {"enabled": bool(row["enabled"]) if row else False}


@app.put("/api/me/notifications")
def set_notification_preference(
    payload: NotificationPreferenceRequest,
    user: dict[str, Any] = Depends(current_user),
):
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            INSERT INTO notification_preferences (user_id, enabled)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET enabled = excluded.enabled, updated_at = CURRENT_TIMESTAMP
            """,
            (user["user_id"], int(payload.enabled)),
        )
        cur.close()
    return {
        "enabled": payload.enabled,
        "message": "Notification preference saved. Delivery still needs an email/push provider integration."
    }


@app.post("/api/careers/apply", status_code=201)
def submit_career_application(payload: CareerApplicationRequest):
    email = payload.email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            INSERT INTO career_applications
              (job_id, job_title, full_name, email, phone, experience, portfolio_url, cover_note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.jobId.strip(), payload.jobTitle.strip(), payload.fullName.strip(),
                email, payload.phone.strip(), payload.experience.strip(),
                (payload.portfolioUrl or "").strip(), (payload.coverNote or "").strip(),
            ),
        )
        application_id = int(cur.lastrowid)
        cur.close()
    return {"message": "Your career application has been received.", "application_id": application_id}


@app.post("/api/public/partnership-enquiries", status_code=201)
def submit_partnership_enquiry(payload: PartnershipEnquiryRequest):
    email = payload.email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            INSERT INTO partnership_enquiries
              (full_name, email, country_code, phone, enquiry_type, enquiry_other,
               organisation, designation, training, training_other, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.fullName.strip(), email, payload.countryCode.strip(),
                payload.phone.strip(), payload.enquiryType.strip(),
                (payload.enquiryOther or "").strip(), payload.organisation.strip(),
                payload.designation.strip(), payload.training.strip(),
                (payload.trainingOther or "").strip(), (payload.description or "").strip(),
            ),
        )
        enquiry_id = int(cur.lastrowid)
        cur.close()
    return {"message": "Your partnership enquiry has been received.", "enquiry_id": enquiry_id}


@app.get("/api/me/attempts")
def list_my_attempts(limit: int = 30, user: dict[str, Any] = Depends(current_user)):
    limit = max(1, min(limit, 100))
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute(
            """
            SELECT qa.attempt_id, qa.score, qa.correct_answers, qa.total_questions,
                   qa.passed, qa.submitted_at, c.course_id, c.course_name,
                   wa.week_number, wa.topic
            FROM quiz_attempts qa
            JOIN course_enrollments ce ON ce.enrollment_id = qa.enrollment_id
            JOIN courses c ON c.course_id = ce.course_id
            JOIN weekly_assignments wa ON wa.assignment_id = qa.assignment_id
            WHERE qa.user_id = ?
            ORDER BY qa.submitted_at DESC
            LIMIT ?
            """,
            (user["user_id"], limit),
        )
        rows = cur.fetchall()
        cur.close()
    return {
        "attempts": [
            {
                **dict(row),
                "attempt_id": int(row["attempt_id"]),
                "week_number": int(row["week_number"]),
                "score": float(row["score"]),
                "correct_answers": int(row["correct_answers"]),
                "total_questions": int(row["total_questions"]),
                "passed": bool(row["passed"]),
                "submitted_at": str(row["submitted_at"]).replace(" ", "T") + "Z",
            }
            for row in rows
        ]
    }


@app.get("/api/me/referral")
def get_my_referral_code(user: dict[str, Any] = Depends(current_user)):
    with db_session() as conn:
        cur = cursor_dict(conn)
        cur.execute("SELECT code FROM referral_codes WHERE user_id = ?", (user["user_id"],))
        row = cur.fetchone()
        if not row:
            code = secrets.token_urlsafe(6).replace("-", "").replace("_", "").upper()[:10]
            cur.execute("INSERT INTO referral_codes (user_id, code) VALUES (?, ?)", (user["user_id"], code))
        else:
            code = row["code"]

        cur.execute("SELECT COUNT(*) AS referral_count FROM referrals WHERE referrer_user_id = ?", (user["user_id"],))
        count = int(cur.fetchone()["referral_count"])
        cur.close()
    return {"referral_code": code, "successful_registrations": count}


# ---------------------------------------------------------------------------
# Run with: uvicorn app:app --reload
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
