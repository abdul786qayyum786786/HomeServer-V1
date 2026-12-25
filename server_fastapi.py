from pathlib import Path
from collections import deque
from datetime import datetime, timezone
import uuid
from http.cookies import SimpleCookie, CookieError
from urllib.parse import quote
import ipaddress
import json
import os
import socket
import sqlite3
import sys
import tempfile
import zipfile
from starlette.background import BackgroundTask

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse, HTMLResponse
import uvicorn

from config import (
    BASE_DIR, HOST, PORT_START, PORT_END, DATABASE_FILE, WEB_DIR, DATA_DIR,
    create_required_directories,
)
from auth.login import verify_login
from auth.sessions import create_session, get_session, invalidate_session
from files.operations import get_download_path, upload_file, delete_shared_item, validate_relative_path
from files.storage import get_shared_folder, get_safe_file_path
from files.listing import list_entries

from files.transfer_service import (
    CHUNK_SIZE,
    TransferError,
    TransferNotFound,
    TransferConflict,
    create_transfer,
    get_transfer_status,
    write_chunk,
    finalize_transfer,
    cancel_transfer,
)

from users.roles import has_permission
from users.accounts import (
    has_active_administrator,
    create_initial_administrator,
    create_user,
    list_users,
    set_user_active,
    delete_user,
)
from database.schema import initialize_database
from integrations.fastapi_adapter import create_notepad_router

if getattr(sys, "frozen", False):
    HTTPS_MANAGER_DIR = Path(sys._MEIPASS) / "HTTPS-Certificate-Manager"
else:
    HTTPS_MANAGER_DIR = Path(__file__).resolve().parent / "HTTPS-Certificate-Manager"

sys.path.insert(0, str(HTTPS_MANAGER_DIR))
from https_certificate.https_integration import enable_https

SESSION_COOKIE = "homeserver_session"
SESSION_LIFETIME = None
MAX_REQUEST_SIZE = 16 * 1024
CHAT_MESSAGES = deque(maxlen=100)

PORT = PORT_START
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def get_notepad_user(request: Request):
    user = get_authenticated_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


app.include_router(
    create_notepad_router(
        get_current_user=get_notepad_user,
        get_user_id=lambda user: user["id"],
        storage_dir=DATA_DIR / "notepad",
    )
)


def get_lan_ipv4():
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
                ip.version == 4 and ip.is_private
                and not ip.is_loopback and not ip.is_link_local
            ):
                return address
    except OSError:
        pass
    return None


def get_authenticated_user(request: Request):
    cookie_header = request.headers.get("cookie", "")
    try:
        cookies = SimpleCookie()
        cookies.load(cookie_header)
        morsel = cookies.get(SESSION_COOKIE)
        token = morsel.value if morsel else None
    except CookieError:
        token = None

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


async def read_json(request: Request, max_size=MAX_REQUEST_SIZE):
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        return None

    try:
        length = int(request.headers.get("content-length", ""))
    except (ValueError, TypeError):
        return None

    if length < 0 or (max_size is not None and length > max_size):
        return None

    try:
        raw = await request.body()
        if len(raw) != length:
            return None
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return None

    return data if isinstance(data, dict) else None


def error(status: int, message: str):
    return JSONResponse({"error": message}, status_code=status)


def require_user(request: Request):
    user = get_authenticated_user(request)
    if user is None:
        return None
    return user


def require_permission(user, permission):
    return has_permission(user["role"], permission)


@app.get("/")
async def home():
    return RedirectResponse("/login.html", status_code=302)


@app.get("/api/setup-status")
async def setup_status():
    return JSONResponse(
        {"setup_required": not has_active_administrator()},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/chat/messages")
async def get_chat_messages(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")

    return {"messages": list(CHAT_MESSAGES)}


@app.get("/api/shared-files")
async def get_shared_files(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    if not require_permission(user, "view_shared"):
        return error(403, "Permission denied.")
    try:
        return {"files": list_entries(get_shared_folder())}
    except (OSError, ValueError):
        return error(500, "Unable to list files.")


@app.get("/api/shared-files/download")
async def download_shared_file(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    names = request.query_params.getlist("name")
    if len(names) != 1:
        return error(400, "Provide one filename.")
    if not require_permission(user, "download_shared"):
        return error(403, "Permission denied.")

    try:
        path = get_download_path(get_shared_folder(), names[0])
    except FileNotFoundError:
        return error(404, "File not found.")
    except ValueError:
        return error(400, "Invalid filename.")
    except OSError:
        return error(500, "Unable to access file.")

    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=path.name,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/shared-files/download-selected")
async def download_selected_shared_files(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")

    if not require_permission(user, "download_shared"):
        return error(403, "Permission denied.")

    names = request.query_params.getlist("name")
    if not names or len(names) > 100:
        return error(400, "Select between 1 and 100 items.")

    if len(set(names)) != len(names):
        return error(400, "Duplicate selections are not allowed.")

    archive_path = None

    try:
        root = Path(get_shared_folder()).resolve(strict=True)

        if not root.is_dir():
            return error(500, "Shared storage is unavailable.")

        selected = []

        for raw_name in names:
            name = validate_relative_path(raw_name)
            path = get_safe_file_path(root, name)

            current = root
            for part in name.split("/"):
                current = current / part
                if current.is_symlink() or current.is_junction():
                    raise ValueError("Linked paths are not allowed.")

            if not path.exists():
                raise FileNotFoundError(name)

            if not path.is_file() and not path.is_dir():
                raise ValueError("Unsupported item type.")

            selected.append((name, path))

        # Remove selections already contained inside a selected folder.
        selected = [
            item for item in selected
            if not any(
                item[0] != parent[0]
                and item[0].startswith(parent[0] + "/")
                and parent[1].is_dir()
                for parent in selected
            )
        ]

        # A single regular file downloads without ZIP compression.
        if len(selected) == 1 and selected[0][1].is_file():
            name, path = selected[0]
            return FileResponse(
                path,
                media_type="application/octet-stream",
                filename=path.name,
                headers={"Cache-Control": "no-store"},
            )

        descriptor, archive_path = tempfile.mkstemp(
            prefix="shared-download-",
            suffix=".zip",
        )
        os.close(descriptor)

        def fail_on_walk_error(exc):
            raise exc

        with zipfile.ZipFile(
            archive_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=1,
        ) as archive:

            for name, path in selected:
                if path.is_file():
                    archive.write(path, arcname=name)
                    continue

                # Preserve the selected folder, including empty folders.
                archive.writestr(name.rstrip("/") + "/", "")

                for current, directories, filenames in os.walk(
                    path,
                    topdown=True,
                    followlinks=False,
                    onerror=fail_on_walk_error,
                ):
                    current_path = Path(current)

                    safe_directories = []
                    for directory in directories:
                        child = current_path / directory
                        if child.is_symlink() or child.is_junction():
                            raise ValueError("Linked directory encountered.")
                        if not child.is_dir():
                            raise ValueError("Invalid directory encountered.")
                        safe_directories.append(directory)

                    directories[:] = safe_directories

                    relative_current = current_path.relative_to(root).as_posix()

                    for directory in directories:
                        directory_path = current_path / directory
                        archive_name = (
                            relative_current + "/" + directory
                        ).strip("/") + "/"
                        archive.writestr(archive_name, "")

                    for filename in filenames:
                        file_path = current_path / filename

                        if file_path.is_symlink() or file_path.is_junction():
                            raise ValueError("Linked file encountered.")

                        if not file_path.is_file():
                            raise ValueError("Invalid file encountered.")

                        archive_name = file_path.relative_to(root).as_posix()
                        archive.write(file_path, arcname=archive_name)

        return FileResponse(
            archive_path,
            media_type="application/zip",
            filename="shared-files.zip",
            headers={"Cache-Control": "no-store"},
            background=BackgroundTask(os.unlink, archive_path),
        )

    except FileNotFoundError:
        return error(404, "One or more selected items were not found.")
    except ValueError:
        return error(400, "Invalid or protected file or folder selection.")
    except OSError:
        if archive_path and os.path.exists(archive_path):
            try:
                os.unlink(archive_path)
            except OSError:
                pass
        return error(500, "Unable to prepare the download.")


@app.delete("/api/shared-files/delete")
async def delete_shared_file(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")

    if not require_permission(user, "delete_shared"):
        return error(403, "Permission denied.")

    names = request.query_params.getlist("name")
    if len(names) != 1:
        return error(400, "Provide one filename or folder.")

    try:
        delete_shared_item(get_shared_folder(), names[0])
    except FileNotFoundError:
        return error(404, "Item not found.")
    except ValueError:
        return error(400, "Invalid or protected path.")
    except OSError:
        return error(500, "Unable to delete item.")

    return {"message": "Item deleted."}

@app.get("/api/me")
async def get_me(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    return {
        "logged_in": True,
        "user": {"username": user["username"], "role": user["role"]},
    }


@app.get("/api/users")
async def get_users(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    if not require_permission(user, "manage_users"):
        return error(403, "Administrator permission required.")
    return {"users": list_users()}


@app.post("/api/chat/messages")
async def post_chat_message(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")

    data = await read_json(request, max_size=None)
    if data is None:
        return error(400, "Invalid JSON request.")

    message = data.get("message")
    if not isinstance(message, str):
        return error(400, "Message must be text.")

    message = message.strip()
    if not message:
        return error(400, "Message cannot be empty.")

    CHAT_MESSAGES.append({
        "id": uuid.uuid4().hex,
        "sender": user["username"],
        "message": message,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

    return JSONResponse({"message": "Chat message sent."}, status_code=201)



def transfer_error_response(exc):
    if isinstance(exc, TransferNotFound):
        return error(404, str(exc))
    if isinstance(exc, (TransferConflict,)):
        return error(409, str(exc))
    if isinstance(exc, ValueError):
        return error(400, str(exc))
    if isinstance(exc, TransferError):
        return error(400, str(exc))
    return error(500, "Transfer operation failed.")


def transfer_user(request):
    user = require_user(request)
    if user is None:
        return None, error(401, "Authentication required.")
    if not require_permission(user, "upload_shared"):
        return None, error(403, "Permission denied.")
    return user, None


@app.post("/api/shared-files/transfers")
async def create_shared_file_transfer(request: Request):
    user, failure = transfer_user(request)
    if failure:
        return failure

    data = await read_json(request)
    if data is None:
        return error(400, "Invalid transfer request.")

    try:
        result = create_transfer(
            user["id"],
            data.get("filename"),
            data.get("total_size"),
            data.get("sha256"),
        )
        return JSONResponse(result, status_code=201)
    except (TransferError, ValueError) as exc:
        return transfer_error_response(exc)
    except OSError:
        return error(500, "Could not create transfer storage.")


@app.get("/api/shared-files/transfers/{transfer_id}")
async def shared_file_transfer_status(request: Request, transfer_id: str):
    user, failure = transfer_user(request)
    if failure:
        return failure

    try:
        return JSONResponse(get_transfer_status(transfer_id, user["id"]))
    except (TransferError, ValueError) as exc:
        return transfer_error_response(exc)
    except OSError:
        return error(500, "Could not read transfer status.")


@app.put("/api/shared-files/transfers/{transfer_id}/chunks/{chunk_index}")
async def upload_shared_file_chunk(
    request: Request,
    transfer_id: str,
    chunk_index: int,
):
    user, failure = transfer_user(request)
    if failure:
        return failure

    if request.headers.get("transfer-encoding"):
        return error(400, "Unsupported transfer encoding.")

    try:
        length = int(request.headers.get("content-length", ""))
        if length < 0 or length > CHUNK_SIZE:
            return error(413, "Invalid chunk size.")
    except (ValueError, TypeError):
        return error(400, "Invalid content length.")

    try:
        data = await request.body()
        if len(data) != length:
            return error(400, "Chunk size does not match content length.")

        result = write_chunk(
            transfer_id,
            user["id"],
            chunk_index,
            data,
        )
        return JSONResponse(result)
    except (TransferError, ValueError) as exc:
        return transfer_error_response(exc)
    except OSError:
        return error(500, "Could not persist upload chunk.")


@app.post("/api/shared-files/transfers/{transfer_id}/finalize")
async def finalize_shared_file_transfer(
    request: Request,
    transfer_id: str,
):
    user, failure = transfer_user(request)
    if failure:
        return failure

    try:
        result = finalize_transfer(transfer_id, user["id"])
        return JSONResponse({
            "message": "Upload completed successfully.",
            "transfer": result,
        })
    except (TransferError, ValueError) as exc:
        return transfer_error_response(exc)
    except OSError:
        return error(500, "Could not finalize uploaded file.")


@app.delete("/api/shared-files/transfers/{transfer_id}")
async def cancel_shared_file_transfer(
    request: Request,
    transfer_id: str,
):
    user, failure = transfer_user(request)
    if failure:
        return failure

    try:
        result = cancel_transfer(transfer_id, user["id"])
        return JSONResponse(result)
    except (TransferError, ValueError) as exc:
        return transfer_error_response(exc)
    except OSError:
        return error(500, "Could not cancel transfer.")



@app.post("/api/setup-admin")
async def setup_admin(request: Request):
    if has_active_administrator():
        return error(403, "Initial setup is already complete.")
    data = await read_json(request)
    if data is None:
        return error(400, "Invalid request.")

    username = data.get("username")
    password = data.get("password")
    confirmation = data.get("confirmation")
    if not all(isinstance(value, str) for value in (username, password, confirmation)):
        return error(400, "Invalid request.")
    if password != confirmation:
        return error(400, "Passwords do not match.")

    success, message = create_initial_administrator(username, password)
    if not success:
        return error(400, message)
    return JSONResponse({"message": message}, status_code=201)


@app.post("/api/users")
async def post_user(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    if not require_permission(user, "manage_users"):
        return error(403, "Administrator permission required.")
    data = await read_json(request)
    if data is None:
        return error(400, "Invalid request.")

    username, password, role = (
        data.get("username"), data.get("password"), data.get("role")
    )
    if not all(isinstance(value, str) for value in (username, password, role)):
        return error(400, "Username, password, and role are required.")

    success, message = create_user(username, password, role)
    if not success:
        return error(400, message)
    return JSONResponse({"message": message}, status_code=201)


@app.post("/api/users/activate")
async def activate_user(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    if not require_permission(user, "manage_users"):
        return error(403, "Administrator permission required.")
    data = await read_json(request)
    if data is None:
        return error(400, "Invalid request.")

    username, active = data.get("username"), data.get("active")
    if not isinstance(username, str) or not isinstance(active, bool):
        return error(400, "Username and Boolean active value are required.")

    success, message = set_user_active(username, active)
    if not success:
        return error(400, message)
    return {"message": message}


@app.post("/api/users/delete")
async def remove_user(request: Request):
    user = require_user(request)
    if user is None:
        return error(401, "Authentication required.")
    if not require_permission(user, "manage_users"):
        return error(403, "Administrator permission required.")
    data = await read_json(request)
    if data is None:
        return error(400, "Invalid request.")

    username = data.get("username")
    if not isinstance(username, str) or not username.strip():
        return error(400, "A valid username is required.")

    success, message = delete_user(username)
    if not success:
        return error(400, message)
    return {"message": message}


@app.post("/api/login")
async def login(request: Request):
    data = await read_json(request)
    if data is None:
        return error(400, "Invalid request.")
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return error(400, "Invalid request.")

    user = verify_login(username, password)
    if user is None:
        return error(401, "Invalid username or password.")

    token = create_session(user, SESSION_LIFETIME)
    response = JSONResponse({
        "message": "Login successful.",
        "user": {"username": user["username"], "role": user["role"]},
    })
    response.set_cookie(
        SESSION_COOKIE,
        token,
        path="/",
        httponly=True,
        samesite="strict",
        
    )
    return response


@app.post("/api/logout")
async def logout(request: Request):
    cookie_header = request.headers.get("cookie", "")
    try:
        cookies = SimpleCookie()
        cookies.load(cookie_header)
        morsel = cookies.get(SESSION_COOKIE)
        token = morsel.value if morsel else None
    except CookieError:
        token = None

    if token:
        invalidate_session(token)

    response = JSONResponse({"message": "Logout successful."})
    response.set_cookie(
        SESSION_COOKIE,
        "",
        path="/",
        httponly=True,
        samesite="strict",
        max_age=0,
    )
    return response


@app.api_route("/api/{unknown_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def unknown_api(unknown_path: str):
    return error(404, "Endpoint not found.")


@app.get("/{requested_path:path}")
async def serve_page(request: Request, requested_path: str):
    path = "/" + requested_path

    user = get_authenticated_user(request)
    if user is None:
        setup_required = not has_active_administrator()
        if setup_required and path != "/setup.html":
            return RedirectResponse("/setup.html", status_code=303, headers={"Cache-Control": "no-store"})
        if not setup_required and path == "/setup.html":
            return RedirectResponse("/login.html", status_code=303, headers={"Cache-Control": "no-store"})
        if path not in ("/login.html", "/setup.html"):
            return RedirectResponse("/login.html", status_code=303, headers={"Cache-Control": "no-store"})

    web_root = Path(WEB_DIR).resolve()
    requested_file = (web_root / requested_path).resolve()
    if not requested_file.is_relative_to(web_root):
        return error(404, "Page not found.")
    if not requested_file.is_file():
        return error(404, "Page not found.")
    if requested_file.name == "notepad.html":
        html = requested_file.read_text(encoding="utf-8")
        config_script = '<script>window.NOTEPAD_CONFIG = { apiBase: "/api/notepad" };</script>'
        html = html.replace("</head>", config_script + "</head>", 1)
        return HTMLResponse(html)

    return FileResponse(requested_file)


def create_listening_socket():
    global PORT
    for port in range(PORT_START, PORT_END + 1):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((HOST, port))
            sock.listen(socket.SOMAXCONN)
            sock.setblocking(False)
            PORT = port
            print(f"Selected available port: {PORT}")
            return sock
        except OSError:
            sock.close()
    raise OSError(f"No available ports between {PORT_START} and {PORT_END}.")


def main():
    os.chdir(BASE_DIR)
    create_required_directories()
    initialize_database()

    lan_ip = get_lan_ipv4()
    certificate_names = ["localhost", "127.0.0.1"]
    if lan_ip:
        certificate_names.append(lan_ip)

    ssl_options = enable_https("TextChat", names=certificate_names)
    listening_socket = create_listening_socket()

    print("HomeServer V1 is running.")
    print(f"This PC: https://127.0.0.1:{PORT}")
    if lan_ip:
        print(f"Other LAN devices: https://{lan_ip}:{PORT}")
    else:
        print("LAN IPv4 address could not be detected.")
        print("Check your network connection.")
    print("Press Ctrl+C to stop the server.")

    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        ssl_certfile=ssl_options["ssl_certfile"],
        ssl_keyfile=ssl_options["ssl_keyfile"],
        log_level="info",
    )
    server = uvicorn.Server(config)
    try:
        server.run(sockets=[listening_socket])
    except KeyboardInterrupt:
        print("\nHomeServer V1 stopped.")
    finally:
        listening_socket.close()


if __name__ == "__main__":
    main()
