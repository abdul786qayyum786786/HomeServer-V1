ROLES = (
    "Administrator",
    "Standard User",
    "Read-Only User",
)

PERMISSIONS = {
    "Administrator": {
        "view_shared",
        "upload_shared",
        "download_shared",
        "delete_shared",
        "manage_users",
    },
    "Standard User": {
        "view_shared",
        "upload_shared",
        "download_shared",
    },
    "Read-Only User": {
        "view_shared",
        "upload_shared",
        "download_shared",
    },
}


def has_permission(role, permission):
    """Return True if a role has the requested permission."""
    return permission in PERMISSIONS.get(role, set())