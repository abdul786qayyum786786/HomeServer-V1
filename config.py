from pathlib import Path
import os
import shutil
import sys

# Application and resource directories
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR

# Persistent data locations
LOCAL_DATA_ROOT = Path(os.environ["LOCALAPPDATA"])
LEGACY_DATA_DIR = LOCAL_DATA_ROOT / "HomeServer-V6"
DATA_DIR = LOCAL_DATA_ROOT / "HomeServer-V1"


def migrate_legacy_data():
    """Safely copy existing V6 data to V1 without deleting the original."""
    if DATA_DIR.exists() or not LEGACY_DATA_DIR.is_dir():
        return

    staging_dir = DATA_DIR.with_name(DATA_DIR.name + ".migrating")

    if staging_dir.exists():
        raise RuntimeError(
            f"An incomplete migration exists at {staging_dir}. "
            "Inspect it before retrying."
        )

    shutil.copytree(LEGACY_DATA_DIR, staging_dir)
    os.rename(staging_dir, DATA_DIR)


# Server settings
HOST = "0.0.0.0"
PORT_START = 8000
PORT_END = 8050

# Bundled web pages
WEB_DIR = RESOURCE_DIR / "web"

# Persistent application data
STORAGE_DIR = DATA_DIR / "storage"
LOGS_DIR = DATA_DIR / "logs"
BACKUPS_DIR = DATA_DIR / "backups"
DATABASE_DIR = DATA_DIR / "database"

DATABASE_FILE = DATABASE_DIR / "homeserver.db"
SHARED_STORAGE_DIR = STORAGE_DIR / "shared"


def create_required_directories():
    """Migrate existing data if necessary and create required directories."""
    migrate_legacy_data()

    directories = [
        STORAGE_DIR,
        LOGS_DIR,
        BACKUPS_DIR,
        DATABASE_DIR,
        SHARED_STORAGE_DIR,
    ]

    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)


if __name__ == "__main__":
    create_required_directories()
    print("HomeServer V1 directories created successfully.")
    print(f"Data directory: {DATA_DIR}")
