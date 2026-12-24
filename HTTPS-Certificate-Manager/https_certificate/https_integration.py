
import inspect
import os
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

from .certificate_manager import HTTPSCertificateManager
from .certificate_web import CertificateWeb


_installation_server = None


def stop_certificate_install_server():
    """Stop the certificate installation HTTP service."""

    global _installation_server

    if _installation_server is None:
        return

    service = _installation_server
    _installation_server = None

    try:
        service.shutdown()
        service.server_close()
        print("Certificate installation service stopped.")
    except Exception as exc:
        print(f"Certificate installation shutdown error: {exc}")


def get_server_directory():
    """Identify the application directory calling this integration."""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    caller_file = Path(inspect.stack()[2].filename).resolve()
    return caller_file.parent

def get_manager_directory():

    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "HTTPS-Certificate-Manager"

    return Path(__file__).resolve().parent.parent

def start_certificate_install_server(port=8080):
    """
    Start one plain-HTTP listener for initial Root CA installation.
    It serves only the installation page and public CA downloads.
    """

    global _installation_server

    if _installation_server is not None:
        return _installation_server

    manager_dir = get_manager_directory()
    certificate_web = CertificateWeb(manager_dir=manager_dir)

    class InstallHandler(BaseHTTPRequestHandler):
        """Restrict HTTP access to public certificate installation resources."""

        def do_GET(self):
            if not certificate_web.handle_request(self):
                self.send_error(404, "Not found")

        def do_HEAD(self):
            self.send_error(405, "Method not allowed")

        def do_POST(self):
            self.send_error(405, "Method not allowed")

        def do_PUT(self):
            self.send_error(405, "Method not allowed")

        def do_DELETE(self):
            self.send_error(405, "Method not allowed")

        def do_PATCH(self):
            self.send_error(405, "Method not allowed")

        def do_OPTIONS(self):
            self.send_error(405, "Method not allowed")

        def log_message(self, format, *args):
            print("Certificate HTTP:", format % args)

    try:
        _installation_server = ThreadingHTTPServer(
            ("0.0.0.0", port),
            InstallHandler
        )
    except OSError as exc:
        print(
            f"Warning: HTTP certificate setup service "
            f"could not start on port {port}: {exc}"
        )
        return None

    thread = threading.Thread(
        target=_installation_server.serve_forever,
        daemon=True,
        name="CertificateInstallServer"
    )
    thread.start()

    print(
        f"Certificate installation page: "
        f"http://<this-PC-IP>:{port}/install"
    )

    return _installation_server


def enable_https(server_name, names=None, manager=None):
    """Prepare HTTPS options for FastAPI/Uvicorn."""

    manager = manager or HTTPSCertificateManager()
    output_dir = (
        Path(os.environ["LOCALAPPDATA"])
        / "HomeServer-V6"
        / "certs"
    )
    cert_file, key_file = manager.create_certificate(
        server_name,
        names,
        output_dir=output_dir
    )


    return {
        "ssl_certfile": str(cert_file),
        "ssl_keyfile": str(key_file),
    }


def enable_httpserver_https(
    http_server,
    server_name,
    names=None,
    manager=None
):
    """Enable HTTPS and the separate HTTP certificate installation service."""

    manager = manager or HTTPSCertificateManager()
    output_dir = (
        Path(os.environ["LOCALAPPDATA"])
        / "HomeServer-V6"
        / "certs"
    )
    cert_file, key_file = manager.create_certificate(
        server_name,
        names,
        output_dir=output_dir
    )

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2

    context.load_cert_chain(
        certfile=str(cert_file),
        keyfile=str(key_file)
    )

    http_server.socket = context.wrap_socket(
        http_server.socket,
        server_side=True
    )

    # Preserve the application's existing GET routes.
    manager_dir = get_manager_directory()
    certificate_web = CertificateWeb(manager_dir=manager_dir)

    original_handler = http_server.RequestHandlerClass
    original_do_get = original_handler.do_GET

    def integrated_do_get(handler):
        if certificate_web.handle_request(handler):
            return
        return original_do_get(handler)

    integrated_handler = type(
        "HTTPSCertificateRequestHandler",
        (original_handler,),
        {"do_GET": integrated_do_get}
    )

    http_server.RequestHandlerClass = integrated_handler

    # Start the separate initial-installation entry point.


    return cert_file, key_file

