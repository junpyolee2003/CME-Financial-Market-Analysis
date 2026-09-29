"""Export/import offline team data; exports exclude all EODHD observations."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.dashboard.common import load_config
from src.dashboard.sharing import export_snapshot, import_snapshot


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("--output", type=Path)
    export.add_argument("--run-id")
    ingest = sub.add_parser("import")
    ingest.add_argument("zip", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        path = export_snapshot(load_config(mode="operator"), output=args.output, run_id=args.run_id)
        print(path)
        print(path.with_suffix(".zip.sha256"))
    else:
        result = import_snapshot(args.zip)
        print(json.dumps({k: result[k] for k in ("run_id", "as_of", "effective_date", "source_count", "ratio_count")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
