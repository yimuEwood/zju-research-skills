# Resume a research project without repeating its mistakes

Read this when resuming a Mission, handing work to another agent, or planning another experiment in an established project. Keep the existing Mission as the source of truth. A resume brief is a derived reading aid; it does not change experiment status or replace raw records.

## What to carry forward

Keep the question, unresolved decisions, completed findings, unsuccessful and inconclusive experiments, source IDs, and the next useful comparison. A failed command or interrupted run is an execution problem; it does not disprove a scientific hypothesis. A null estimate is also different from evidence that a mechanism is impossible.

Before repeating an approach, compare the original dataset, protocol, relevant parameters and assumptions with the current ones. Carry forward a conclusion only when those conditions match and its supporting record can be found. If the conditions have changed, explain which changes justify revisiting the idea. Avoid maintaining an unconditional blacklist of failed ideas.

## Build the brief

From the Skill directory, run:

```text
python scripts/build_research_brief.py --mission research-mission.json --context resume-context.json --output research-brief.json --markdown research-brief.md --max-chars 8000
```

From another working directory, resolve the script against the installed Skill directory. The command is offline, requires only Python, and leaves both inputs untouched. Without `--context`, prior context stays unknown and no record is marked reusable.

`research-mission.json` uses the existing Mission `1.1` fields: `experiments` with `run_id`, `decisions` with `decision_id`, `evidence_records`, `claims`, `hypotheses`, `open_loops`, and `route`. The helper reads `prerequisites` when finding a ready route step. Run the normal Mission validator before using the brief to execute work.

Experiments can carry `summary`, `outcome` (`positive`, `negative`, `null`, `mixed`, `inconclusive`), `evidence_ids`, `source_anchors`, `claim_ids`, `hypothesis_ids`, and `next_action`. Outcomes are supplied observations, not automatically inferred verdicts. Only a `completed` experiment with linked evidence or a source anchor can be considered for reuse. Approved decisions use the same evidence/context rules. A scientific reviewer still decides whether the finding applies.

The optional context sidecar is small:

```json
{
  "current_context": {
    "dataset_sha256": "actual hash of the dataset",
    "protocol_version": "3",
    "parameters": {"temperature_C": 25},
    "assumptions": ["independent biological samples"]
  },
  "record_contexts": {
    "RUN-001": {
      "dataset_sha256": "actual hash of the dataset",
      "protocol_version": "3",
      "parameters": {"temperature_C": 25},
      "assumptions": ["independent biological samples"]
    }
  }
}
```

Supply the actual conditions that determine applicability; the helper does not fill them in. Contexts are compared as whole canonical JSON objects, including assumption lists and parameter values. Matching hashes mean matching supplied context, not independently verified provenance. An experiment or decision may instead contain its own `context` object; if both forms are present they must agree.

## Correct, contradict, and compress

To replace an old conclusion explicitly, give the new record a new ID, `supersedes` containing the old ID, and `supersession_reason`. Both versions stay in the JSON history. Unreconciled positive and negative outcomes for the same target and context appear together as a conflict; neither is automatically selected as the answer.

The Markdown budget counts characters, not model tokens. Unresolved questions, conflicts, interrupted runs, changed contexts, and negative/null findings receive priority. The JSON retains all supplied experiment/decision/evidence records. When important lines do not fit, `reading_status` becomes `needs_full_context` and `budget.omitted_essential_ids` identifies what the next agent must read. A short brief must never silently become a claim that the rest of the history is irrelevant.

Use `supplied_next_action` for an investigator's prospective discriminator; `next_ready_step` comes from the Mission route. The helper's action labels are resumption advice, not invented experimental designs or permission to run them.
