
import sqlite3

from config import DATABASE_FILE
from auth.passwords import verify_password


def verify_login(username, password):
    """Verify a user's username and password."""

    if not isinstance(username, str) or not isinstance(password, str):
        return None

    username = username.strip()

    if not username or not password:
        return None

    try:
        with sqlite3.connect(DATABASE_FILE) as connection:
            connection.row_factory = sqlite3.Row

            user = connection.execute(
                """
                SELECT id, username, password_hash, role, is_active
                FROM users
                WHERE username = ? COLLATE NOCASE
                """,
                (username,),
            ).fetchone()

        if user is None:
            return None

        if user["is_active"] != 1:
            return None

        if not verify_password(password, user["password_hash"]):
            return None

        return {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
        }

    except sqlite3.Error:
        return None
