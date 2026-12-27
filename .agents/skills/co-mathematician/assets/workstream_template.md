# Workstream

## Scope

- goal_id:
- kind:
- owner, executor and reviewer: see `status.yaml`

## Inputs

- Approved goal:
- Project context:
- Constraints:
- Language policy:
- Existing input files: link in `inputs.md`; read in place and keep unchanged.

## Plan

1. Record assumptions.
2. Reuse inputs through `--input` and verify their versions. Save new artifacts under `artifacts/`.
3. Track failed explorations.
4. Use `record-claim` and cite each revision in the report with provenance and uncertainty.
5. Submit claims and the report for independent review using `review-queue`.

## Completion Gate

- `report.md` exists.
- Independent approvals for the current versions exist under `reviews/`.
- No blocking review remains.
- Provenance, uncertainty, and failed explorations are explicit.
