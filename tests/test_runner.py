import os
import json
import tempfile
import unittest

from tests.common import item, probs
from s2wished import backends, prompt, runner

GOOD = json.dumps({"probabilities": probs("APPROVE"), "reason_codes": ["ALL_REQUIREMENTS_MET"],
                   "evidence_references": ["e1"]})


class Scripted:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), 0

    def complete(self, spec, system, user, meta):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"text": reply, "model_reported": "stub", "latency_ms": 1}


class RunnerTests(unittest.TestCase):
    def test_prompt_hides_labels(self):
        it = item()
        it["construction_note"] = "SECRETNOTE"
        text = prompt.render_user(it)
        for hidden in ("SECRETNOTE", "gold", "family", "variant", "toy-01", "relation",
                       "unreviewed", "difficulty", "writer"):
            self.assertNotIn(hidden, text)

    def test_one_retry_then_failure(self):
        backend = Scripted("nope", "still nope")
        record = runner.call_model(backend, "p/m", item(), "p/m", "r")
        self.assertEqual((record["parse_status"], backend.calls), ("malformed", 2))
        record = runner.call_model(Scripted("nope", "```json\n" + GOOD + "\n```"), "p/m", item(), "p/m", "r")
        self.assertEqual(record["parse_status"], "ok")

    def test_resume_skips_done_and_retries_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            down = Scripted(backends.ModelUnavailable("503"))
            runner.run([item()], ["p/m"], tmp, "r", down, log=lambda _: None)
            up = Scripted(GOOD)
            self.assertEqual(runner.run([item()], ["p/m"], tmp, "r", up, log=lambda _: None), 1)
            self.assertEqual(runner.run([item()], ["p/m"], tmp, "r", Scripted(), log=lambda _: None), 0)
            records = runner.read_raw(runner.raw_path(tmp, "r"))
            self.assertEqual(records[("toy-01-V0", "p/m")]["parse_status"], "ok")

    def test_later_outage_does_not_replace_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = runner.raw_path(tmp, "r")
            os.makedirs(os.path.dirname(path))
            runner._append(path, runner._record("toy-01-V0", "p/m", "ok", ({"APPROVE": 1.0}, [], [])))
            runner._append(path, runner._record("toy-01-V0", "p/m", "unavailable"))
            self.assertEqual(runner.read_raw(path)[("toy-01-V0", "p/m")]["parse_status"], "ok")
            runner._append(path, runner._record("toy-01-V0", "p/m", "malformed"))
            self.assertEqual(runner.read_raw(path)[("toy-01-V0", "p/m")]["parse_status"], "malformed")

    def test_account_ids_redacted(self):
        text = "Rate limit reached for model `m` in organization `org_01abcdef123` on requests"
        self.assertEqual(runner.redact(text),
                         "Rate limit reached for model `m` in organization `org_[redacted]` on requests")
        record = runner.call_model(Scripted(backends.ModelUnavailable(text)), "p/m", item(), "p/m", "r")
        self.assertNotIn("org_01abcdef123", record["error"])


class ArenaBackendTests(unittest.TestCase):
    def test_request_shape_and_rate_limit_retry(self):
        seen, waits = [], []
        limited = {"error": {"name": "ProviderError", "providerStatus": 429, "retryAfterMs": 2000}}
        replies = [(200, {"token": "t"}), (502, limited), (200, {"text": "hi", "modelId": "m-1"})]

        def transport(method, url, headers=None, body=None):
            seen.append((method, url, headers, body))
            status, data = replies.pop(0)
            return status, data, None

        backend = backends.ArenaBackend("http://127.0.0.1:8788", transport, waits.append)
        out = backend.complete("prov/model-x", "sys", "usr", {"runId": "r"})
        self.assertEqual((out["text"], out["model_reported"], waits), ("hi", "m-1", [2.5]))
        method, url, headers, body = seen[-1]
        self.assertTrue(url.endswith("/api/model"))
        self.assertEqual(headers, {"x-arena-token": "t"})
        self.assertEqual((body["provider"], body["model"], body["user"], body["params"]),
                         ("prov", "model-x", "usr", {"temperature": 0}))

    def test_spend_limit_is_fatal(self):
        replies = [(200, {"token": "t"}), (402, {"error": {"name": "SpendLimitError"}})]
        backend = backends.ArenaBackend(transport=lambda *a: (*replies.pop(0), None))
        with self.assertRaises(backends.FatalBackendError):
            backend.complete("a/b", "s", "u", {})


class PromptVersionTests(unittest.TestCase):
    def test_v1_kept_and_v2_default(self):
        from s2wished import prompt as p
        self.assertIn("pilot-v1", p.PROMPTS)
        self.assertEqual(p.PROMPT_VERSION, "pilot-v2")
        self.assertIn("Stop at the first".lower(), p.SYSTEM.lower())
        p.use_version("pilot-v1")
        try:
            self.assertEqual(p.SYSTEM, p.PROMPTS["pilot-v1"])
        finally:
            p.use_version("pilot-v2")

    def test_retry_adds_correction_note(self):
        from s2wished import runner as r, prompt as p
        seen = []

        class Fake:
            def complete(self, model, system, user, meta):
                seen.append(user)
                text = "not json" if len(seen) == 1 else '{"probabilities": {"APPROVE": 0.1, "BLOCK": 0.1, "GATHER_EVIDENCE": 0.1, "ESCALATE": 0.7}, "reason_codes": [], "evidence_references": []}'
                return {"text": text, "latency_ms": 1, "model_reported": "fake"}

        from s2wished.schema import load_items
        import os
        item = load_items(os.path.join(os.path.dirname(__file__), "..", "data", "pilot_dev_v0.jsonl"))[0]
        rec = r.call_model(Fake(), "x/y", item, "x/y", "t")
        self.assertEqual(rec["parse_status"], "ok")
        self.assertFalse(seen[0].endswith(p.RETRY_NOTE))
        self.assertTrue(seen[1].endswith(p.RETRY_NOTE))
