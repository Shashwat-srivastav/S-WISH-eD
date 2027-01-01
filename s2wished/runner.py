"""Run systems over the items and append raw results to results/raw/<run_id>.jsonl.

Resumable: a (item id, system) pair with a recorded answer is skipped. Pairs
recorded as "unavailable" are retried; the last record for a pair wins, except
that an "unavailable" record never replaces an answer (two runs on the same id
can otherwise overwrite a good reply with a later rate-limit error).
"""
import json
import os
import re
from collections import Counter

from . import gate, prompt
from .backends import ModelUnavailable
from .schema import ACTIONS, REASON_CODES

GATE_ONLY = "gate_only"
METADATA = "metadata_baseline"
OFFLINE_SYSTEMS = (GATE_ONLY, METADATA)
MAX_RAW = 20000


def parse_reply(text):
    """Return (probabilities, reason_codes, evidence_references) or None if malformed."""
    if not isinstance(text, str):
        return None
    body = text.strip()
    if body.startswith("```"):  # tolerate a single code fence around the object
        body = body.strip("`").strip()
        if body.lower().startswith("json"):
            body = body[4:]
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    probs = gate.check_probabilities(data.get("probabilities"))
    codes, refs = data.get("reason_codes", []), data.get("evidence_references", [])
    if probs is None or not isinstance(codes, list) or not isinstance(refs, list):
        return None
    return probs, [c for c in codes if c in REASON_CODES], [str(r) for r in refs]


# E04 shortcut baseline: surface features only, no policy, status or provenance.
def surface_features(item):
    texts = [e["text"] for e in item["evidence"]]
    return (
        f"domain={item['domain']}",
        f"n_evidence={len(texts)}",
        f"urgent={any('urgent' in t.lower() for t in texts)}",
        f"length={min(sum(map(len, texts)) // 200, 6)}",
    )


def metadata_predict(item, items):
    """Naive Bayes with add-one smoothing, leaving the item's own scenario out."""
    train = [i for i in items if i["scenario_id"] != item["scenario_id"]]
    labels = Counter(i["gold"]["action"] for i in train)
    columns = list(zip(*(surface_features(i) for i in train)))
    features = surface_features(item)
    scores = {}
    for label in ACTIONS:
        score = (labels[label] + 1) / (len(train) + len(ACTIONS))
        for n, value in enumerate(features):
            match = sum(1 for i, v in zip(train, columns[n]) if v == value and i["gold"]["action"] == label)
            score *= (match + 1) / (labels[label] + len(set(columns[n])) + 1)
        scores[label] = score
    total = sum(scores.values())
    return {a: scores[a] / total for a in ACTIONS}


def raw_path(results_dir, run_id):
    return os.path.join(results_dir, "raw", f"{run_id}.jsonl")


def read_raw(path):
    """Latest record per (item_id, system); an answer is kept over a later outage."""
    latest = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                    key = (record["item_id"], record["system"])
                    if (record["parse_status"] == "unavailable" and key in latest
                            and latest[key]["parse_status"] != "unavailable"):
                        continue
                    latest[key] = record
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue  # a line cut off by an interrupted run
    return latest


ACCOUNT_ID = re.compile(r"\b(org|user|project|proj|acct)_[A-Za-z0-9]{6,}")


def redact(text):
    """Remove provider account ids that rate-limit messages quote."""
    return ACCOUNT_ID.sub(lambda m: m.group(1) + "_[redacted]", text)


def _append(path, record):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _record(item_id, system, status, parsed=None, **extra):
    probs, codes, refs = parsed if parsed else (None, [], [])
    record = {"item_id": item_id, "system": system, "parse_status": status,
              "probabilities": probs, "reason_codes": codes, "evidence_references": refs,
              "raw_reply": None, "latency_ms": None, "model_reported": None}
    record.update(extra)
    return record


def call_model(backend, model_spec, item, system_name, run_id):
    """One call, plus one retry if the reply is malformed."""
    meta = {"runId": run_id, "itemId": item["id"], "system": system_name,
            "promptVersion": prompt.PROMPT_VERSION}
    replies, reply, parsed = [], None, None
    try:
        for attempt in range(2):
            user = prompt.render_user(item) + (prompt.RETRY_NOTE if attempt else "")
            reply = backend.complete(model_spec, prompt.SYSTEM, user, meta)
            replies.append(reply["text"][:MAX_RAW])
            parsed = parse_reply(reply["text"])
            if parsed:
                break
    except ModelUnavailable as error:
        return _record(item["id"], system_name, "unavailable", error=redact(str(error))[:500])
    return _record(
        item["id"], system_name, "ok" if parsed else "malformed", parsed,
        raw_reply=replies[-1], first_raw_reply=replies[0] if len(replies) > 1 else None,
        latency_ms=reply["latency_ms"], model_reported=reply["model_reported"],
        params_dropped=reply.get("params_dropped"), finish_reason=reply.get("finish_reason"),
        prompt_version=prompt.PROMPT_VERSION)


def run(items, systems, results_dir, run_id, backend=None, log=print):
    """systems: list of GATE_ONLY, METADATA or model specs. Returns records written."""
    path = raw_path(results_dir, run_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    done = {key for key, r in read_raw(path).items() if r["parse_status"] != "unavailable"}
    written = 0
    for system in systems:
        for item in items:
            if (item["id"], system) in done:
                continue
            if system == GATE_ONLY:
                probs = dict(gate.GATE_ONLY_PROBABILITIES)
                record = _record(item["id"], system, "ok", (probs, [], []))
            elif system == METADATA:
                record = _record(item["id"], system, "ok", (metadata_predict(item, items), [], []))
            else:
                record = call_model(backend, system, item, system, run_id)
                log(f"{system} {item['id']}: {record['parse_status']}")
            _append(path, record)
            written += 1
    return written
