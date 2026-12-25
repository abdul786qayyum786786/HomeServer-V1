"""Persistent, resumable large-file upload service for HomeServer V1."""

import hashlib
import os
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager

from config import DATABASE_FILE, DATA_DIR
from files.operations import validate_relative_path
from files.storage import get_shared_folder, get_safe_file_path


MAX_TRANSFER_SIZE = 1024 ** 4
CHUNK_SIZE = 8 * 1024 * 1024
TRANSFER_DIR = DATA_DIR / "transfers"

_locks = {}
_locks_guard = threading.Lock()


class TransferError(Exception):
    """Base error for transfer operations."""


class TransferNotFound(TransferError):
    """Transfer does not exist or does not belong to the user."""


class TransferConflict(TransferError):
    """Transfer state or chunk conflicts with the requested operation."""


@contextmanager
def _connection():
    """Open, commit or roll back, and always close a database connection."""
    connection = sqlite3.connect(DATABASE_FILE, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _validate_transfer_id(transfer_id):
    if not isinstance(transfer_id, str) or not re.fullmatch(
        r"[0-9a-f]{32}", transfer_id
    ):
        raise ValueError("Invalid transfer ID.")


def _validate_owner_id(owner_id):
    if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
        raise ValueError("Invalid transfer owner.")


def _lock_for(transfer_id):
    _validate_transfer_id(transfer_id)

    with _locks_guard:
        return _locks.setdefault(transfer_id, threading.RLock())


def _get_owned_transfer(connection, transfer_id, owner_id):
    row = connection.execute(
        """
        SELECT *
        FROM file_transfers
        WHERE id = ? AND owner_id = ?
        """,
        (transfer_id, owner_id),
    ).fetchone()

    if row is None:
        raise TransferNotFound("Transfer not found.")

    return row


def _part_path(transfer_id):
    return TRANSFER_DIR / (transfer_id + ".part")


def _is_linked(path):
    return path.is_symlink() or (
        hasattr(path, "is_junction") and path.is_junction()
    )


def _validate_sha256(value):
    if value is None:
        return None

    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in value)
    ):
        raise ValueError("Invalid SHA-256 value.")

    return value.lower()


def _ensure_storage():
    TRANSFER_DIR.mkdir(parents=True, exist_ok=True)

    if _is_linked(TRANSFER_DIR) or not TRANSFER_DIR.is_dir():
        raise TransferError("Transfer storage cannot be a linked directory.")


def create_transfer(owner_id, filename, total_size, expected_sha256=None):
    """Create persistent metadata and an empty partial upload file."""
    _validate_owner_id(owner_id)

    if isinstance(total_size, bool) or not isinstance(total_size, int):
        raise ValueError("Invalid file size.")

    if total_size < 0 or total_size > MAX_TRANSFER_SIZE:
        raise ValueError("File size must be between 0 and 1 TiB.")

    filename = validate_relative_path(filename)
    expected_sha256 = _validate_sha256(expected_sha256)

    _ensure_storage()

    transfer_id = uuid.uuid4().hex
    total_chunks = (total_size + CHUNK_SIZE - 1) // CHUNK_SIZE
    part_path = _part_path(transfer_id)

    try:
        with _connection() as connection:
            user = connection.execute(
                "SELECT id FROM users WHERE id = ? AND is_active = 1",
                (owner_id,),
            ).fetchone()

            if user is None:
                raise TransferError("Transfer owner is not an active user.")

            with part_path.open("xb"):
                pass

            connection.execute(
                """
                INSERT INTO file_transfers (
                    id, owner_id, filename, total_size,
                    chunk_size, total_chunks, sha256, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'uploading')
                """,
                (
                    transfer_id,
                    owner_id,
                    filename,
                    total_size,
                    CHUNK_SIZE,
                    total_chunks,
                    expected_sha256,
                ),
            )
    except Exception:
        part_path.unlink(missing_ok=True)
        raise

    return get_transfer_status(transfer_id, owner_id)


def get_transfer_status(transfer_id, owner_id):
    """Return transfer progress without exposing another user's transfer."""
    _validate_transfer_id(transfer_id)
    _validate_owner_id(owner_id)

    with _connection() as connection:
        transfer = _get_owned_transfer(connection, transfer_id, owner_id)

        chunk_rows = connection.execute(
            """
            SELECT chunk_index
            FROM file_transfer_chunks
            WHERE transfer_id = ?
            ORDER BY chunk_index
            """,
            (transfer_id,),
        ).fetchall()

        received = len(chunk_rows)

        result = {
            "id": transfer["id"],
            "filename": transfer["filename"],
            "total_size": transfer["total_size"],
            "chunk_size": transfer["chunk_size"],
            "total_chunks": transfer["total_chunks"],
            "received_chunks": received,
            "received_chunk_indices": [row["chunk_index"] for row in chunk_rows],
            "status": transfer["status"],
            "sha256": transfer["sha256"],
        }

    return result


def write_chunk(transfer_id, owner_id, chunk_index, data):
    """Persist one chunk before recording its receipt in SQLite."""
    _validate_transfer_id(transfer_id)
    _validate_owner_id(owner_id)

    if isinstance(chunk_index, bool) or not isinstance(chunk_index, int):
        raise ValueError("Invalid chunk index.")

    if not isinstance(data, bytes):
        raise ValueError("Chunk data must be bytes.")

    with _lock_for(transfer_id):
        with _connection() as connection:
            transfer = _get_owned_transfer(connection, transfer_id, owner_id)

            if transfer["status"] != "uploading":
                raise TransferConflict("Transfer is not accepting chunks.")

            if chunk_index < 0 or chunk_index >= transfer["total_chunks"]:
                raise ValueError("Chunk index is outside the transfer.")

            offset = chunk_index * transfer["chunk_size"]
            expected_length = min(
                transfer["chunk_size"],
                transfer["total_size"] - offset,
            )

            if len(data) != expected_length:
                raise ValueError("Chunk length does not match the expected size.")

            digest = hashlib.sha256(data).hexdigest()

            existing = connection.execute(
                """
                SELECT chunk_size, sha256
                FROM file_transfer_chunks
                WHERE transfer_id = ? AND chunk_index = ?
                """,
                (transfer_id, chunk_index),
            ).fetchone()

            if existing is not None:
                if (
                    existing["chunk_size"] == len(data)
                    and existing["sha256"] == digest
                ):
                    duplicate = True
                else:
                    raise TransferConflict(
                        "This chunk was already received with different content."
                    )
            else:
                duplicate = False

                part_path = _part_path(transfer_id)

                if not part_path.is_file() or _is_linked(part_path):
                    raise TransferError("Partial upload file is unavailable.")

                with part_path.open("r+b") as destination:
                    destination.seek(offset)
                    destination.write(data)
                    destination.flush()
                    os.fsync(destination.fileno())

                connection.execute(
                    """
                    INSERT INTO file_transfer_chunks (
                        transfer_id, chunk_index, chunk_size, sha256
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (transfer_id, chunk_index, len(data), digest),
                )

        return get_transfer_status(transfer_id, owner_id)


def _verify_file(path, transfer, chunk_rows):
    """Verify every stored chunk and calculate the complete file SHA-256."""
    if not path.is_file() or _is_linked(path):
        raise TransferError("Transfer file is unavailable or unsafe.")

    if path.stat().st_size != transfer["total_size"]:
        raise TransferError("Uploaded file size verification failed.")

    if len(chunk_rows) != transfer["total_chunks"]:
        raise TransferConflict("Upload chunk records are incomplete.")

    overall_digest = hashlib.sha256()

    with path.open("rb") as source:
        for index, chunk in enumerate(chunk_rows):
            if chunk["chunk_index"] != index:
                raise TransferConflict("Upload chunk sequence is incomplete.")

            offset = index * transfer["chunk_size"]
            expected_length = min(
                transfer["chunk_size"],
                transfer["total_size"] - offset,
            )

            if chunk["chunk_size"] != expected_length:
                raise TransferConflict("Stored chunk size is invalid.")

            data = source.read(expected_length)

            if len(data) != expected_length:
                raise TransferError("File ended unexpectedly during verification.")

            chunk_digest = hashlib.sha256(data).hexdigest()

            if chunk_digest != chunk["sha256"]:
                raise TransferError(
                    "Chunk integrity verification failed. "
                    "The transfer cannot be published."
                )

            overall_digest.update(data)

        if source.read(1):
            raise TransferError("Unexpected extra data in uploaded file.")

    return overall_digest.hexdigest()


def _create_destination_directories(root, filename):
    current = root

    for part in filename.split("/")[:-1]:
        current = current / part

        if _is_linked(current):
            raise TransferError("Linked directories cannot be accessed.")

        try:
            current.mkdir()
        except FileExistsError:
            if _is_linked(current):
                raise TransferError("Linked directories cannot be accessed.")

            if not current.is_dir():
                raise TransferError("Invalid destination directory.")

    return get_safe_file_path(root, filename)


def _mark_failed(transfer_id, owner_id):
    with _connection() as connection:
        connection.execute(
            """
            UPDATE file_transfers
            SET status = 'failed',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND owner_id = ?
              AND status = 'verifying'
            """,
            (transfer_id, owner_id),
        )


def _verify_or_fail(path, transfer, chunk_rows, transfer_id, owner_id):
    """Mark corrupted or incomplete stored data as failed."""
    try:
        return _verify_file(path, transfer, chunk_rows)
    except TransferError:
        _mark_failed(transfer_id, owner_id)
        raise


def finalize_transfer(transfer_id, owner_id):
    """
    Verify all chunks and publish the file.

    A transfer left in 'verifying' after a server restart can be finalized
    again. A previously published file is reconciled without overwriting it.
    """
    _validate_transfer_id(transfer_id)
    _validate_owner_id(owner_id)

    with _lock_for(transfer_id):
        with _connection() as connection:
            transfer = _get_owned_transfer(connection, transfer_id, owner_id)

            if transfer["status"] == "completed":
                return get_transfer_status(transfer_id, owner_id)

            if transfer["status"] not in ("uploading", "verifying"):
                raise TransferConflict("Transfer cannot be finalized.")

            chunk_rows = connection.execute(
                """
                SELECT chunk_index, chunk_size, sha256
                FROM file_transfer_chunks
                WHERE transfer_id = ?
                ORDER BY chunk_index
                """,
                (transfer_id,),
            ).fetchall()

            if len(chunk_rows) != transfer["total_chunks"]:
                raise TransferConflict("Upload is incomplete.")

            connection.execute(
                """
                UPDATE file_transfers
                SET status = 'verifying',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND owner_id = ?
                """,
                (transfer_id, owner_id),
            )

        part_path = _part_path(transfer_id)

        root = get_shared_folder()
        destination = _create_destination_directories(
            root,
            transfer["filename"],
        )

        part_exists = part_path.is_file() and not _is_linked(part_path)
        destination_exists = destination.exists() or _is_linked(destination)

        if destination_exists:
            if _is_linked(destination) or not destination.is_file():
                raise TransferConflict("Destination already exists or is unsafe.")

            if part_exists:
                if not os.path.samefile(part_path, destination):
                    raise TransferConflict("A file with this name already exists.")
            elif part_path.exists():
                raise TransferError("Partial upload path is unsafe.")

            # A matching destination with no partial file is the recovery
            # case where publication and partial-file removal already happened.
            actual_hash = _verify_or_fail(destination, transfer, chunk_rows, transfer_id, owner_id)

        else:
            if not part_exists:
                raise TransferError("Partial upload file is unavailable.")

            actual_hash = _verify_or_fail(part_path, transfer, chunk_rows, transfer_id, owner_id)

            expected_hash = transfer["sha256"]

            if expected_hash and actual_hash != expected_hash:
                _mark_failed(transfer_id, owner_id)
                raise TransferError("Whole-file SHA-256 verification failed.")

            # Hard-link publication is atomic and cannot overwrite an existing
            # destination. The partial file remains available for crash recovery.
            try:
                os.link(part_path, destination)
            except FileExistsError:
                raise TransferConflict("A file with this name already exists.")
            except OSError as exc:
                raise TransferError(
                    "Could not safely publish the completed file."
                ) from exc

        expected_hash = transfer["sha256"]

        if expected_hash and actual_hash != expected_hash:
            _mark_failed(transfer_id, owner_id)
            raise TransferError("Whole-file SHA-256 verification failed.")

        # Commit completion before removing the partial path. If the server
        # stops here, the next finalization can recognize the same hard link.
        with _connection() as connection:
            connection.execute(
                """
                UPDATE file_transfers
                SET status = 'completed',
                    sha256 = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND owner_id = ?
                """,
                (actual_hash, transfer_id, owner_id),
            )

        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            pass

        return get_transfer_status(transfer_id, owner_id)


def cancel_transfer(transfer_id, owner_id):
    """Cancel an unfinished transfer and remove its partial file."""
    _validate_transfer_id(transfer_id)
    _validate_owner_id(owner_id)

    with _lock_for(transfer_id):
        with _connection() as connection:
            transfer = _get_owned_transfer(connection, transfer_id, owner_id)

            if transfer["status"] == "completed":
                raise TransferConflict("Completed transfers cannot be cancelled.")

            if transfer["status"] == "verifying":
                raise TransferConflict(
                    "A transfer being finalized must be finalized or recovered first."
                )

            if transfer["status"] == "cancelled":
                return {"id": transfer_id, "status": "cancelled"}

            connection.execute(
                """
                UPDATE file_transfers
                SET status = 'cancelled',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND owner_id = ?
                """,
                (transfer_id, owner_id),
            )

            connection.execute(
                "DELETE FROM file_transfer_chunks WHERE transfer_id = ?",
                (transfer_id,),
            )

        _part_path(transfer_id).unlink(missing_ok=True)

    return {"id": transfer_id, "status": "cancelled"}
