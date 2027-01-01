#!/usr/bin/env python3
"""Run the gate-only and metadata baselines, and optionally prompted hosted models.

Offline:  python scripts/run_pilot.py --run-id offline
Arena:    python scripts/run_pilot.py --run-id r1 --backend arena --models provider/model
OpenAI-compatible:
          python scripts/run_pilot.py --run-id r1 --backend openai_compatible \\
              --base-url https://host/v1 --key-env MY_KEY_VAR --models model-name
Add --dry-run to print the first prompt and the call count without calling anything.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from s2wished import backends, gate, prompt, runner  # noqa: E402
from s2wished.schema import load_items, validate_dataset  # noqa: E402
from score import score_run  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--backend", choices=("none", "arena", "openai_compatible"), default="none")
    parser.add_argument("--server", default="http://127.0.0.1:8788", help="arena server")
    parser.add_argument("--base-url", help="openai_compatible base URL")
    parser.add_argument("--key-env", help="name of the environment variable holding the API key")
    parser.add_argument("--models", default="", help="comma-separated model specs")
    parser.add_argument("--limit", type=int, help="only the first N items")
    parser.add_argument("--data", default=os.path.join(ROOT, "data", "pilot_dev_v0.jsonl"))
    parser.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    parser.add_argument("--threshold", type=float, default=gate.DEFAULT_THRESHOLD)
    parser.add_argument("--prompt-version", choices=sorted(prompt.PROMPTS), default=prompt.PROMPT_VERSION)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    prompt.use_version(args.prompt_version)

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", args.run_id):
        parser.error("--run-id may only use letters, digits and . _ -")
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if models and args.backend == "none":
        parser.error("--models needs --backend")
    if args.backend != "none" and not models:
        parser.error("--backend needs --models")
    items = load_items(args.data)
    errors = validate_dataset(items)
    if errors:
        raise SystemExit("dataset is invalid; run scripts/validate_data.py")
    selected = items[: args.limit] if args.limit else items
    systems = list(runner.OFFLINE_SYSTEMS) + models

    if args.dry_run:
        print("[system]\n" + prompt.SYSTEM)
        print("\n[user]\n" + prompt.render_user(selected[0]))
        calls = len(selected) * len(models)
        print(f"\nDry run: {len(selected)} items x {len(models)} models = {calls} calls "
              f"(up to {2 * calls} with malformed-reply retries). Nothing was sent.")
        return 0

    backend = None
    try:
        if args.backend == "arena":
            backend = backends.ArenaBackend(args.server)
        elif args.backend == "openai_compatible":
            if not args.base_url or not args.key_env:
                parser.error("openai_compatible needs --base-url and --key-env")
            backend = backends.OpenAICompatibleBackend(args.base_url, args.key_env)
        if args.limit:
            # The metadata baseline needs the whole set to be meaningful.
            runner.run(items, list(runner.OFFLINE_SYSTEMS), args.results_dir, args.run_id)
            runner.run(selected, models, args.results_dir, args.run_id, backend)
        else:
            runner.run(items, systems, args.results_dir, args.run_id, backend)
    except backends.FatalBackendError as error:
        raise SystemExit(f"stopped: {error}. Re-run with the same --run-id to resume.")
    if args.limit:
        print("--limit run: not scored. Re-run without --limit to finish, then score.")
        return 0
    score_run(args.run_id, args.data, args.results_dir, args.threshold)
    return 0


if __name__ == "__main__":
    sys.exit(main())
