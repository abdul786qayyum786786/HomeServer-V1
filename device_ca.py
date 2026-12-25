"""Create and manage the HomeServer V1 device issuing CA using Windows DPAPI."""

import ctypes
import os
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from config import DATA_DIR


CA_DIR = DATA_DIR / "security"
CA_KEY_FILE = CA_DIR / "device_ca_private_key.dpapi"
CA_CERT_FILE = CA_DIR / "device_ca_certificate.pem"

DPAPI_UI_FORBIDDEN = 0x01


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _dpapi_transform(data, protect):
    """Protect or unprotect bytes using Windows DPAPI for the current user."""

    if os.name != "nt":
        raise OSError("Device CA private-key protection requires Windows DPAPI.")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    input_buffer = ctypes.create_string_buffer(data)
    input_blob = DATA_BLOB(
        len(data),
        ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    output_blob = DATA_BLOB()

    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            ctypes.POINTER(DATA_BLOB),
            wintypes.LPCWSTR,
            ctypes.POINTER(DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DATA_BLOB),
        ]
        function.restype = wintypes.BOOL

        success = function(
            ctypes.byref(input_blob),
            "HomeServer V6 Device CA",
            None,
            None,
            None,
            DPAPI_UI_FORBIDDEN,
            ctypes.byref(output_blob),
        )
    else:
        function = crypt32.CryptUnprotectData
        description = wintypes.LPWSTR()
        function.argtypes = [
            ctypes.POINTER(DATA_BLOB),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DATA_BLOB),
        ]
        function.restype = wintypes.BOOL

        success = function(
            ctypes.byref(input_blob),
            ctypes.byref(description),
            None,
            None,
            None,
            DPAPI_UI_FORBIDDEN,
            ctypes.byref(output_blob),
        )

    if not success:
        error = ctypes.get_last_error()
        raise ctypes.WinError(error)

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        kernel32.LocalFree(output_blob.pbData)


def _create_ca():
    """Create a self-signed P-256 device issuing CA."""

    private_key = ec.generate_private_key(ec.SECP256R1())

    subject = x509.Name([
        x509.NameAttribute(
            NameOID.COMMON_NAME,
            "HomeServer V6 Device Issuing CA",
        ),
        x509.NameAttribute(
            NameOID.ORGANIZATION_NAME,
            "HomeServer V6",
        ),
    ])

    now = datetime.now(timezone.utc)

    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=0),
            critical=True,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(
                private_key.public_key()
            ),
            critical=False,
        )
        .sign(private_key, hashes.SHA256())
    )

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    protected_key = _dpapi_transform(private_pem, protect=True)

    CA_DIR.mkdir(parents=True, exist_ok=True)

    key_temp = CA_KEY_FILE.with_suffix(".tmp")
    cert_temp = CA_CERT_FILE.with_suffix(".tmp")

    try:
        with key_temp.open("xb") as file:
            file.write(protected_key)

        with cert_temp.open("xb") as file:
            file.write(
                certificate.public_bytes(serialization.Encoding.PEM)
            )

        os.replace(key_temp, CA_KEY_FILE)
        os.replace(cert_temp, CA_CERT_FILE)

    finally:
        key_temp.unlink(missing_ok=True)
        cert_temp.unlink(missing_ok=True)

    return private_key, certificate


def load_device_ca():
    """Load the existing device CA and verify its certificate/key match."""

    if not CA_KEY_FILE.is_file() or not CA_CERT_FILE.is_file():
        raise FileNotFoundError(
            "Device CA is incomplete. Refusing to generate a replacement."
        )

    protected_key = CA_KEY_FILE.read_bytes()
    private_pem = _dpapi_transform(protected_key, protect=False)

    private_key = serialization.load_pem_private_key(
        private_pem,
        password=None,
    )

    certificate = x509.load_pem_x509_certificate(
        CA_CERT_FILE.read_bytes()
    )

    private_public = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    certificate_public = certificate.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    if private_public != certificate_public:
        raise RuntimeError("Device CA private key does not match its certificate.")

    constraints = certificate.extensions.get_extension_for_class(
        x509.BasicConstraints
    ).value

    if not constraints.ca or constraints.path_length != 0:
        raise RuntimeError("Device CA certificate has invalid CA constraints.")

    return private_key, certificate


def initialize_device_ca():
    """Create the device CA once, or load and validate the existing CA."""

    key_exists = CA_KEY_FILE.exists()
    cert_exists = CA_CERT_FILE.exists()

    if key_exists != cert_exists:
        raise RuntimeError(
            "Device CA files are incomplete. Refusing automatic replacement."
        )

    if key_exists:
        return load_device_ca()

    return _create_ca()


if __name__ == "__main__":
    private_key, certificate = initialize_device_ca()

    print("Device CA initialized and verified.")
    print(f"Certificate: {CA_CERT_FILE}")
    print(f"Protected private key: {CA_KEY_FILE}")
    print(f"Subject: {certificate.subject.rfc4514_string()}")
    print(f"Serial: {certificate.serial_number}")
    print(f"Private key type: {type(private_key).__name__}")
    print("Private key protection: Windows DPAPI (CurrentUser)")
