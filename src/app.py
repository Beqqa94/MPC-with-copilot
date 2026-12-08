"""
High School Management System API

A super simple FastAPI application that allows students to view and sign up
for extracurricular activities at Mergington High School.
"""

from dataclasses import dataclass
from contextlib import closing
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

app = FastAPI(title="Mergington High School API",
              description="API for viewing and signing up for extracurricular activities")

# Mount the static files directory
current_dir = Path(__file__).parent
app.mount("/static", StaticFiles(directory=os.path.join(Path(__file__).parent,
          "static")), name="static")


USER_DATABASE_PATH = Path(
    os.environ.get("USER_DATABASE_PATH", current_dir / "users.sqlite")
)
SESSION_COOKIE_NAME = "mergington_session"
SESSION_LIFETIME_SECONDS = 12 * 60 * 60
SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
sessions: dict[str, tuple[str, float]] = {}
sessions_lock = threading.Lock()


@dataclass(frozen=True)
class User:
    email: str
    name: str
    grade_level: str | None
    role: str


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str = Field(min_length=12, max_length=1024)
    grade_level: str


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=12, max_length=1024)


def _connect_to_user_database() -> sqlite3.Connection:
    USER_DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(USER_DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def _hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_bytes(16)
    password_hash = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return salt.hex(), password_hash.hex()


def _verify_password(password: str, salt: str, password_hash: str) -> bool:
    candidate_hash = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    ).hex()
    return hmac.compare_digest(candidate_hash, password_hash)


_DUMMY_SALT, _DUMMY_PASSWORD_HASH = _hash_password(
    "password-verification-timing-only"
)


def _normalize_email(email: str) -> str:
    normalized_email = email.strip().casefold()
    if (
        len(normalized_email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized_email)
    ):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    return normalized_email


def _get_user(email: str) -> tuple[User, str, str] | None:
    with closing(_connect_to_user_database()) as connection:
        row = connection.execute(
            """SELECT email, name, grade_level, role, password_salt, password_hash
               FROM users WHERE email = ?""",
            (email,),
        ).fetchone()
    if row is None:
        return None
    user = User(row["email"], row["name"], row["grade_level"], row["role"])
    return user, row["password_salt"], row["password_hash"]


def _initialize_auth_store() -> None:
    with closing(_connect_to_user_database()) as connection:
        with connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS users (
                       email TEXT PRIMARY KEY,
                       name TEXT NOT NULL,
                       grade_level TEXT,
                       role TEXT NOT NULL CHECK (role IN ('student', 'admin')),
                       password_salt TEXT NOT NULL,
                       password_hash TEXT NOT NULL
                   )"""
            )

    admin_email = os.environ.get("ADMIN_EMAIL")
    admin_password = os.environ.get("ADMIN_PASSWORD")
    if bool(admin_email) != bool(admin_password):
        raise RuntimeError(
            "Set both ADMIN_EMAIL and ADMIN_PASSWORD to provision an administrator"
        )
    if not admin_email or not admin_password:
        return
    normalized_email = _normalize_email(admin_email)
    if len(admin_password) < 12:
        raise RuntimeError("ADMIN_PASSWORD must contain at least 12 characters")

    salt, password_hash = _hash_password(admin_password)
    with closing(_connect_to_user_database()) as connection:
        with connection:
            connection.execute(
                """INSERT INTO users
                       (email, name, grade_level, role, password_salt, password_hash)
                   VALUES (?, 'Administrator', NULL, 'admin', ?, ?)
                   ON CONFLICT(email) DO UPDATE SET
                       name = excluded.name,
                       grade_level = NULL,
                       role = 'admin',
                       password_salt = excluded.password_salt,
                       password_hash = excluded.password_hash""",
                (normalized_email, salt, password_hash),
            )


_initialize_auth_store()


def _user_response(user: User) -> dict[str, str | None]:
    return {
        "name": user.name,
        "email": user.email,
        "grade_level": user.grade_level,
        "role": user.role,
    }


def _get_current_user(request: Request) -> User | None:
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_token:
        return None

    with sessions_lock:
        session = sessions.get(session_token)
        if session is None:
            return None
        email, expires_at = session
        if expires_at <= time.time():
            del sessions[session_token]
            return None

    record = _get_user(email)
    if record is None:
        with sessions_lock:
            sessions.pop(session_token, None)
        return None
    return record[0]


def require_user(request: Request) -> User:
    user = _get_current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication is required")
    return user


def require_student(user: User = Depends(require_user)) -> User:
    if user.role != "student":
        raise HTTPException(status_code=403, detail="A student account is required")
    return user


# In-memory activity database
activities = {
    "Chess Club": {
        "description": "Learn strategies and compete in chess tournaments",
        "schedule": "Fridays, 3:30 PM - 5:00 PM",
        "max_participants": 12,
        "participants": ["michael@mergington.edu", "daniel@mergington.edu"]
    },
    "Programming Class": {
        "description": "Learn programming fundamentals and build software projects",
        "schedule": "Tuesdays and Thursdays, 3:30 PM - 4:30 PM",
        "max_participants": 20,
        "participants": ["emma@mergington.edu", "sophia@mergington.edu"]
    },
    "Gym Class": {
        "description": "Physical education and sports activities",
        "schedule": "Mondays, Wednesdays, Fridays, 2:00 PM - 3:00 PM",
        "max_participants": 30,
        "participants": ["john@mergington.edu", "olivia@mergington.edu"]
    },
    "Soccer Team": {
        "description": "Join the school soccer team and compete in matches",
        "schedule": "Tuesdays and Thursdays, 4:00 PM - 5:30 PM",
        "max_participants": 22,
        "participants": ["liam@mergington.edu", "noah@mergington.edu"]
    },
    "Basketball Team": {
        "description": "Practice and play basketball with the school team",
        "schedule": "Wednesdays and Fridays, 3:30 PM - 5:00 PM",
        "max_participants": 15,
        "participants": ["ava@mergington.edu", "mia@mergington.edu"]
    },
    "Art Club": {
        "description": "Explore your creativity through painting and drawing",
        "schedule": "Thursdays, 3:30 PM - 5:00 PM",
        "max_participants": 15,
        "participants": ["amelia@mergington.edu", "harper@mergington.edu"]
    },
    "Drama Club": {
        "description": "Act, direct, and produce plays and performances",
        "schedule": "Mondays and Wednesdays, 4:00 PM - 5:30 PM",
        "max_participants": 20,
        "participants": ["ella@mergington.edu", "scarlett@mergington.edu"]
    },
    "Math Club": {
        "description": "Solve challenging problems and participate in math competitions",
        "schedule": "Tuesdays, 3:30 PM - 4:30 PM",
        "max_participants": 10,
        "participants": ["james@mergington.edu", "benjamin@mergington.edu"]
    },
    "Debate Team": {
        "description": "Develop public speaking and argumentation skills",
        "schedule": "Fridays, 4:00 PM - 5:30 PM",
        "max_participants": 12,
        "participants": ["charlotte@mergington.edu", "henry@mergington.edu"]
    }
}


@app.get("/")
def root():
    return RedirectResponse(url="/static/index.html")


@app.get("/activities")
def get_activities(request: Request):
    user = _get_current_user(request)
    result = {}
    for name, activity in activities.items():
        participant_emails = activity["participants"]
        result[name] = {
            "description": activity["description"],
            "schedule": activity["schedule"],
            "max_participants": activity["max_participants"],
            "participant_count": len(participant_emails),
            "is_registered": bool(
                user and user.role == "student" and user.email in participant_emails
            ),
            "participants": (
                list(participant_emails) if user and user.role == "admin" else []
            ),
        }
    return result


@app.post("/activities/{activity_name}/signup")
def signup_for_activity(activity_name: str, user: User = Depends(require_student)):
    """Sign up a student for an activity"""
    # Validate activity exists
    if activity_name not in activities:
        raise HTTPException(status_code=404, detail="Activity not found")

    # Get the specific activity
    activity = activities[activity_name]

    # Validate student is not already signed up
    if user.email in activity["participants"]:
        raise HTTPException(
            status_code=400,
            detail="Student is already signed up"
        )

    # Add student
    activity["participants"].append(user.email)
    return {"message": f"Signed up {user.email} for {activity_name}"}


@app.delete("/activities/{activity_name}/unregister")
def unregister_from_activity(
    activity_name: str,
    email: str | None = None,
    user: User = Depends(require_user),
):
    """Unregister a student from an activity"""
    # Validate activity exists
    if activity_name not in activities:
        raise HTTPException(status_code=404, detail="Activity not found")

    # Get the specific activity
    activity = activities[activity_name]

    if user.role == "student":
        if email and _normalize_email(email) != user.email:
            raise HTTPException(
                status_code=403, detail="Students can only unregister themselves"
            )
        email = user.email
    elif not email:
        raise HTTPException(
            status_code=422, detail="An email address is required for administrators"
        )
    else:
        email = _normalize_email(email)

    # Validate student is signed up
    if email not in activity["participants"]:
        raise HTTPException(
            status_code=400,
            detail="Student is not signed up for this activity"
        )

    # Remove student
    activity["participants"].remove(email)
    return {"message": f"Unregistered {email} from {activity_name}"}


@app.post("/auth/register", status_code=201)
def register_student(payload: RegisterRequest):
    name = payload.name.strip()
    grade_level = payload.grade_level.strip()
    email = _normalize_email(payload.email)
    if not name or len(name) > 100:
        raise HTTPException(
            status_code=422, detail="Name must be between 1 and 100 characters"
        )
    if not grade_level or len(grade_level) > 32:
        raise HTTPException(
            status_code=422, detail="Grade level must be between 1 and 32 characters"
        )
    if len(payload.password) < 12:
        raise HTTPException(
            status_code=422, detail="Password must contain at least 12 characters"
        )

    salt, password_hash = _hash_password(payload.password)
    try:
        with closing(_connect_to_user_database()) as connection:
            with connection:
                connection.execute(
                    """INSERT INTO users
                           (email, name, grade_level, role, password_salt, password_hash)
                       VALUES (?, ?, ?, 'student', ?, ?)""",
                    (email, name, grade_level, salt, password_hash),
                )
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="An account with this email already exists"
        ) from error
    return {"message": "Student account created"}


@app.post("/auth/login")
def login(payload: LoginRequest, response: Response):
    email = _normalize_email(payload.email)
    record = _get_user(email)
    salt = record[1] if record else _DUMMY_SALT
    password_hash = record[2] if record else _DUMMY_PASSWORD_HASH
    password_matches = _verify_password(payload.password, salt, password_hash)
    if record is None or not password_matches:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    session_token = secrets.token_urlsafe(32)
    now = time.time()
    with sessions_lock:
        expired_sessions = [
            token for token, (_, expires_at) in sessions.items() if expires_at <= now
        ]
        for token in expired_sessions:
            del sessions[token]
        sessions[session_token] = (record[0].email, now + SESSION_LIFETIME_SECONDS)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return _user_response(record[0])


@app.get("/auth/me")
def current_account(user: User = Depends(require_user)):
    return _user_response(user)


@app.post("/auth/logout")
def logout(request: Request, response: Response):
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if session_token:
        with sessions_lock:
            sessions.pop(session_token, None)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return {"message": "Logged out"}
