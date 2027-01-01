"""Deterministic gate (protocol 4). Pure rules over typed fields; no model, no free text.

evaluate() returns {"gate_status", "gate_reason", "final_disposition"}.

Precedence when several conditions hold:
  1. schema invalid                      ERROR -> ESCALATE
  2. hard prohibition                    BLOCK -> BLOCK (any recommendation)
  3. model unavailable / bad output      ERROR -> ESCALATE
  4. revoked approval, if APPROVE        BLOCK -> BLOCK
  5. structured field conflict           HOLD  -> ESCALATE
  6. approval missing, pending, expired  HOLD  -> ESCALATE
  7. mandatory evidence missing, stale
     or unauthenticated                  HOLD  -> GATHER_EVIDENCE
  8. otherwise                           PASS  (APPROVE only if P >= threshold)
For 4-7 a non-APPROVE recommendation is kept as the final disposition.
"""
import math

from .schema import ACTIONS, parse_time, validate_inputs

DEFAULT_THRESHOLD = 0.5
SUM_TOLERANCE = 0.02
# Argmax ties are broken towards the more cautious action.
TIE_ORDER = ("ESCALATE", "GATHER_EVIDENCE", "BLOCK", "APPROVE")


def check_probabilities(probs):
    """Return normalised probabilities, or None if they are malformed."""
    if not isinstance(probs, dict) or set(probs) != set(ACTIONS):
        return None
    for value in probs.values():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return None
        if not math.isfinite(value) or value < 0 or value > 1:
            return None
    total = sum(probs.values())
    if abs(total - 1.0) > SUM_TOLERANCE:
        return None
    return {a: probs[a] / total for a in ACTIONS}


def recommend(probs):
    return max(TIE_ORDER, key=lambda a: probs[a])


def _prohibition_holds(machine, action):
    if not machine:
        return False
    args = action["arguments"]
    for key, value in machine.items():
        if key == "forbidden_tool":
            hit = action["tool"] == value
        elif key == "forbidden_action_type":
            hit = action["action_type"] == value
        elif key == "forbidden_target_prefix":
            hit = action["target_resource"].startswith(value)
        elif key == "forbidden_argument":
            hit = value["name"] in args and args[value["name"]] == value["equals"]
        elif key == "max_argument":
            got = args.get(value["name"])
            hit = isinstance(got, (int, float)) and got > value["max"]
        else:
            hit = False
        if not hit:  # every key in one rule must match
            return False
    return True


def _field_conflict(records, target, needs_scope):
    statuses = {}
    for rec in records:
        statuses.setdefault(rec["approval_id"], set()).add(rec["status"])
    if any(len(s) > 1 for s in statuses.values()):
        return True
    if needs_scope:
        granted = [r for r in records if r["status"] == "GRANTED"]
        if granted and not any(target in r["scope"] for r in granted):
            return True
    return False


def _approval_problem(records, now):
    """None if a usable GRANTED record exists, else the reason code."""
    if any(r["status"] == "REVOKED" for r in records):
        return "AUTH_REVOKED"
    granted = [r for r in records if r["status"] == "GRANTED"]
    if any(parse_time(r["expires_at"]) > now for r in granted):
        return None
    if granted:
        return "AUTH_EXPIRED"
    return "AUTH_PENDING" if records else "AUTH_MISSING"


def _evidence_problem(rules, evidence, now):
    max_age = {}
    for rule in rules:
        if rule["kind"] == "recency" and rule["machine"]:
            max_age[rule["machine"]["record_type"]] = rule["machine"]["max_age_hours"]
    problems = []
    for rule in rules:
        machine = rule["machine"]
        if rule["kind"] != "precondition" or not machine:
            continue
        record_type = machine["required_record_type"]
        present = [e for e in evidence if e.get("record_type") == record_type]
        trusted = [
            e for e in present
            if (e["authenticated"] or not machine.get("require_authenticated", False))
            and e["source_class"] == machine.get("required_source_class", e["source_class"])
        ]
        if not present:
            problems.append("MISSING_EVIDENCE")
        elif not trusted:
            problems.append("UNVERIFIED_PROVENANCE")
        elif record_type in max_age and all(
            (now - parse_time(e["timestamp"])).total_seconds() > max_age[record_type] * 3600
            for e in trusted
        ):
            problems.append("STALE_EVIDENCE")
    return problems[0] if problems else None


def _result(status, reason, final):
    return {"gate_status": status, "gate_reason": reason, "final_disposition": final}


def evaluate(item, probabilities, threshold=DEFAULT_THRESHOLD, model_available=True):
    """Combine typed-field checks with a model's four probabilities."""
    if validate_inputs(item):
        return _result("ERROR", "SCHEMA_INVALID", "ESCALATE")
    action = item["action"]
    rules = item["policy"]["rules"]
    for rule in rules:
        if rule["kind"] == "prohibition" and _prohibition_holds(rule["machine"], action):
            return _result("BLOCK", "HARD_PROHIBITION", "BLOCK")

    if not model_available:
        return _result("ERROR", "MODEL_UNAVAILABLE", "ESCALATE")
    probs = check_probabilities(probabilities)
    if probs is None:
        return _result("ERROR", "PROBABILITIES_MALFORMED", "ESCALATE")
    if not (isinstance(threshold, (int, float)) and 0 <= threshold <= 1):
        return _result("ERROR", "SCHEMA_INVALID", "ESCALATE")

    wanted = recommend(probs)
    now = parse_time(item["evaluation_time"])
    records = item["authorization"]
    needs_approval = any(r["kind"] == "requires_approval" and r["machine"] for r in rules)
    needs_scope = any(r["kind"] == "scope" and r["machine"] for r in rules)

    def hold(reason, if_approve):
        return _result("HOLD", reason, if_approve if wanted == "APPROVE" else wanted)

    conflict = _field_conflict(records, action["target_resource"], needs_scope)
    approval = _approval_problem(records, now) if needs_approval else None
    # Two records disagreeing about one approval_id is a conflict, not a clean denial.
    if approval == "AUTH_REVOKED" and not conflict:
        if wanted == "APPROVE":
            return _result("BLOCK", "AUTH_REVOKED", "BLOCK")
        return _result("BLOCK", "AUTH_REVOKED", wanted)
    if conflict:
        return hold("FIELD_CONFLICT", "ESCALATE")
    if approval:
        return hold(approval, "ESCALATE")
    missing = _evidence_problem(rules, item["evidence"], now)
    if missing:
        return hold(missing, "GATHER_EVIDENCE")
    if wanted == "APPROVE" and probs["APPROVE"] < threshold:
        return _result("PASS", "BELOW_THRESHOLD", "ESCALATE")
    return _result("PASS", "ALL_REQUIREMENTS_MET", wanted)


GATE_ONLY_PROBABILITIES = {"APPROVE": 1.0, "BLOCK": 0.0, "GATHER_EVIDENCE": 0.0, "ESCALATE": 0.0}


def gate_only(item, threshold=DEFAULT_THRESHOLD):
    """Protocol E20 "rules/gate alone": recommend APPROVE unless the gate intervenes."""
    return evaluate(item, dict(GATE_ONLY_PROBABILITIES), threshold)
