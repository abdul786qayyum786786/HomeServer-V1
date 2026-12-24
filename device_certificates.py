"""Issue, register, authorize, and revoke HomeServer V6 device certificates."""

import hashlib
from contextlib import closing
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from config import DATABASE_FILE
from device_ca import initialize_device_ca


CERTIFICATE_VALIDITY_DAYS = 365
MAX_DEVICE_NAME_LENGTH = 128


def _validate_device_name(device_name):
    """Validate a user-visible device name."""

    if not isinstance(device_name, str):
        raise ValueError("Device name must be text.")

    device_name = device_name.strip()

    if not device_name or len(device_name) > MAX_DEVICE_NAME_LENGTH:
        raise ValueError("Device name must contain 1 to 128 characters.")

    if any(ord(character) < 32 or ord(character) == 127 for character in device_name):
        raise ValueError("Device name contains unsupported control characters.")

    return device_name


def _validate_csr(csr):
    """Verify the CSR signature and enforce supported public-key strength."""

    if not csr.is_signature_valid:
        raise ValueError("CSR signature verification failed.")

    public_key = csr.public_key()

    if isinstance(public_key, rsa.RSAPublicKey):
        if public_key.key_size < 2048:
            raise ValueError("RSA device keys must be at least 2048 bits.")

    elif isinstance(public_key, ec.EllipticCurvePublicKey):
        if public_key.curve.name not in ("secp256r1", "secp384r1"):
            raise ValueError("Only P-256 and P-384 device keys are supported.")

    else:
        raise ValueError("Unsupported device public-key type.")


def issue_device_certificate(csr_pem, device_name, enrollment_token):
    """Issue and register a device certificate using one valid enrollment token."""

    device_name = _validate_device_name(device_name)

    if not isinstance(enrollment_token, str) or not enrollment_token:
        raise ValueError("A valid enrollment token is required.")

    if isinstance(csr_pem, str):
        csr_pem = csr_pem.encode("utf-8")

    if not isinstance(csr_pem, bytes) or len(csr_pem) > 65536:
        raise ValueError("CSR must be valid PEM data no larger than 64 KiB.")

    try:
        csr = x509.load_pem_x509_csr(csr_pem)
    except ValueError as exc:
        raise ValueError("Invalid PEM certificate signing request.") from exc

    _validate_csr(csr)

    ca_private_key, ca_certificate = initialize_device_ca()

    device_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "HomeServer V6"),
        x509.NameAttribute(NameOID.COMMON_NAME, device_name),
        x509.NameAttribute(NameOID.SERIAL_NUMBER, device_id),
    ])

    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_certificate.subject)
        .public_key(csr.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=CERTIFICATE_VALIDITY_DAYS))
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None),
            critical=True,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]),
            critical=False,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(csr.public_key()),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(
                ca_private_key.public_key()
            ),
            critical=False,
        )
        .sign(ca_private_key, hashes.SHA256())
    )

    certificate_pem = certificate.public_bytes(
        serialization.Encoding.PEM
    ).decode("ascii")

    fingerprint = certificate.fingerprint(hashes.SHA256()).hex()
    serial_number = format(certificate.serial_number, "x")

    token_hash = hashlib.sha256(
        enrollment_token.encode("utf-8")
    ).hexdigest()

    with closing(sqlite3.connect(DATABASE_FILE, timeout=10)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")

        cursor = connection.execute(
            """
            UPDATE device_enrollment_tokens
            SET used_at = ?
            WHERE token_hash_sha256 = ?
              AND used_at IS NULL
              AND expires_at > ?
            """,
            (now.isoformat(), token_hash, now.isoformat()),
        )

        if cursor.rowcount != 1:
            raise ValueError("Enrollment token is invalid, expired, or already used.")

        connection.execute(
            """
            INSERT INTO device_certificates (
                fingerprint_sha256,
                serial_number,
                device_name,
                certificate_pem,
                status
            )
            VALUES (?, ?, ?, ?, 'active')
            """,
            (
                fingerprint,
                serial_number,
                device_name,
                certificate_pem,
            ),
        )

    return {
        "device_id": device_id,
        "device_name": device_name,
        "certificate_pem": certificate_pem,
        "fingerprint_sha256": fingerprint,
        "serial_number": serial_number,
        "expires_at": certificate.not_valid_after_utc.isoformat(),
    }


def is_device_certificate_authorized(certificate_der):
    """Validate certificate properties and require active database registration."""

    if not isinstance(certificate_der, bytes) or not certificate_der:
        return False

    try:
        certificate = x509.load_der_x509_certificate(certificate_der)

        now = datetime.now(timezone.utc)

        if now < certificate.not_valid_before_utc:
            return False

        if now >= certificate.not_valid_after_utc:
            return False

        constraints = certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value

        if constraints.ca:
            return False

        usage = certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        ).value

        if ExtendedKeyUsageOID.CLIENT_AUTH not in usage:
            return False

        fingerprint_hex = certificate.fingerprint(hashes.SHA256()).hex()

        with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
            row = connection.execute(
                """
                SELECT id
                FROM device_certificates
                WHERE fingerprint_sha256 = ?
                  AND status = 'active'
                """,
                (fingerprint_hex,),
            ).fetchone()

        return row is not None

    except (ValueError, TypeError, x509.ExtensionNotFound):
        return False


def record_device_activity(certificate_der):
    """Update last-seen time for an active registered device."""

    if not certificate_der:
        return False

    digest = hashes.Hash(hashes.SHA256())
    digest.update(certificate_der)
    fingerprint = digest.finalize().hex()

    with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE device_certificates
            SET last_seen_at = CURRENT_TIMESTAMP
            WHERE fingerprint_sha256 = ?
              AND status = 'active'
            """,
            (fingerprint,),
        )

    return cursor.rowcount == 1


def revoke_device_certificate(fingerprint_sha256):
    """Revoke a registered device certificate by its SHA-256 fingerprint."""

    if not isinstance(fingerprint_sha256, str):
        raise ValueError("Certificate fingerprint must be text.")

    fingerprint = fingerprint_sha256.strip().lower()

    if len(fingerprint) != 64 or any(
        character not in "0123456789abcdef" for character in fingerprint
    ):
        raise ValueError("Invalid SHA-256 certificate fingerprint.")

    with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE device_certificates
            SET status = 'revoked',
                revoked_at = CURRENT_TIMESTAMP
            WHERE fingerprint_sha256 = ?
              AND status = 'active'
            """,
            (fingerprint,),
        )

    return cursor.rowcount == 1


def create_enrollment_token(created_by, lifetime_minutes=10):
    """Create a random, single-use enrollment token and store only its hash."""

    if not isinstance(lifetime_minutes, int) or isinstance(lifetime_minutes, bool):
        raise ValueError("Token lifetime must be an integer.")

    if not 1 <= lifetime_minutes <= 30:
        raise ValueError("Token lifetime must be between 1 and 30 minutes.")

    if not isinstance(created_by, int) or isinstance(created_by, bool):
        raise ValueError("An authenticated administrator ID is required.")

    with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
        administrator = connection.execute(
            """
            SELECT id
            FROM users
            WHERE id = ?
              AND role = 'Administrator'
              AND is_active = 1
            """,
            (created_by,),
        ).fetchone()

    if administrator is None:
        raise ValueError("Only an active administrator can create enrollment tokens.")

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    now = datetime.now(timezone.utc)
    expires_at = (
        now + timedelta(minutes=lifetime_minutes)
    ).isoformat()

    with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
        connection.execute(
            """
            INSERT INTO device_enrollment_tokens (
                token_hash_sha256,
                created_by,
                expires_at
            )
            VALUES (?, ?, ?)
            """,
            (token_hash, created_by, expires_at),
        )

    return {
        "token": token,
        "expires_at": expires_at,
    }


def consume_enrollment_token(token):
    """Atomically validate and consume an enrollment token exactly once."""

    if not isinstance(token, str) or not token or len(token) > 256:
        return False

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    with closing(sqlite3.connect(DATABASE_FILE, timeout=10)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")

        cursor = connection.execute(
            """
            UPDATE device_enrollment_tokens
            SET used_at = ?
            WHERE token_hash_sha256 = ?
              AND used_at IS NULL
              AND expires_at > ?
            """,
            (now, token_hash, now),
        )

        return cursor.rowcount == 1


if __name__ == "__main__":
    ca_key, ca_certificate = initialize_device_ca()
    print("Device certificate manager loaded.")
    print("CA subject:", ca_certificate.subject.rfc4514_string())
    print("CA key type:", type(ca_key).__name__)
    print("Certificate validity:", CERTIFICATE_VALIDITY_DAYS, "days")
