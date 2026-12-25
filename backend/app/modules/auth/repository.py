import sqlite3
from contextlib import closing

from app.core.identity import Role, User

DEMO_USERS = [(role.name.lower(), role.value) for role in Role]


def find_user(path: str, username: str) -> User | None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, role TEXT)")
        db.executemany("INSERT OR IGNORE INTO users VALUES (?, ?)", DEMO_USERS)
        row = db.execute("SELECT role FROM users WHERE username = ?", (username,)).fetchone()
    return User(user_id=username, role=row[0]) if row else None
