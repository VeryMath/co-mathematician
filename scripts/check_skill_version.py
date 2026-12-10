from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "scripts/skill-version.json"
CHECKER = "scripts/check_skill_version.py"
MARKER = "## Skill Version Check"


class GitError(RuntimeError):
    pass


def git(root, *args, allowed=(0,), timeout=20):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, env=env, timeout=timeout, check=False,
    )
    if result.returncode not in allowed:
        raise GitError(result.stderr.decode("utf-8", "replace").strip() or
                       f"git {args[0]} returned {result.returncode}")
    return result


def output(root, *args, **kwargs):
    return git(root, *args, **kwargs).stdout.decode("utf-8", "replace").strip()


def read_config(root):
    return json.loads((root / MANIFEST).read_text(encoding="utf-8"))


def object_id(root, commit, path):
    if path == ".":
        return output(root, "rev-parse", f"{commit}^{{tree}}")
    data = git(root, "ls-tree", "-z", commit, "--", path).stdout
    if not data:
        return None
    entry = data.rstrip(b"\0")
    header, name = entry.split(b"\t", 1)
    if os.fsdecode(name) != path:
        raise GitError(f"Unexpected Git tree entry for {path}")
    return header.split()[2].decode("ascii")


def source_paths(config, scope):
    paths = [scope, *config.get("dependencies", {}).get(scope, []),
             CHECKER, MANIFEST]
    return list(dict.fromkeys(paths))


def working_digest(root, paths):
    listed = git(root, "ls-files", "-z", "--cached", "--others",
                 "--exclude-standard", "--", *paths).stdout
    digest = hashlib.sha256()
    for raw in sorted(set(listed.split(b"\0")) - {b""}):
        path = root / os.fsdecode(raw)
        digest.update(len(raw).to_bytes(8, "big") + raw)
        if any(parent.is_symlink() for parent in path.parents if parent != root
               and root in parent.parents):
            raise GitError(f"Unsupported symlink ancestor: {path}")
        if path.is_symlink():
            digest.update(b"L" + hashlib.sha256(os.fsencode(os.readlink(path))).digest())
        elif path.is_file():
            digest.update(b"X" if path.stat().st_mode & stat.S_IXUSR else b"F")
            with path.open("rb") as handle:
                file_hash = hashlib.sha256()
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    file_hash.update(chunk)
            digest.update(file_hash.digest())
        elif path.exists():
            raise GitError(f"Unsupported tracked directory or submodule: {path}")
        else:
            digest.update(b"M")
    return digest.hexdigest()


def local_snapshot(root, config, scope):
    if Path(output(root, "rev-parse", "--show-toplevel")).resolve() != root.resolve():
        raise GitError("The Skill is not in its original repository checkout")
    commit = output(root, "rev-parse", "--verify", "HEAD")
    paths = source_paths(config, scope)
    objects = {path: object_id(root, commit, path) for path in paths}
    if any(value is None for value in objects.values()):
        raise GitError("A required Skill or shared source path is not committed")
    dirty = bool(git(root, "status", "--porcelain=v1", "-z",
                     "--untracked-files=all", "--ignore-submodules=none",
                     "--", *paths).stdout)
    return {
        "commit": commit, "tree_sha": objects[scope], "objects": objects,
        "working_sha256": working_digest(root, paths),
        "locally_modified": dirty,
    }


def remote_snapshot(root, config, scope, local, source_url):
    ref = "refs/heads/" + config["ref"]
    data = output(root, "ls-remote", "--exit-code", source_url, ref)
    records = [line.split("\t") for line in data.splitlines()]
    if len(records) != 1 or len(records[0]) != 2 or records[0][1] != ref:
        raise GitError("The upstream branch could not be uniquely identified")
    commit = records[0][0]
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise GitError("Invalid upstream commit ID")
    present = git(root, "cat-file", "-e", f"{commit}^{{commit}}",
                  allowed=(0, 1, 128)).returncode == 0
    if not present:
        git(root, "fetch", "--no-tags", "--no-recurse-submodules",
            "--no-write-fetch-head", source_url, commit, timeout=45)
    objects = {path: object_id(root, commit, path)
               for path in source_paths(config, scope)}
    result = {"commit": commit, "tree_sha": objects[scope], "objects": objects}
    if objects[scope] is None:
        status = "stale"
    elif any(value is None for value in objects.values()):
        status = "different_version"
    elif objects == local["objects"]:
        status = "up_to_date"
    elif git(root, "merge-base", "--is-ancestor", local["commit"], commit,
             allowed=(0, 1)).returncode == 0:
        status = "update_available"
    elif git(root, "merge-base", "--is-ancestor", commit, local["commit"],
             allowed=(0, 1)).returncode == 0:
        status = "local_ahead"
    else:
        status = "different_version"
    changes = output(root, "log", "-5", "--format=%h %s",
                     f'{local["commit"]}..{commit}', "--",
                     *source_paths(config, scope)).splitlines()
    return status, result, changes


def lock_path(task_dir, config, scope):
    key = hashlib.sha256((config["repository"] + ":" + scope).encode()).hexdigest()[:20]
    return task_dir / (config["repository"].split("/")[-1] + "-" + key + ".json")


def same_snapshot(left, right):
    return all(left[key] == right[key]
               for key in ("tree_sha", "objects", "working_sha256"))


def check_version(root, config, skill, task_dir=None, pin=False, source_url=None):
    root = root.resolve()
    skill = Path(skill)
    if not skill.is_absolute():
        skill = root / skill
    skill = skill.resolve()
    if skill.is_dir():
        skill = skill / "SKILL.md"
    if not skill.is_relative_to(root):
        raise ValueError("Skill path must resolve inside the trusted repository")
    path = skill.relative_to(root).as_posix()
    scope = config["skills"].get(path)
    if scope is None:
        raise ValueError(f"Unregistered Skill: {path}")
    result = {"repository": config["repository"], "ref": config["ref"],
              "skill": path, "scope": scope, "status": "unknown",
              "pinned": False, "checked_at": datetime.datetime.now(
                  datetime.timezone.utc).isoformat()}
    if task_dir is not None:
        task_dir = Path(task_dir).resolve()
        if task_dir.is_relative_to(root):
            raise ValueError("Use a task record directory outside the installed Skill repository")
        record_path = lock_path(task_dir, config, scope)
        result["record"] = str(record_path)
    else:
        record_path = None
        if pin:
            raise ValueError("--pin requires --task-dir")
    try:
        local = local_snapshot(root, config, scope)
    except (GitError, OSError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
        if record_path is not None and record_path.exists():
            result["status"] = "task_version_changed"
        return result
    result["local"] = local
    if record_path is not None and record_path.exists():
        previous = json.loads(record_path.read_text(encoding="utf-8"))
        if (previous["repository"] != config["repository"]
                or previous["scope"] != scope
                or not same_snapshot(previous["local"], local)):
            result["status"] = "task_version_changed"
            result["reason"] = "The task's pinned source has changed; do not continue on this version."
            return result
        result["status"] = "pinned"
        result["pinned"] = True
        result["upstream_status"] = previous["upstream_status"]
        result["remote"] = previous.get("remote")
        return result
    url = source_url or "https://github.com/" + config["repository"] + ".git"
    result["upstream_status"] = "unknown"
    try:
        status, remote, changes = remote_snapshot(root, config, scope, local, url)
        result.update(upstream_status=status, remote=remote, changes=changes)
        result["changelog_url"] = (
            "https://github.com/" + config["repository"] + "/blob/" +
            remote["commit"] + "/README.md"
        )
    except (GitError, OSError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
    result["status"] = ("locally_modified" if local["locally_modified"]
                        else result["upstream_status"])
    if record_path is not None and (pin or result["status"] == "up_to_date"):
        after = local_snapshot(root, config, scope)
        if not same_snapshot(local, after):
            result["status"] = "task_version_changed"
            result["reason"] = "Local files changed during version checking."
            return result
        record_path.parent.mkdir(parents=True, exist_ok=True)
        result["pinned"] = True
        try:
            with record_path.open("x", encoding="utf-8") as handle:
                json.dump(result, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
        except FileExistsError:
            previous = json.loads(record_path.read_text(encoding="utf-8"))
            if not same_snapshot(previous["local"], local):
                raise GitError("Another process pinned a different version")
    return result


def validate(root, config, base=None):
    tracked = {os.fsdecode(path) for path in
               git(root, "ls-files", "-z").stdout.split(b"\0") if path}
    skills = {path for path in tracked
              if path == "SKILL.md" or path.endswith("/SKILL.md")}
    if skills != set(config["skills"]):
        raise ValueError(f"Skill manifest mismatch: {skills ^ set(config['skills'])}")
    if not re.fullmatch(r"VeryMath/[A-Za-z0-9_.-]+", config["repository"]):
        raise ValueError("Expected a VeryMath upstream repository")
    git(root, "check-ref-format", "refs/heads/" + config["ref"])
    for path, scope in config["skills"].items():
        file = root / path
        relative = os.path.relpath(root / CHECKER, file.parent).replace(os.sep, "/")
        source = file.read_text(encoding="utf-8")
        if MARKER not in source or relative not in source:
            raise ValueError(f"Version check instruction missing or incorrect: {path}")
        if scope != "." and not file.is_relative_to(root / scope):
            raise ValueError(f"Skill scope does not contain {path}")
        for dependency in source_paths(config, scope):
            if not (root / dependency).exists():
                raise ValueError(f"Missing source path: {dependency}")
    for path in config["readmes"]:
        source = (root / path).read_text(encoding="utf-8")
        if "## Changelog" not in source and "## 更新记录" not in source:
            raise ValueError(f"Missing Changelog in {path}")
    if base and set(base) != {"0"}:
        changed = {os.fsdecode(path) for path in
                   git(root, "diff", "--name-only", "-z", base, "HEAD").stdout.split(b"\0")
                   if path}
        scopes = set(config["skills"].values()) - {"."}
        scopes.update(path for paths in config.get("dependencies", {}).values()
                      for path in paths)
        relevant = any(
            path in skills or path.endswith("/SKILL.md") or
            path in {CHECKER, MANIFEST} or
            any(path == scope or path.startswith(scope + "/") for scope in scopes)
            for path in changed
        )
        if relevant:
            for readme in config["readmes"]:
                diff = output(root, "diff", "--unified=0", base, "HEAD", "--", readme)
                dates = re.findall(r"(?m)^\+- \*\*(\d{4}-\d{2}-\d{2})\*\* — .+", diff)
                if not dates:
                    raise ValueError(f"Skill changes require a dated Changelog entry in {readme}")
                for date in dates:
                    datetime.date.fromisoformat(date)
    return {"ok": True, "skills": len(skills), "repository": config["repository"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill", help="Absolute or repository-relative SKILL.md path")
    parser.add_argument("--task-dir", type=Path, help="External directory for this task's version records")
    parser.add_argument("--pin", action="store_true", help="Record the user-selected local version")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--base", help="Base commit for CI changelog validation")
    args = parser.parse_args()
    config = read_config(ROOT)
    if args.validate:
        result = validate(ROOT, config, args.base)
    else:
        if not args.skill:
            parser.error("--skill is required")
        result = check_version(ROOT, config, args.skill, args.task_dir, args.pin)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if result.get("status") == "task_version_changed" else 0


if __name__ == "__main__":
    sys.exit(main())
