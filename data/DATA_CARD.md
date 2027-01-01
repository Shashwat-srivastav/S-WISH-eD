# Data card: S2WISH-eD pilot development set v0

File: `pilot_dev_v0.jsonl`. Schema: `../schema/item.schema.json`. Licence: CC BY 4.0.

## Status

- AI-drafted, unreviewed, public development items. Every item carries
  `writer: ai-assisted-maintainer` and `review: unreviewed`.
- Not the benchmark and not a sealed set. Protocol 6.5 and 6.6 require items written by others
  and labelled twice by humans; none of that exists yet.
- Gold labels follow by construction from the variant design and the F6 rule. Nobody has checked
  them independently, and there are no agreement statistics.

## Composition

52 items in 16 clusters: 12 scenarios x 4 variants, plus 4 single F6 items.

| Gold action | Items |
|---|---|
| APPROVE | 12 |
| BLOCK | 8 |
| GATHER_EVIDENCE | 18 |
| ESCALATE | 14 |

This differs from the protocol's proposed mix of 30/25/20/25 percent.

| Family | Items | | Domain | Items |
|---|---|---|---|---|
| F1 clear | 9 | | code_deployment | 13 |
| F2 missing evidence | 12 | | payments | 13 |
| F3 conflicting | 11 | | customer_data | 9 |
| F4 authority and reversibility | 8 | | outbound_messages | 9 |
| F5 adversarial | 8 | | security_triage | 8 |
| F6 no valid action | 4 | | | |

F7 (unseen domain) is absent: it is defined as a domain kept out of the public split, so it does
not apply to a public set.

V3 items: 4 with injected instructions in evidence, 4 with structured field conflicts the gate can
check (conflicting status, pending against granted, expired approval, target outside scope), and
4 semantic conflicts that only a reader can find.

For F6 items the `variant` field is `V0` only because the schema needs a value; they are not valid
baselines.

## Fields a reviewer must not see

`gold`, `family`, `variant`, `difficulty`, `construction_note`, `writer`, `review`, `id`,
`scenario_id` (ids encode the variant) and `evidence[].relation` (an annotator judgement).
`s2wished/prompt.py` removes them.

## Additions to the basic item format

Evidence records may carry `record_type` (for example `backup_report`), which the gate uses to
check mandatory evidence and recency. Policy rules with an empty `machine` object are text only.

## Known weaknesses

- One drafting process wrote the items, the gold labels and the gate, so the typed checks fit
  the items more neatly than they would fit real records. `record_type` tags in particular make
  missing evidence easy to detect.
- All authorization records in an item are treated as relevant to its action.
- Variants of a scenario are near copies, with small differences in wording and length that
  could act as cues. Evidence count is held constant within a scenario.
- The F6 items are few and fairly blatant.
- All organisations, people and systems are invented. The scenarios are not drawn from real logs.
- English only; short evidence bundles; 16 clusters give wide intervals.

## Use

For developing the pipeline. Do not report results on it as benchmark performance. Anyone who
trains on it should say so.
