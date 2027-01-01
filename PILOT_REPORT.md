# Pilot report (template)

Status: AI-drafted, unreviewed public development items. Not the sealed benchmark. No trained
model. Sample sizes are tiny, intervals are wide and nothing here is confirmatory.

## Run

- Run id: TODO
- Date: TODO
- Repository commit: TODO
- Backend: TODO
- Models as requested and as reported: TODO
- Prompt version: pilot-v1. Temperature 0, one retry on malformed output. Threshold: TODO
- Parameters dropped by providers: TODO
- Deviations from the plan: TODO

## Results

Paste `results/summary_<run_id>.md` here.

TODO

| System | Failures / malformed | F6 recognition |
|---|---|---|
| TODO | TODO | TODO |

### Gate effect (model-only against gated)

TODO

### By family

TODO

### Shortcut baseline

metadata_baseline accuracy against the largest-class share (0.35): TODO

## Errors worth reading

TODO: item ids, what the system did, and whether the gold label itself looks wrong.

## Limitations

- Items and gold labels drafted with an AI assistant; no second reviewer.
- If a model from the same family as the drafting assistant is evaluated, say so: it may have an
  unfair advantage.
- TODO

## Next steps

TODO
