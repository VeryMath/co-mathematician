from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "scripts/skill-version.json"
CHECKER = "scripts/check_skill_version.py"
MARKER = "## Skill Version Check"
CATALOG = "scripts/skill-catalog.json"
PROTOCOL = 2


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


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate field: {key}")
        result[key] = value
    return result


def read_config(root, commit=None):
    source = ((root / MANIFEST).read_bytes() if commit is None
              else git(root, "show", f"{commit}:{MANIFEST}").stdout)
    config = json.loads(source, object_pairs_hook=_pairs)
    if type(config.get("schema_version", 1)) is not int or config.get("schema_version", 1) not in (1, PROTOCOL):
        raise ValueError("Unsupported manifest protocol. Upgrade the checker before proceeding.")
    if not re.fullmatch(r"VeryMath/[A-Za-z0-9][A-Za-z0-9_.-]*", config["repository"]):
        raise ValueError("Invalid VeryMath repository")
    if not isinstance(config["skills"], dict) or not isinstance(config.get("dependencies", {}), dict):
        raise ValueError("Expected Skill and dependency mappings")
    for path in (*config["skills"], *config["skills"].values()):
        validate_path(path)
    for source in config.get("dependencies", {}):
        dependency_paths(config, source)
    if config.get("schema_version", 1) == PROTOCOL:
        names = set()
        for path, package in config["packages"].items():
            if path in (".", "skills") or config["skills"].get(validate_path(path)+"/SKILL.md") != path:
                raise ValueError(f"Invalid package scope {path}")
            if not isinstance(package.get("aliases", []), list):
                raise ValueError(f"Invalid alias list for {path}")
            for identity in [package["id"], *package.get("aliases", [])]:
                if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", identity) or identity in names:
                    raise ValueError(f"Duplicate or invalid public ID or alias: {identity}")
                names.add(identity)
    elif "packages" in config:
        raise ValueError("Package releases require manifest protocol 2")
    return config


def validate_path(path):
    if (not isinstance(path, str) or not path or "\\" in path or ":" in path
            or path.startswith(("/", "-")) or ".." in PurePosixPath(path).parts
            or ".git" in PurePosixPath(path).parts or str(PurePosixPath(path)) != path
            or any(c in path for c in "*?[\0\n\r")):
        raise ValueError(f"Unsafe repository path: {path!r}")
    return path


def public_packages(config):
    # 仓库导航和包内模块不能单独安装。旧格式从映射关系推断。
    if "packages" in config:
        return config["packages"]
    return {scope: {"id": PurePosixPath(scope).name}
            for path, scope in config["skills"].items()
            if path == scope + "/SKILL.md" and scope not in (".", "skills")}


def dependency_paths(config, scope):
    result, active = [], set()
    def visit(node):
        validate_path(node)
        if node in active:
            raise ValueError(f"Circular dependency at {node}")
        if node in result:
            return
        active.add(node)
        result.append(node)
        edges = config.get("dependencies", {}).get(node, [])
        if not isinstance(edges, list) or any(not isinstance(item, str) for item in edges):
            raise ValueError(f"Expected a path list for {node}")
        if len(set(edges)) != len(edges):
            raise ValueError(f"Repeated dependency for {node}")
        for child in sorted(edges):
            visit(child)
        active.remove(node)
    visit(scope)
    return result


def effective_config(config, scope):
    # 对运行行为有影响的配置进入比较，名称翻译、其他包的发布记录只用于目录。
    included = dependency_paths(config, scope)
    return {
        "repository": config["repository"],
        "scope": scope,
        "entrypoints": {p: s for p, s in config["skills"].items() if s in included},
        "dependencies": {p: sorted(set(config.get("dependencies", {}).get(p, []))) for p in included},
        "runtime": {p: config.get("packages", {}).get(p, {}).get("runtime", {}) for p in included},
        "policy": config.get("policy", {}),
    }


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
    paths = [*dependency_paths(config, scope), CHECKER, MANIFEST]
    return list(dict.fromkeys(paths))


def snapshot_at(root, commit, scope, config=None):
    config = read_config(root, commit) if config is None else config
    objects = {path: object_id(root, commit, path) for path in source_paths(config, scope)}
    return {
        "commit": commit, "tree_sha": objects[scope], "objects": objects,
        "effective": effective_config(config, scope),
        "protocol": config.get("schema_version", 1),
        "release": public_packages(config).get(scope, {}),
        "catalog": object_id(root, commit, CATALOG),
    }


def changes_between(left, right):
    old, new = left["objects"], right["objects"]
    scope = left["effective"]["scope"]
    path_changes = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
    flags = []
    if left["protocol"] != right["protocol"] or CHECKER in path_changes:
        flags.append("protocol")
    if left["effective"] != right["effective"]:
        flags.append("configuration")
    other = right["effective"]["scope"]
    if scope in path_changes or other in path_changes:
        flags.append("package")
    if any(p not in (scope, other, MANIFEST, CHECKER) for p in path_changes):
        flags.append("dependency")
    if (MANIFEST in path_changes or left.get("catalog") != right.get("catalog")) and not flags:
        flags.append("catalog")
    return flags, path_changes


def impact(before, after, flags):
    if not set(flags) - {"catalog", "repin"}:
        return "none"
    if before == after and set(flags) & {"package", "dependency", "configuration"}:
        return "unknown"
    return after.get("result_impact", "unknown")


def resolve_commit(root, ref):
    return output(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def release_report(root, base, head="HEAD"):
    base, head = resolve_commit(root, base), resolve_commit(root, head)
    old, new = read_config(root, base), read_config(root, head)
    if old["repository"] != new["repository"]:
        raise ValueError("Repository identity has changed")
    before, after = public_packages(old), public_packages(new)
    rows = []
    for key in sorted(before.keys() | after.keys()):
        package = after.get(key, before.get(key))
        changed_paths = []
        if key not in before:
            flags = ["added"]
        elif key not in after:
            flags = ["removed"]
        else:
            flags, changed_paths = changes_between(
                snapshot_at(root, base, key, old), snapshot_at(root, head, key, new))
        relevant = bool(set(flags) - {"catalog"})
        rows.append({"scope": key, "id": package["id"], "changes": flags,
                     "changed_paths": changed_paths,
                     "before": before.get(key, {}).get("version"),
                     "after": after.get(key, {}).get("version"),
                     "result_impact": impact(before.get(key, {}), after.get(key, {}), flags),
                     "dependents": sorted(p for p in after if p != key and
                                          any(d == key or d.startswith(key + "/")
                                              for d in dependency_paths(new, p)[1:])),
                     "notes": package.get("change", ""),
                     "checks": package.get("checks", []) if relevant else []})
    return {"repository": new["repository"], "base": base, "head": head, "packages": rows}


def report_summary(report):
    lines = ["## Skill version impact", "",
             "This comparison reads Git objects. Execution results belong to the test jobs.", "",
             "| Method | Change | Result impact | Used by | Declared checks |",
             "| --- | --- | --- | --- | --- |"]
    for row in report["packages"]:
        change = ", ".join(row["changes"]) or "unchanged"
        checks = str(len(row["checks"])) if row["checks"] else "none requested"
        if set(row["changes"]) - {"catalog"} and not row["checks"]:
            checks = "manual review needed"
        users = ", ".join(row["dependents"]) or "—"
        lines.append(f"| {row['id']} | {change} | {row['result_impact']} | {users} | {checks} |")
    return "\n".join(lines)


def working_digest(root, paths, *, historical_manifest=None):
    listed = git(root, "ls-files", "-z", "--cached", "--others",
                 "--exclude-standard", "--", *paths).stdout
    digest = hashlib.sha256()
    for raw in sorted(set(listed.split(b"\0")) - {b""}):
        path = root / os.fsdecode(raw)
        digest.update(len(raw).to_bytes(8, "big") + raw)
        if any(parent.is_symlink() for parent in path.parents if parent != root
               and root in parent.parents):
            raise GitError(f"Unsupported symlink ancestor: {path}")
        if historical_manifest is not None and raw == os.fsencode(MANIFEST):
            digest.update(b"F" + hashlib.sha256(historical_manifest).digest())
        elif path.is_symlink():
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
    committed = read_config(root, commit)
    snapshot = snapshot_at(root, commit, scope, config)
    if any(value is None for value in snapshot["objects"].values()):
        raise GitError("A required Skill or shared source path is not committed")
    paths = [p for p in snapshot["objects"] if p != MANIFEST]
    dirty = bool(git(root, "status", "--porcelain=v1", "-z",
                     "--untracked-files=all", "--ignore-submodules=none",
                     "--", *paths).stdout)
    snapshot.update(working_sha256=working_digest(root, paths), locally_modified=(
        dirty or effective_config(committed, scope) != snapshot["effective"]
        or committed.get("schema_version", 1) != snapshot["protocol"]
        or public_packages(committed).get(scope, {}) != snapshot["release"]))
    return snapshot


def fetch_head(root, config, source_url):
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
    return commit


def remote_snapshot(root, config, scope, local, source_url, remote_commit=None):
    commit = remote_commit or fetch_head(root, config, source_url)
    upstream = read_config(root, commit)
    if upstream["repository"] != config["repository"]:
        raise ValueError("Unexpected upstream identity")
    result = snapshot_at(root, commit, scope, upstream)
    flags, paths = changes_between(local, result)
    result.update(change_types=flags, changed_paths=paths)
    if result["tree_sha"] is None or scope not in upstream["skills"].values():
        status = "stale"
    elif any(value is None for value in result["objects"].values()):
        status = "different_version"
    elif not set(flags) - {"catalog"}:
        status = "up_to_date"
    elif git(root, "merge-base", "--is-ancestor", local["commit"], commit,
             allowed=(0, 1)).returncode == 0:
        status = "update_available"
    elif git(root, "merge-base", "--is-ancestor", commit, local["commit"],
             allowed=(0, 1)).returncode == 0:
        status = "local_ahead"
    else:
        status = "different_version"
    changes = [] if status == "up_to_date" else output(root, "log", "-5", "--format=%h %s",
                     f'{local["commit"]}..{commit}', "--",
                     *sorted(set(source_paths(config, scope)) | set(source_paths(upstream, scope)))).splitlines()
    return status, result, changes


def lock_path(task_dir, config, scope):
    key = hashlib.sha256((config["repository"] + ":" + scope).encode()).hexdigest()[:20]
    return task_dir / (config["repository"].split("/")[-1] + "-" + key + ".json")


def same_snapshot(left, right):
    if "effective" not in left or "effective" not in right:
        return all(left[key] == right[key] for key in ("tree_sha", "objects", "working_sha256"))
    flags, _ = changes_between(left, right)
    return not set(flags) - {"catalog"} and left["working_sha256"] == right["working_sha256"]


def matches_record(root, previous, local, config, scope):
    if previous["repository"] != config["repository"] or previous["scope"] != scope:
        return False
    old = previous["local"]
    if "effective" in old:
        return same_snapshot(old, local)
    # 旧任务保存整份清单。先核对全部内容，再判断是否只有无关目录变化。
    legacy = dict(local, working_sha256=working_digest(root, source_paths(config, scope)))
    if same_snapshot(old, legacy):
        return True
    if (old["locally_modified"] or local["locally_modified"]
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", old["commit"])):
        return False
    if git(root, "cat-file", "-e", old["commit"] + "^{commit}", allowed=(0, 1, 128)).returncode:
        return False
    original = snapshot_at(root, old["commit"], scope)
    if old["objects"] != original["objects"] or old["tree_sha"] != original["tree_sha"]:
        return False
    if changes_between(original, local)[0] != ["catalog"]:
        return False
    manifest = git(root, "show", old["commit"] + ":" + MANIFEST).stdout
    return old["working_sha256"] == working_digest(
        root, source_paths(config, scope), historical_manifest=manifest)


def create_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as handle:
        temporary = Path(handle.name)
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink()


def check_version(root, config, skill, task_dir=None, pin=False, source_url=None, *,
                  offline=False, remote_commit=None):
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
        if record_path.is_symlink():
            raise ValueError("A task record must be a regular file")
        previous = json.loads(record_path.read_bytes(), object_pairs_hook=_pairs)
        if not matches_record(root, previous, local, config, scope):
            result["status"] = "task_version_changed"
            result["reason"] = "The task's pinned source has changed; do not continue on this version."
            return result
        result["status"] = "pinned"
        result["pinned"] = True
        result["pinned_commit"] = previous["local"]["commit"]
        result["upstream_checked_at"] = previous["checked_at"] if previous.get("remote") else None
        result["last_upstream_status"] = previous["upstream_status"]
        result["upstream_status"] = "unknown" if offline else previous["upstream_status"]
        result["remote"] = previous.get("remote")
        return result
    url = source_url or "https://github.com/" + config["repository"] + ".git"
    result["upstream_status"] = "unknown"
    if offline:
        result["reason"] = "Offline comparison requested. Upstream has not been checked."
    else:
        try:
            status, remote, changes = remote_snapshot(root, config, scope, local, url, remote_commit)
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
        after = local_snapshot(root, read_config(root), scope)
        if not same_snapshot(local, after):
            result["status"] = "task_version_changed"
            result["reason"] = "Local files changed during version checking."
            return result
        result["pinned"] = True
        result["pinned_commit"] = local["commit"]
        result["reproducible_from_git"] = not local["locally_modified"]
        try:
            create_record(record_path, result)
        except FileExistsError:
            previous = json.loads(record_path.read_bytes(), object_pairs_hook=_pairs)
            if not matches_record(root, previous, local, config, scope):
                raise GitError("Another process pinned a different version")
            result["pinned_commit"] = previous["local"]["commit"]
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
    if config.get("schema_version", 1) == PROTOCOL:
        entries = config["packages"]
        scopes = {s for p,s in config["skills"].items() if s != "skills" and p == s+"/SKILL.md"}
        if set(entries) != scopes:
            raise ValueError("Public package metadata does not match the declared entrypoints")
        names = set()
        for scope, package in entries.items():
            name = package["id"]
            if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or name in names:
                raise ValueError(f"Duplicate or invalid ID: {name}")
            names.add(name)
            if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[a-z][a-z0-9.-]*)?", package["version"]):
                raise ValueError(f"Invalid release version for {name}")
            if package["channel"] not in ("stable", "preview") or (
                package["channel"] == "stable" and "-" in package["version"]
            ):
                raise ValueError(f"Invalid release channel for {name}")
            if package["result_impact"] not in ("none","implementation","mathematical","unknown"):
                raise ValueError(f"Invalid result impact for {name}")
            if not package["change"].strip() or not isinstance(package["checks"], list):
                raise ValueError(f"Expected a change note and check instructions for {name}")
            if not all(isinstance(test, str) and test.strip() for test in package["checks"]):
                raise ValueError(f"Invalid check instructions for {name}")
        if config["repository"] != "VeryMath/co-mathematician":
            data = json.loads((root/CATALOG).read_bytes(), object_pairs_hook=_pairs)
            listed = [s["id"] for s in data["skills"]]
            if data["repo"] != config["repository"].split("/")[1] or len(listed) != len(names) or set(listed) != names:
                raise ValueError("Bilingual catalog differs from the public manifest")
            if CATALOG not in tracked:
                raise ValueError("Track the bilingual catalog")
    for parent in config.get("dependencies", {}):
        dependency_paths(config, parent)
        if not (root / parent).exists():
            raise ValueError(f"Unknown dependency source: {parent}")
        if not any(parent in dependency_paths(config, scope) for scope in set(config["skills"].values())):
            raise ValueError(f"Unreachable dependency source: {parent}")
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
            if (not (root / dependency).exists()
                    or not (root / dependency).resolve().is_relative_to(root.resolve())):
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
            path in {CHECKER, MANIFEST, CATALOG} or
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--validate", action="store_true")
    group.add_argument("--report", action="store_true", help="Compare two committed releases")
    group.add_argument("--batch", action="store_true", help="Check all public packages in this checkout")
    parser.add_argument("--offline", action="store_true", help="Do not contact upstream")
    parser.add_argument("--summary", action="store_true", help="Show a Markdown release report")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--root", type=Path, default=ROOT, help="Inspect another trusted checkout")
    parser.add_argument("--base", help="Base commit for CI changelog validation")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    config = read_config(root)
    if args.summary and not args.report:
        parser.error("--summary requires --report")
    if args.skill and (args.batch or args.validate or args.report):
        parser.error("--skill is a single-package operation")
    if args.validate:
        result = validate(root, config, args.base)
    elif args.report:
        if not args.base:
            parser.error("--report requires --base")
        result = release_report(root, args.base, args.head)
        if args.summary:
            print(report_summary(result))
            return 0
    elif args.batch:
        scopes = list(public_packages(config))
        need_remote = any(not args.task_dir or not lock_path(args.task_dir, config, s).exists()
                          for s in scopes)
        remote = None
        unavailable = ""
        if need_remote and not args.offline:
            try:
                remote = fetch_head(root, config, "https://github.com/" + config["repository"] + ".git")
            except (GitError, OSError, subprocess.TimeoutExpired) as exc:
                unavailable = str(exc)
        rows = [check_version(root, config, scope, args.task_dir, args.pin, offline=args.offline or bool(unavailable),
                              remote_commit=remote) for scope in scopes]
        result = {"repository": config["repository"], "packages": rows}
        if unavailable:
            result.update(upstream_status="unknown", reason=unavailable)
            for row in rows:
                if not row["pinned"] and row.get("upstream_status") == "unknown":
                    row["reason"] = unavailable
        if any(p["status"] == "task_version_changed" for p in rows):
            result["status"] = "task_version_changed"
    else:
        if not args.skill:
            parser.error("--skill is required")
        result = check_version(root, config, args.skill, args.task_dir, args.pin, offline=args.offline)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if result.get("status") == "task_version_changed" else 0


if __name__ == "__main__":
    sys.exit(main())
