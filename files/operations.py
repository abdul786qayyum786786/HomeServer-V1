
from pathlib import Path
import os
import shutil

from files.listing import list_files
from files.storage import get_safe_file_path


MAX_UPLOAD_SIZE = 1024 * 1024 * 1024
CHUNK_SIZE = 64 * 1024


def validate_filename(name):
    """Validate one filename or directory name."""

    if not isinstance(name, str) or not name or len(name) > 180:
        raise ValueError("Invalid filename.")

    if name in (".", "..") or name != name.strip():
        raise ValueError("Invalid filename.")

    if any(ord(char) < 32 for char in name):
        raise ValueError("Control characters are not allowed.")

    if any(char in name for char in '<>:"/\\|?*'):
        raise ValueError("Filename contains invalid characters.")

    if name.endswith((".", " ")):
        raise ValueError("Filename cannot end with a dot or space.")

    reserved = {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }

    if name.split(".", 1)[0].upper() in reserved:
        raise ValueError("Reserved filename.")

    return name


def validate_relative_path(name):
    """Validate a relative path containing safe directory and file names."""

    if not isinstance(name, str) or not name or len(name) > 500:
        raise ValueError("Invalid relative file path.")

    normalized = name.replace("\\", "/")
    parts = normalized.split("/")

    if any(not part for part in parts):
        raise ValueError("Invalid relative file path.")

    for part in parts:
        validate_filename(part)

    return "/".join(parts)


def get_download_path(folder, name):
    """Resolve an existing regular file inside an authorized folder."""

    name = validate_relative_path(name)
    root = Path(folder).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Storage folder is unavailable.")

    target = get_safe_file_path(root, name)

    if not target.is_file():
        raise FileNotFoundError("File not found.")

    return target


def upload_file(folder, name, source, content_length):
    """Create a new file inside authorized storage without overwriting."""

    name = validate_relative_path(name)

    if (
        isinstance(content_length, bool)
        or not isinstance(content_length, int)
        or content_length < 0
    ):
        raise ValueError("Invalid content length.")

    if content_length > MAX_UPLOAD_SIZE:
        raise OverflowError("Upload exceeds the 1 GiB limit.")

    root = Path(folder).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Storage folder is unavailable.")

    parts = name.split("/")
    current = root

    # Create missing directories safely.
    for part in parts[:-1]:
        current = current / part

        if current.is_symlink() or current.is_junction():
            raise ValueError("Linked directories cannot be accessed.")

        try:
            current.mkdir()
        except FileExistsError:
            if current.is_symlink() or current.is_junction():
                raise ValueError("Linked directories cannot be accessed.")

            if not current.is_dir():
                raise NotADirectoryError("Invalid storage directory.")

    target = get_safe_file_path(root, name)

    if target.is_symlink() or target.is_junction():
        raise ValueError("Linked files cannot be overwritten.")

    written = 0
    created = False

    try:
        # Exclusive creation prevents overwriting existing files.
        with target.open("xb") as destination:
            created = True

            while written < content_length:
                chunk = source.read(
                    min(CHUNK_SIZE, content_length - written)
                )

                if not chunk:
                    raise OSError("Upload ended before all bytes arrived.")

                destination.write(chunk)
                written += len(chunk)

    except FileExistsError:
        raise

    except Exception:
        if created:
            try:
                if target.exists() and not target.is_symlink():
                    target.unlink()
            except OSError:
                pass
        raise

    return {
        "name": name,
        "size": written,
    }


def list_authorized_files(folder):
    """List files inside an authorized folder."""

    return list_files(folder)


def delete_shared_item(folder, name):
    """Move a file or directory safely to the Windows Recycle Bin."""

    from send2trash import send2trash

    name = validate_relative_path(name)
    root = Path(folder).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("Storage folder is unavailable.")

    target = get_safe_file_path(root, name)

    if target.is_symlink() or target.is_junction():
        raise ValueError("Linked paths cannot be deleted.")

    if not target.exists():
        raise FileNotFoundError("Item not found.")

    if not target.is_file() and not target.is_dir():
        raise ValueError("Unsupported item type.")

    # Refuse deletion if the folder contains any linked paths.
    if target.is_dir():
        for current, directories, files in os.walk(
            target, topdown=True, followlinks=False
        ):
            for item_name in directories + files:
                item = Path(current) / item_name

                if item.is_symlink() or item.is_junction():
                    raise ValueError(
                        "Folder contains linked paths and cannot be deleted."
                    )

    send2trash(str(target))