from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from markdown_it import MarkdownIt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.co_math.skills import load_skill_registry, suggest_skills


def questions(path):
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    blocks = [t for t in MarkdownIt().parse(source) if t.level == 0 and t.map
              and t.type in ("heading_open", "hr", "paragraph_open")]
    group = ""
    for index, token in enumerate(blocks):
        line = lines[token.map[0]].strip()
        if token.tag == "h2":
            group = line.removeprefix("## ").strip()
        if line == "**Query**":
            end = next((other.map[0] for other in blocks[index+1:]
                        if other.type in ("heading_open", "hr")), len(lines))
            # 早期题集使用项目旧名。
            target = "co-mathematician" if group == "AI4Math-Co-Mathematician" else group
            yield target, "\n".join(lines[token.map[1]:end]).strip()


def evaluate(workspace, rows, field):
    counts = {"n": 0, "top1": 0, "top3": 0}
    for expected, query in rows:
        if not expected or not query:
            raise ValueError("Missing label or question")
        result = suggest_skills(workspace, query, refresh=False)
        guesses = [r.get(field, "").split("/")[-1] for r in result]
        counts["n"] += 1
        counts["top1"] += int(expected in guesses[:1])
        counts["top3"] += int(expected in guesses[:3])
    if not counts["n"]:
        raise ValueError("Empty test group")
    return counts


def main():
    parser = argparse.ArgumentParser(description="Measure routing from a saved directory without running methods")
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--catalog", type=Path, help="Earlier public group list, for regression checks")
    parser.add_argument("--queries", type=Path, help="Local Markdown with level-two repository names and **Query**")
    args = parser.parse_args()
    registry = load_skill_registry(args.workspace)["skills"]
    items = ([item for group in json.loads(args.catalog.read_bytes()) for item in group["skills"]]
             if args.catalog else [r["catalog"] for r in registry if r.get("catalog")
                                   and r["name"] != "co-mathematician"])
    if len(items) != len({item["id"] for item in items}):
        raise ValueError("Ambiguous public IDs")
    results = {key: evaluate(args.workspace, ((r["id"], r[key]) for r in items), "name")
               for key in ("id", "zh", "en", "use_zh", "use_en")}
    if args.queries:
        results["repository"] = evaluate(args.workspace, questions(args.queries), "repository")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
