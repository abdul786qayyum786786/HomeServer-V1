
import json
import urllib.request
import urllib.error
from http.cookies import SimpleCookie

BASE_URL = "http://127.0.0.1:8000"

username = input("Username: ").strip()
password = input("Password: ")

def request(path, method="GET", data=None, cookie=None):
    body = None if data is None else json.dumps(data).encode("utf-8")

    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if cookie:
        headers["Cookie"] = cookie

    req = urllib.request.Request(
        BASE_URL + path,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(req) as response:
            return response.status, response.headers, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode()

status, headers, body = request(
    "/api/login",
    "POST",
    {"username": username, "password": password},
)

print("\nLogin status:", status)

if status != 200:
    print(body)
    raise SystemExit("Login failed. Check the credentials and login route.")

cookies = SimpleCookie()
cookies.load(headers.get("Set-Cookie", ""))
session = cookies.get("homeserver_session")

if session is None:
    raise SystemExit("Login succeeded but no session cookie was returned.")

cookie = f"homeserver_session={session.value}"

status, _, body = request(
    "/api/chat/messages",
    "POST",
    {"message": "HomeServer V1 chat test"},
    cookie,
)
print("\nSend status:", status)
print(body)

status, _, body = request("/api/chat/messages", cookie=cookie)
print("\nRead status:", status)
print(body)
