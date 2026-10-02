"""Run the NQ Part 2 provider health audit without exposing credentials."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.part2_audit import run_provider_health
from src.nq.providers.base import atomic_csv, load_provider_environment


def main() -> int:
    load_provider_environment()
    result = run_provider_health()
    output = ROOT / "analysis/nq/inputs/part2_provider_health.csv"
    atomic_csv(result, output)
    for row in result.itertuples(index=False):
        print(f"{row.provider}: {row.connectivity_status}")
    print(f"Wrote {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
