"""Print source lifecycle and active generation status."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import LIFECYCLE_DIR, NASA_INDEX_DIR, nasa_lifecycle_profile
from eka.index.generations import GenerationManager
from eka.ingest.lifecycle import LifecycleManager


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--variant", choices=("fixed", "heading"), default="heading")
    args = parser.parse_args()
    profile = nasa_lifecycle_profile(args.variant)
    lifecycle = LifecycleManager(LIFECYCLE_DIR, profile)
    state = lifecycle.state()
    pointer = GenerationManager(NASA_INDEX_DIR, args.variant).current()
    payload = {"profile": profile, "variant": args.variant,
               "active_generation": pointer, "source_state": state}
    if args.json:
        print(json.dumps(payload, indent=2))
        return
    print(f"profile={profile} variant={args.variant}")
    print(f"generation={(pointer or {}).get('generation_id', 'none')}")
    print(f"snapshot={state.get('source_snapshot', 'none')} last_success={state.get('last_successful_at', 'never')}")
    for source_id, item in sorted(state.get("documents", {}).items()):
        print(
            f"{source_id}: status={item.get('source_status')} "
            f"disposition={item.get('disposition')} hash={item.get('content_hash', '')[:12]} "
            f"indexed={item.get('indexed_at', '') or 'never'}"
        )


if __name__ == "__main__":
    main()
