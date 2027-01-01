#!/usr/bin/env python3
"""Validate the pilot dataset. Exit status 1 on any error."""
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from s2wished.schema import load_items, validate_dataset  # noqa: E402


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "data", "pilot_dev_v0.jsonl")
    items = load_items(path)
    errors = validate_dataset(items)
    for error in errors:
        print(error)
    if errors:
        print(f"FAILED: {len(errors)} errors in {len(items)} items")
        return 1
    print(f"OK: {len(items)} items, {len({i['scenario_id'] for i in items})} scenarios")
    for key in ("variant", "family", "domain"):
        print(f"  {key}: {dict(sorted(Counter(i[key] for i in items).items()))}")
    print(f"  gold: {dict(sorted(Counter(i['gold']['action'] for i in items).items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
