
import base64
import hashlib
import ipaddress
import plistlib
import shutil
import socket
import subprocess
import uuid
import os

from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

class HTTPSCertificateManager:

    def __init__(self, manager_dir=None):

        self.base_dir = (
            Path(manager_dir).resolve()
            if manager_dir
            else Path(__file__).parent.parent.resolve()
        )

        self.ca_dir = (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "HTTPS-Certificate-Manager"
            / "ca"
        )

        self.ca_file = self.ca_dir / "rootCA.pem"

    def get_caroot(self):

        result = subprocess.run(
            ["mkcert", "-CAROOT"],
            capture_output=True,
            text=True,
            check=True
        )

        return Path(result.stdout.strip())

    def initialize_root_ca(self):

        self.ca_dir.mkdir(parents=True, exist_ok=True)

        caroot = self.get_caroot()

        signing_ca = caroot / "rootCA.pem"
        signing_key = caroot / "rootCA-key.pem"

        # Initialize the computer's CA if it does not exist
        if not signing_ca.exists() or not signing_key.exists():

            print("Initializing computer Root CA...")

            subprocess.run(
                ["mkcert", "-install"],
                check=True
            )

            caroot = self.get_caroot()

            signing_ca = caroot / "rootCA.pem"
            signing_key = caroot / "rootCA-key.pem"

        if not signing_ca.exists() or not signing_key.exists():
            raise FileNotFoundError(
                "Root CA initialization failed."
            )

        # Copy the public Root CA only if it does not exist.
        # Never silently replace an existing Root CA.
        if not self.ca_file.exists():

            shutil.copy2(signing_ca, self.ca_file)

        elif self.ca_file.read_bytes() != signing_ca.read_bytes():

            raise RuntimeError(
                "Root CA mismatch. Existing Root CA was not replaced. "
                "Manual review is required."
            )

        # Prepare client installation files
        self.prepare_client_certificates()

        self.verify_root_ca()

        print("Computer Root CA initialized successfully.")

        return True

    def prepare_client_certificates(self):

        pem_data = self.ca_file.read_bytes()

        certificate_data = base64.b64decode(
            pem_data
            .replace(b"-----BEGIN CERTIFICATE-----", b"")
            .replace(b"-----END CERTIFICATE-----", b"")
            .replace(b"\n", b"")
            .replace(b"\r", b"")
        )

        # Windows and Android
        (self.ca_dir / "rootCA.cer").write_bytes(certificate_data)
        (self.ca_dir / "rootCA.crt").write_bytes(certificate_data)

        # iPhone and iPad
        profile = {
            "PayloadContent": [
                {
                    "PayloadType": "com.apple.security.root",
                    "PayloadVersion": 1,
                    "PayloadIdentifier": "local.httpsmanager.rootca",
                    "PayloadUUID": str(uuid.uuid4()),
                    "PayloadDisplayName": "Trusted Root CA",
                    "PayloadContent": certificate_data,
                }
            ],
            "PayloadType": "Configuration",
            "PayloadVersion": 1,
            "PayloadIdentifier": "local.httpsmanager.profile",
            "PayloadUUID": str(uuid.uuid4()),
            "PayloadDisplayName": "HTTPS Root CA",
        }

        (self.ca_dir / "rootCA.mobileconfig").write_bytes(
            plistlib.dumps(profile)
        )

    def verify_root_ca(self):

        if not self.ca_file.exists():
            raise FileNotFoundError(
                "Manager Root CA certificate not found."
            )

        signing_ca = self.get_caroot() / "rootCA.pem"

        if not signing_ca.exists():
            raise FileNotFoundError(
                "Computer signing Root CA not found."
            )

        manager_hash = hashlib.sha256(
            self.ca_file.read_bytes()
        ).hexdigest()

        signing_hash = hashlib.sha256(
            signing_ca.read_bytes()
        ).hexdigest()

        if manager_hash != signing_hash:
            raise RuntimeError(
                "Root CA mismatch. Certificate generation stopped."
            )

        return True



    def verify_server_certificate(self, cert_file, key_file, expected_names=None):

        try:
            cert = x509.load_pem_x509_certificate(
                Path(cert_file).read_bytes()
            )

            private_key = serialization.load_pem_private_key(
                Path(key_file).read_bytes(),
                password=None
            )

            ca = x509.load_pem_x509_certificate(
                self.ca_file.read_bytes()
            )

            # Check certificate and private key match
            cert_public = cert.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo
            )

            key_public = private_key.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo
            )

            if cert_public != key_public:
                return False

            # Check issuing Root CA
            if cert.issuer != ca.subject:
                return False

            # Verify certificate signature
            ca.public_key().verify(
                cert.signature,
                cert.tbs_certificate_bytes,
                padding.PKCS1v15(),
                cert.signature_hash_algorithm
            )

            # Check certificate validity
            now = datetime.now(timezone.utc)

            if cert.not_valid_before_utc > now:
                return False

            if cert.not_valid_after_utc <= now + timedelta(days=30):
                return False

            # Check requested DNS names and IP addresses
            if expected_names:
                san = cert.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                ).value

                for name in expected_names:
                    try:
                        ip = ipaddress.ip_address(name)

                        if ip not in san.get_values_for_type(x509.IPAddress):
                            return False

                    except ValueError:
                        dns_names = san.get_values_for_type(x509.DNSName)

                        if name.lower() not in [
                            dns.lower() for dns in dns_names
                        ]:
                            return False

            return True

        except Exception:
            return False


    def get_local_ipv4(self):

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        try:
            sock.connect(("192.0.2.1", 80))
            return sock.getsockname()[0]
        finally:
            sock.close()


    def create_certificate(
    self,
    server_name,
    names=None,
    output_dir=None
    ):

        if not server_name:
            raise ValueError("Server name is required.")

        self.initialize_root_ca()
        self.verify_root_ca()

        output_dir = (
            Path(output_dir).resolve()
            if output_dir
            else self.base_dir.parent / server_name / "certs"
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        cert_file = output_dir / "cert.pem"
        key_file = output_dir / "key.pem"

        if names is None:
            names = [
                self.get_local_ipv4(),
                "localhost",
                "127.0.0.1",
            ]

        if (
            cert_file.exists()
            and key_file.exists()
            and self.verify_server_certificate(
                cert_file, key_file, names
            )
        ):
            print(f"Existing certificate reused: {server_name}")
            print(f"Certificate: {cert_file}")
            return cert_file, key_file

        temp_cert = output_dir / "cert-new.pem"
        temp_key = output_dir / "key-new.pem"

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

        backup_cert = output_dir / f"cert-backup-{timestamp}.pem"
        backup_key = output_dir / f"key-backup-{timestamp}.pem"

        cert_backed_up = False
        key_backed_up = False
        cert_installed = False
        key_installed = False

        try:
            command = [
                "mkcert",
                "-cert-file", str(temp_cert),
                "-key-file", str(temp_key),
                *names,
            ]

            subprocess.run(command, check=True)

            if not self.verify_server_certificate(
                temp_cert, temp_key, names
            ):
                raise RuntimeError(
                    "New server certificate failed verification."
                )

            try:
                if cert_file.exists():
                    os.replace(cert_file, backup_cert)
                    cert_backed_up = True

                if key_file.exists():
                    os.replace(key_file, backup_key)
                    key_backed_up = True

                os.replace(temp_cert, cert_file)
                cert_installed = True

                os.replace(temp_key, key_file)
                key_installed = True

            except Exception:
                # Remove only newly installed replacement files.
                if cert_installed:
                    cert_file.unlink(missing_ok=True)

                if key_installed:
                    key_file.unlink(missing_ok=True)

                # Restore original files.
                if cert_backed_up:
                    os.replace(backup_cert, cert_file)

                if key_backed_up:
                    os.replace(backup_key, key_file)

                raise

            print(f"New certificate created: {server_name}")
            print(f"Certificate: {cert_file}")
            print(f"Private key: {key_file}")

            return cert_file, key_file

        finally:
            temp_cert.unlink(missing_ok=True)
            temp_key.unlink(missing_ok=True)

