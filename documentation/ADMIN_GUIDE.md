# HomeServer V1 — Administrator Guide

## 1. Control Panel

The Windows application is named `HomeServer_ControlPanel.exe`. It provides controls for the HomeServer service and the separate certificate-installation service.

Use the Control Panel to:
- Start the HomeServer service.
- Stop the HomeServer service.
- Start or stop the certificate-installation service.
- View the current server address and service status.
- Open the application log, log folder, data folder, and certificate folder where those shortcuts are available.

Do not start a second copy of the server while another instance is already listening on its port.

## 2. Network access

HomeServer binds for network access and selects an available application port from the configured range. The Control Panel displays the current address. The address can change when the host receives a different LAN IP address or selects a different available port.

For another device to connect:
- Both devices must have network connectivity to each other.
- The host firewall must permit the HomeServer application port on the intended network profile.
- The client must use the current IP address and port displayed by the Control Panel.

Do not disable Windows Firewall globally. Do not change a network profile from Public to Private solely to make the application work without understanding the network's trust level.

## 3. Certificate installation service

The certificate-installation service uses HTTP on port `8080` to serve the installation page and public CA downloads. Its URL has this form:

`http://SERVER-IP:8080/install`

This HTTP endpoint is for initial certificate setup only. Normal application access uses HTTPS on the application port.

On each client device:
1. Open the installation URL supplied by the administrator.
2. Follow the platform-specific instructions shown on the page.
3. Install the public root CA certificate using the operating system's certificate settings.
4. Where the operating system requires it, explicitly enable full trust for the installed root certificate.
5. Close and reopen the browser, then test the HTTPS server address.

The exact steps vary by Windows, Android, and iOS versions. iOS device installation and trust have not been confirmed in the recorded acceptance work.

Never distribute the CA private key. The installation page should expose only the public CA certificate and installation instructions.

## 4. Persistent data and logs

The application stores persistent runtime data under the current Windows user's local application-data directory:

`%LOCALAPPDATA%\HomeServer-V1\`

The verified database location is:

`%LOCALAPPDATA%\HomeServer-V1\database\homeserver.db`

The Control Panel provides shortcuts to the data and log locations. Use those shortcuts or inspect the current `config.py` before assuming the names of additional files or folders.

Back up the complete HomeServer-V1 runtime data directory while the server is stopped. Protect backups because they may contain account records, notes, chat data, certificates, and shared files.

## 5. Account administration

- Keep at least one active administrator account.
- Create individual accounts instead of sharing one login.
- Grant Administrator only when required.
- Disable or remove accounts when access is no longer appropriate.
- Protect the administrator password and the Windows account that owns the server data.

## 6. Routine maintenance

- Keep a separate backup of the runtime data directory.
- Confirm that the server starts and stops cleanly after application updates.
- Test HTTPS from at least one other device after certificate or network changes.
- Review logs when a service fails to start.
- Do not delete the runtime database, certificate material, or shared files as a troubleshooting shortcut.
