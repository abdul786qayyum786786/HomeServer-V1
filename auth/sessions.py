import secrets
import threading


_sessions = {}
_sessions_lock = threading.Lock()


def create_session(user, lifetime_seconds=None):
    """Create a session valid until explicitly invalidated or server shutdown."""

    if not isinstance(user, dict):
        raise ValueError("User must be a dictionary.")

    if not all(key in user for key in ("id", "username", "role")):
        raise ValueError("User must contain id, username, and role.")

    token = secrets.token_urlsafe(32)

    session_data = {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
        },
    }

    with _sessions_lock:
        _sessions[token] = session_data

    return token


def get_session(token):
    """Return session user information, or None if invalid."""

    if not isinstance(token, str) or not token:
        return None

    with _sessions_lock:
        session = _sessions.get(token)

        if session is None:
            return None

        return session["user"].copy()


def invalidate_session(token):
    """Invalidate a session, returning True if it existed."""

    if not isinstance(token, str) or not token:
        return False

    with _sessions_lock:
        return _sessions.pop(token, None) is not None
