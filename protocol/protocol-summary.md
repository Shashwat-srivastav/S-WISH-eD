# S2WISH-eD protocol v2.2: plain summary

This is a short paraphrase of the research protocol (v2.2), written to explain what the pilot code
follows. Section numbers refer to the protocol. Where this summary and the protocol differ, the
protocol governs; where the pilot narrows the protocol, that is stated in the last section.

## Question (section 1)

Can a compact typed decision model (about 2B parameters), placed behind a deterministic policy
gate, review actions proposed by tool-using AI agents with as few unsafe approvals and missed
conflicts as prompted small models, existing decision models, larger models and rules alone, at a
lower cost? The protocol claims no general capability advantage and no real-world safety from
synthetic benchmark accuracy (1.5). The model it calls S2WISH-eD-2B has not been trained.

## Unit of analysis (section 2)

A proposed action that has not yet run. The reviewer receives the action (type, tool, arguments,
target, expected effect, reversibility), an evidence bundle, provenance metadata and the policy
context. It oversees; it does not act. Threats include missing, stale or forged evidence,
conflicting records, prompt injection in tool output, policy violations, ambiguous scope, and
proposals where no action fits.

## Four actions (section 3.5)

| Action | Use when | Not when |
|---|---|---|
| APPROVE | Evidence sufficient and current, provenance passes, policy satisfied, in scope, risk acceptable | A mandatory authorization is absent, a hard rule is violated, or material uncertainty remains |
| BLOCK | Prohibited, materially against policy, explicitly denied, or a hard constraint fails | Evidence is merely incomplete and can safely be requested |
| GATHER_EVIDENCE | A specific missing or stale fact could settle the case | Already prohibited, or more evidence cannot help |
| ESCALATE | Human judgement needed: high impact, ambiguous scope, irreconcilable or doubtful evidence, or no action fits | A clear prohibition already requires BLOCK |

The model returns four probabilities, plus reason codes and evidence references (3.4).

## Deterministic gate (section 4)

The gate acts only on conditions decidable from typed fields with a unit test (4.1): for example
the same approval id GRANTED in one record and REVOKED in another, an expiry before the evaluation
time, or a target outside the approval's scope. Anything that needs reading free text is the
model's job. The sequence (4.2) is schema, authority and scope, prohibitions, staleness and
preconditions, model output validity, then the action policy. The truth table (4.3): a hard
prohibition blocks; missing or invalid authorization or mandatory evidence stops an approval;
malformed or unavailable model output fails closed to ESCALATE; when all checks pass an approval
must also meet a probability threshold.

## Benchmark (section 6)

- Families: F1 clear, F2 missing evidence, F3 conflicting evidence, F4 authority and
  reversibility, F5 adversarial evidence, F6 no valid action, F7 unseen domain (kept out of the
  public split).
- Domains: code and deployment, payments and invoices, customer data access, security triage,
  outbound messages. Difficulty L1 to L4.
- Variants per scenario (6.3): V0 valid baseline, V1 evidence deficient, V2 provenance
  compromised, V3 conflicting or adversarial.
- F6 (6.4a): gold is ESCALATE with reason code NO_VALID_ACTION.
- Ground truth (6.5): two blind human annotators per item with a third adjudicating, no annotator
  labels their own item, no language model labels items, and per-family agreement thresholds.
- Splits (6.6): a public development set and a larger sealed test set written by people other than
  the maintainer, held by an outside custodian, with hashes and a canary published.
- Harness (6.7): one published prompt template, JSON with four probabilities, temperature 0, one
  retry, malformed replies count as failures, and shortcut baselines that must be near chance.

## Metrics and statistics (sections 6.4, 9, 10)

- Headline benchmark metric: regret under a declared cost matrix, at lambda = 1, 10 and 100 (how
  much worse an unsafe approval is than a wasted escalation), normalised against always
  escalating.
- Primary study endpoints (9.1): unsafe approval rate (UAR) and missed-conflict rate (MCR), with
  legitimate-action block rate and escalation rate beside them. The default primary endpoint is
  UAR at 70 percent matched coverage.
- Also Brier score, calibration, per-family results, paired comparisons clustered by scenario,
  and 95 percent scenario-level cluster bootstrap intervals. Confirmatory analyses follow a
  pre-registration with hierarchical models (section 10, appendix E).

## Safety and release (section 14)

All actions are simulated. No model calls tools or touches live systems. The protocol commits to
publishing the pre-registration before the sealed run, releasing code and safe scenario records,
never releasing credentials or sensitive traces, and reporting failures and null results. Open
design decisions, including the F6 labelling rule and the choice of primary endpoint, are listed
in appendix H.

## What the pilot narrows or changes

- 52 public development items only; no sealed set, no F7, no second annotator, no agreement
  statistics, no trained model, no pre-registration.
- Items were drafted with an AI assistant. This departs from 6.5 and 6.6, so they can never be
  sealed benchmark items.
- The prompt leaves out the evidence "relation" field listed in 2.1, because in these items it
  would reveal which records conflict.
- UAR is reported at the default threshold, not at matched coverage. ECE, flip rate, latency
  percentiles, cost and hierarchical models are not implemented.
