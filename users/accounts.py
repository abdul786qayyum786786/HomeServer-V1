
import sqlite3

from config import DATABASE_FILE
from auth.passwords import hash_password
from users.roles import ROLES


def create_user(username, password, role):
    """Create a user account."""

    if not isinstance(username, str):
        return False, "Username must be text."

    username = username.strip()

    if not username or len(username) > 64:
        return False, "Username must contain 1-64 characters."

    if not isinstance(password, str) or len(password) < 12:
        return False, "Password must contain at least 12 characters."

    if role not in ROLES:
        return False, "Invalid role."

    password_hash = hash_password(password)

    try:
        with sqlite3.connect(DATABASE_FILE) as connection:
            connection.execute("BEGIN")

            connection.execute(
                """
                INSERT INTO users (username, password_hash, role)
                VALUES (?, ?, ?)
                """,
                (username, password_hash, role),
            )

            connection.commit()

        return True, "User account created successfully."

    except sqlite3.IntegrityError:
        return False, "That username already exists."

    except sqlite3.Error:
        return False, "Account creation failed. Please check the database."



def list_users():
    """Return account details without password hashes."""

    try:
        with sqlite3.connect(DATABASE_FILE) as connection:
            connection.row_factory = sqlite3.Row

            rows = connection.execute(
                """
                SELECT id, username, role, is_active, created_at
                FROM users
                ORDER BY id
                """
            ).fetchall()

        return [dict(row) for row in rows]

    except sqlite3.Error:
        return []




def set_user_active(username, active):
    """Change account status without disabling the last active administrator."""

    if not isinstance(username, str) or not username.strip():
        return False, "A valid username is required."

    if not isinstance(active, bool):
        return False, "Active must be True or False."

    try:
        with sqlite3.connect(DATABASE_FILE) as connection:
            connection.execute("BEGIN IMMEDIATE")

            user = connection.execute(
                """
                SELECT id, role, is_active
                FROM users
                WHERE username = ? COLLATE NOCASE
                """,
                (username.strip(),),
            ).fetchone()

            if user is None:
                return False, "User not found."

            if user[1] == "Administrator" and user[2] == 1 and not active:
                count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM users
                    WHERE role = 'Administrator' AND is_active = 1
                    """
                ).fetchone()[0]

                if count <= 1:
                    return False, "Cannot deactivate the last active administrator."

            connection.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (int(active), user[0]),
            )

        return True, "Account status updated successfully."

    except sqlite3.Error:
        return False, "Database error. Account status was not confirmed."


def delete_user(username):
    """Delete a user account."""

    if not isinstance(username, str) or not username.strip():
        return False, "A valid username is required."

    username = username.strip()

    try:
        with sqlite3.connect(DATABASE_FILE, timeout=10) as connection:
            connection.execute("BEGIN IMMEDIATE")

            user = connection.execute(
                """
                SELECT id, role, is_active
                FROM users
                WHERE username = ? COLLATE NOCASE
                """,
                (username,),
            ).fetchone()

            if user is None:
                return False, "User not found."

            user_id, role, is_active = user

            if role == "Administrator" and is_active == 1:
                count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM users
                    WHERE role = 'Administrator' AND is_active = 1
                    """
                ).fetchone()[0]

                if count <= 1:
                    return False, "Cannot delete the last active administrator."

            connection.execute(
                "DELETE FROM users WHERE id = ?",
                (user_id,),
            )

            connection.commit()

        return True, "User account deleted successfully."

    except sqlite3.Error:
        return False, "Account deletion failed. Please check the database."


def has_active_administrator():
    """Return True if an active administrator account exists."""

    try:
        with sqlite3.connect(DATABASE_FILE) as connection:
            result = connection.execute(
                """
                SELECT 1
                FROM users
                WHERE role = 'Administrator'
                  AND is_active = 1
                LIMIT 1
                """
            ).fetchone()

        return result is not None

    except sqlite3.Error:
        # Fail safely: do not allow setup if the database cannot be checked.
        return True


def create_initial_administrator(username, password):
    """Create the first administrator only when none is active."""

    if not isinstance(username, str):
        return False, "Username must be text."

    username = username.strip()

    if not username or len(username) > 64:
        return False, "Username must contain 1-64 characters."

    if not isinstance(password, str) or len(password) < 12:
        return False, "Password must contain at least 12 characters."

    password_hash = hash_password(password)

    try:
        with sqlite3.connect(DATABASE_FILE, timeout=10) as connection:
            connection.execute("BEGIN IMMEDIATE")

            existing_admin = connection.execute(
                """
                SELECT 1
                FROM users
                WHERE role = 'Administrator'
                  AND is_active = 1
                LIMIT 1
                """
            ).fetchone()

            if existing_admin is not None:
                return False, "An active administrator already exists."

            connection.execute(
                """
                INSERT INTO users (username, password_hash, role)
                VALUES (?, ?, 'Administrator')
                """,
                (username, password_hash),
            )

            connection.commit()

        return True, "Initial administrator created successfully."

    except sqlite3.IntegrityError:
        return False, "That username already exists."

    except sqlite3.Error:
        return False, "Setup failed. Please check the database."