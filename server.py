
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from http.cookies import SimpleCookie, CookieError
import ipaddress
import json
import os
import socket

from urllib.parse import urlsplit
import sqlite3
from config import BASE_DIR, HOST, PORT_START, PORT_END, DATABASE_FILE, WEB_DIR

PORT = PORT_START

from auth.login import verify_login
from auth.sessions import create_session, get_session, invalidate_session

from urllib.parse import parse_qs, quote, urlsplit

from files.operations import get_download_path, upload_file
from files.storage import get_shared_folder
from users.roles import has_permission

from users.accounts import (
    has_active_administrator,
    create_initial_administrator,
    create_user,
    list_users,
    set_user_active,
    delete_user,
)

from files.listing import list_files

from config import create_required_directories
from database.schema import initialize_database

import sys

if getattr(sys, "frozen", False):
    HTTPS_MANAGER_DIR = (
        Path(sys._MEIPASS)
        / "HTTPS-Certificate-Manager"
    )
else:
    HTTPS_MANAGER_DIR = (
        Path(__file__).resolve().parent
        / "HTTPS-Certificate-Manager"
    )

sys.path.insert(0, str(HTTPS_MANAGER_DIR))

from https_certificate import enable_https, start_certificate_install_server

SESSION_COOKIE = "homeserver_session"
SESSION_LIFETIME = 30 * 60
MAX_REQUEST_SIZE = 16 * 1024


def get_lan_ipv4():
    """Detect the preferred local IPv4 address."""

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        sock.connect(("192.0.2.1", 80))
        address = sock.getsockname()[0]

        if not ipaddress.ip_address(address).is_loopback:
            return address

    except OSError:
        pass

    finally:
        sock.close()

    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]

        for address in addresses:
            ip = ipaddress.ip_address(address)

            if (
                ip.version == 4
                and ip.is_private
                and not ip.is_loopback
                and not ip.is_link_local
            ):
                return address

    except OSError:
        pass

    return None


class HomeServerHandler(SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def send_json(self, status, data, extra_headers=None):
        body = json.dumps(data).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")

        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            return None

        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None

        if not 0 <= length <= MAX_REQUEST_SIZE:
            return None

        try:
            data = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

        return data if isinstance(data, dict) else None

    def get_session_token(self):
        cookie_header = self.headers.get("Cookie", "")

        try:
            cookies = SimpleCookie()
            cookies.load(cookie_header)
            morsel = cookies.get(SESSION_COOKIE)
            return morsel.value if morsel else None
        except CookieError:
            return None

    def get_authenticated_user(self):
        """Return the current active database account for a valid session."""

        token = self.get_session_token()
        session_user = get_session(token)

        if session_user is None:
            return None

        try:
            with sqlite3.connect(DATABASE_FILE) as connection:
                connection.row_factory = sqlite3.Row

                user = connection.execute(
                    """
                    SELECT id, username, role, is_active
                    FROM users
                    WHERE id = ?
                    """,
                    (session_user["id"],),
                ).fetchone()

        except sqlite3.Error:
            return None

        if user is None or user["is_active"] != 1:
            invalidate_session(token)
            return None

        return {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
        }


    def handle_file_listing(self, user, folder, permission):
        if not has_permission(user["role"], permission):
            self.send_json(403, {"error": "Permission denied."})
            return

        try:
            self.send_json(200, {"files": list_files(folder)})
        except (OSError, ValueError):
            self.send_json(500, {"error": "Unable to list files."})

    def handle_file_download(self, user, folder, permission, name):
        if not has_permission(user["role"], permission):
            self.send_json(403, {"error": "Permission denied."})
            return

        try:
            path = get_download_path(folder, name)
        except FileNotFoundError:
            self.send_json(404, {"error": "File not found."})
            return
        except ValueError:
            self.send_json(400, {"error": "Invalid filename."})
            return
        except OSError:
            self.send_json(500, {"error": "Unable to access file."})
            return

        try:
            size = path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(path.name)
            )
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            with path.open("rb") as source:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except OSError:
            self.close_connection = True

    def handle_file_upload(self, user, folder, permission, name):
        if not has_permission(user["role"], permission):
            self.close_connection = True
            self.send_json(403, {"error": "Permission denied."})
            return

        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self.send_json(400, {"error": "Unsupported transfer encoding."})
            return

        try:
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                raise ValueError("Content-Length is required.")

            length = int(raw_length)
            if length < 0:
                raise ValueError("Invalid content length.")
        except (ValueError, TypeError):
            self.close_connection = True
            self.send_json(400, {"error": "Invalid content length."})
            return

        from files.operations import MAX_UPLOAD_SIZE

        if length > MAX_UPLOAD_SIZE:
            self.close_connection = True
            self.send_json(413, {"error": "Upload exceeds the 1 GiB limit."})
            return

        try:
            result = upload_file(folder, name, self.rfile, length)
            self.send_json(201, {"message": "Upload successful.", "file": result})
        except FileExistsError:
            self.send_json(409, {"error": "A file with that name already exists."})
        except OverflowError:
            self.send_json(413, {"error": "Upload exceeds the 1 GiB limit."})
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except OSError:
            self.close_connection = True
            self.send_json(500, {"error": "Upload failed."})


    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        params = parse_qs(parsed.query, keep_blank_values=True)

        if path == "/":
            self.send_response(302)
            self.send_header("Location", "/login.html")
            self.end_headers()
            return

        user = self.get_authenticated_user()

        if (
            path.startswith("/api/")
            and path != "/api/setup-status"
            and user is None
        ):
            self.send_json(401, {"error": "Authentication required."})
            return

        if path == "/api/chat/messages":
            with sqlite3.connect(DATABASE_FILE) as connection:
                connection.row_factory = sqlite3.Row
                messages = connection.execute("""
                    SELECT recent.id,
                           users.username AS sender,
                           recent.message,
                           recent.created_at
                    FROM (
                        SELECT id, sender_id, message, created_at
                        FROM chat_messages
                        ORDER BY id DESC
                        LIMIT 100
                    ) AS recent
                    JOIN users ON users.id = recent.sender_id
                    ORDER BY recent.id ASC
                """).fetchall()

            self.send_json(200, {
                "messages": [dict(message) for message in messages]
            })
            return


        if path == "/api/shared-files":
            self.handle_file_listing(
                user, get_shared_folder(), "view_shared"
            )
            return

        if path == "/api/shared-files/download":
            names = params.get("name", [])

            if len(names) != 1:
                self.send_json(400, {"error": "Provide one filename."})
                return

            self.handle_file_download(
                user, get_shared_folder(), "download_shared", names[0]
            )
            return

        if path == "/api/setup-status":
            setup_required = not has_active_administrator()
            self.send_json(
                200,
                {"setup_required": setup_required},
                [("Cache-Control", "no-store")],
            )
            return

        if path == "/api/me":
            self.send_json(
                200,
                {
                    "logged_in": True,
                    "user": {
                        "username": user["username"],
                        "role": user["role"],
                    },
                },
            )
            return


        if path == "/api/users":
            if not has_permission(user["role"], "manage_users"):
                self.send_json(403, {"error": "Administrator permission required."})
                return

            self.send_json(200, {"users": list_users()})
            return

        if path.startswith("/api/"):
            self.send_json(404, {"error": "Endpoint not found."})
            return

        if user is None:
            setup_required = not has_active_administrator()

            if setup_required and path != "/setup.html":
                self.send_response(303)
                self.send_header("Location", "/setup.html")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return

            if not setup_required and path == "/setup.html":
                self.send_response(303)
                self.send_header("Location", "/login.html")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return

            if path not in ("/login.html", "/setup.html"):
                self.send_response(303)
                self.send_header("Location", "/login.html")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return

        super().do_GET()


    def do_POST(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        params = parse_qs(parsed.query, keep_blank_values=True)

        if path == "/api/chat/messages":
            user = self.get_authenticated_user()

            if user is None:
                self.send_json(401, {
                    "error": "Authentication required."
                })
                return

            data = self.read_json()

            if data is None:
                self.send_json(400, {
                    "error": "Invalid JSON request."
                })
                return

            message = data.get("message")

            if not isinstance(message, str):
                self.send_json(400, {
                    "error": "Message must be text."
                })
                return

            message = message.strip()

            if not message or len(message) > 2000:
                self.send_json(400, {
                    "error": "Message must contain 1Ã¢â‚¬â€œ2000 characters."
                })
                return

            with sqlite3.connect(DATABASE_FILE) as connection:
                connection.execute("""
                    INSERT INTO chat_messages (sender_id, message)
                    VALUES (?, ?)
                """, (user["id"], message))

            self.send_json(201, {
                "message": "Chat message sent."
            })
            return

        # Shared file uploads
        if path == "/api/shared-files/upload":
            user = self.get_authenticated_user()

            if user is None:
                self.send_json(401, {"error": "Authentication required."})
                return

            names = params.get("name", [])
            if len(names) != 1:
                self.send_json(400, {"error": "Provide one filename."})
                return

            self.handle_file_upload(
                user, get_shared_folder(), "upload_shared", names[0]
            )
            return

        # Initial administrator setup
        if path == "/api/setup-admin":
            if has_active_administrator():
                self.send_json(
                    403,
                    {"error": "Initial setup is already complete."},
                )
                return

            data = self.read_json()

            if data is None:
                self.send_json(400, {"error": "Invalid request."})
                return

            username = data.get("username")
            password = data.get("password")
            confirmation = data.get("confirmation")

            if not all(
                isinstance(value, str)
                for value in (username, password, confirmation)
            ):
                self.send_json(400, {"error": "Invalid request."})
                return

            if password != confirmation:
                self.send_json(400, {"error": "Passwords do not match."})
                return

            success, message = create_initial_administrator(
                username, password
            )

            if not success:
                self.send_json(400, {"error": message})
                return

            self.send_json(201, {"message": message})
            return

        # Create a user account
        if path == "/api/users":
            user = self.get_authenticated_user()

            if user is None:
                self.send_json(401, {"error": "Authentication required."})
                return

            if not has_permission(user["role"], "manage_users"):
                self.send_json(
                    403,
                    {"error": "Administrator permission required."},
                )
                return

            data = self.read_json()

            if data is None:
                self.send_json(400, {"error": "Invalid request."})
                return

            username = data.get("username")
            password = data.get("password")
            role = data.get("role")

            if not all(
                isinstance(value, str)
                for value in (username, password, role)
            ):
                self.send_json(
                    400,
                    {"error": "Username, password, and role are required."},
                )
                return

            success, message = create_user(username, password, role)

            if not success:
                self.send_json(400, {"error": message})
                return

            self.send_json(201, {"message": message})
            return

        # Activate or deactivate a user account
        if path == "/api/users/activate":
            user = self.get_authenticated_user()

            if user is None:
                self.send_json(401, {"error": "Authentication required."})
                return

            if not has_permission(user["role"], "manage_users"):
                self.send_json(
                    403,
                    {"error": "Administrator permission required."},
                )
                return

            data = self.read_json()

            if data is None:
                self.send_json(400, {"error": "Invalid request."})
                return

            username = data.get("username")
            active = data.get("active")

            if (
                not isinstance(username, str)
                or not isinstance(active, bool)
            ):
                self.send_json(
                    400,
                    {"error": "Username and Boolean active value are required."},
                )
                return

            success, message = set_user_active(username, active)

            if not success:
                self.send_json(400, {"error": message})
                return

            self.send_json(200, {"message": message})
            return

        # Delete a user account
        if path == "/api/users/delete":
            user = self.get_authenticated_user()

            if user is None:
                self.send_json(401, {"error": "Authentication required."})
                return

            if not has_permission(user["role"], "manage_users"):
                self.send_json(
                    403,
                    {"error": "Administrator permission required."},
                )
                return

            data = self.read_json()

            if data is None:
                self.send_json(400, {"error": "Invalid request."})
                return

            username = data.get("username")

            if not isinstance(username, str) or not username.strip():
                self.send_json(
                    400,
                    {"error": "A valid username is required."},
                )
                return

            success, message = delete_user(username)

            if not success:
                self.send_json(400, {"error": message})
                return

            self.send_json(200, {"message": message})
            return

        # Login and logout
        if path == "/api/login":
            self.handle_login()
        elif path == "/api/logout":
            self.handle_logout()
        else:
            self.send_json(404, {"error": "Endpoint not found."})
            return

    def handle_login(self):
        data = self.read_json()

        if data is None:
            self.send_json(400, {"error": "Invalid request."})
            return

        username = data.get("username")
        password = data.get("password")

        if not isinstance(username, str) or not isinstance(password, str):
            self.send_json(400, {"error": "Invalid request."})
            return

        user = verify_login(username, password)

        if user is None:
            self.send_json(401, {"error": "Invalid username or password."})
            return

        token = create_session(user, SESSION_LIFETIME)

        cookie = (
            f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; "
            f"SameSite=Strict; Max-Age={SESSION_LIFETIME}"
        )

        self.send_json(
            200,
            {
                "message": "Login successful.",
                "user": {
                    "username": user["username"],
                    "role": user["role"],
                },
            },
            [("Set-Cookie", cookie)],
        )

    def handle_logout(self):
        token = self.get_session_token()

        if token:
            invalidate_session(token)

        cookie = (
            f"{SESSION_COOKIE}=; Path=/; HttpOnly; "
            "SameSite=Strict; Max-Age=0"
        )

        self.send_json(
            200,
            {"message": "Logout successful."},
            [("Set-Cookie", cookie)],
        )

def create_server():
    global PORT

    for port in range(PORT_START, PORT_END + 1):
        try:
            server = ThreadingHTTPServer(
                (HOST, port),
                HomeServerHandler
            )

            PORT = port
            print(f"Selected available port: {PORT}")
            return server

        except OSError:
            continue

    raise OSError(
        f"No available ports between {PORT_START} and {PORT_END}."
    )

def create_https_server():
    http_server = create_server()

    lan_ip = get_lan_ipv4()

    certificate_names = [
        "localhost",
        "127.0.0.1",
    ]

    if lan_ip:
        certificate_names.append(lan_ip)

    try:
        enable_httpserver_https(
            http_server,
            "TextChat",
            names=certificate_names,
        )
    except Exception:
        http_server.server_close()
        raise

    return http_server

def main():
    os.chdir(BASE_DIR)

    create_required_directories()
    initialize_database()

    server = create_https_server()

    lan_ip = get_lan_ipv4()

    print("HomeServer V6 is running.")
    print(f"This PC: https://127.0.0.1:{PORT}")

    if lan_ip:
        print(f"Other LAN devices: https://{lan_ip}:{PORT}")
    else:
        print("LAN IPv4 address could not be detected.")
        print("Check your network connection.")

    print("Press Ctrl+C to stop the server.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nHomeServer V6 stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


