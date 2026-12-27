from __future__ import annotations

from collections import Counter
import hashlib
import math
import re
import unicodedata
from pathlib import Path
from typing import Any

import frontmatter
from markdown_it import MarkdownIt

from .records import edit_workspace, local, read_record, write_record, write_text
from .schemas import utc_timestamp
from .skill_sources import SKILL_ROOT, discover, locked_entry

REGISTRY_JSON = "skill_registry.json"
REGISTRY_MD = "SKILL_REGISTRY.md"

COMMON_CJK_MATH_ALIASES: dict[str, tuple[str, ...]] = {
    "优化": ("optimization", "optimize", "optimizer"),
    "流形": ("manifold",),
    "半定": ("semidefinite", "sdp"),
    "锥": ("cone", "conic"),
    "非线性": ("nonlinear",),
    "矩阵": ("matrix", "matrices"),
    "证明": ("proof", "prove"),
    "形式化": ("formal", "formalization"),
    "文献": ("literature", "reference"),
    "引用": ("citation", "provenance"),
    "审查": ("review", "reviewer"),
    "工作区": ("workspace",),
    "研究": ("research",),
}


def refresh_skill_registry(
    workspace: str | Path,
    *,
    repo_root: str | Path = ".",
    task: str = "",
) -> dict[str, Any]:
    skills = [_skill_entry(path, info) for path, info in discover(Path(repo_root), task=task)]
    skills.sort(key=lambda item: (item["name"], item["path"]))
    names = Counter(item["name"] for item in skills)
    for item in skills:
        if names[item["name"]] > 1:
            item["ambiguous"] = True
    registry = {
        "generated_at": utc_timestamp(),
        "skill_root": SKILL_ROOT.as_posix(),
        "task": task,
        "skills": skills,
    }
    with edit_workspace(workspace) as root:
        project = local(root, "project")
        write_record(project / REGISTRY_JSON, registry, replace=True)
        write_text(project / REGISTRY_MD, _registry_markdown(registry), replace=True)
    return registry


def suggest_skills(
    workspace: str | Path,
    query: str,
    *,
    repo_root: str | Path = ".",
    refresh: bool = False,
    limit: int = 3,
    task: str = "",
) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValueError("Expected a positive limit")
    registry = (
        refresh_skill_registry(workspace, repo_root=repo_root, task=task)
        if refresh
        else load_skill_registry(workspace)
    )
    if registry.get("task", "") != task:
        raise ValueError("The saved directory belongs to a different task. Refresh it.")
    query = _normalize(query)
    if not query:
        return []

    documents = [_document(s) for s in registry["skills"]]
    counts = Counter(word for doc in documents for word in doc)
    weights = {word: 1 + math.log((len(documents)+1)/(total+1)) for word, total in counts.items()}
    terms = _terms(query)
    translated = {word for phrase, aliases in COMMON_CJK_MATH_ALIASES.items()
                  if phrase in query for word in aliases if word not in query}
    matches: list[dict] = []
    for skill, doc in zip(registry["skills"], documents):
        name = _normalize(skill["name"])
        catalog = skill.get("catalog", {})
        labels = [name, *(_normalize(catalog.get(k, "")) for k in ("zh", "en"))]
        aliases = [_normalize(alias) for alias in catalog.get("aliases", [])]
        exact = query in labels
        phrase = next((v for v in labels + aliases if len(v) > 1 and v in query), "")
        common = terms & doc.keys()
        if not (exact or phrase or common):
            continue
        ordered = sorted(common, key=lambda w: (-weights[w] * doc[w], -len(w), w))
        literal = [w for w in ordered if w not in translated]
        if catalog and not (exact or phrase) and len(query) > 4 and len(literal) == 1 and literal[0] in {
            "分析", "研究", "翻译", "文章", "问题", "使用", "检查", "数据", "时间", "计算", "方法",
            "证明", "目标", "版本", "模型", "工作", "结果", "help", "check", "paper", "analysis",
        }:
            continue
        score = sum(weights[w]**2 * doc[w] * (0.2 if w in translated and catalog else 1)
                    for w in ordered)
        length = math.sqrt(sum((weights[w]*boost)**2 for w, boost in doc.items()))
        score = score / max(length, 1)
        if not (exact or phrase) and (score < 0.22 or
                (len(common) == 1 and counts[ordered[0]] > max(2, len(documents)/3))):
            continue
        priority = 10000 if exact else 1000 if name == phrase else 100 if query in aliases else 0
        if not exact and any(len(word) > 1 and word in query for word in
                             _normalize(catalog.get("keywords", "")).split()):
            score += 0.8
        if not exact and name.endswith("-helper") and name.removesuffix("-helper") not in query:
            score *= 0.55
        terms_to_show = [word for word in literal if not any(
            word != other and word in other for other in literal)]
        match = dict(skill, score=round(priority + (4 if phrase else 0) + score, 4),
                     matched=[phrase] if phrase else (terms_to_show or ordered)[:3])
        language = "zh" if re.search(r"[\u3400-\u9fff]", query) else "en"
        for field in ("use", "input", "check", "exclude", "runtime"):
            match[field] = catalog.get(f"{field}_{language}", "")
        match["use"] = match["use"] or skill.get("description", "")
        matches.append(match)

    matches.sort(key=lambda item: (-item["score"], item["name"], item["path"]))
    return matches[:limit]


def load_skill_registry(workspace: str | Path) -> dict[str, Any]:
    path = local(Path(workspace), Path("project") / REGISTRY_JSON)
    if not path.exists():
        return {"skill_root": SKILL_ROOT.as_posix(), "skills": []}
    data = read_record(path)
    if not isinstance(data.get("skills"), list):
        raise ValueError("Invalid skill directory")
    return data


def _skill_entry(path: Path, info: dict) -> dict:
    contents = path.read_bytes()
    meta, title = parse_skill(contents.decode("utf-8-sig"))
    name = info.get("name") or meta.get("name") or path.parent.name
    return dict(info, name=name, description=meta.get("description", ""), title=title or name,
                directory=Path(info["path"]).parent.as_posix(),
                entry_sha256=hashlib.sha256(contents).hexdigest())


def locate(project: Path, skill: str, *, task: str = "", skill_path: str = "") -> tuple[Path, dict]:
    pinned = locked_entry(project.resolve(strict=True), skill, task)
    if pinned:
        path, info = pinned
        if skill_path and info["path"] != skill_path:
            raise ValueError(f"Use the recorded location of {skill}")
        return path, _skill_entry(path, info)
    matches = []
    for path, info in discover(project, task=task):
        if skill_path and info["path"] != skill_path:
            continue
        if info.get("name") and info["name"] != skill:
            continue
        entry = _skill_entry(path, info)
        if entry["name"] == skill:
            matches.append((path, entry))
    if len(matches) != 1:
        raise ValueError(f"Found {len(matches)} matches for {skill}. Check sources and --skill-path.")
    return matches[0]


def parse_skill(text: str) -> tuple[dict[str, str], str]:
    values, body = frontmatter.parse(text, handler=frontmatter.YAMLHandler())
    meta = {str(key): value for key, value in values.items() if isinstance(value, str)}
    tokens = MarkdownIt().parse(body)
    title = next((tokens[i+1].content for i, token in enumerate(tokens)
                  if token.type == "heading_open" and token.tag == "h1"), "")
    return meta, title


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    value = re.sub(r"(?<=[a-z0-9])(?=[\u3400-\u9fff])|(?<=[\u3400-\u9fff])(?=[a-z0-9])", " ", value)
    return " ".join(value.split())


def _terms(text: str) -> set[str]:
    tokens = {w for w in re.findall(r"[a-z0-9]+", text) if len(w) > 1}
    tokens.difference_update("the and that to is for in as or by of an with this can how do when on from".split())
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        for size in (2, 3, 4):
            tokens.update(run[i:i+size] for i in range(len(run)-size+1))
    for phrase, aliases in COMMON_CJK_MATH_ALIASES.items():
        if phrase in text:
            tokens.update(aliases)
    return tokens


def _document(skill: dict) -> dict[str, float]:
    catalog = skill.get("catalog", {})
    doc = {}
    for boost, fields in [
        (0.8, [catalog.get(k, "") for k in ("input_zh", "input_en", "check_zh", "check_en")]),
        (1.0, [skill["description"], skill["title"]]),
        (1.5, [catalog.get(k, "") for k in ("use_zh", "use_en")]),
        (2.5, [catalog.get("keywords", ""), *catalog.get("aliases", [])]),
        (3.0, [skill["name"], catalog.get("zh", ""), catalog.get("en", "")]),
    ]:
        for term in _terms(_normalize(" ".join(fields))):
            doc[term] = boost
    return doc


def _registry_markdown(registry: dict[str, Any]) -> str:
    lines = [
        "# Project Skill Registry",
        "",
        "Generated by `co-math refresh-skills` from project copies, registered sources and fixed versions.",
        "",
        f"- skill_root: `{registry.get('skill_root', SKILL_ROOT.as_posix())}`",
        f"- generated_at: `{registry.get('generated_at', '')}`",
        "",
        "## Skills",
        "",
    ]
    skills = registry.get("skills", [])
    if not skills:
        lines.append("No project-local skills were found.")
    for skill in skills:
        lines.extend(
            [
                f"### {skill.get('name', '')}",
                "",
                f"- path: `{skill.get('path', '')}`",
                f"- source: {skill['source_status']} {skill.get('commit', '')}",
                f"- version: {skill.get('version') or 'unversioned'}",
                f"- description: {skill.get('description', '')}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"
