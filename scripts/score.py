#!/usr/bin/env python3
"""Score results/raw/<run_id>.jsonl into results/summary_<run_id>.json and .md."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from s2wished import gate, runner, scoring  # noqa: E402
from s2wished.schema import load_items  # noqa: E402


def score_run(run_id, data, results_dir, threshold):
    path = runner.raw_path(results_dir, run_id)
    records = runner.read_raw(path)
    if not records:
        raise SystemExit(f"no raw results in {path}")
    summary = scoring.score(load_items(data), records, threshold)
    summary["run_id"] = run_id
    base = os.path.join(results_dir, f"summary_{run_id}")
    with open(base + ".json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, indent=2)
        handle.write("\n")
    table = scoring.markdown_table(summary)
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(table)
    print(table)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--data", default=os.path.join(ROOT, "data", "pilot_dev_v0.jsonl"))
    parser.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    parser.add_argument("--threshold", type=float, default=gate.DEFAULT_THRESHOLD)
    args = parser.parse_args()
    score_run(args.run_id, args.data, args.results_dir, args.threshold)


if __name__ == "__main__":
    main()
