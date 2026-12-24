
from pathlib import Path
import os
import sys

# Application and resource directories
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR

# Persistent data location for both Python and EXE
DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "HomeServer-V6"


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
    """Create the directories required by HomeServer V6."""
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
    print("HomeServer V6 directories created successfully.")
    print(f"Data directory: {DATA_DIR}")
