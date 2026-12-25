import sqlite3
from contextlib import closing

from config import DATABASE_FILE, DATABASE_DIR


def initialize_database():
    """Initialize HomeServer V1 tables without deleting existing data."""

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DATABASE_FILE)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")

        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK (role IN (
                        'Administrator',
                        'Standard User',
                        'Read-Only User'
                    )),
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (sender_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS file_transfers (
                id TEXT PRIMARY KEY,
                owner_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                total_size INTEGER NOT NULL CHECK (total_size >= 0),
                chunk_size INTEGER NOT NULL CHECK (chunk_size > 0),
                total_chunks INTEGER NOT NULL CHECK (total_chunks >= 0),
                received_chunks TEXT NOT NULL DEFAULT '[]',
                sha256 TEXT,
                status TEXT NOT NULL DEFAULT 'uploading'
                    CHECK (status IN (
                        'uploading',
                        'verifying',
                        'completed',
                        'cancelled',
                        'failed'
                    )),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (owner_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS file_transfer_chunks (
                transfer_id TEXT NOT NULL,
                chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
                chunk_size INTEGER NOT NULL CHECK (chunk_size >= 0),
                sha256 TEXT NOT NULL,
                received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (transfer_id, chunk_index),
                FOREIGN KEY (transfer_id)
                    REFERENCES file_transfers(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_file_transfers_owner_status
            ON file_transfers(owner_id, status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_file_transfers_updated
            ON file_transfers(updated_at)
        """)


        connection.execute("""
            CREATE TABLE IF NOT EXISTS device_certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fingerprint_sha256 TEXT NOT NULL UNIQUE,
                serial_number TEXT NOT NULL UNIQUE,
                device_name TEXT NOT NULL,
                certificate_pem TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'revoked')),
                issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revoked_at TEXT,
                last_seen_at TEXT
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_device_certificates_status
            ON device_certificates(status)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS device_enrollment_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash_sha256 TEXT NOT NULL UNIQUE,
                created_by INTEGER,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (created_by)
                    REFERENCES users(id)
                    ON DELETE SET NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_device_enrollment_tokens_expiry
            ON device_enrollment_tokens(expires_at, used_at)
        """)

    print("Database initialized successfully.")
    print(f"Database location: {DATABASE_FILE}")


if __name__ == "__main__":
    initialize_database()
