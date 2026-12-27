from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[\w-][\w.-]{0,159}", value) or value.endswith("."):
        raise ValueError(f"Invalid project identifier: {value!r}")
    return value


def required(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be non-empty text.")
    return value.strip()


def local(root: Path, relative: str | Path) -> Path:
    value = str(relative).replace("\\", "/")
    path = Path(value)
    if (root.is_symlink() or not path.parts or path.is_absolute() or ".." in path.parts
            or ":" in value or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError(f"Path must stay within the workspace: {value!r}")
    current = root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise ValueError(f"Symbolic link in project path: {current}")
    return current


def digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def snapshot(root: Path, relative: str | Path) -> dict[str, str]:
    path = local(root, relative)
    if not path.is_file():
        raise ValueError(f"Source is missing or not a regular file: {relative}")
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for data in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(data)
    return {"path": path.relative_to(root).as_posix(), "sha256": sha.hexdigest()}


def source_issues(root: Path, sources: list[dict], cache: dict[str, str] | None = None) -> list[str]:
    issues = []
    if cache is None:
        cache = {}
    for source in sources:
        relative = source["path"]
        path = local(root, relative)
        if not path.is_file():
            issues.append(f"Missing source: {relative}")
            continue
        if relative not in cache:
            cache[relative] = snapshot(root, relative)["sha256"]
        if source.get("sha256") != cache[relative]:
            issues.append(f"Source changed: {relative}")
    return issues


def read_record(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Unsafe or missing record: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def write_text(path: Path, content: str, *, replace: bool = False) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Unsafe output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".co-math-write-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists() and not replace:
            raise FileExistsError(f"Record already exists: {path}")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_record(path: Path, data: dict, *, replace: bool = False) -> None:
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", replace=replace)


@contextmanager
def edit_workspace(workspace: str | Path) -> Iterator[Path]:
    root = Path(workspace)
    project = local(root, "project")
    if not project.is_dir():
        raise ValueError(f"Project is not initialized: {root}")
    # 仅串行化同一个工作目录中的命令，Git 合并仍需复查版本。
    lock = local(root, "project/.co-math.lock")
    with lock.open("a+b") as handle:
        if os.name == "nt":
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_EX)
        if (project / "ARCHIVED.md").exists():
            raise ValueError("Reopen the archived project before making changes.")
        yield root
