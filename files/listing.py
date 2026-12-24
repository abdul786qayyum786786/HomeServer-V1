
from pathlib import Path


def list_files(folder):
    """Recursively list regular files inside an authorized folder."""

    root = Path(folder).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("The storage location is not a directory.")

    results = []

    def scan(directory):
        try:
            items = sorted(
                directory.iterdir(),
                key=lambda item: item.name.casefold()
            )
        except OSError:
            return

        for item in items:
            # Never follow symbolic links or junctions.
            if item.is_symlink() or item.is_junction():
                continue

            if item.is_dir():
                scan(item)
                continue

            if not item.is_file():
                continue

            try:
                relative_name = item.relative_to(root).as_posix()

                results.append({
                    "name": relative_name,
                    "size": item.stat().st_size,
                })

            except OSError:
                continue

    scan(root)

    return sorted(
        results,
        key=lambda entry: entry["name"].casefold()
    )


def list_entries(folder):
    """List regular files and directories without following linked paths."""

    root = Path(folder).resolve(strict=True)

    if not root.is_dir():
        raise NotADirectoryError("The storage location is not a directory.")

    results = []

    def scan(directory):
        try:
            items = sorted(
                directory.iterdir(),
                key=lambda item: item.name.casefold()
            )
        except OSError:
            return

        for item in items:
            if item.is_symlink() or item.is_junction():
                continue

            try:
                relative_name = item.relative_to(root).as_posix()

                if item.is_dir():
                    results.append({
                        "name": relative_name,
                        "type": "directory",
                    })
                    scan(item)

                elif item.is_file():
                    results.append({
                        "name": relative_name,
                        "type": "file",
                        "size": item.stat().st_size,
                    })

            except OSError:
                continue

    scan(root)

    return sorted(
        results,
        key=lambda entry: entry["name"].casefold()
    )