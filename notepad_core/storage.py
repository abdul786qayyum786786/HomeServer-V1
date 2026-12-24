from pathlib import Path
from datetime import datetime, timezone
import json
import re
import uuid


PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STORAGE = PROJECT_DIR / "storage"


def _shared_folder(user_id, storage_dir=None):
    user_id = str(user_id)

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id):
        raise ValueError("Invalid user ID.")

    root = Path(storage_dir) if storage_dir else DEFAULT_STORAGE
    root.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_notes(root)
    return root


def _migrate_legacy_notes(root):
    """Move existing per-user notes into the common shared folder."""
    for folder in list(root.iterdir()):
        if not folder.is_dir():
            continue

        for source in folder.glob("*.json"):
            try:
                note = json.loads(source.read_text(encoding="utf-8"))
                if not isinstance(note, dict):
                    continue

                note_id = source.stem
                target = root / f"{note_id}.json"

                if target.exists():
                    note_id = uuid.uuid4().hex
                    note["id"] = note_id
                    target = root / f"{note_id}.json"

                temporary = target.with_suffix(".tmp")
                temporary.write_text(
                    json.dumps(note, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                temporary.replace(target)
                source.unlink()

            except (OSError, json.JSONDecodeError, ValueError):
                continue


def list_notes(user_id, storage_dir=None):
    folder = _shared_folder(user_id, storage_dir)
    notes = []

    for path in folder.glob("*.json"):
        try:
            note = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(note, dict):
                notes.append(note)
        except (OSError, json.JSONDecodeError):
            continue

    return sorted(notes, key=lambda n: n.get("updated_at", ""), reverse=True)


def get_note(user_id, note_id, storage_dir=None):
    if not re.fullmatch(r"[a-f0-9]{32}", str(note_id)):
        return None

    path = _shared_folder(user_id, storage_dir) / f"{note_id}.json"

    if not path.is_file():
        return None

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_note(user_id, title, content, note_id=None, storage_dir=None):
    title = str(title).strip()
    content = str(content)

    if not title or len(title) > 200:
        raise ValueError("Title must contain 1-200 characters.")

    if len(content.encode("utf-8")) > 1_000_000:
        raise ValueError("Note content exceeds the 1 MB limit.")

    folder = _shared_folder(user_id, storage_dir)
    existing = None

    if note_id:
        existing = get_note(user_id, note_id, storage_dir)
        if existing is None:
            raise ValueError("Note not found or access denied.")
    else:
        note_id = uuid.uuid4().hex

    now = datetime.now(timezone.utc).isoformat()

    note = {
        "id": note_id,
        "owner_id": str(existing.get("owner_id", user_id)) if existing else str(user_id),
        "title": title,
        "content": content,
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
    }

    path = folder / f"{note_id}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(note, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)

    return note


def delete_note(user_id, note_id, storage_dir=None):
    note = get_note(user_id, note_id, storage_dir)

    if note is None:
        return False

    path = _shared_folder(user_id, storage_dir) / f"{note_id}.json"
    path.unlink()
    return True
