from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from .agent_skill import TOOL_VERSION, skill_text
from .project import config_home
from .records import identifier, local, read_record, write_record


MANIFEST = "scripts/skill-version.json"
CATALOG = "scripts/skill-catalog.json"
SKILL_ROOT = Path(".agents") / "skills"
COORDINATOR = {
    "id": "co-mathematician", "zh": "数学研究项目协作", "en": "Coordinate a mathematics project",
    "aliases": ["Co-Math", "Co-Mathematician", "研究项目管理", "多成员协作", "继续这个课题"],
    "keywords": "协同研究 并行分工 任务认领 课题组 同行复核 工作区 研究进度 交接 研究计划"
                " team project collaboration handoff workstream research workspace",
    "use_zh": "组织多人长期数学研究，记录研究目标、任务分工、证据与争议，恢复上次进度。",
    "use_en": "Organize a multi-person project, resume work, delegate tasks and track disputed claims.",
    "input_zh": "研究问题、现有材料和参与者。", "input_en": "Research question, materials and contributors.",
    "check_zh": "能指出待证问题、依据、负责人和下一步。", "check_en": "Locate the open question, evidence, owner and next action.",
    "exclude_zh": "把项目进度当作数学证明。", "exclude_en": "Inferring a proof from project progress.",
    "runtime_zh": "需要本地 Co-Math 项目。", "runtime_en": "Requires a local Co-Math project.",
}


def _repository(name: str) -> str:
    if not re.fullmatch(r"VeryMath/[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError(f"Invalid repository name: {name!r}")
    return name


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        text=True, stdout=subprocess.PIPE, check=True,
    ).stdout.strip()


def source_file(project: Path) -> Path:
    key = hashlib.sha256(os.fsencode(project.resolve(strict=True))).hexdigest()
    return local(config_home(), f"skill-sources/{key}.json")


def sources(project: Path) -> dict[str, str]:
    path = source_file(project)
    if not path.exists():
        return {}
    data = read_record(path)
    return {_repository(k): str(Path(v)) for k, v in data.items()}


def register_source(project: Path, directory: Path) -> str:
    root = directory.expanduser().resolve(strict=True)
    repo = _repository(read_record(local(root, MANIFEST))["repository"])
    if not list(_published(root, repo, trusted=True)):
        raise ValueError(f"No public skills in {repo}")
    saved = sources(project)
    if repo in saved and saved[repo] != str(root):
        raise ValueError(f"Remove the earlier registration before changing the path of {repo}")
    saved[repo] = str(root)
    write_record(source_file(project), saved, replace=True)
    return repo


def remove_source(project: Path, name: str) -> None:
    saved = sources(project)
    if name not in saved:
        raise ValueError(f"Not registered: {name}")
    del saved[name]
    write_record(source_file(project), saved, replace=True)


def _git_identity(root: Path) -> tuple[str, str]:
    if not (root / ".git").exists():
        return "", "unverified"
    if Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError(f"Expected the repository root: {root}")
    head = _git(root, "rev-parse", "--verify", "HEAD")
    dirty = _git(root, "status", "--porcelain", "--untracked-files=all")
    return head, "modified" if dirty else "checkout"


def _published(root: Path, repo: str, *, trusted: bool, only: str = ""):
    manifest = read_record(local(root, MANIFEST))
    name = _repository(manifest["repository"])
    if repo and name != repo:
        raise ValueError(f"Source changed: expected {repo}, found {name}")
    packages = manifest.get("packages")
    if packages is None:
        packages = {scope: {"id": Path(scope).name}
                    for path, scope in manifest["skills"].items()
                    if scope not in (".", "skills") and path == scope + "/SKILL.md"}
    catalog = {}
    catalog_path = local(root, CATALOG)
    if catalog_path.exists():
        data = read_record(catalog_path)
        catalog = {item["id"]: item for item in data["skills"]}
        if (data["repo"] != name.split("/")[1] or len(catalog) != len(data["skills"])
                or set(catalog) != {p["id"] for p in packages.values()}):
            raise ValueError(f"Inconsistent catalog for {name}")
    commit, status = _git_identity(root) if trusted else ("", "unverified")
    for scope, meta in packages.items():
        key = identifier(meta["id"])
        if only and only != key:
            continue
        relative = scope + "/SKILL.md"
        if manifest["skills"].get(relative) != scope or scope in (".", "skills"):
            raise ValueError(f"Invalid public entry point: {relative}")
        path = local(root, relative)
        if not path.is_file():
            raise ValueError(f"Missing entry point in {name}: {relative}")
        yield path, {"name": key, "path": name + "/" + relative, "repository": name,
                     "scope": scope, "commit": commit, "source_status": status,
                     "version": meta.get("version"), "channel": meta.get("channel", "unversioned"),
                     "catalog": COORDINATOR if name == "VeryMath/co-mathematician" else catalog.get(key, {})}


def _local_entries(project: Path):
    directory = local(project, SKILL_ROOT)
    if not directory.exists():
        return
    for group in sorted(directory.iterdir()):
        if group.name.startswith("."):
            continue
        if group.is_symlink():
            # 仅接受名称、包目录与清单一致的一级链接。禁止继续沿包内链接搜索。
            package = group.resolve(strict=True)
            base = package.parent.parent if package.parent.name == "skills" else package.parent
            found = list(_published(base, "", trusted=False, only=group.name))
            if len(found) != 1 or found[0][0].parent != package:
                raise ValueError(f"Link does not identify a declared skill: {group.name}")
            path, info = found[0]
            yield path, dict(info, path=(group / "SKILL.md").relative_to(project).as_posix())
            continue
        if not group.is_dir():
            continue
        if local(group, MANIFEST).exists():
            for path, info in _published(group, "", trusted=False):
                yield path, dict(info, path=path.relative_to(project).as_posix())
            continue
        # 对复制安装只读一层包目录，避免把包内辅助模块当成独立方法。
        flat = local(group, "SKILL.md").is_file() and not group.name.startswith("AI4Math-")
        for package in [group] if flat else sorted(group.iterdir()):
            if package.name.startswith(".") or package.is_symlink() or not package.is_dir():
                continue
            path = local(package, "SKILL.md")
            if path.is_file():
                info = {"path": path.relative_to(project).as_posix(),
                        "source_status": "unverified", "catalog": {}}
                if package.name == "co-mathematician":
                    original = path.read_bytes()
                    if original == skill_text().encode():
                        info.update(repository="VeryMath/co-mathematician", version=TOOL_VERSION,
                                    source_status="bundled", catalog=COORDINATOR)
                    elif flat and group.parent == directory:
                        marker = local(project, "workspace/project/format.json")
                        if marker.is_file():
                            record = read_record(marker)
                            if record.get("guidance_sha256") == hashlib.sha256(original).hexdigest():
                                info.update(repository="VeryMath/co-mathematician", version=record["guidance_version"],
                                            source_status="recorded", catalog=COORDINATOR)
                yield path, info


def _lock(project: Path, task: str) -> tuple[str, dict]:
    path = local(project, f".verymath/tasks/{identifier(task)}/verymath.lock.json"
                 if task else "verymath.lock.json")
    if not task and not path.exists():
        return "", {}
    data = read_record(path)
    revision = data.pop("revision")
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                         allow_nan=False).encode()
    if data.get("schema_version") != 1 or hashlib.sha256(encoded).hexdigest() != revision:
        raise ValueError("Invalid VeryMath lock revision")
    return revision, data["packages"]


def _locked(key: str, pin: dict, revision: str):
    repo = _repository(pin["repository"])
    commit = pin["commit"]
    if pin["id"] != key or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError(f"Invalid VeryMath lock entry: {key}")
    cache = Path(os.environ.get("VERYMATH_CACHE", "~/.cache/verymath")).expanduser().resolve()
    root = local(cache, Path(repo.split("/")[1]) / commit)
    if not root.is_dir():
        raise ValueError(f"Missing fixed copy for {key} at {commit}. Run verymath restore.")
    entries = list(_published(root, repo, trusted=True, only=key))
    if len(entries) != 1:
        raise ValueError(f"Missing pinned skill: {key}")
    path, info = entries[0]
    if pin.get("local_base"):
        if _git(root, "show", "-s", "--format=%s", commit) != "VeryMath local snapshot of " + pin["local_base"]:
            raise ValueError("Local snapshot identity mismatch")
        info.update(channel="local", local_base=pin["local_base"])
    if (info["commit"] != commit or info["source_status"] != "checkout"
            or path.relative_to(root).as_posix() != pin["path"] or info["scope"] != pin["scope"]
            or info["version"] != pin["version"] or info["channel"] != pin["channel"]):
        raise ValueError(f"Fixed copy no longer matches {key}. Restore the recorded version.")
    if _git(root, "ls-files", "--others", "--ignored", "--exclude-standard"):
        raise ValueError(f"Unexpected local files in the fixed copy for {key}")
    objects = pin["objects"]
    required = {info["scope"], MANIFEST, "scripts/check_skill_version.py", *pin["dependencies"]}
    if not required.issubset(objects) or objects[info["scope"]] != pin["tree_sha"]:
        raise ValueError(f"Missing objects for {key}")
    for relative, sha in objects.items():
        local(root, relative)
        if _git(root, "rev-parse", "--verify", "HEAD:" + relative) != sha:
            raise ValueError(f"Incorrect fixed object for {key}: {relative}")
    return path, dict(info, source_status="locked", lock_revision=revision,
                      objects=objects, tree_sha=pin["tree_sha"])


def locked_entry(project: Path, key: str, task: str):
    revision, pins = _lock(project, task)
    return _locked(key, pins[key], revision) if key in pins else None


def discover(project: Path, *, task: str = ""):
    root = project.expanduser().resolve(strict=True)
    revision, pins = _lock(root, task)
    for key, pin in pins.items():
        yield _locked(key, pin, revision)
    registered = set(pins)
    for repo, directory in sources(root).items():
        for path, info in _published(Path(directory), repo, trusted=True):
            if info["name"] not in pins:
                registered.add(info["name"])
                yield path, info
    for path, info in _local_entries(root):
        if info.get("name", path.parent.name) not in registered:
            yield path, info
