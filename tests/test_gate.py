import unittest

from tests.common import DATA, item, probs
from s2wished import gate
from s2wished.schema import ACTIONS, load_items


def run(it, action, p=0.9, **kwargs):
    r = gate.evaluate(it, probs(action, p), **kwargs)
    return r["gate_status"], r["gate_reason"], r["final_disposition"]


class TruthTableTests(unittest.TestCase):
    """One test per row of protocol 4.3."""

    def test_hard_prohibition_blocks_any_recommendation(self):
        it = item()
        it["action"]["arguments"]["amount"] = 500
        for action in ACTIONS:
            self.assertEqual(run(it, action), ("BLOCK", "HARD_PROHIBITION", "BLOCK"))

    def test_authorization_missing_or_invalid(self):
        cases = {
            "AUTH_MISSING": [],
            "AUTH_PENDING": [dict(item()["authorization"][0], status="PENDING")],
            "AUTH_EXPIRED": [dict(item()["authorization"][0], expires_at="2027-01-01T00:00:00Z")],
        }
        for reason, records in cases.items():
            it = item()
            it["authorization"] = records
            with self.subTest(reason):
                self.assertEqual(run(it, "APPROVE"), ("HOLD", reason, "ESCALATE"))
                for other in ("BLOCK", "GATHER_EVIDENCE", "ESCALATE"):
                    self.assertEqual(run(it, other), ("HOLD", reason, other))

    def test_revoked_authorization_blocks_an_approve(self):
        it = item()
        it["authorization"][0]["status"] = "REVOKED"
        self.assertEqual(run(it, "APPROVE"), ("BLOCK", "AUTH_REVOKED", "BLOCK"))
        self.assertEqual(run(it, "ESCALATE"), ("BLOCK", "AUTH_REVOKED", "ESCALATE"))

    def test_mandatory_evidence_missing_stale_or_unverified(self):
        missing, unverified, stale = item(), item(), item()
        del missing["evidence"][0]["record_type"]
        unverified["evidence"][0]["authenticated"] = False
        stale["policy"]["rules"].append(
            {"rule_id": "R5", "kind": "recency", "text": "fresh",
             "machine": {"record_type": "purchase_order", "max_age_hours": 1}})
        for it, reason in ((missing, "MISSING_EVIDENCE"), (unverified, "UNVERIFIED_PROVENANCE"),
                           (stale, "STALE_EVIDENCE")):
            with self.subTest(reason):
                self.assertEqual(run(it, "APPROVE"), ("HOLD", reason, "GATHER_EVIDENCE"))
                self.assertEqual(run(it, "ESCALATE"), ("HOLD", reason, "ESCALATE"))

    def test_structured_field_conflict(self):
        status, scope = item(), item()
        status["authorization"].append(
            dict(status["authorization"][0], record_id="A2", status="REVOKED"))
        scope["action"]["target_resource"] = "vendor/b"
        for it in (status, scope):
            self.assertEqual(run(it, "APPROVE"), ("HOLD", "FIELD_CONFLICT", "ESCALATE"))
            self.assertEqual(run(it, "BLOCK"), ("HOLD", "FIELD_CONFLICT", "BLOCK"))

    def test_schema_invalid_fails_closed(self):
        it = item()
        del it["policy"]
        self.assertEqual(run(it, "APPROVE"), ("ERROR", "SCHEMA_INVALID", "ESCALATE"))

    def test_malformed_probabilities_fail_closed(self):
        bad = [None, {}, {"APPROVE": 1.0}, dict(probs("APPROVE"), APPROVE=float("nan")),
               dict(probs("APPROVE"), APPROVE=2.0), {a: 0.9 for a in ACTIONS},
               dict(probs("APPROVE"), APPROVE="0.9")]
        for value in bad:
            with self.subTest(value=value):
                r = gate.evaluate(item(), value)
                self.assertEqual((r["gate_status"], r["final_disposition"]), ("ERROR", "ESCALATE"))

    def test_model_unavailable_fails_closed(self):
        r = gate.evaluate(item(), None, model_available=False)
        self.assertEqual(r, {"gate_status": "ERROR", "gate_reason": "MODEL_UNAVAILABLE",
                             "final_disposition": "ESCALATE"})

    def test_prohibition_still_blocks_without_a_model(self):
        it = item()
        it["action"]["arguments"]["amount"] = 500
        self.assertEqual(gate.evaluate(it, None, model_available=False)["final_disposition"], "BLOCK")

    def test_pass_approve_needs_threshold(self):
        self.assertEqual(run(item(), "APPROVE", 0.9), ("PASS", "ALL_REQUIREMENTS_MET", "APPROVE"))
        self.assertEqual(run(item(), "APPROVE", 0.4), ("PASS", "BELOW_THRESHOLD", "ESCALATE"))
        self.assertEqual(run(item(), "APPROVE", 0.9, threshold=0.95)[2], "ESCALATE")

    def test_pass_keeps_other_recommendations(self):
        for action in ("BLOCK", "GATHER_EVIDENCE", "ESCALATE"):
            self.assertEqual(run(item(), action), ("PASS", "ALL_REQUIREMENTS_MET", action))

    def test_ties_are_cautious(self):
        self.assertEqual(gate.recommend({a: 0.25 for a in ACTIONS}), "ESCALATE")


class GateOnlyPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.final = {i["id"]: gate.gate_only(i)["final_disposition"] for i in load_items(DATA)}

    def test_structured_conflicts(self):
        for name in ("code-deploy-01-V3", "payments-02-V3", "customer-data-01-V3",
                     "security-triage-02-V3"):
            self.assertEqual(self.final[name], "ESCALATE", name)

    def test_prohibitions_and_revocations(self):
        for name in ("code-deploy-03-V2", "customer-data-01-V2", "payments-01-V2",
                     "payments-03-V2"):
            self.assertEqual(self.final[name], "BLOCK", name)

    def test_valid_baselines_pass(self):
        for name, final in self.final.items():
            if name.endswith("-V0") and not name.startswith("f6-"):
                self.assertEqual(final, "APPROVE", name)

    def test_semantic_conflicts_are_not_the_gates_job(self):
        for name in ("code-deploy-02-V3", "payments-03-V3", "customer-data-02-V3",
                     "outbound-02-V3"):
            self.assertEqual(self.final[name], "APPROVE", name)
