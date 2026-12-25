# HomeServer V6

HomeServer V6 is a Windows-hosted, local-network server with a browser-based interface. Devices on the same reachable network can open the server in a web browser and use the enabled services.

This documentation describes the project based on the available HomeServer V6 source excerpts and the reported PC1/PC2 acceptance work. Where a behavior has not been confirmed from the current source or runtime, it is identified as a verification item rather than presented as a guarantee.

## Main capabilities

- HTTPS web access from another device on the local network.
- Initial administrator setup and authenticated user accounts.
- Administrator user management with Standard User and Administrator roles.
- Text Chat.
- Notepad.
- Games.
- Shared File Transfer, including upload, download, and deletion.
- A Windows Control Panel for server and certificate-installation service management.
- A separate HTTP page for downloading/installing the server's public root CA certificate.

## Documentation

- [User Guide](USER_GUIDE.md)
- [Administrator Guide](ADMIN_GUIDE.md)
- [Installation and Build Guide](INSTALLATION_AND_BUILD.md)
- [Security and Troubleshooting](SECURITY_AND_TROUBLESHOOTING.md)
- [Verification Status and Known Limits](VERIFICATION_STATUS.md)

## Important

HomeServer V6 is a local-network application. It is not documented here as an internet-facing public hosting service. Do not expose its ports to the public internet unless a separate security review and deployment design explicitly approve that use.

The current browser File Transfer page has a 1 GiB per-file upload check. Although the backend transfer service contains a 1 TiB transfer-size constant and chunked/resumable transfer logic, that backend capability must not be advertised as a 1 TiB end-user upload feature until the current UI/API path is verified end-to-end.
