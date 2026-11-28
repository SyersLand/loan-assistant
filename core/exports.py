"""Audit trail for data that leaves the system: every download is recorded with who took what, and a fingerprint.

No Streamlit code here. The screens call record_export() from the download button's click callback, so the entry is
written when the button is pressed (the browser then saves the file; Streamlit cannot confirm receipt).
The content itself is never written to the log, only its size and SHA-256, so the entry holds no personal data.
"""
import hashlib
import re
import sqlite3

from core import audit
from core.access import can

# What may be exported, and the permission needed. An unknown kind is a programming error, not a user error.
KINDS = {
    "reconciliation_result": "report.view",
    "control_mapping": "report.view",
}
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def safe_filename(name: str) -> str:
    """Base name only, characters limited to letters, digits, dot, dash and underscore."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return _UNSAFE.sub("_", base).lstrip(".")[:80] or "download"


def record_export(conn: sqlite3.Connection, actor: str, role: str, kind: str, filename: str,
                  content: str | bytes) -> None:
    """Write `export.downloaded` (kind, file name, size, SHA-256). A role without the permission gets
    `export.denied` in the log and a PermissionError."""
    permission = KINDS.get(kind)
    if permission is None:
        raise ValueError(f"unknown export kind: {kind!r}")
    if not can(role, permission):
        audit.append(conn, actor, role, "export.denied", "export", kind, {"needs": permission})
        raise PermissionError(f"role '{role}' may not export '{kind}'")
    data = content.encode("utf-8") if isinstance(content, str) else bytes(content)
    audit.append(conn, actor, role, "export.downloaded", "export", kind, {
        "kind": kind, "filename": safe_filename(filename), "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest()})
