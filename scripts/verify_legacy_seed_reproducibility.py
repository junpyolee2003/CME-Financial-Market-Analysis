from pathlib import Path
import hashlib

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

MANIFEST_PATH = (
    ROOT
    / "config"
    / "legacy_seed_manifest_v1.csv"
)

GENERATED_DIR = (
    ROOT
    / "data"
    / "processed"
    / "legacy_seeds"
)


def canonical_sha256(path: Path) -> str:
    text = path.read_bytes().decode("utf-8-sig")

    text = (
        text
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )

    canonical = text.encode("utf-8")

    return (
        hashlib
        .sha256(canonical)
        .hexdigest()
        .upper()
    )


def main():
    print("=" * 90)
    print("VERIFY LEGACY SEED REPRODUCIBILITY")
    print("=" * 90)

    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(
            f"Manifest not found: {MANIFEST_PATH}"
        )

    manifest = pd.read_csv(MANIFEST_PATH)

    required_columns = {
        "filename",
        "rows",
        "start_date",
        "end_date",
        "sha256",
    }

    missing = required_columns - set(manifest.columns)

    if missing:
        raise ValueError(
            f"Manifest missing columns: {sorted(missing)}"
        )

    failures = []

    for _, row in manifest.iterrows():
        filename = row["filename"]
        path = GENERATED_DIR / filename

        print()
        print(filename)

        if not path.exists():
            print("FAIL  file missing")
            failures.append(filename)
            continue

        df = pd.read_csv(path)

        actual_rows = len(df)
        expected_rows = int(row["rows"])

        if actual_rows == expected_rows:
            print(f"PASS  rows={actual_rows}")
        else:
            print(
                f"FAIL  rows "
                f"expected={expected_rows} "
                f"actual={actual_rows}"
            )
            failures.append(filename)

        if "Date" not in df.columns:
            print("FAIL  Date column missing")
            failures.append(filename)
            continue

        dates = pd.to_datetime(
            df["Date"],
            errors="coerce",
        )

        actual_start = dates.min().strftime("%Y-%m-%d")
        actual_end = dates.max().strftime("%Y-%m-%d")

        expected_start = str(row["start_date"])
        expected_end = str(row["end_date"])

        if actual_start == expected_start:
            print(f"PASS  start={actual_start}")
        else:
            print(
                f"FAIL  start "
                f"expected={expected_start} "
                f"actual={actual_start}"
            )
            failures.append(filename)

        if actual_end == expected_end:
            print(f"PASS  end={actual_end}")
        else:
            print(
                f"FAIL  end "
                f"expected={expected_end} "
                f"actual={actual_end}"
            )
            failures.append(filename)

        actual_hash = canonical_sha256(path)
        expected_hash = str(row["sha256"]).upper()

        if actual_hash == expected_hash:
            print("PASS  canonical SHA-256")
        else:
            print("FAIL  canonical SHA-256")
            print("  expected:", expected_hash)
            print("  actual  :", actual_hash)
            failures.append(filename)

    print()
    print("=" * 90)

    if failures:
        unique_failures = sorted(set(failures))

        print(
            f"FAILED: {len(unique_failures)} "
            f"dataset(s)"
        )

        for filename in unique_failures:
            print(" -", filename)

        raise SystemExit(1)

    print("All legacy seed outputs are reproducible.")
    print("=" * 90)


if __name__ == "__main__":
    main()