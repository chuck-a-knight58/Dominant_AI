"""Save conversations and KINK_SPACE changes to local files, and load them back.

    kink_space/sessions/<id>.json   one file per conversation (history, what the chat showed, notes)
    kink_space/spaces/<sub>.json    her KINK_SPACE: names and interview answers are written here

Everything stays on this machine. Files are written whole (to a temporary file,
then renamed), readable by this user only. Before a session first changes an
existing KINK_SPACE, a copy is kept as .<name>.backup-<time>.json next to it.
A KINK_SPACE that wouldn't pass validation is never written.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .session import SAVE_FORMAT, Session, now_iso
from .space import KINK_SPACE_DIR, build

SESSIONS_DIR = KINK_SPACE_DIR / "sessions"
SPACES_DIR = KINK_SPACE_DIR / "spaces"
TEMPLATE = KINK_SPACE_DIR / "kink_space_template.json"
SESSION_ID = re.compile(r"^[0-9a-f]{32}$")


def _write_private(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "sub"


def is_template(path: Path) -> bool:
    return path.resolve() == TEMPLATE.resolve()


# --- KINK_SPACE ------------------------------------------------------------------

def save_space(sess: Session) -> dict | None:
    """Write the session's KINK_SPACE if names or answers changed. A session started from the
    blank template gets a new file named after her. Returns an event dict, or None."""
    if not sess.space_dirty:
        return None
    errors, _ = build.validate_space(sess.catalog, sess.space)
    if errors:
        return {"event": "save_error", "detail": "her KINK_SPACE would be invalid, so it was not saved: " + "; ".join(errors[:3])}
    now = now_iso()
    sess.space["updated_at"] = now
    sess.space["created_at"] = sess.space.get("created_at") or now
    backup = None
    if is_template(sess.space_path):
        base = _slug(sess.sub_name)
        path, n = SPACES_DIR / f"{base}.json", 2
        while path.exists():
            path, n = SPACES_DIR / f"{base}_{n}.json", n + 1
        sess.space_path = path
        sess._backed_up = True   # a brand-new file has nothing to back up
    else:
        if not getattr(sess, "_backed_up", False) and sess.space_path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = sess.space_path.with_name(f".{sess.space_path.stem}.backup-{stamp}.json")
            shutil.copy2(sess.space_path, backup)
            os.chmod(backup, 0o600)
        sess._backed_up = True
    _write_private(sess.space_path, sess.space)
    sess.space_dirty = False
    return {"event": "space_saved", "file": sess.space_path.name, "backup": backup.name if backup else None}


# --- sessions ---------------------------------------------------------------------

def session_path(sid: str) -> Path:
    if not SESSION_ID.match(sid or ""):
        raise ValueError("bad session id")
    return SESSIONS_DIR / f"{sid}.json"


def save_session(sess: Session) -> None:
    _write_private(session_path(sess.id), sess.to_dict())


def load_session(sid: str) -> dict:
    path = session_path(sid)
    if not path.exists():
        raise ValueError("no saved session with that id")
    data = json.loads(path.read_text())
    if data.get("format") != SAVE_FORMAT:
        raise ValueError("not a saved Dominant AI session")
    return data


def space_path_for(data: dict) -> Path:
    """Where a saved session's KINK_SPACE lives now."""
    name = data.get("space_file") or ""
    if name == TEMPLATE.name:
        return TEMPLATE
    if Path(name).name != name or not name.endswith(".json") or name.startswith("."):
        raise ValueError("bad KINK_SPACE name in the saved session")
    path = SPACES_DIR / name
    if not path.exists():
        raise ValueError(f"her KINK_SPACE file ({name}) is missing, so this session can't be resumed")
    return path


def when(updated_at: str | None) -> float:
    """A saved time as a number, so times compare properly across clock changes."""
    try:
        return datetime.fromisoformat(updated_at or "").timestamp()
    except ValueError:
        return 0.0


def list_sessions() -> list[dict]:
    out = []
    if not SESSIONS_DIR.exists():
        return out
    for p in SESSIONS_DIR.glob("*.json"):
        if not SESSION_ID.match(p.stem):
            continue
        try:
            d = json.loads(p.read_text())
        except ValueError:
            continue
        if d.get("format") != SAVE_FORMAT:
            continue
        turns = sum(1 for m in d.get("display", []) if m.get("kind") == "sub")
        out.append({"id": d["id"], "mode": d.get("mode"), "space_file": d.get("space_file"),
                    "sub": d.get("names", {}).get("sub"), "dom": d.get("names", {}).get("dom"),
                    "created_at": d.get("created_at"), "updated_at": d.get("updated_at"), "messages": turns,
                    "opened": any(m.get("kind") == "dom" for m in d.get("display", []))})
    out.sort(key=lambda s: when(s.get("updated_at")), reverse=True)
    return out
