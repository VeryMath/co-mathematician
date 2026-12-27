---
name: co-mathematician
description: Use when creating, continuing, reviewing, or completing a durable coding-agent-driven mathematical research project.
---

# Co-Mathematician

Use the repository files as durable project memory. The active coding-agent
conversation coordinates the work; `co-math` only manages project files and
reports their current state.

## Project Lifecycle

- Create a project with `co-math new "<name>"`. Return the new path and ask the
  user to open that directory. Do not start the research in the creation
  conversation.
- Use `co-math list` to find existing projects.
- At the start of a project session, run `co-math resume --project .`.
  Inspect existing projects with `co-math doctor --diff`. Preserve local
  instructions. Use `upgrade --expected-sha256` only after the user chooses
  the packaged guidance. A local backup keeps the previous guidance.
- Before closing or handing off a session, update the Recent Progress, Open
  Questions, and Next Action sections in `workspace/project/PROJECT_STATUS.md`.
  Name the relevant report and the specific step that needs attention.
- When unsure what to do, run `co-math next --project .` and take only the next
  useful action.
- Ask the user to confirm before archiving finished work with
  `co-math archive --project .`. Archiving never deletes research files. Use
  `co-math reopen --project .` to continue later.

Keep replies short: current situation, first blocker if any, and one next action.

## Research Workflow

1. Read `AGENTS.md` and the current files under `workspace/project/`.
2. Respect the selected document language. Ask for any missing choices.
   Clarify the question and available materials, desired outcome, and what
   evidence could change the user's view. For beginners include one example,
   one boundary case and the prerequisites. For researchers state quantifiers,
   known results, open steps and resources. Preserve notes even if the user
   stops after understanding an example, reproducing a result or identifying a gap.
3. Run `co-math suggest-skills --query "..." ` to search the project copies and
   registered repositories. Use `co-math skill-source locate --skill ID` to read
   the selected method and follow its workflow. When resuming a fixed task, use
   its `--task` on lookup, location and `skill-handoff`. Record relative program
   and output paths for reproducible work. Manual work remains possible without
   any domain Skill.
4. Record the question in `workspace/project/GOALS.yaml`. Use `propose-goal`
   with the expected revision (0 for a new goal), statement, assumptions and
   acceptance criteria. Include mandatory claim ids with `--require-claim`.
5. Wait for explicit user confirmation of that revision and record the exact
   decision via `confirm-goal` with the returned revision and SHA-256. Never
   manufacture a confirmation. Start work only under an approved goal.
6. Save proof attempts, computations, literature notes, failed routes, and
   uncertainty in the workstream directory. Reuse upstream files with
   `co-math new-workstream --input <workspace-relative-path>`; read the links in
   `inputs.md` and keep shared inputs unchanged instead of copying them.
7. Write substantive `## Provenance`, `## Uncertainty` and
   `## Failed Explorations` sections. Use `review-queue` for the precise
   version of each claim and report. An independent reviewer must read the
   sources and check the argument before using `review` with the matching
   fingerprint and their own reasoning. Preserve self-checks as `self-check`.
   A person or agent involved in authorship cannot provide independent approval.
   Record an objection with `--decision dispute`, evidence and a review question.
8. Create a linked outline with `co-math render-final --workspace workspace --outline`.
   Read the linked source reports and write `workspace/final/working_paper.md`.
   Explain the question and assumptions, order the results by mathematical
   dependency, and place each limitation near the result it affects.
   Keep links to the original reports, evidence, and review records.
   For a partial paper use `render-final`. Before generating a complete paper
   run `check-gate --gate project_completion` and `render-final --complete`.
   A handwritten manuscript remains an editable draft. Preserve existing edits.

## Joining and handing over work

Use `join` to inspect goals, members, assignments and available tasks.
Personal projects use `solo`. In a team, register actual participants with
`add-member`. Keep human owners, executing agents and independent reviewers
distinct. Read `next --mine MEMBER`. Use `claim-workstream` with the current
task revision. Use `handoff TASK` to inspect inputs, results and remaining work.
Transfer with `--member`, `--to`, `--expected-revision`, `--result`,
`--unresolved`, `--next-action` and `--criteria`. Preserve contribution history.
Use the team's existing private repository or local files. Keep credentials,
private conversations and personal drafts out of shared project records.

## Recording Key Claims

Use `record-claim ID --workstream-id TASK --expected-revision N --record PATH`.
Supply a workspace-relative YAML record with statement, assumptions, judgment
(supported, refuted, open), evidence (kind, path, scope), authors, contributors
and dependencies such as `C1@1`. Keep a counterexample with the exact hypotheses
it satisfies. State the scope of numerical observations and record verification
as tested, unverified or failed. Use a new id for a new problem variant.
Link to the saved revision in the report. After changes, inspect `impact ID`
and request review of affected results. Never overwrite an earlier revision.
Use `#page=12` for PDF page 12 and `#paragraph=3` for the third paragraph
of a text document. External sources can use DOI or arXiv links.

When the user requests Lean verification, check the selected claim in the
project's Lean environment. Save the Lean declaration and verification output.
Record compilation, unfinished proofs, axioms, and correspondence with the
original claim separately from the independent review of the mathematical report.

## Durable Files

```text
workspace/project/       question, goals, status, messages
workspace/workstreams/   proofs, computations, literature, failures, reviews
workspace/final/         final working paper
```

Important claims must point to user input, literature, a proof, a computation,
or a review. Keep failed attempts and unresolved uncertainty visible.
