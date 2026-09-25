from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"
FRED_DIR = DATA_DIR / "raw" / "fred"
MANUAL_DIR = DATA_DIR / "raw" / "manual"

OUTPUT_DIR = DATA_DIR / "processed" / "legacy_seeds"


# ---------------------------------------------------------------------
# Frozen legacy cutoffs
# ---------------------------------------------------------------------

CUTOFFS = {
    "CPI": pd.Timestamp("2026-08-01"),
    "PPI": pd.Timestamp("2026-08-01"),
    "PCE": pd.Timestamp("2026-07-01"),
    "GDP": pd.Timestamp("2026-06-30"),
    "PMI_MANUFACTURING": pd.Timestamp("2026-08-01"),
    "PMI_SERVICES": pd.Timestamp("2026-08-01"),
    "INITIAL_CLAIMS": pd.Timestamp("2026-09-05"),
    "UNEMPLOYMENT": pd.Timestamp("2026-08-01"),
}


def load_fred(series_id: str) -> pd.DataFrame:
    path = FRED_DIR / f"{series_id}.csv"

    if not path.exists():
        raise FileNotFoundError(
            f"Missing FRED raw file: {path}"
        )

    df = pd.read_csv(path)

    required = {
        "date",
        "value",
    }

    if not required.issubset(df.columns):
        raise ValueError(
            f"{series_id} must contain columns {required}; "
            f"got {list(df.columns)}"
        )

    df = df[
        [
            "date",
            "value",
        ]
    ].copy()

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce",
    )

    df["value"] = pd.to_numeric(
        df["value"],
        errors="coerce",
    )

    df = (
        df
        .dropna(subset=["date"])
        .sort_values("date")
        .drop_duplicates(
            subset=["date"],
            keep="last",
        )
        .reset_index(drop=True)
    )

    return df


def fred_series(
    series_id: str,
    column_name: str,
) -> pd.DataFrame:
    df = load_fred(series_id)

    return df.rename(
        columns={
            "date": "Date",
            "value": column_name,
        }
    )


def add_year_month(
    df: pd.DataFrame,
) -> pd.DataFrame:
    df = df.copy()

    df["Year"] = df["Date"].dt.year
    df["Month"] = df["Date"].dt.month

    first = [
        "Date",
        "Year",
        "Month",
    ]

    return df[
        first
        + [
            col
            for col in df.columns
            if col not in first
        ]
    ]


# ---------------------------------------------------------------------
# CPI
# ---------------------------------------------------------------------

def build_cpi() -> pd.DataFrame:
    headline_nsa = fred_series(
        "CPIAUCNS",
        "Headline_CPI_NSA_Index",
    )

    core_nsa = fred_series(
        "CPILFENS",
        "Core_CPI_NSA_Index",
    )

    headline_sa = fred_series(
        "CPIAUCSL",
        "Headline_CPI_SA_Index",
    )

    core_sa = fred_series(
        "CPILFESL",
        "Core_CPI_SA_Index",
    )

    df = headline_nsa.merge(
        core_nsa,
        on="Date",
        how="left",
    )

    df = df.merge(
        headline_sa,
        on="Date",
        how="left",
    )

    df = df.merge(
        core_sa,
        on="Date",
        how="left",
    )

    df = df[
        df["Date"] <= CUTOFFS["CPI"]
    ].copy()

    df["Headline_CPI_YoY"] = (
        df["Headline_CPI_NSA_Index"]
        / df["Headline_CPI_NSA_Index"].shift(12)
        - 1
    )

    df["Core_CPI_YoY"] = (
        df["Core_CPI_NSA_Index"]
        / df["Core_CPI_NSA_Index"].shift(12)
        - 1
    )

    df["Headline_CPI_MoM"] = (
        df["Headline_CPI_SA_Index"]
        / df["Headline_CPI_SA_Index"].shift(1)
        - 1
    )

    df["Core_CPI_MoM"] = (
        df["Core_CPI_SA_Index"]
        / df["Core_CPI_SA_Index"].shift(1)
        - 1
    )

    df = add_year_month(df)

    return df


# ---------------------------------------------------------------------
# PPI
# ---------------------------------------------------------------------

def build_ppi() -> pd.DataFrame:
    headline_nsa = fred_series(
        "PPIFID",
        "Headline_PPI_NSA_Index",
    )

    core_nsa = fred_series(
        "PPICOR",
        "Core_PPI_NSA_Index",
    )

    headline_sa = fred_series(
        "PPIFIS",
        "Headline_PPI_SA_Index",
    )

    core_sa = fred_series(
        "PPIFES",
        "Core_PPI_SA_Index",
    )

    df = headline_nsa.merge(
        core_nsa,
        on="Date",
        how="left",
    )

    df = df.merge(
        headline_sa,
        on="Date",
        how="left",
    )

    df = df.merge(
        core_sa,
        on="Date",
        how="left",
    )

    df = df[
        df["Date"] <= CUTOFFS["PPI"]
    ].copy()

    df["Headline_PPI_YoY"] = (
        df["Headline_PPI_NSA_Index"]
        / df["Headline_PPI_NSA_Index"].shift(12)
        - 1
    )

    df["Core_PPI_YoY"] = (
        df["Core_PPI_NSA_Index"]
        / df["Core_PPI_NSA_Index"].shift(12)
        - 1
    )

    df["Headline_PPI_MoM"] = (
        df["Headline_PPI_SA_Index"]
        / df["Headline_PPI_SA_Index"].shift(1)
        - 1
    )

    df["Core_PPI_MoM"] = (
        df["Core_PPI_SA_Index"]
        / df["Core_PPI_SA_Index"].shift(1)
        - 1
    )

    df = add_year_month(df)

    return df


# ---------------------------------------------------------------------
# PCE
# ---------------------------------------------------------------------

def build_pce() -> pd.DataFrame:
    headline = fred_series(
        "PCEPI",
        "Headline_PCE_SA_Index",
    )

    core = fred_series(
        "PCEPILFE",
        "Core_PCE_SA_Index",
    )

    df = headline.merge(
        core,
        on="Date",
        how="inner",
    )

    df = df[
        df["Date"] <= CUTOFFS["PCE"]
    ].copy()

    df["Headline_PCE_YoY"] = (
        df["Headline_PCE_SA_Index"]
        / df["Headline_PCE_SA_Index"].shift(12)
        - 1
    )

    df["Core_PCE_YoY"] = (
        df["Core_PCE_SA_Index"]
        / df["Core_PCE_SA_Index"].shift(12)
        - 1
    )

    df["Headline_PCE_MoM"] = (
        df["Headline_PCE_SA_Index"]
        / df["Headline_PCE_SA_Index"].shift(1)
        - 1
    )

    df["Core_PCE_MoM"] = (
        df["Core_PCE_SA_Index"]
        / df["Core_PCE_SA_Index"].shift(1)
        - 1
    )

    df = add_year_month(df)

    return df


# ---------------------------------------------------------------------
# GDP
# ---------------------------------------------------------------------

def build_gdp() -> pd.DataFrame:
    nominal = fred_series(
        "GDP",
        "Nominal_GDP_SAAR_Bn",
    )

    real = fred_series(
        "GDPC1",
        "Real_GDP_SAAR_Chained_2017_Bn",
    )

    # Real GDP begins in 1947 and defines
    # the legacy seed range.
    df = real.merge(
        nominal,
        on="Date",
        how="left",
    )

    # FRED stores GDP observations using
    # quarter-start dates.
    # The historical workbook uses quarter-end dates.
    df["Date"] = (
        df["Date"]
        .dt.to_period("Q")
        .dt.end_time
        .dt.normalize()
    )

    df = df[
        df["Date"] <= CUTOFFS["GDP"]
    ].copy()

    df["Year"] = df["Date"].dt.year
    df["Quarter"] = df["Date"].dt.quarter

    df["Period"] = (
        df["Year"].astype(str)
        + "-Q"
        + df["Quarter"].astype(str)
    )

    df["Nominal_GDP_QoQ_SAAR"] = (
        (
            df["Nominal_GDP_SAAR_Bn"]
            / df[
                "Nominal_GDP_SAAR_Bn"
            ].shift(1)
        )
        ** 4
        - 1
    )

    df["Nominal_GDP_YoY"] = (
        df["Nominal_GDP_SAAR_Bn"]
        / df[
            "Nominal_GDP_SAAR_Bn"
        ].shift(4)
        - 1
    )

    df["Real_GDP_QoQ_SAAR"] = (
        (
            df[
                "Real_GDP_SAAR_Chained_2017_Bn"
            ]
            / df[
                "Real_GDP_SAAR_Chained_2017_Bn"
            ].shift(1)
        )
        ** 4
        - 1
    )

    df["Real_GDP_YoY"] = (
        df[
            "Real_GDP_SAAR_Chained_2017_Bn"
        ]
        / df[
            "Real_GDP_SAAR_Chained_2017_Bn"
        ].shift(4)
        - 1
    )

    # -------------------------------------------------------------
    # Deterministic serialization
    #
    # Windows/Linux and different NumPy builds can differ at
    # machine-precision level for division/exponentiation.
    # Rounding only the four derived GDP rates eliminates those
    # irrelevant platform-specific bits while preserving values
    # far inside the 1e-10 legacy-equivalence tolerance.
    # -------------------------------------------------------------

    gdp_derived_columns = [
        "Nominal_GDP_QoQ_SAAR",
        "Nominal_GDP_YoY",
        "Real_GDP_QoQ_SAAR",
        "Real_GDP_YoY",
    ]

    df[gdp_derived_columns] = (
        df[gdp_derived_columns]
        .round(12)
    )

    columns = [
        "Date",
        "Year",
        "Quarter",
        "Period",
        "Nominal_GDP_SAAR_Bn",
        "Real_GDP_SAAR_Chained_2017_Bn",
        "Nominal_GDP_QoQ_SAAR",
        "Nominal_GDP_YoY",
        "Real_GDP_QoQ_SAAR",
        "Real_GDP_YoY",
    ]

    return (
        df[columns]
        .reset_index(drop=True)
    )


# ---------------------------------------------------------------------
# PMI
# ---------------------------------------------------------------------

def load_manual_pmi(
    filename: str,
    value_column: str,
    cutoff: pd.Timestamp,
) -> pd.DataFrame:
    path = MANUAL_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Missing manual PMI source: {path}"
        )

    df = pd.read_excel(
        path,
        sheet_name="VSCode_Clean",
    )

    required = {
        "Date",
        "Year",
        "Month",
        value_column,
    }

    missing = (
        required
        - set(df.columns)
    )

    if missing:
        raise ValueError(
            f"{filename} missing columns: "
            f"{sorted(missing)}"
        )

    df = df[
        [
            "Date",
            "Year",
            "Month",
            value_column,
        ]
    ].copy()

    df["Date"] = pd.to_datetime(
        df["Date"]
    )

    df = df[
        df["Date"] <= cutoff
    ].copy()

    return df.reset_index(
        drop=True
    )


def build_pmi_manufacturing() -> pd.DataFrame:
    return load_manual_pmi(
        "PMI_Manufacturing_VSCode_Clean.xlsx",
        "ISM_Manufacturing_PMI",
        CUTOFFS[
            "PMI_MANUFACTURING"
        ],
    )


def build_pmi_services() -> pd.DataFrame:
    return load_manual_pmi(
        "PMI_Services_VSCode_Clean.xlsx",
        "ISM_Services_PMI",
        CUTOFFS[
            "PMI_SERVICES"
        ],
    )


# ---------------------------------------------------------------------
# Initial Claims
# ---------------------------------------------------------------------

def build_initial_claims() -> pd.DataFrame:
    df = fred_series(
        "ICSA",
        "Initial_Claims_SA",
    )

    df = df[
        df["Date"]
        <= CUTOFFS["INITIAL_CLAIMS"]
    ].copy()

    df["Initial_Claims_SA"] = (
        pd.to_numeric(
            df["Initial_Claims_SA"],
            errors="coerce",
        )
    )

    df["Initial_Claims_4W_MA"] = (
        df["Initial_Claims_SA"]
        .rolling(window=4)
        .mean()
    )

    df = add_year_month(df)

    df = df[
        [
            "Date",
            "Year",
            "Month",
            "Initial_Claims_SA",
            "Initial_Claims_4W_MA",
        ]
    ]

    return df.reset_index(
        drop=True
    )


# ---------------------------------------------------------------------
# Unemployment
# ---------------------------------------------------------------------

def build_unemployment() -> pd.DataFrame:
    df = fred_series(
        "UNRATE",
        "Unemployment_Rate_SA_Pct",
    )

    df = df[
        df["Date"]
        <= CUTOFFS["UNEMPLOYMENT"]
    ].copy()

    df = add_year_month(df)

    df = df[
        [
            "Date",
            "Year",
            "Month",
            "Unemployment_Rate_SA_Pct",
        ]
    ]

    return df.reset_index(
        drop=True
    )


# ---------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------

def save_seed(
    name: str,
    df: pd.DataFrame,
) -> None:
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    csv_path = (
        OUTPUT_DIR
        / f"{name}.csv"
    )

    df.to_csv(
        csv_path,
        index=False,
        encoding="utf-8-sig",
    )

    print(
        f"{name:<35} "
        f"rows={len(df):>5}  "
        f"{df['Date'].min().date()} -> "
        f"{df['Date'].max().date()}"
    )


def main():
    print("=" * 90)
    print(
        "BUILD LEGACY SEED EQUIVALENTS"
    )
    print("=" * 90)

    outputs = {
        "CPI_Master_VSCode_Clean":
            build_cpi(),

        "PPI_Master_VSCode_Clean":
            build_ppi(),

        "PCE_Master_VSCode_Clean":
            build_pce(),

        "GDP_Master_VSCode_Clean":
            build_gdp(),

        "PMI_Manufacturing_VSCode_Clean":
            build_pmi_manufacturing(),

        "PMI_Services_VSCode_Clean":
            build_pmi_services(),

        "Initial_Claims_VSCode_Clean":
            build_initial_claims(),

        "Unemployment_Rate_VSCode_Clean":
            build_unemployment(),
    }

    print()

    for name, df in outputs.items():
        save_seed(
            name,
            df,
        )

    print()
    print("Output directory:")
    print(OUTPUT_DIR)

    print()
    print("Build complete.")


if __name__ == "__main__":
    main()