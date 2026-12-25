
import os
from pathlib import Path


class CertificateWeb:

    def __init__(self, manager_dir=None):

        self.base_dir = (
            Path(manager_dir)
            if manager_dir
            else Path(__file__).parent.parent
        )

        self.web_dir = self.base_dir / "web"

        if not self.web_dir.is_dir():
            self.web_dir = self.base_dir.parent / "web"

        self.ca_dir = (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "HTTPS-Certificate-Manager"
            / "ca"
        )

        self.downloads = {
            "/download/rootCA.cer": "rootCA.cer",
            "/download/rootCA.crt": "rootCA.crt",
            "/download/rootCA.mobileconfig": "rootCA.mobileconfig",
        }

    def handle_request(self, handler):

        path = handler.path.split("?", 1)[0]

        # Installation page
        if path in ("/", "/install", "/install.html"):

            file_path = self.web_dir / "install.html"

            if not file_path.exists():
                handler.send_error(404, "Installation page not found")
                return True

            content = file_path.read_bytes()

            handler.send_response(200)
            handler.send_header(
                "Content-Type",
                "text/html; charset=utf-8"
            )
            handler.send_header("Content-Length", str(len(content)))
            handler.end_headers()
            handler.wfile.write(content)

            return True

        # Root CA certificate downloads
        if path in self.downloads:

            filename = self.downloads[path]
            file_path = self.ca_dir / filename

            if not file_path.exists():
                handler.send_error(404, "Certificate file not found")
                return True

            content = file_path.read_bytes()

            handler.send_response(200)
            handler.send_header(
                "Content-Type",
                "application/octet-stream"
            )
            handler.send_header(
                "Content-Disposition",
                f'attachment; filename="{filename}"'
            )
            handler.send_header("Content-Length", str(len(content)))
            handler.end_headers()
            handler.wfile.write(content)

            return True

        # Let the host server handle other URLs
        return False
