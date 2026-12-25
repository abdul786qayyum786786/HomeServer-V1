# HomeServer V6 — User Guide

## 1. Connect to HomeServer

1. Ask the server administrator for the current HTTPS address.
2. Connect your device to the same local network as the HomeServer PC, or to a network that can route to it.
3. Open the supplied address in a modern browser. The address normally resembles:

   `https://SERVER-IP:PORT`

4. If the browser reports that the connection is not trusted, follow the administrator's root CA installation instructions in the HTTPS section below. Do not bypass certificate warnings as a routine workaround.

The server chooses an available port from its configured range (currently documented in the Control Panel as 8000–8050). The actual address and port shown by the running Control Panel are authoritative; do not assume a particular port or IP address.

## 2. First-time administrator setup

On a fresh installation with no active administrator, the server directs an unauthenticated browser to the setup page.

1. Open the server address.
2. Complete the initial administrator setup page.
3. Keep the administrator credentials private.
4. Sign in and use the administrator dashboard.

The exact setup fields and password policy should be taken from the live setup page. Do not reuse a weak or shared password.

## 3. Sign in

1. Open the server address.
2. Enter your account credentials on the login page.
3. After successful sign-in, use only the services and actions permitted for your account.

If you are redirected to the login page, your session may have expired or may no longer be valid. Sign in again.

## 4. User Management (administrators)

The User Management page is intended for account administration.

Administrators can:
- Create an account using a username and initial password.
- Assign either `Standard User` or `Administrator`.
- Review existing accounts.
- Manage account status and account records using the controls available on the page.

The current page source specifies usernames of 1–80 characters without spaces and initial passwords of at least 8 characters. Follow the live form's validation messages if they differ.

Grant Administrator access only to people who genuinely need it. Share initial credentials through a secure channel and ask users to change them if the application provides that option.

## 5. Text Chat

1. Sign in.
2. Open Text Chat from the dashboard or service navigation.
3. Read the conversation and use the message box to send a message.
4. Keep messages appropriate for everyone who has access to the server.

The server code excerpt shows a bounded in-memory message collection as well as a database-backed chat write path. Do not assume that every message is retained permanently unless the current UI and database behavior have been verified.

## 6. Notepad

1. Sign in.
2. Open Notepad.
3. Create or edit notes using the available interface.
4. Use the application's save controls and confirm that changes remain after reloading.

The Notepad integration is served through the FastAPI application. Exact synchronization, sharing, and retention behavior should be confirmed from the current Notepad interface before relying on it for important records.

## 7. Games

1. Sign in.
2. Open Games from the dashboard.
3. Select an available game and follow its on-screen instructions.

Available games and any multiplayer behavior depend on the current build. Do not assume that every game supports simultaneous remote players.

## 8. File Transfer

1. Sign in.
2. Open File Transfer.
3. Use the upload controls to select files or folders.
4. Select items to download or delete.
5. Confirm the selected items carefully before deleting.

The current browser page checks that an individual upload does not exceed 1 GiB. The server-side transfer module contains additional large-transfer and chunking logic, but the currently exposed browser workflow must be tested before claiming larger upload support.

Treat the shared folder as shared data: upload only files you intend to make available to authorized server users. Deletion may be permanent or may depend on the server's configured deletion behavior; keep an independent backup of important files.

## 9. Sign out and close

Use the application's sign-out control when finished, especially on shared devices. Closing the browser does not necessarily stop the HomeServer service; the administrator controls the server from the Windows Control Panel.
