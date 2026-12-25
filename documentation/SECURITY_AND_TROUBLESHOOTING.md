# HomeServer V1 — Security and Troubleshooting

## Security essentials

### Use HTTPS for normal access

Use the HTTPS address displayed by the Control Panel. The separate HTTP service on port 8080 is intended for initial root CA installation and public certificate downloads, not normal application use.

Do not train users to ignore browser certificate warnings. Install and trust the correct public root CA on each client device using the supported operating-system procedure.

### Protect the root CA private key

The root CA private key is highly sensitive. Do not copy it to client devices, include it in customer packages, or send it through chat or email. Client devices need the public root CA certificate only.

### Keep the server on a trusted network

This project is intended for local-network use. Do not forward its ports from a router to the public internet or expose it to untrusted networks without a separate security assessment.

### Protect accounts and data

Use unique accounts, strong passwords, limited administrator access, and regular backups. Protect the Windows account and `%LOCALAPPDATA%\HomeServer-V1\` directory.

## Troubleshooting

### The client cannot open the server address

1. Confirm HomeServer is running in the Control Panel.
2. Use the current IP address and port shown by the Control Panel.
3. Confirm the client and server have network connectivity.
4. Check that Windows Firewall permits the application port on the intended network profile.
5. Check the Control Panel and server logs.

Do not assume the IP address or port is permanent.

### The browser reports a certificate warning

1. Confirm the URL uses the current server IP address and port.
2. Open the certificate installation URL supplied by the administrator:

   `http://SERVER-IP:8080/install`

3. Install the correct public root CA certificate on the client.
4. Complete any platform-specific trust step.
5. Restart the browser and retry HTTPS.

Do not install a certificate received from an untrusted source.

### The certificate installation page does not load

1. Confirm the certificate-installation service is running.
2. Confirm the URL uses port `8080` and the current server IP.
3. Check whether Windows Firewall permits the installation service on the intended network.
4. Review the Control Panel log for startup or bind errors.

### The server will not start

1. Confirm another HomeServer instance is not already running.
2. Check whether the selected application port is already in use.
3. Check the Control Panel and server logs.
4. Confirm the runtime data directory is accessible.
5. Do not delete the database or certificate directory as a first troubleshooting step.

### Login or account access fails

- Check the username and password.
- Confirm the account is active.
- Ask an administrator to verify the account role and status.
- If this is a fresh data directory, check whether initial administrator setup is still required.

### File upload fails

- Check available disk space in the server's data volume.
- Check the selected file size. The current browser upload page rejects an individual file larger than 1 GiB.
- Check that the account has upload permission.
- Review server logs for storage or permission errors.

### Download or delete fails

- Confirm the selected item still exists.
- Confirm the account has the required permission.
- Check that the server's shared storage is accessible.
- Review logs for file access, path validation, or operating-system errors.

## Logs

Use the Control Panel's log shortcuts where available. The exact current log filenames should be confirmed from the running build's configuration. Preserve logs when reporting a fault; remove passwords, session cookies, private keys, and other secrets before sharing them.
