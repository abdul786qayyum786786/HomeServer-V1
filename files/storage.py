from pathlib import Path

from config import SHARED_STORAGE_DIR


def get_shared_folder():
    """Return the shared storage folder."""

    SHARED_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    return Path(SHARED_STORAGE_DIR).resolve()


def get_safe_file_path(root, relative_path):
    """Return a safe path inside the authorized storage root."""

    if not isinstance(relative_path, str) or not relative_path:
        raise ValueError("A valid relative file path is required.")

    if len(relative_path) > 500:
        raise ValueError("File path is too long.")

    # Accept browser folder paths, which use forward slashes.
    normalized = relative_path.replace("\\", "/")

    parts = normalized.split("/")

    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid relative file path.")

    if normalized.startswith("/"):
        raise ValueError("Absolute paths are not allowed.")

    if any(":" in part for part in parts):
        raise ValueError("Invalid file path.")

    root_path = Path(root).resolve(strict=True)

    if not root_path.is_dir():
        raise NotADirectoryError("Storage folder is unavailable.")

    target_path = root_path.joinpath(*parts)

    # Reject symbolic links and junctions in every path component.
    current = root_path

    for part in parts:
        current = current / part

        if current.is_symlink() or current.is_junction():
            raise ValueError("Linked paths cannot be accessed.")

    resolved_target = target_path.resolve()

    if not resolved_target.is_relative_to(root_path):
        raise ValueError("Access outside the authorized folder is forbidden.")

    return resolved_target