# HomeServer V1 — Documentation Verification Status

Documentation date: 2026-12-25

This file separates recorded tests from assumptions that still need direct confirmation.

## Recorded as working in source mode

The project owner reported successful source-mode operation and testing of:

- HomeServer startup.
- HTTPS login page access from Windows and Android browsers after CA installation.
- User Management.
- Text Chat.
- Notepad.
- Games.
- File Transfer upload and download.
- File Transfer deletion after installing the `send2trash` dependency.

The database was observed at:

`%LOCALAPPDATA%\HomeServer-V1\database\homeserver.db`

## Packaged application

A previous PyInstaller one-file build completed successfully. Build completion alone is not runtime acceptance.

The current project build script has been changed to place the EXE, PyInstaller working files, and specification under `SourceCode\BuildOutput`. The new output must be launched and tested before it replaces the prior packaged application.

## Recorded network and certificate details

- Main application uses HTTPS.
- The Control Panel reports an automatic application-port range of 8000–8050.
- Certificate installation service uses HTTP port 8080.
- The installation route is `/install`.
- Windows and Android browser access was reported working after certificate installation.
- iOS installation and trust were not verified on an iOS device.

## Important file-transfer limit

The current browser `FileTransfer.html` checks each selected file and skips uploads larger than 1 GiB.

The backend `files\transfer_service.py` contains:
- `MAX_TRANSFER_SIZE = 1024 ** 4` (1 TiB).
- `CHUNK_SIZE = 8 * 1024 * 1024` (8 MiB).
- Persistent transfer metadata and partial-file handling.

These facts do not prove that the current browser upload endpoint exposes the backend's full 1 TiB resumable-transfer capability. Public documentation therefore states the currently visible 1 GiB browser limit and does not promise 1 TiB end-user uploads.

## Items requiring source/runtime confirmation before publishing as final product documentation

- Exact current database schema and backup/restore procedure.
- Exact session lifetime and password hashing parameters.
- Full permission matrix for Standard User and Administrator.
- Whether Chat and Notepad data are persistent, and their retention behavior.
- Exact Games list and multiplayer behavior.
- Final packaged EXE acceptance on the renamed project path.
- Exact log filenames and rotation policy.
- iOS certificate installation and trust.
- Whether the 1 TiB chunked transfer service is connected to the live browser workflow.

## Release documentation rule

Update this file whenever an item above is verified. Do not turn an untested capability into a product promise.
