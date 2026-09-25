from __future__ import annotations

import csv
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

INVENTORY_PATH = (
    PROJECT_ROOT
    / "data"
    / "catalog"
    / "inventory.csv"
)

NOTEBOOK_PATH = (
    PROJECT_ROOT
    / "CME Market Analysis.ipynb"
)


# ---------------------------------------------------------------------
# Frozen Macro Regime v2: 31 raw-series inputs
# ---------------------------------------------------------------------

BASELINE_INPUTS = {
    # Inflation
    "Headline_CPI_YoY": (
        "inventory",
        "CPIAUCSL",
    ),

    "Core_CPI_YoY": (
        "inventory",
        "CPILFESL",
    ),

    "Headline_PPI_YoY": (
        "inventory",
        "PPIFIS",
    ),

    "Core_PPI_YoY": (
        "inventory",
        "PPIFES",
    ),

    "Headline_PCE_YoY": (
        "inventory",
        "PCEPI",
    ),

    "Core_PCE_YoY": (
        "inventory",
        "PCEPILFE",
    ),

    # Growth
    "Nominal_GDP_YoY": (
        "inventory",
        "GDP",
    ),

    "Real_GDP_YoY": (
        "inventory",
        "GDPC1",
    ),

    "ISM_Manufacturing_PMI": (
        "path",
        "data/raw/manual/"
        "PMI_Manufacturing_VSCode_Clean.xlsx",
    ),

    "ISM_Services_PMI": (
        "path",
        "data/raw/manual/"
        "PMI_Services_VSCode_Clean.xlsx",
    ),

    # Labor
    "Initial_Claims_4W_MA": (
        "inventory",
        "ICSA",
    ),

    "Unemployment_Rate_SA_Pct": (
        "inventory",
        "UNRATE",
    ),

    # Rates
    "US_2Y": (
        "inventory",
        "DGS2",
    ),

    "US_5Y": (
        "inventory",
        "DGS5",
    ),

    "US_10Y": (
        "inventory",
        "DGS10",
    ),

    "US_20Y": (
        "inventory",
        "DGS20",
    ),

    "US_30Y": (
        "inventory",
        "DGS30",
    ),

    # Rate structure
    "US_2Y10Y_Spread": (
        "inventory",
        "T10Y2Y",
    ),

    "US_10Y_TIPS_Real_Yield": (
        "inventory",
        "DFII10",
    ),

    "US_5Y5Y_Forward_Inflation": (
        "inventory",
        "T5YIFR",
    ),

    # Monetary policy
    "Fed_Funds_Rate": (
        "inventory",
        "DFF",
    ),

    # Financial conditions
    "VIX": (
        "inventory",
        "VIXCLS",
    ),

    "MOVE": (
        "inventory",
        "MOVE",
    ),

    "SKEW": (
        "inventory",
        "SKEW",
    ),

    "DXY": (
        "inventory",
        "DX-Y.NYB",
    ),

    # Market confirmation
    "Nasdaq100_Futures": (
        "inventory",
        "NQ=F",
    ),

    "Gold_Futures": (
        "inventory",
        "GC=F",
    ),

    "Silver_Futures": (
        "inventory",
        "SI=F",
    ),

    "Copper_Futures": (
        "inventory",
        "HG=F",
    ),

    "Natural_Gas_Futures": (
        "inventory",
        "NG=F",
    ),

    "Wheat_Futures": (
        "inventory",
        "ZW=F",
    ),
}


# ---------------------------------------------------------------------
# Legacy workbook dependencies
# ---------------------------------------------------------------------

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


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------

def normalized_repo_path(
    value: str,
) -> str:
    """
    Normalize Windows path separators while preserving legitimate
    dot-prefixed paths such as .github/workflows/ci.yml.

    Only an actual leading "./" relative-path prefix is removed.
    """

    path = value.replace(
        "\\",
        "/",
    )

    while path.startswith("./"):
        path = path[2:]

    return path


def tracked_files() -> set[str]:
    result = subprocess.run(
        [
            "git",
            "ls-files",
        ],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    return {
        normalized_repo_path(
            line.strip()
        )
        for line
        in result.stdout.splitlines()
        if line.strip()
    }


def load_inventory() -> dict[
    str,
    list[dict[str, str]],
]:
    if not INVENTORY_PATH.exists():
        raise FileNotFoundError(
            "Missing inventory: "
            f"{INVENTORY_PATH.relative_to(PROJECT_ROOT)}"
        )

    by_series: dict[
        str,
        list[dict[str, str]],
    ] = {}

    with INVENTORY_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:
        for row in csv.DictReader(
            handle
        ):
            series_id = (
                row["series_id"]
                .strip()
            )

            by_series.setdefault(
                series_id,
                [],
            ).append(
                row
            )

    return by_series


def select_inventory_row(
    inventory: dict[
        str,
        list[dict[str, str]],
    ],
    series_id: str,
) -> dict[str, str] | None:
    rows = inventory.get(
        series_id,
        [],
    )

    if not rows:
        return None

    # Prefer explicitly successful collection.
    for row in rows:
        if (
            row.get(
                "status",
                "",
            ).lower()
            == "ok"
        ):
            return row

    return rows[0]


# ---------------------------------------------------------------------
# 31 baseline input audit
# ---------------------------------------------------------------------

def audit_baseline_inputs() -> tuple[
    int,
    int,
    list[str],
]:
    inventory = load_inventory()

    tracked = tracked_files()

    passed = 0

    missing: list[str] = []

    print("=" * 72)
    print(
        "FROZEN MACRO REGIME INPUT AUDIT"
    )
    print("=" * 72)
    print()

    for (
        regime_input,
        (
            source_type,
            locator,
        ),
    ) in BASELINE_INPUTS.items():

        if source_type == "inventory":
            row = select_inventory_row(
                inventory,
                locator,
            )

            if row is None:
                print(
                    f"MISSING  "
                    f"{regime_input:<32} "
                    f"inventory series={locator}"
                )

                missing.append(
                    regime_input
                )

                continue

            raw_path = (
                normalized_repo_path(
                    row["file_path"]
                )
            )

            file_exists = (
                PROJECT_ROOT
                / raw_path
            ).exists()

            file_tracked = (
                raw_path
                in tracked
            )

            status_ok = (
                row.get(
                    "status",
                    "",
                ).lower()
                == "ok"
            )

            if (
                file_exists
                and file_tracked
                and status_ok
            ):
                print(
                    f"PASS     "
                    f"{regime_input:<32} "
                    f"{locator:<12} "
                    f"{raw_path}"
                )

                passed += 1

            else:
                problems = []

                if not status_ok:
                    problems.append(
                        "status="
                        f"{row.get('status', '')}"
                    )

                if not file_exists:
                    problems.append(
                        "file_missing"
                    )

                if not file_tracked:
                    problems.append(
                        "not_git_tracked"
                    )

                print(
                    f"BLOCKED  "
                    f"{regime_input:<32} "
                    f"{locator:<12} "
                    f"{', '.join(problems)}"
                )

                missing.append(
                    regime_input
                )

        elif source_type == "path":
            repo_path = (
                normalized_repo_path(
                    locator
                )
            )

            file_exists = (
                PROJECT_ROOT
                / repo_path
            ).exists()

            file_tracked = (
                repo_path
                in tracked
            )

            if (
                file_exists
                and file_tracked
            ):
                print(
                    f"PASS     "
                    f"{regime_input:<32} "
                    f"{repo_path}"
                )

                passed += 1

            else:
                problems = []

                if not file_exists:
                    problems.append(
                        "file_missing"
                    )

                if not file_tracked:
                    problems.append(
                        "not_git_tracked"
                    )

                print(
                    f"BLOCKED  "
                    f"{regime_input:<32} "
                    f"{repo_path}  "
                    f"{', '.join(problems)}"
                )

                missing.append(
                    regime_input
                )

        else:
            raise ValueError(
                "Unsupported source type: "
                f"{source_type}"
            )

    return (
        passed,
        len(BASELINE_INPUTS),
        missing,
    )


# ---------------------------------------------------------------------
# Legacy seed bootstrap audit
# ---------------------------------------------------------------------

def audit_legacy_dependencies() -> list[str]:
    tracked = tracked_files()

    print()
    print("=" * 72)
    print(
        "LEGACY NOTEBOOK SEED DEPENDENCIES"
    )
    print("=" * 72)
    print()

    bootstrap_requirements = (
        "scripts/build_legacy_seeds.py",

        "scripts/"
        "verify_legacy_seed_reproducibility.py",

        "scripts/"
        "bootstrap_legacy_seed_workbooks.py",

        "scripts/"
        "validate_legacy_seeds.py",

        "config/"
        "legacy_seed_manifest_v1.csv",
    )

    missing_bootstrap = [
        path
        for path
        in bootstrap_requirements
        if (
            normalized_repo_path(
                path
            )
            not in tracked
        )
    ]

    if missing_bootstrap:
        for repo_path in LEGACY_SEEDS:
            print(
                f"BLOCKED   "
                f"{repo_path:<48} "
                "bootstrap pipeline incomplete"
            )

        print()
        print(
            "Missing bootstrap components:"
        )

        for path in missing_bootstrap:
            print(
                f"  - {path}"
            )

        return list(
            LEGACY_SEEDS
        )

    for repo_path in LEGACY_SEEDS:
        print(
            f"RESOLVED  "
            f"{repo_path:<48} "
            "generated by reproducible bootstrap"
        )

    return []


# ---------------------------------------------------------------------
# Offline pipeline file audit
# ---------------------------------------------------------------------

def audit_offline_reproduction_pipeline() -> list[str]:
    tracked = tracked_files()

    print()
    print("=" * 72)
    print(
        "OFFLINE REPRODUCTION PIPELINE"
    )
    print("=" * 72)
    print()

    required_paths = (
        # Frozen release calendar
        "data/raw/frozen_baseline/"
        "macro_release_calendar_2026-09-23.csv",

        "data/raw/frozen_baseline/"
        "macro_release_calendar_2026-09-23.parquet",

        # Exact frozen macro cache state
        "data/raw/frozen_baseline/"
        "macro_target_series_2026-09-23.csv",

        # Frozen market / claims tail
        "data/raw/frozen_baseline/"
        "tail_2026-09-23/"
        "Initial_Claims_tail.csv",

        "data/raw/frozen_baseline/"
        "tail_2026-09-23/"
        "fred_market_tail.csv",

        "data/raw/frozen_baseline/"
        "tail_2026-09-23/"
        "yahoo_market_tail.csv",

        # Offline reconstruction scripts
        "scripts/"
        "build_offline_regime_inputs.py",

        "scripts/"
        "apply_frozen_macro_targets.py",

        "scripts/"
        "build_offline_release_aware_views.py",

        "scripts/"
        "build_offline_feature_library.py",

        "scripts/"
        "build_offline_final_regime.py",

        # CI
        ".github/workflows/ci.yml",
    )

    missing: list[str] = []

    for repo_path in required_paths:
        normalized = (
            normalized_repo_path(
                repo_path
            )
        )

        exists = (
            PROJECT_ROOT
            / normalized
        ).exists()

        is_tracked = (
            normalized
            in tracked
        )

        if (
            exists
            and is_tracked
        ):
            print(
                f"PASS     "
                f"{normalized}"
            )

        else:
            problems = []

            if not exists:
                problems.append(
                    "file_missing"
                )

            if not is_tracked:
                problems.append(
                    "not_git_tracked"
                )

            print(
                f"BLOCKED  "
                f"{normalized} "
                f"{', '.join(problems)}"
            )

            missing.append(
                normalized
            )

    return missing


# ---------------------------------------------------------------------
# CI wiring audit
# ---------------------------------------------------------------------

def audit_ci_wiring() -> list[str]:
    print()
    print("=" * 72)
    print(
        "FRESH-CLONE CI WIRING"
    )
    print("=" * 72)
    print()

    ci_path = (
        PROJECT_ROOT
        / ".github"
        / "workflows"
        / "ci.yml"
    )

    if not ci_path.exists():
        print(
            "BLOCKED  CI workflow missing"
        )

        return [
            ".github/workflows/ci.yml"
        ]

    ci_text = ci_path.read_text(
        encoding="utf-8",
    )

    required_commands = (
        "python scripts/"
        "build_legacy_seeds.py",

        "python scripts/"
        "verify_legacy_seed_reproducibility.py",

        "python scripts/"
        "bootstrap_legacy_seed_workbooks.py",

        "python scripts/"
        "validate_legacy_seeds.py",

        "python scripts/"
        "build_offline_regime_inputs.py",

        "python scripts/"
        "apply_frozen_macro_targets.py",

        "python scripts/"
        "build_offline_release_aware_views.py",

        "python scripts/"
        "build_offline_feature_library.py",

        "python scripts/"
        "build_offline_final_regime.py",
    )

    missing: list[str] = []

    for command in required_commands:
        if command in ci_text:
            print(
                f"PASS     "
                f"{command}"
            )

        else:
            print(
                f"BLOCKED  "
                f"{command}"
            )

            missing.append(
                command
            )

    return missing


# ---------------------------------------------------------------------
# Historical/live notebook status
#
# FRED_API_KEY and update_cache may still appear in the notebook.
# This is informational only. They are NOT used by the versioned
# fresh-clone offline reproduction path.
# ---------------------------------------------------------------------

def report_notebook_status() -> None:
    print()
    print("=" * 72)
    print(
        "HISTORICAL / LIVE NOTEBOOK STATUS"
    )
    print("=" * 72)
    print()

    if not NOTEBOOK_PATH.exists():
        print(
            "INFO     working notebook missing"
        )

        return

    notebook_text = (
        NOTEBOOK_PATH.read_text(
            encoding="utf-8"
        )
    )

    for token in (
        "FRED_API_KEY",
        "update_cache",
    ):
        if token in notebook_text:
            print(
                f"INFO     "
                f"{token:<20} "
                "present in live notebook; "
                "not used by offline reproduction."
            )

        else:
            print(
                f"INFO     "
                f"{token:<20} "
                "not referenced."
            )


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------

def main() -> int:
    (
        passed,
        total,
        missing_inputs,
    ) = audit_baseline_inputs()

    unresolved_legacy = (
        audit_legacy_dependencies()
    )

    offline_blockers = (
        audit_offline_reproduction_pipeline()
    )

    ci_blockers = (
        audit_ci_wiring()
    )

    report_notebook_status()

    print()
    print("=" * 72)
    print("SUMMARY")
    print("=" * 72)

    print(
        "Versioned baseline inputs : "
        f"{passed}/{total}"
    )

    print(
        "Missing/blocked inputs    : "
        f"{len(missing_inputs)}"
    )

    print(
        "Unresolved legacy seeds   : "
        f"{len(unresolved_legacy)}"
    )

    print(
        "Offline pipeline blockers : "
        f"{len(offline_blockers)}"
    )

    print(
        "CI wiring blockers        : "
        f"{len(ci_blockers)}"
    )

    blockers = (
        missing_inputs
        + unresolved_legacy
        + offline_blockers
        + ci_blockers
    )

    print()

    if blockers:
        print(
            "STATUS: NOT YET FRESH-CLONE "
            "OFFLINE REPRODUCIBLE"
        )

        print()
        print("Blockers:")

        for item in blockers:
            print(
                f"  - {item}"
            )

        return 1

    print(
        "STATUS: FRESH-CLONE "
        "OFFLINE REPRODUCIBLE"
    )

    print(
        "The frozen Macro Regime v2 "
        "can be rebuilt without "
        "FRED_API_KEY or data/update_cache."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(
        main()
    )