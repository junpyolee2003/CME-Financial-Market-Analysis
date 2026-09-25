from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

GENERATED_DIR = (
    ROOT
    / "data"
    / "processed"
    / "legacy_seeds"
)

DATA_DIR = ROOT / "data"


SEEDS = [
    "CPI_Master_VSCode_Clean",
    "PPI_Master_VSCode_Clean",
    "PCE_Master_VSCode_Clean",
    "GDP_Master_VSCode_Clean",
    "PMI_Manufacturing_VSCode_Clean",
    "PMI_Services_VSCode_Clean",
    "Initial_Claims_VSCode_Clean",
    "Unemployment_Rate_VSCode_Clean",
]


def main():
    print("=" * 90)
    print("BOOTSTRAP LEGACY SEED WORKBOOKS")
    print("=" * 90)

    for name in SEEDS:
        source = GENERATED_DIR / f"{name}.csv"
        target = DATA_DIR / f"{name}.xlsx"

        if not source.exists():
            raise FileNotFoundError(
                f"Generated seed missing: {source}"
            )

        df = pd.read_csv(
            source,
            parse_dates=["Date"],
        )

        with pd.ExcelWriter(
            target,
            engine="openpyxl",
        ) as writer:
            df.to_excel(
                writer,
                sheet_name="VSCode_Clean",
                index=False,
            )

        print(
            f"CREATED  {target.name:<40} "
            f"rows={len(df)}"
        )

    print()
    print("Legacy compatibility workbooks are ready.")


if __name__ == "__main__":
    main()