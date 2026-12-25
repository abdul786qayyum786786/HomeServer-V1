# HomeServer V6 — Installation and Build Guide

## 1. Current source layout

The current project root is:

`D:\Projects\CompletedSoftwareProjects\PortableServer\HomeServer-V6`

The source directory is:

`D:\Projects\CompletedSoftwareProjects\PortableServer\HomeServer-V6\SourceCode`

Important source files and directories include:

- `server_fastapi.py` — FastAPI application and server startup.
- `control_panel.py` — Windows Control Panel.
- `config.py` — application paths and configuration.
- `auth\` — login and session logic.
- `users\` — account and role logic.
- `database\` — database schema and initialization.
- `files\` — shared-file operations, storage, and transfer services.
- `integrations\` — integrations such as the Notepad adapter.
- `HTTPS-Certificate-Manager\` — HTTPS and root CA installation support.
- `web\` — browser interface pages and static assets.
- `requirements.txt` — Python dependencies.
- `build_control_panel.bat` — PyInstaller build script.

## 2. Source-mode prerequisites

The recorded development environment used Windows 11 and Python 3.14.8 in a project virtual environment.

From the `SourceCode` directory, install dependencies with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the source-mode server or Control Panel using the project's intended entry point. For normal operation, prefer the Control Panel rather than starting duplicate server processes.

## 3. Build the Control Panel EXE

The build script is:

`SourceCode\build_control_panel.bat`

The current intended build output layout is:

```text
SourceCode\
└── BuildOutput\
    ├── dist\
    │   └── HomeServer_ControlPanel.exe
    ├── build\
    │   └── HomeServer_ControlPanel\
    └── specs\
        └── HomeServer_ControlPanel.spec
```

From PowerShell:

```powershell
cd "D:\Projects\CompletedSoftwareProjects\PortableServer\HomeServer-V6\SourceCode"
.\build_control_panel.bat
```

The script checks required Python packages, expected project files, and application imports before invoking PyInstaller.

A successful PyInstaller build proves that packaging completed. It does not prove that the packaged application starts correctly or that all bundled resources work at runtime.

## 4. Post-build acceptance

After a successful build:

1. Confirm `BuildOutput\dist\HomeServer_ControlPanel.exe` exists.
2. Launch that exact EXE.
3. Confirm the Control Panel opens.
4. Start HomeServer and confirm the displayed HTTPS address is reachable locally.
5. Start the certificate-installation service and confirm the installation page loads from another device.
6. Stop and restart the server from the Control Panel.
7. From a second device, test login and each enabled service: User Management, Text Chat, Notepad, Games, and File Transfer upload, download, and delete.
8. Confirm the browser has no certificate warning after the client certificate installation/trust procedure.

Do not distribute the build until these checks pass.

## 5. Runtime data is separate from the EXE

The persistent data directory is:

`%LOCALAPPDATA%\HomeServer-V6\`

Rebuilding the EXE should not be treated as a backup operation. Preserve the runtime data directory and keep the source and rollback copies until the new packaged build has passed acceptance.

## 6. Build artifacts versus customer files

- `BuildOutput\build\` contains PyInstaller working files.
- `BuildOutput\specs\` contains the PyInstaller specification.
- `BuildOutput\dist\` contains the resulting EXE.

Only the intended deliverable should be distributed. Do not distribute development virtual environments, source backups, rollback quarantine, databases, private keys, or personal runtime data.
