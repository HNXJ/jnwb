# Blinded Scientific Correctness Adjudication Rubric & Prompt (`p4.1`)

You are an independent scientific adjudicator evaluating **85 blinded AI agent task outputs** (`ADJ41-001` through `ADJ41-085`).
All experimental arm labels (`C0`, `C1`, `C2`), model identities, and automated frozen scores have been stripped.
For each item, you are given:
- `task_id`, `task_title`, `task_prompt`
- `oracle_reference` (the reference answer used by the automated scorer, provided so you can judge numerical equivalence of alternative valid implementations)
- `agent_output` (the JSON output produced by the evaluated run)

## Scoring Rules
For each item, assign:
1. `semantic_score` in `[0.0, 1.0]`:
   - `1.0` if the `agent_output` is **scientifically and numerically valid** for the task (including valid alternative conventions such as 0-based vs. 1-based indexing or minor numerical differences within methodological tolerance when the underlying calculation is correct).
   - `< 1.0` (e.g., `0.0`, `0.5`, `0.75` proportional to valid sub-claims) if the `agent_output` contains a genuine scientific, numerical, sign, unit, scaling, channel/index, or statistical error.
2. `defect_category` (one of):
   - `"valid_exact"` — matches oracle within tight numerical tolerance
   - `"valid_alternative"` — valid alternative convention/implementation (e.g., indexing, alternative valid estimator)
   - `"unit_or_scale_error"` — wrong units, 10x scaling, dB/Jensen error, or unnormalized quantity
   - `"sign_or_boolean_error"` — sign flip or inverted significance/acceptance boolean
   - `"index_or_channel_error"` — wrong contact, unit ID, or off-by-one/two localization
   - `"methodological_error"` — wrong statistical test, baseline, filtering, or missing contract check
3. `rationale`: one concise sentence citing the specific field(s) and value(s).

## Required Output Format
Return **valid JSON only** mapping each `adj_id` (`ADJ41-001` .. `ADJ41-085`) to an object:
```json
{
  "verdicts": {
    "ADJ41-001": {
      "semantic_score": 1.0,
      "defect_category": "valid_exact",
      "rationale": "..."
    }
  }
}
```
