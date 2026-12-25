
import os
import sys
import threading
import time
import uvicorn
import tkinter as tk
from tkinter import messagebox
import webbrowser
from pathlib import Path

import config
import server_fastapi as server

from https_certificate import (
    start_certificate_install_server,
    stop_certificate_install_server,
)


# ---------------------------------------------------------
# LOGGING
# ---------------------------------------------------------

config.LOGS_DIR.mkdir(parents=True, exist_ok=True)

log_file = open(
    config.LOGS_DIR / "control_panel.log",
    "a",
    encoding="utf-8",
    buffering=1,
)

sys.stdout = log_file
sys.stderr = log_file


# ---------------------------------------------------------
# COLORS
# ---------------------------------------------------------

BACKGROUND = "#101820"
PANEL = "#192631"
PANEL_LIGHT = "#223442"

TEXT = "#E8EEF2"
MUTED = "#9EADB8"

GREEN = "#35C477"
RED = "#E05B5B"
ORANGE = "#E6A23C"
BLUE = "#3987C9"

BUTTON = "#294052"
BUTTON_HOVER = "#36566D"


# ---------------------------------------------------------
# CONTROL PANEL
# ---------------------------------------------------------

class HomeServerControlPanel:

    def __init__(self, root):

        self.root = root

        self.root.title("HomeServer V1 - Control Panel")
        self.root.geometry("900x760")
        self.root.minsize(820, 700)
        self.root.configure(bg=BACKGROUND)

        self.http_server = None
        self.server_thread = None
        self.listening_socket = None
        self.listening_socket = None

        self.certificate_server = None
        self.certificate_url = None

        self.server_state = "stopped"
        self.certificate_state = "stopped"

        self.close_when_stopped = False

        self.local_url = None
        self.lan_url = None

        self.setup_interface()

        self.refresh_addresses()
        self.refresh_address_job()

        self.root.protocol(
            "WM_DELETE_WINDOW",
            self.close_app
        )

    # -----------------------------------------------------
    # INTERFACE
    # -----------------------------------------------------

    def setup_interface(self):

        header = tk.Frame(
            self.root,
            bg=BACKGROUND
        )
        header.pack(fill="x", padx=25, pady=(20, 12))

        tk.Label(
            header,
            text="HomeServer",
            bg=BACKGROUND,
            fg=TEXT,
            font=("Segoe UI", 25, "bold")
        ).pack(anchor="w")

        tk.Label(
            header,
            text="TEXT CHAT SERVER",
            bg=BACKGROUND,
            fg=MUTED,
            font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(2, 0))

        # SERVER STATUS

        status_panel = self.create_panel(self.root)

        tk.Label(
            status_panel,
            text="SERVER STATUS",
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w")

        self.status_label = tk.Label(
            status_panel,
            text="STOPPED",
            bg=PANEL,
            fg=RED,
            font=("Segoe UI", 16, "bold")
        )
        self.status_label.pack(anchor="w", pady=(5, 10))

        button_row = tk.Frame(
            status_panel,
            bg=PANEL
        )
        button_row.pack(anchor="w")

        self.start_button = self.create_button(
            button_row,
            "START SERVER",
            self.start_server,
            GREEN
        )
        self.start_button.pack(side="left", padx=(0, 8))

        self.stop_button = self.create_button(
            button_row,
            "STOP SERVER",
            self.stop_server,
            RED
        )
        self.stop_button.pack(side="left", padx=8)
        self.stop_button.config(state="disabled")

        self.open_button = self.create_button(
            button_row,
            "OPEN WEBSITE",
            self.open_website,
            BLUE
        )
        self.open_button.pack(side="left", padx=8)

        # NETWORK CONNECTIONS

        network_panel = self.create_panel(self.root)

        self.section_title(
            network_panel,
            "NETWORK CONNECTIONS"
        )

        self.local_address_label = self.create_address_row(
            network_panel,
            "THIS COMPUTER"
        )

        self.lan_address_label = self.create_address_row(
            network_panel,
            "OTHER LAN DEVICES"
        )

        # CERTIFICATE INSTALLATION

        certificate_panel = self.create_panel(self.root)

        self.section_title(
            certificate_panel,
            "CERTIFICATE INSTALLATION"
        )

        self.certificate_status_label = tk.Label(
            certificate_panel,
            text="Installation service: STOPPED",
            bg=PANEL,
            fg=RED,
            font=("Segoe UI", 10, "bold")
        )
        self.certificate_status_label.pack(anchor="w", pady=(2, 8))

        self.certificate_url_label = tk.Label(
            certificate_panel,
            text="Installation address: Not running",
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 9),
            anchor="w"
        )
        self.certificate_url_label.pack(anchor="w", pady=(0, 8))

        certificate_buttons = tk.Frame(
            certificate_panel,
            bg=PANEL
        )
        certificate_buttons.pack(anchor="w")

        self.certificate_start_button = self.create_button(
            certificate_buttons,
            "START INSTALLATION",
            self.start_certificate_service,
            GREEN
        )
        self.certificate_start_button.pack(side="left", padx=(0, 8))

        self.certificate_stop_button = self.create_button(
            certificate_buttons,
            "STOP INSTALLATION",
            self.stop_certificate_service,
            RED
        )
        self.certificate_stop_button.pack(side="left", padx=8)
        self.certificate_stop_button.config(state="disabled")

        # QUICK ACCESS

        quick_panel = self.create_panel(self.root)

        self.section_title(
            quick_panel,
            "QUICK ACCESS"
        )

        quick_row = tk.Frame(
            quick_panel,
            bg=PANEL
        )
        quick_row.pack(anchor="w")

        self.create_button(
            quick_row,
            "OPEN LOG FILE",
            lambda: self.open_path(
                config.LOGS_DIR / "control_panel.log"
            )
        ).pack(side="left", padx=(0, 8))

        self.create_button(
            quick_row,
            "OPEN LOG FOLDER",
            lambda: self.open_path(config.LOGS_DIR)
        ).pack(side="left", padx=8)

        self.create_button(
            quick_row,
            "OPEN DATA FOLDER",
            lambda: self.open_path(config.DATA_DIR)
        ).pack(side="left", padx=8)

        self.create_button(
            quick_row,
            "OPEN CERTIFICATES",
            lambda: self.open_path(
                config.DATA_DIR / "certs"
            )
        ).pack(side="left", padx=8)

        # SERVER INFORMATION

        info_panel = self.create_panel(self.root)

        self.section_title(
            info_panel,
            "SERVER INFORMATION"
        )

        self.info_labels = {}

        information = [
            ("Service", "HomeServer V1"),
            ("Protocol", "HTTPS"),
            ("Port", "Automatic selection: 8000â€“8050"),
            ("Data location", str(config.DATA_DIR)),
        ]

        for name, value in information:

            row = tk.Frame(
                info_panel,
                bg=PANEL
            )
            row.pack(fill="x", pady=3)

            tk.Label(
                row,
                text=name + ":",
                bg=PANEL,
                fg=MUTED,
                font=("Segoe UI", 9),
                width=14,
                anchor="w"
            ).pack(side="left")

            value_label = tk.Label(
                row,
                text=value,
                bg=PANEL,
                fg=TEXT,
                font=("Segoe UI", 9),
                anchor="w"
            )
            value_label.pack(side="left", fill="x", expand=True)

            self.info_labels[name] = value_label

        # FOOTER

        tk.Label(
            self.root,
            text="HomeServer V1 | Local Network Server",
            bg=BACKGROUND,
            fg=MUTED,
            font=("Segoe UI", 8)
        ).pack(pady=(5, 12))

    # -----------------------------------------------------
    # UI HELPERS
    # -----------------------------------------------------

    def create_panel(self, parent):

        panel = tk.Frame(
            parent,
            bg=PANEL,
            padx=18,
            pady=13
        )

        panel.pack(
            fill="x",
            padx=25,
            pady=6
        )

        return panel

    def section_title(self, parent, title):

        tk.Label(
            parent,
            text=title,
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(0, 9))

    def create_button(
        self,
        parent,
        text,
        command,
        color=BUTTON
    ):

        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=color,
            fg="#FFFFFF",
            activebackground=BUTTON_HOVER,
            activeforeground="#FFFFFF",
            disabledforeground="#87949D",
            relief="flat",
            bd=0,
            padx=13,
            pady=7,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2"
        )

    def create_address_row(self, parent, title):

        row = tk.Frame(
            parent,
            bg=PANEL
        )
        row.pack(fill="x", pady=5)

        tk.Label(
            row,
            text=title,
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 8, "bold"),
            width=19,
            anchor="w"
        ).pack(side="left")

        address_label = tk.Label(
            row,
            text="Detecting...",
            bg=PANEL,
            fg=TEXT,
            font=("Segoe UI", 9),
            anchor="w",
            cursor="hand2"
        )
        address_label.pack(
            side="left",
            fill="x",
            expand=True
        )

        open_button = self.create_button(
            row,
            "OPEN",
            lambda: None
        )
        open_button.pack(side="left", padx=4)

        copy_button = self.create_button(
            row,
            "COPY",
            lambda: None
        )
        copy_button.pack(side="left", padx=4)

        return {
            "label": address_label,
            "open": open_button,
            "copy": copy_button,
        }

    # -----------------------------------------------------
    # ADDRESS MANAGEMENT
    # -----------------------------------------------------

    def refresh_addresses(self):

        port = (
            server.PORT
        )

        self.local_url = f"https://127.0.0.1:{port}"

        self.local_address_label["label"].config(
            text=self.local_url
        )

        self.local_address_label["label"].bind(
            "<Button-1>",
            lambda event: webbrowser.open(self.local_url)
        )

        self.local_address_label["open"].config(
            command=lambda: webbrowser.open(self.local_url)
        )

        self.local_address_label["copy"].config(
            command=lambda: self.copy_text(self.local_url)
        )

        ip = server.get_lan_ipv4()

        if ip:

            self.lan_url = f"https://{ip}:{port}"

            self.lan_address_label["label"].config(
                text=self.lan_url
            )

            self.lan_address_label["label"].bind(
                "<Button-1>",
                lambda event: webbrowser.open(self.lan_url)
            )

            self.lan_address_label["open"].config(
                command=lambda: webbrowser.open(self.lan_url)
            )

            self.lan_address_label["copy"].config(
                command=lambda: self.copy_text(self.lan_url)
            )

        else:

            self.lan_url = None

            self.lan_address_label["label"].config(
                text="LAN address unavailable"
            )

            self.lan_address_label["label"].unbind(
                "<Button-1>"
            )

            self.lan_address_label["open"].config(
                state="disabled"
            )

            self.lan_address_label["copy"].config(
                state="disabled"
            )

    def refresh_address_job(self):

        self.refresh_addresses()

        self.root.after(
            5000,
            self.refresh_address_job
        )

    def copy_text(self, value):

        if not value:
            return

        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        self.root.update()

    # -----------------------------------------------------
    # SERVER STARTUP
    # -----------------------------------------------------

    def start_server(self):

        if self.server_state != "stopped":
            return

        self.server_state = "starting"

        self.status_label.config(
            text="STARTING...",
            fg=ORANGE
        )

        self.start_button.config(state="disabled")
        self.stop_button.config(state="disabled")

        threading.Thread(
            target=self.start_server_worker,
            daemon=True
        ).start()

    def start_server_worker(self):

        listening_socket = None
        uvicorn_server = None
        server_thread = None

        try:
            server.os.chdir(server.BASE_DIR)
            server.create_required_directories()
            server.initialize_database()

            lan_ip = server.get_lan_ipv4()
            certificate_names = ["localhost", "127.0.0.1"]

            if lan_ip:
                certificate_names.append(lan_ip)

            ssl_options = server.enable_https(
                "TextChat",
                names=certificate_names
            )

            listening_socket = server.create_listening_socket()

            uvicorn_config = uvicorn.Config(
                server.app,
                host=server.HOST,
                port=server.PORT,
                ssl_certfile=ssl_options["ssl_certfile"],
                ssl_keyfile=ssl_options["ssl_keyfile"],
                log_level="info",
            )

            uvicorn_server = uvicorn.Server(uvicorn_config)

            server_thread = threading.Thread(
                target=uvicorn_server.run,
                kwargs={"sockets": [listening_socket]},
                daemon=True
            )
            server_thread.start()

            deadline = time.monotonic() + 15

            while time.monotonic() < deadline:

                if uvicorn_server.started:
                    self.root.after(
                        0,
                        lambda: self.startup_succeeded(
                            uvicorn_server,
                            listening_socket,
                            server_thread
                        )
                    )
                    return

                if not server_thread.is_alive():
                    raise RuntimeError(
                        "Uvicorn stopped before completing startup."
                    )

                time.sleep(0.1)

            raise TimeoutError("Server startup timed out.")

        except Exception as exc:

            if uvicorn_server is not None:
                uvicorn_server.should_exit = True

            if server_thread is not None:
                server_thread.join(timeout=5)

            if listening_socket is not None:
                listening_socket.close()

            print(f"Server startup error: {exc}")

            self.root.after(
                0,
                lambda error=str(exc): self.startup_failed(error)
            )

    def startup_succeeded(self, http_server, listening_socket, server_thread):

        self.http_server = http_server
        self.listening_socket = listening_socket
        self.server_thread = server_thread

        self.server_state = "running"

        self.status_label.config(
            text="RUNNING",
            fg=GREEN
        )

        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")

        self.info_labels["Port"].config(
            text=str(server.PORT)
        )

        self.refresh_addresses()

        if self.close_when_stopped:
            self.stop_server()
            return

        try:

            opened = webbrowser.open(
                self.local_url + "/",
                new=2
            )

            if not opened:

                messagebox.showwarning(
                    "Browser not opened",
                    "The server is running.\n\n"
                    "Open this address manually:\n"
                    + self.local_url + "/"
                )

        except Exception as exc:

            messagebox.showerror(
                "Browser error",
                "The server is running, but the browser "
                "could not be opened.\n\n"
                + str(exc)
            )

    def startup_failed(self, error):

        self.server_state = "stopped"

        self.http_server = None

        self.status_label.config(
            text="STOPPED",
            fg=RED
        )

        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")

        messagebox.showerror(
            "Server startup error",
            error
        )

        if self.close_when_stopped:
            self.finish_close()

    # -----------------------------------------------------
    # SERVER SHUTDOWN
    # -----------------------------------------------------

    def stop_server(self):

        if self.server_state != "running":
            return

        current_server = self.http_server

        self.server_state = "stopping"

        self.status_label.config(
            text="STOPPING...",
            fg=ORANGE
        )

        self.start_button.config(state="disabled")
        self.stop_button.config(state="disabled")

        threading.Thread(
            target=self.finish_stop_worker,
            args=(current_server,),
            daemon=True
        ).start()

    def finish_stop_worker(self, current_server):

        try:
            current_server.should_exit = True

            if self.server_thread is not None:
                self.server_thread.join(timeout=15)

                if self.server_thread.is_alive():
                    raise TimeoutError("Server did not stop in time.")

            if self.listening_socket is not None:
                self.listening_socket.close()

        except Exception as exc:
            print(f"Server shutdown error: {exc}")

        self.root.after(0, self.show_stopped)

    def show_stopped(self):

        self.http_server = None
        self.server_thread = None

        self.server_state = "stopped"

        self.status_label.config(
            text="STOPPED",
            fg=RED
        )

        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")

        self.info_labels["Port"].config(
            text="Automatic selection: 8000â€“8050"
        )

        self.refresh_addresses()

        if self.close_when_stopped:
            self.finish_close()

    # -----------------------------------------------------
    # CERTIFICATE INSTALLATION SERVICE
    # -----------------------------------------------------

    def start_certificate_service(self):

        if self.certificate_state != "stopped":
            return

        self.certificate_state = "starting"

        self.certificate_start_button.config(
            state="disabled"
        )

        self.certificate_status_label.config(
            text="Installation service: STARTING",
            fg=ORANGE
        )

        try:

            service = start_certificate_install_server()

            if service is None:
                raise RuntimeError(
                    "The certificate installation service "
                    "could not start. Port 8080 may be in use."
                )

            self.certificate_server = service

            ip = server.get_lan_ipv4()

            if ip:
                self.certificate_url = (
                    f"http://{ip}:8080/install"
                )
            else:
                self.certificate_url = (
                    "http://127.0.0.1:8080/install"
                )

            self.certificate_state = "running"

            self.certificate_status_label.config(
                text="Installation service: RUNNING",
                fg=GREEN
            )

            self.certificate_url_label.config(
                text="Installation address: "
                + self.certificate_url
            )

            self.certificate_start_button.config(
                state="disabled"
            )

            self.certificate_stop_button.config(
                state="normal"
            )

        except Exception as exc:

            self.certificate_state = "stopped"
            self.certificate_server = None

            self.certificate_status_label.config(
                text="Installation service: STOPPED",
                fg=RED
            )

            self.certificate_start_button.config(
                state="normal"
            )

            messagebox.showerror(
                "Certificate installation error",
                str(exc)
            )

    def stop_certificate_service(self):

        if self.certificate_state != "running":
            return

        self.certificate_state = "stopping"

        self.certificate_start_button.config(
            state="disabled"
        )

        self.certificate_stop_button.config(
            state="disabled"
        )

        self.certificate_status_label.config(
            text="Installation service: STOPPING",
            fg=ORANGE
        )

        threading.Thread(
            target=self.stop_certificate_worker,
            daemon=True
        ).start()

    def stop_certificate_worker(self):

        try:
            stop_certificate_install_server()

        except Exception as exc:
            print(f"Certificate service shutdown error: {exc}")

        self.root.after(
            0,
            self.certificate_service_stopped
        )

    def certificate_service_stopped(self):

        self.certificate_server = None
        self.certificate_url = None

        self.certificate_state = "stopped"

        self.certificate_status_label.config(
            text="Installation service: STOPPED",
            fg=RED
        )

        self.certificate_url_label.config(
            text="Installation address: Not running"
        )

        self.certificate_start_button.config(
            state="normal"
        )

        self.certificate_stop_button.config(
            state="disabled"
        )

        if self.close_when_stopped:
            self.finish_close()

    # -----------------------------------------------------
    # QUICK ACCESS
    # -----------------------------------------------------

    def open_path(self, path):

        path = Path(path)

        try:

            if not path.exists():

                messagebox.showwarning(
                    "Folder or file not found",
                    str(path)
                )
                return

            os.startfile(str(path))

        except Exception as exc:

            messagebox.showerror(
                "Could not open location",
                str(exc)
            )

    def open_website(self):

        if self.http_server is None:
            messagebox.showinfo(
                "Server stopped",
                "Start the server first."
            )
            return

        webbrowser.open(
            self.local_url + "/login.html",
            new=2
        )

    # -----------------------------------------------------
    # APPLICATION EXIT
    # -----------------------------------------------------

    def close_app(self):

        if self.close_when_stopped:
            return

        if self.server_state == "starting":
            self.close_when_stopped = True
            return

        self.close_when_stopped = True

        if self.server_state == "running":
            self.stop_server()
            return

        if self.certificate_state == "running":
            self.stop_certificate_service()
            return

        if self.certificate_state == "stopping":
            return

        self.finish_close()

    def finish_close(self):

        if self.server_state != "stopped":
            return

        if self.certificate_state == "running":
            self.stop_certificate_service()
            return

        if self.certificate_state != "stopped":
            return

        self.root.destroy()


# ---------------------------------------------------------
# APPLICATION ENTRY POINT
# ---------------------------------------------------------

if __name__ == "__main__":

    window = tk.Tk()

    app = HomeServerControlPanel(window)

    window.mainloop()

