# Personal and team research

[中文说明](research-workflows.zh-CN.md) · [Project guide](../README.md)

Run workflow commands in the project folder. Questions, tasks, claims and
reviews live in ordinary files. A project works without a domain Skill, model
configuration or team account. The browser reads saved material. Your private
repository or operating system controls access.

## Starting with a question or a source

```bash
co-math new Cycles --language English --question 'Does every connected graph with at least as many edges as vertices have a Hamilton cycle?' --outcome 'Proof or counterexample' --reconsider 'A graph satisfying every hypothesis with no Hamilton cycle'
```

You can also use `--material` alone to describe an existing paper, program or
computation. Open the returned folder and run `co-math resume` and
`co-math next --mine`. Clarify the available material, intended result and
what would change your mind. Ask for an example, a boundary case and prerequisites,
or specify quantifiers, notation and the open step. A personal study may stop
after understanding a result, reproducing it, finding a counterexample or
isolating a gap. Save notes in `workspace/project/notes/` and the next action
in `PROJECT_STATUS.md`.

A triangle with one pendant edge has four vertices, four edges and a cycle.
Its degree-one vertex cannot belong to a cycle. Record the existence of a
cycle separately from the existence of a Hamilton cycle.

## Goal revisions and decisions

```bash
co-math propose-goal G1 --expected-revision 0 --statement 'Check whether the hypotheses guarantee a Hamilton cycle' --assumptions 'Finite simple connected undirected graph, n ≥ 3, m ≥ n' --criteria 'A proof or counterexample satisfying every hypothesis' --require-claim C2 --json
```

Use expected revision 0 for a new goal. Read the returned revision and SHA-256
and have the researcher inspect the statement, assumptions and acceptance
criteria. Only record an explicit decision for that version. Shell variables
in the examples stand for values obtained from your project and participants.

```bash
co-math confirm-goal G1 --by solo --expected-revision "$GOAL_REVISION" --expected-sha256 "$GOAL_SHA" --confirmation "$USER_DECISION"
co-math check-gate --gate goal_approval --goal-id G1
co-math new-workstream --goal-id G1 --title 'Four-vertex counterexample' --kind proof --json
```

Personal projects default to `solo`. In a team, record the lead's member id.
To change assumptions or criteria, call `propose-goal` with the current revision
and complete new content. The old decision stays in the history. The new draft
lists affected tasks and awaits confirmation. Repeat `--require-claim` to name
mandatory results. Both goals and tasks are required by default. Exploratory
branches can use `--optional`.

## Claims and evidence

Save the following graph and argument in `workspace/project/materials/paw.md`.

> The vertices are {0, 1, 2, 3} and the edges are {01, 12, 20, 23}. The first
> three vertices form a triangle, and vertex 3 is adjacent to vertex 2. The graph
> is connected with m = n = 4. A cycle through a vertex requires two distinct
> incident edges. Vertex 3 has only one. Hence there is no Hamilton cycle.

Use the returned task id for `TASK`. File arguments are relative to
`workspace/`. A task keeps `notes.md`, `artifacts/`, `failures/` and `report.md`.

```bash
co-math record-claim C2 --workstream-id "$TASK" --expected-revision 0 --submission-id paw-proof-1 --statement 'Every graph satisfying the hypotheses has a Hamilton cycle' --assumptions 'Finite simple connected undirected graph, n ≥ 3, m ≥ n' --judgment refuted --type counterexample --evidence project/materials/paw.md --scope 'Four vertices, four edges, a leaf that cannot belong to a cycle'
co-math show-claim C2
co-math impact C2
```

Use `co-math evidence C2` to print selected current claims, evidence references, sharing limits and review state as JSON. Multiple claim IDs are supported. Pipe this local output into `paper-writing/scripts/evidence.py - --sources workspace`. Refresh the export before drafting. This command has no network operation or publication effect.

A judgment is `supported`, `refuted` or `open`. Each entry needs a source and
its scope. The canonical record is `project/claims/<id>/<revision>.json`.
Link to the revision in the report and explain the argument. Repeat
`--depends-on C1@1` for existing direct dependencies. Record a simultaneous
induction as one proof unit. Cycles and outdated dependencies are rejected.
`show-claim C2 --revision 1` retrieves the original version.

For multiple evidence types supply `--record project/notes/C2.yaml` in place
of individual fields. This example reuses the graph above.

```yaml
statement: Every graph satisfying the hypotheses has a Hamilton cycle
assumptions: Finite simple connected undirected graph, n ≥ 3, m ≥ n
quantifiers: All graphs satisfying the assumptions
notation: n vertices, m edges
judgment: refuted
authors: [solo]
dependencies: []
sharing: private
uses: [Manuscript section 2]
evidence:
  - kind: counterexample
    path: project/materials/paw.md
    scope: Check connectivity, edge count and the degree obstruction
```

| Evidence type | Required information |
| --- | --- |
| `proof`, `counterexample`, `question` | Give the `path` and `scope` with the hypotheses, argument or precise gap. |
| `citation` | Include the paper version, page and theorem number in `locator`. Save the source or a citation note in the project. |
| `computation` | Record `verification` as `tested`, `unverified` or `failed`. Explain the code, inputs, environment and sample limits. |
| `formal` | Describe `compilation`, `placeholders`, `axioms` and `correspondence` separately. Link to the verification output. |

Computations cover only the stated sample. Keep findings supported solely by
failed or unverified computations open. Map participant ids to contributions
in `contributors`. The team decides paper authorship separately. Keep private
chats, model credentials and unshared drafts out of shared records.

## Assignments and handoffs

Run `co-math join` to inspect an existing project without writing. Register
real participants using stable ids and display names. Roles include `lead`,
`coordinator`, `member`, `reviewer` and `guest`. Register an executing agent
or independent agent separately with `--kind agent`.

```bash
co-math add-member "$MEMBER" --name "$DISPLAY_NAME" --role member --scope 'Team materials'
co-math next --mine "$MEMBER"
co-math claim-workstream "$TASK" --member "$MEMBER" --expected-revision "$TASK_REVISION"
co-math handoff "$TASK"
```

New tasks accept `--owner`, `--executor`, `--reviewer` and `--human-review`.
Team tasks default to unassigned. Personal projects can use `--unassigned`.
Set `CO_MATH_MEMBER` locally for `next --mine`. Tasks use separate directories
and are grouped by `goal_id`. A competing local request reports the current
owner and revision. Read the latest task revision before transferring work.

```bash
co-math handoff "$TASK" --member "$MEMBER" --to "$NEXT_MEMBER" --expected-revision "$TASK_REVISION" --result "$RESULT" --unresolved "$GAP" --next-action "$NEXT_STEP" --criteria "$ACCEPTANCE"
```

The handoff keeps prior owners, input versions, results, gaps and the next
check. The next participant can use `handoff "$TASK"` to locate the material.
When moving from personal work to a team, the original `solo` owner can
transfer the task to a registered person. Assign an independent reviewer
outside the authors and contributors.

## Reviews and papers

Write nonempty `## Provenance`, `## Uncertainty` and `## Failed Explorations`
sections. Independent reviewers inspect the goal, statement, inputs and
original evidence and repeat the argument or computation. Use the
`fingerprint` from the queue. Check the claims first and then the report.
They have separate fingerprints.

```bash
co-math review-queue --mine "$REVIEWER" --json
co-math review C2 --target claim --reviewer "$REVIEWER" --decision "$DECISION" --expected-sha256 "$CLAIM_FINGERPRINT" --comment "$REASON"
co-math review "$TASK" --target report --reviewer "$REVIEWER" --decision "$DECISION" --expected-sha256 "$REPORT_FINGERPRINT" --comment "$REPORT_REASON"
```

Use `approve` for independent acceptance, `request-changes` for a blocking
objection, or `self-check` for personal checks. Use `dispute` with
`--evidence`, `--scope` and a specific review question. Opposite judgments
on the same statement and assumptions retain both sources and block inclusion.
After checking each objection, an independent approval can name its id with
`--resolves`. Personal checks, independent agent reviews and independent
human reviews are distinguished. Identities are declared locally. Participants
remain responsible for checking identity and mathematical correctness.

```bash
co-math check-gate --gate workstream_completion --workstream-id "$TASK"
co-math check-gate --gate final_render
co-math render-final --outline
co-math check-gate --gate project_completion
```

One reviewed report with valid upstream dependencies is enough for a partial
paper via `render-final`. A complete paper via `render-final --complete` requires
reviewed results in every mandatory goal and task, including all required
claims. Mandatory claims must be settled. The output is
`workspace/final/working_paper.md`. Replacing it requires `--overwrite`.
`final/revisions/` preserves the generated text and its sources. An edited
manuscript is shown as a draft. Use `impact C2` to locate downstream claims,
references and affected papers.

## Changes and Git collaboration

Inputs and evidence are pinned by SHA-256. After inspecting changed inputs,
run `refresh-workstream "$TASK" --member "$MEMBER" --expected-revision "$TASK_REVISION" --reason "$REASON"`.
Supply the full list with repeated `--input` to change paths. Submit new
revisions for affected claims and obtain fresh review. Use a new id for a
different problem variant. For concurrent work pass `--expected-task-revision`
and `--expected-goal-revision` to `record-claim` with the versions used by
the author. Repeating the same `--submission-id` and content
returns the stored result. A stale submission returns exit code 2 and saves a
candidate with differences under `project/candidates/`.

A file lock serializes commands in one working directory. Across machines,
use separate branches in the team's private repository. The coordinator
checks for competing assignments and revisions on the latest common base,
preserves both contributions and runs `co-math doctor --check` and the
relevant review gates before merging. Confirm the sharing scope and obtain
separate permission before sending or publishing material.

Open older projects directly. `co-math doctor --diff` inspects the installed
guidance without writing. To install the inspected version, pass its previous
`installed_sha256` to `co-math upgrade --expected-sha256 "$INSTALLED_SHA"`.
The previous copy stays under `.co-math/backups/`. Custom instructions and
research files are preserved. Legacy goals remain readable. A task with no
source pins needs `refresh-workstream` with the owner, original authors
(repeat `--author`) and inputs. Use expected revision 0 for a legacy task.
Historical reviews remain visible. Obtain a new independent review when the
original version cannot be established.
