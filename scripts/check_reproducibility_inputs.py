from __future__ import annotations

import csv
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

INVENTORY_PATH = PROJECT_ROOT / "data" / "catalog" / "inventory.csv"
NOTEBOOK_PATH = PROJECT_ROOT / "CME Market Analysis.ipynb"


# ---------------------------------------------------------------------
# Frozen Macro Regime v2: 31 raw-series inputs
#
# Each entry maps the regime input to the versioned raw dataset that
# should be able to reproduce it.
# ---------------------------------------------------------------------
BASELINE_INPUTS = {
    # Inflation
    "Headline_CPI_YoY": ("inventory", "CPIAUCSL"),
    "Core_CPI_YoY": ("inventory", "CPILFESL"),
    "Headline_PPI_YoY": ("inventory", "PPIFIS"),
    "Core_PPI_YoY": ("inventory", "PPIFES"),
    "Headline_PCE_YoY": ("inventory", "PCEPI"),
    "Core_PCE_YoY": ("inventory", "PCEPILFE"),

    # Growth
    "Nominal_GDP_YoY": ("inventory", "GDP"),
    "Real_GDP_YoY": ("inventory", "GDPC1"),
    "ISM_Manufacturing_PMI": (
        "path",
        "data/raw/manual/PMI_Manufacturing_VSCode_Clean.xlsx",
    ),
    "ISM_Services_PMI": (
        "path",
        "data/raw/manual/PMI_Services_VSCode_Clean.xlsx",
    ),

    # Labor
    "Initial_Claims_4W_MA": ("inventory", "ICSA"),
    "Unemployment_Rate_SA_Pct": ("inventory", "UNRATE"),

    # Rates
    "US_2Y": ("inventory", "DGS2"),
    "US_5Y": ("inventory", "DGS5"),
    "US_10Y": ("inventory", "DGS10"),
    "US_20Y": ("inventory", "DGS20"),
    "US_30Y": ("inventory", "DGS30"),

    # Rate structure
    "US_2Y10Y_Spread": ("inventory", "T10Y2Y"),
    "US_10Y_TIPS_Real_Yield": ("inventory", "DFII10"),
    "US_5Y5Y_Forward_Inflation": ("inventory", "T5YIFR"),

    # Monetary policy
    "Fed_Funds_Rate": ("inventory", "DFF"),

    # Financial conditions
    "VIX": ("inventory", "VIXCLS"),
    "MOVE": ("inventory", "MOVE"),
    "SKEW": ("inventory", "SKEW"),
    "DXY": ("inventory", "DX-Y.NYB"),

    # Market confirmation
    "Nasdaq100_Futures": ("inventory", "NQ=F"),
    "Gold_Futures": ("inventory", "GC=F"),
    "Silver_Futures": ("inventory", "SI=F"),
    "Copper_Futures": ("inventory", "HG=F"),
    "Natural_Gas_Futures": ("inventory", "NG=F"),
    "Wheat_Futures": ("inventory", "ZW=F"),
}


# Legacy seed files used by the current notebook.
LEGACY_SEEDS = (
    "data/CPI_Master_VSCode_Clean.xlsx",
    "data/PPI_Master_VSCode_Clean.xlsx",
    "data/PCE_Master_VSCode_Clean.xlsx",
    "data/GDP_Master_VSCode_Clean.xlsx",
    "data/PMI_Manufacturing_VSCode_Clean.xlsx",
    "data/PMI_Services_VSCode_Clean.xlsx",
    "data/Initial_Claims_VSCode_Clean.xlsx",
    "data/Unemployment_Rate_VSCode_Clean.xlsx",
)


def normalized_repo_path(value: str) -> str:
    return value.replace("\\", "/").lstrip("./")


def tracked_files() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return {
        normalized_repo_path(line.strip())
        for line in result.stdout.splitlines()
        if line.strip()
    }


def load_inventory() -> dict[str, list[dict[str, str]]]:
    if not INVENTORY_PATH.exists():
        raise FileNotFoundError(
            f"Missing inventory: {INVENTORY_PATH.relative_to(PROJECT_ROOT)}"
        )

    by_series: dict[str, list[dict[str, str]]] = {}

    with INVENTORY_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:
        for row in csv.DictReader(handle):
            series_id = row["series_id"].strip()
            by_series.setdefault(series_id, []).append(row)

    return by_series


def select_inventory_row(
    inventory: dict[str, list[dict[str, str]]],
    series_id: str,
) -> dict[str, str] | None:
    rows = inventory.get(series_id, [])

    if not rows:
        return None

    # Prefer an explicitly successful collection.
    for row in rows:
        if row.get("status", "").lower() == "ok":
            return row

    return rows[0]


def audit_baseline_inputs() -> tuple[int, int, list[str]]:
    inventory = load_inventory()
    tracked = tracked_files()

    passed = 0
    missing: list[str] = []

    print("=" * 72)
    print("FROZEN MACRO REGIME INPUT AUDIT")
    print("=" * 72)
    print()

    for regime_input, (source_type, locator) in BASELINE_INPUTS.items():

        if source_type == "inventory":
            row = select_inventory_row(inventory, locator)

            if row is None:
                print(
                    f"MISSING  {regime_input:<32} "
                    f"inventory series={locator}"
                )
                missing.append(regime_input)
                continue

            raw_path = normalized_repo_path(row["file_path"])
            file_exists = (PROJECT_ROOT / raw_path).exists()
            file_tracked = raw_path in tracked
            status_ok = row.get("status", "").lower() == "ok"

            if file_exists and file_tracked and status_ok:
                print(
                    f"PASS     {regime_input:<32} "
                    f"{locator:<12} {raw_path}"
                )
                passed += 1
            else:
                problems = []

                if not status_ok:
                    problems.append(
                        f"status={row.get('status', '')}"
                    )

                if not file_exists:
                    problems.append("file_missing")

                if not file_tracked:
                    problems.append("not_git_tracked")

                print(
                    f"BLOCKED  {regime_input:<32} "
                    f"{locator:<12} {', '.join(problems)}"
                )
                missing.append(regime_input)

        elif source_type == "path":
            repo_path = normalized_repo_path(locator)
            file_exists = (PROJECT_ROOT / repo_path).exists()
            file_tracked = repo_path in tracked

            if file_exists and file_tracked:
                print(
                    f"PASS     {regime_input:<32} "
                    f"{repo_path}"
                )
                passed += 1
            else:
                problems = []

                if not file_exists:
                    problems.append("file_missing")

                if not file_tracked:
                    problems.append("not_git_tracked")

                print(
                    f"BLOCKED  {regime_input:<32} "
                    f"{repo_path}  {', '.join(problems)}"
                )
                missing.append(regime_input)

        else:
            raise ValueError(
                f"Unsupported source type: {source_type}"
            )

    return passed, len(BASELINE_INPUTS), missing


def audit_legacy_dependencies() -> list[str]:
    tracked = tracked_files()

    print()
    print("=" * 72)
    print("LEGACY NOTEBOOK SEED DEPENDENCIES")
    print("=" * 72)
    print()

    untracked_dependencies: list[str] = []

    for repo_path in LEGACY_SEEDS:
        repo_path = normalized_repo_path(repo_path)

        exists = (PROJECT_ROOT / repo_path).exists()
        is_tracked = repo_path in tracked

        if is_tracked:
            print(f"TRACKED   {repo_path}")
        else:
            local_state = (
                "exists locally"
                if exists
                else "absent locally"
            )

            print(
                f"LEGACY    {repo_path:<48} "
                f"not tracked ({local_state})"
            )
            untracked_dependencies.append(repo_path)

    return untracked_dependencies


def audit_notebook_coupling() -> list[str]:
    print()
    print("=" * 72)
    print("NOTEBOOK COUPLING CHECK")
    print("=" * 72)
    print()

    blockers: list[str] = []

    if not NOTEBOOK_PATH.exists():
        print("BLOCKED  frozen notebook is missing")
        return ["notebook_missing"]

    notebook_text = NOTEBOOK_PATH.read_text(
        encoding="utf-8"
    )

    checks = {
        "FRED_API_KEY": (
            "Notebook requires external FRED API credentials."
        ),
        "update_cache": (
            "Notebook depends on mutable local update-cache logic."
        ),
        "CPI_Master_VSCode_Clean.xlsx": (
            "Notebook still references legacy root-level Excel seeds."
        ),
    }

    for token, message in checks.items():
        if token in notebook_text:
            print(f"FOUND    {token:<32} {message}")
            blockers.append(token)
        else:
            print(f"PASS     {token:<32} not referenced")

    return blockers


def main() -> int:
    passed, total, missing = audit_baseline_inputs()
    legacy = audit_legacy_dependencies()
    coupling = audit_notebook_coupling()

    print()
    print("=" * 72)
    print("SUMMARY")
    print("=" * 72)

    print(f"Versioned baseline inputs : {passed}/{total}")
    print(f"Missing/blocked inputs    : {len(missing)}")
    print(f"Untracked legacy seeds    : {len(legacy)}")
    print(f"Notebook coupling flags   : {len(coupling)}")

    if missing:
        print()
        print("Missing/blocked Macro Regime inputs:")
        for item in missing:
            print(f"  - {item}")

    print()

    if missing or legacy or coupling:
        print(
            "STATUS: NOT YET FRESH-CLONE REPRODUCIBLE"
        )
        print(
            "This is an audit result, not a model failure."
        )
        return 1

    print("STATUS: INPUT LAYER READY FOR REPRODUCTION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())