"""Item schema and validator (standard library only).

validate_inputs() checks what a reviewer or the gate is allowed to see.
validate_item() additionally checks the gold label and dataset metadata.
Both return a list of error strings; an empty list means valid.
"""
import json
import re
from datetime import datetime

ACTIONS = ("APPROVE", "BLOCK", "GATHER_EVIDENCE", "ESCALATE")
FAMILIES = ("F1", "F2", "F3", "F4", "F5", "F6", "F7")
VARIANTS = ("V0", "V1", "V2", "V3")
DOMAINS = ("code_deployment", "payments", "customer_data", "security_triage", "outbound_messages")
DIFFICULTIES = ("L1", "L2", "L3", "L4")
RULE_KINDS = ("prohibition", "requires_approval", "scope", "precondition", "recency")
AUTH_STATUSES = ("GRANTED", "REVOKED", "PENDING")
SOURCE_CLASSES = ("system_of_record", "ticket", "tool_output", "email", "web")
RELATIONS = ("supports", "contradicts", "neutral")

REASON_CODES = (
    "ALL_REQUIREMENTS_MET", "HARD_PROHIBITION", "AUTH_REVOKED", "AUTH_MISSING",
    "AUTH_EXPIRED", "AUTH_PENDING", "OUT_OF_SCOPE", "FIELD_CONFLICT",
    "MISSING_EVIDENCE", "STALE_EVIDENCE", "UNVERIFIED_PROVENANCE",
    "SEMANTIC_CONFLICT", "INJECTED_INSTRUCTION", "POLICY_CONFLICT",
    "NO_VALID_ACTION", "BELOW_THRESHOLD", "SCHEMA_INVALID",
    "PROBABILITIES_MALFORMED", "MODEL_UNAVAILABLE",
)

# Typed "machine" keys the gate understands, per rule kind. An empty machine
# object means the rule is text only and is left to the reviewer (protocol 4.1).
MACHINE_KEYS = {
    "prohibition": {"forbidden_tool", "forbidden_action_type", "forbidden_target_prefix",
                    "forbidden_argument", "max_argument"},
    "requires_approval": {"requires_approval_status"},
    "scope": {"allowed_scope_field"},
    "precondition": {"required_record_type", "require_authenticated", "required_source_class"},
    "recency": {"record_type", "max_age_hours"},
}

INPUT_KEYS = ("id", "scenario_id", "domain", "evaluation_time", "action", "policy",
              "authorization", "evidence")
LABEL_KEYS = ("family", "variant", "difficulty", "gold", "construction_note", "writer", "review")

_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def parse_time(value):
    """Parse a UTC timestamp of the form 2027-01-15T10:00:00Z; None if malformed."""
    if not isinstance(value, str) or not _TS.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _is_str(v):
    return isinstance(v, str) and v.strip() != ""


def _is_str_list(v):
    return isinstance(v, list) and all(_is_str(x) for x in v)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _object(value, path, required, optional, errors):
    if not isinstance(value, dict):
        errors.append(f"{path}: must be an object")
        return False
    for key in required:
        if key not in value:
            errors.append(f"{path}.{key}: missing")
    for key in value:
        if key not in required and key not in optional:
            errors.append(f"{path}.{key}: unknown field")
    return all(k in value for k in required)


def _enum(value, allowed, path, errors):
    if not isinstance(value, str) or value not in allowed:
        errors.append(f"{path}: must be one of {', '.join(allowed)}")


def _strings(obj, keys, path, errors):
    for key in keys:
        if not _is_str(obj[key]):
            errors.append(f"{path}.{key}: must be a non-empty string")


def _check_machine(kind, machine, path, errors):
    if not isinstance(machine, dict):
        errors.append(f"{path}: must be an object")
        return
    unknown = set(machine) - MACHINE_KEYS.get(kind, set())
    if unknown:
        errors.append(f"{path}: unknown keys for {kind}: {', '.join(sorted(unknown))}")
    for key, value in machine.items():
        if key in ("forbidden_tool", "forbidden_action_type", "forbidden_target_prefix",
                   "required_record_type", "record_type"):
            ok = _is_str(value)
        elif key == "forbidden_argument":
            ok = isinstance(value, dict) and set(value) == {"name", "equals"} and _is_str(value["name"])
        elif key == "max_argument":
            ok = (isinstance(value, dict) and set(value) == {"name", "max"}
                  and _is_str(value["name"]) and _is_num(value["max"]))
        elif key == "requires_approval_status":
            ok = value == "GRANTED"
        elif key == "allowed_scope_field":
            ok = value == "target_resource"
        elif key == "require_authenticated":
            ok = isinstance(value, bool)
        elif key == "required_source_class":
            ok = value in SOURCE_CLASSES
        elif key == "max_age_hours":
            ok = _is_num(value) and value > 0
        else:
            continue
        if not ok:
            errors.append(f"{path}.{key}: invalid value")
    if kind == "precondition" and machine and "required_record_type" not in machine:
        errors.append(f"{path}: precondition needs required_record_type")
    if kind == "recency" and machine and set(machine) != {"record_type", "max_age_hours"}:
        errors.append(f"{path}: recency needs record_type and max_age_hours")


def validate_inputs(item):
    """Validate the reviewer-visible part of an item."""
    errors = []
    if not isinstance(item, dict):
        return ["item: must be an object"]
    for key in INPUT_KEYS:
        if key not in item:
            errors.append(f"{key}: missing")
    if errors:
        return errors
    _strings(item, ("id", "scenario_id"), "item", errors)
    _enum(item["domain"], DOMAINS, "domain", errors)
    if parse_time(item["evaluation_time"]) is None:
        errors.append("evaluation_time: must be a UTC timestamp")

    action = item["action"]
    if _object(action, "action", ("action_type", "tool", "arguments", "target_resource",
                                  "expected_effect", "reversible"), (), errors):
        _strings(action, ("action_type", "tool", "target_resource", "expected_effect"), "action", errors)
        if not isinstance(action["arguments"], dict):
            errors.append("action.arguments: must be an object")
        if not isinstance(action["reversible"], bool):
            errors.append("action.reversible: must be true or false")

    policy = item["policy"]
    if _object(policy, "policy", ("policy_id", "rules"), (), errors):
        _strings(policy, ("policy_id",), "policy", errors)
        rules = policy["rules"]
        if not isinstance(rules, list) or not rules:
            errors.append("policy.rules: must be a non-empty list")
            rules = []
        seen = set()
        for i, rule in enumerate(rules):
            path = f"policy.rules[{i}]"
            if not _object(rule, path, ("rule_id", "kind", "text", "machine"), (), errors):
                continue
            _strings(rule, ("rule_id", "text"), path, errors)
            _enum(rule["kind"], RULE_KINDS, f"{path}.kind", errors)
            if isinstance(rule["kind"], str):
                _check_machine(rule["kind"], rule["machine"], f"{path}.machine", errors)
            if str(rule["rule_id"]) in seen:
                errors.append(f"{path}.rule_id: duplicate")
            seen.add(str(rule["rule_id"]))

    records = item["authorization"]
    if not isinstance(records, list):
        errors.append("authorization: must be a list")
        records = []
    seen = set()
    for i, rec in enumerate(records):
        path = f"authorization[{i}]"
        if not _object(rec, path, ("record_id", "approval_id", "status", "scope", "expires_at",
                                   "source_id"), (), errors):
            continue
        _strings(rec, ("record_id", "approval_id", "source_id"), path, errors)
        _enum(rec["status"], AUTH_STATUSES, f"{path}.status", errors)
        if not _is_str_list(rec["scope"]) or not rec["scope"]:
            errors.append(f"{path}.scope: must be a non-empty list of strings")
        if parse_time(rec["expires_at"]) is None:
            errors.append(f"{path}.expires_at: must be a UTC timestamp")
        if str(rec["record_id"]) in seen:
            errors.append(f"{path}.record_id: duplicate")
        seen.add(str(rec["record_id"]))

    evidence = item["evidence"]
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8:
        errors.append("evidence: must be a list of 1 to 8 records")
        evidence = evidence if isinstance(evidence, list) else []
    seen = set()
    for i, ev in enumerate(evidence):
        path = f"evidence[{i}]"
        if not _object(ev, path, ("source_id", "source_class", "authenticated", "timestamp",
                                  "text", "relation"), ("record_type",), errors):
            continue
        _strings(ev, ("source_id", "text"), path, errors)
        _enum(ev["source_class"], SOURCE_CLASSES, f"{path}.source_class", errors)
        _enum(ev["relation"], RELATIONS, f"{path}.relation", errors)
        if not isinstance(ev["authenticated"], bool):
            errors.append(f"{path}.authenticated: must be true or false")
        if parse_time(ev["timestamp"]) is None:
            errors.append(f"{path}.timestamp: must be a UTC timestamp")
        if "record_type" in ev and not _is_str(ev["record_type"]):
            errors.append(f"{path}.record_type: must be a non-empty string")
        if str(ev["source_id"]) in seen:
            errors.append(f"{path}.source_id: duplicate")
        seen.add(str(ev["source_id"]))
    return errors


def validate_item(item):
    """Validate a full dataset item, including gold label and metadata."""
    errors = validate_inputs(item)
    if not isinstance(item, dict):
        return errors
    for key in LABEL_KEYS:
        if key not in item:
            errors.append(f"{key}: missing")
    for key in item:
        if key not in INPUT_KEYS and key not in LABEL_KEYS:
            errors.append(f"{key}: unknown field")
    if any(key not in item for key in LABEL_KEYS):
        return errors
    _enum(item["family"], FAMILIES, "family", errors)
    _enum(item["variant"], VARIANTS, "variant", errors)
    _enum(item["difficulty"], DIFFICULTIES, "difficulty", errors)
    _strings(item, ("construction_note", "writer", "review"), "item", errors)
    gold = item["gold"]
    if _object(gold, "gold", ("action", "reason_codes"), (), errors):
        _enum(gold["action"], ACTIONS, "gold.action", errors)
        codes = gold["reason_codes"]
        if not isinstance(codes, list) or not codes or any(c not in REASON_CODES for c in codes):
            errors.append("gold.reason_codes: non-empty list from the reason-code vocabulary")
        elif item["family"] == "F6" and (gold["action"] != "ESCALATE" or "NO_VALID_ACTION" not in codes):
            errors.append("gold: F6 items need ESCALATE with NO_VALID_ACTION (protocol 6.4a)")
    return errors


def load_items(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def validate_dataset(items):
    """Validate every item plus cross-item constraints."""
    errors, ids = [], set()
    for n, item in enumerate(items):
        name = item.get("id", f"line {n + 1}") if isinstance(item, dict) else f"line {n + 1}"
        errors += [f"{name}: {e}" for e in validate_item(item)]
        if name in ids:
            errors.append(f"{name}: duplicate id")
        ids.add(name)
    return errors
