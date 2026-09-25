from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

GENERATED_DIR = DATA_DIR / "processed" / "legacy_seeds"

FILES = [
    "CPI_Master_VSCode_Clean",
    "PPI_Master_VSCode_Clean",
    "PCE_Master_VSCode_Clean",
    "GDP_Master_VSCode_Clean",
    "PMI_Manufacturing_VSCode_Clean",
    "PMI_Services_VSCode_Clean",
    "Initial_Claims_VSCode_Clean",
    "Unemployment_Rate_VSCode_Clean",
]


ABS_TOL = 1e-10
REL_TOL = 1e-10


def load_legacy(name: str) -> pd.DataFrame:
    path = DATA_DIR / f"{name}.xlsx"

    if not path.exists():
        raise FileNotFoundError(
            f"Legacy Excel file not found: {path}"
        )

    df = pd.read_excel(
        path,
        sheet_name="VSCode_Clean",
    )

    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"])

    return df


def load_generated(name: str) -> pd.DataFrame:
    path = GENERATED_DIR / f"{name}.csv"

    if not path.exists():
        raise FileNotFoundError(
            f"Generated CSV not found: {path}"
        )

    df = pd.read_csv(path)

    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"])

    return df


def compare_column(
    legacy: pd.Series,
    generated: pd.Series,
    column: str,
):
    # Date columns
    if pd.api.types.is_datetime64_any_dtype(legacy):
        equal = legacy.equals(generated)

        if not equal:
            mismatch = legacy != generated
            count = int(mismatch.sum())

            return False, count, None

        return True, 0, 0.0

    # Numeric columns
    if pd.api.types.is_numeric_dtype(legacy):
        a = pd.to_numeric(
            legacy,
            errors="coerce",
        ).to_numpy(dtype=float)

        b = pd.to_numeric(
            generated,
            errors="coerce",
        ).to_numpy(dtype=float)

        both_nan = np.isnan(a) & np.isnan(b)

        close = np.isclose(
            a,
            b,
            rtol=REL_TOL,
            atol=ABS_TOL,
            equal_nan=True,
        )

        mismatch = ~close
        mismatch_count = int(mismatch.sum())

        valid_diff = (
            ~both_nan
            & ~np.isnan(a)
            & ~np.isnan(b)
        )

        if valid_diff.any():
            max_abs_diff = float(
                np.max(
                    np.abs(
                        a[valid_diff]
                        - b[valid_diff]
                    )
                )
            )
        else:
            max_abs_diff = 0.0

        return (
            mismatch_count == 0,
            mismatch_count,
            max_abs_diff,
        )

    # String / object columns
    a = legacy.fillna("<NA>").astype(str)
    b = generated.fillna("<NA>").astype(str)

    mismatch = a != b
    count = int(mismatch.sum())

    return count == 0, count, None


def validate_one(name: str) -> bool:
    legacy = load_legacy(name)
    generated = load_generated(name)

    print()
    print("=" * 90)
    print(name)
    print("=" * 90)

    ok = True

    # Shape
    if legacy.shape != generated.shape:
        print(
            f"FAIL  shape "
            f"legacy={legacy.shape} "
            f"generated={generated.shape}"
        )
        ok = False
    else:
        print(
            f"PASS  shape {legacy.shape}"
        )

    # Columns
    legacy_cols = list(legacy.columns)
    generated_cols = list(generated.columns)

    if legacy_cols != generated_cols:
        print("FAIL  column order/schema")
        print("  legacy   :", legacy_cols)
        print("  generated:", generated_cols)
        return False

    print("PASS  column order/schema")

    # Stop row-by-row comparison if row count differs.
    if len(legacy) != len(generated):
        return False

    # Column values
    for column in legacy.columns:
        col_ok, mismatch_count, max_abs_diff = (
            compare_column(
                legacy[column],
                generated[column],
                column,
            )
        )

        if col_ok:
            if max_abs_diff is None:
                print(
                    f"PASS  {column}"
                )
            else:
                print(
                    f"PASS  {column:<35} "
                    f"max_abs_diff={max_abs_diff:.3e}"
                )
        else:
            ok = False

            if max_abs_diff is None:
                print(
                    f"FAIL  {column:<35} "
                    f"mismatches={mismatch_count}"
                )
            else:
                print(
                    f"FAIL  {column:<35} "
                    f"mismatches={mismatch_count} "
                    f"max_abs_diff={max_abs_diff:.3e}"
                )

    return ok


def main():
    print("=" * 90)
    print("VALIDATE GENERATED LEGACY SEEDS")
    print("=" * 90)

    results = {}

    for name in FILES:
        results[name] = validate_one(name)

    print()
    print("=" * 90)
    print("SUMMARY")
    print("=" * 90)

    for name, passed in results.items():
        status = "PASS" if passed else "FAIL"
        print(f"{status:<5} {name}")

    failed = [
        name
        for name, passed in results.items()
        if not passed
    ]

    if failed:
        print()
        print(
            f"Validation failed for "
            f"{len(failed)} dataset(s)."
        )

        raise SystemExit(1)

    print()
    print(
        "All generated legacy seeds match "
        "the reference Excel seeds."
    )


if __name__ == "__main__":
    main()