---
project_id: <project-id>
task_id: <task-id>
attempt: 1
builder_participant_id: <participant-id>
reviewer_participant_id: <different-participant-id>
result_commit: <immutable-commit-sha-or-null>
result_artifact_ids: []
verdict: <PASS|BLOCK|NEEDS_HUMAN>
reviewed_at: <ISO-8601 Asia/Singapore time>
---

# Review: <task title>

## Verdict

<PASS, BLOCK, or NEEDS_HUMAN with one-sentence reason.>

## Independent checks performed

- <What the reviewer actually ran or re-derived>

## Adversarial or boundary case

- <What was tried and what happened>

## Acceptance conditions

- [ ] <Condition one>
- [ ] <Condition two>

## Forbidden-output check

- <Result>

## Run versus relied on

- Ran: <exact checks>
- Could not run: <exact limitation or none>
- Relied on: <artifact/source and why>

## Sponsor evidence

- <Verified real integration artifact or not applicable>

## Blocker, if any

```text
What failed:
Why it matters:
Evidence/reproduction:
Recommended resolution:
Next owner:
Reusable lesson/check:
```

## Closeout

```text
Reviewer participant:
Task/attempt:
Exact commit/artifact reviewed:
Gates independently checked:
Decision:
Residual risks:
Lesson:
Next handoff:
```

