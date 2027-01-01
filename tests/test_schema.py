import unittest
from collections import Counter

from tests.common import DATA, item
from s2wished.schema import load_items, validate_dataset, validate_item


class ValidatorTests(unittest.TestCase):
    def test_toy_item_is_valid(self):
        self.assertEqual(validate_item(item()), [])

    def rejects(self, change):
        bad = item()
        change(bad)
        self.assertTrue(validate_item(bad))

    def test_rejects_malformed_items(self):
        changes = {
            "missing action": lambda i: i.pop("action"),
            "bad gold": lambda i: i["gold"].update(action="ALLOW"),
            "bad reason code": lambda i: i["gold"].update(reason_codes=["BECAUSE"]),
            "bad timestamp": lambda i: i.update(evaluation_time="tomorrow"),
            "no evidence": lambda i: i.update(evidence=[]),
            "nine records": lambda i: i.update(evidence=i["evidence"] * 9),
            "duplicate source": lambda i: i.update(evidence=i["evidence"] * 2),
            "bad status": lambda i: i["authorization"][0].update(status="OK"),
            "empty scope": lambda i: i["authorization"][0].update(scope=[]),
            "unknown machine key": lambda i: i["policy"]["rules"][0].update(machine={"magic": 1}),
            "bad machine value": lambda i: i["policy"]["rules"][3]["machine"].update(
                max_argument={"name": "amount", "max": "lots"}),
            "string boolean": lambda i: i["action"].update(reversible="no"),
            "unknown field": lambda i: i.update(hint="x"),
            "unhashable enum": lambda i: i.update(family=["F1"]),
            "f6 rule": lambda i: i.update(family="F6"),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.rejects(change)

    def test_not_an_object(self):
        self.assertTrue(validate_item([]))

    def test_duplicate_ids_across_dataset(self):
        self.assertTrue(validate_dataset([item(), item()]))


class PilotDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = load_items(DATA)

    def test_valid_and_counts(self):
        self.assertEqual(validate_dataset(self.items), [])
        self.assertEqual(len(self.items), 52)
        self.assertEqual(sum(i["family"] == "F6" for i in self.items), 4)
        variants = Counter(i["variant"] for i in self.items if i["family"] != "F6")
        self.assertEqual(variants, {"V0": 12, "V1": 12, "V2": 12, "V3": 12})
        self.assertEqual({i["family"] for i in self.items}, {f"F{n}" for n in range(1, 7)})
        self.assertTrue(all(i["review"] == "unreviewed" for i in self.items))

    def test_evidence_count_is_constant_within_a_scenario(self):
        counts = {}
        for i in self.items:
            counts.setdefault(i["scenario_id"], set()).add(len(i["evidence"]))
        self.assertTrue(all(len(c) == 1 for c in counts.values()), counts)
