---
name: co-mathematician
description: Use when creating, continuing, reviewing, or completing a durable coding-agent-driven mathematical research project.
---


## Skill Version Check

Before using this Skill for a research task, resolve this SKILL.md to its actual source file (follow installation symlinks). The shared checker is `../scripts/check_skill_version.py` relative to this file's directory. Run it with Python 3.10+ and Git; use one absolute task-record directory outside the installed repository for the entire research task:

    python "<absolute checker path>" --skill "<absolute SKILL.md path>" --task-dir "<absolute task record directory>"

If `pinned=true`, use that version and keep it unchanged; repeat this check when reloading the Skill. For `update_available`, `different_version`, `local_ahead`, `stale`, or `locally_modified`, briefly show the upstream status and available change summary, then ask whether to keep the current version or update. Never overwrite local modifications or automatically update. After the user chooses the version, rerun with `--pin` and the same task directory. An approved update must be checked again from the updated checkout before pinning. For `unknown`, report the reason; if a local Git snapshot is available and the user chooses to proceed, pin it without claiming it is current. If the checker or Git checkout is unavailable, report that version verification is unavailable. On `task_version_changed`, stop using the changed Skill for the current task. Never delete or replace an existing task record to bypass this check.

# Co-Mathematician

Import the folder containing this file as one Skill in EduWork. Check that
EduWork can run `co-math --help`. The CLI is available through the
[Co-Math installation instructions](https://github.com/VeryMath/co-mathematician#manual-installation).

- For a new project, run `co-math new "<name>"`. Use `--projects-home` if the
  user specifies a parent directory. Return the project path and have the
  user open it in EduWork before starting research.
- For an existing project, use `co-math list` if its location is unknown.
  Open the selected project and run `co-math resume --project .` from its root.

Read the project's `AGENTS.md` and `.agents/skills/co-mathematician/SKILL.md`.
Follow those instructions for goals, research work, review, and the working
paper. Keep the research files in that project.
