"""
ERCOT Battery Storage Dispatch Optimization — Data Loader
Cleans, standardizes, and merges four ERCOT datasets into energy.db (SQLite).

Tables written:
  dam_prices        — Day-Ahead Market hourly settlement point prices
  rtm_prices_hourly — Real-Time Market prices averaged from 15-min to hourly
  native_load       — Hourly ERCOT system and zonal load (MW)
  fuel_mix_hourly   — Hourly generation by fuel type (MWh per hour)
  merged_dispatch   — Inner-joined table for battery dispatch analysis
"""

import os
import glob
import re
import pandas as pd
import sqlite3

# ── Paths ─────────────────────────────────────────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR      = os.path.join(PROJECT_ROOT, "data", "raw")
DB_PATH      = os.path.join(PROJECT_ROOT, "data", "db", "energy.db")

DAM_DIR  = os.path.join(RAW_DIR, "dam")
RTM_DIR  = os.path.join(RAW_DIR, "rtm")
LOAD_DIR = os.path.join(RAW_DIR, "load")
FUEL_DIR = os.path.join(RAW_DIR, "fuel_mix", "FuelMixReport_PreviousYears")

FUEL_MONTH_SHEETS = ["Jan","Feb","Mar","Apr","May","Jun",
                     "Jul","Aug","Sep","Oct","Nov","Dec"]

# Settlement points to retain (hub prices, not load zones)
HB_POINTS = ["HB_BUSAVG","HB_HOUSTON","HB_HUBAVG","HB_NORTH","HB_PAN","HB_SOUTH","HB_WEST"]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fix_hour24(series: pd.Series) -> pd.Series:
    """Convert ERCOT 'MM/DD/YYYY 24:00' strings to proper Timestamps."""
    fixed = series.astype(str).str.strip()
    mask = fixed.str.endswith("24:00")
    normal = pd.to_datetime(fixed[~mask], format="%m/%d/%Y %H:%M", errors="coerce")
    midnight = pd.to_datetime(
        fixed[mask].str.replace("24:00", "00:00", regex=False),
        format="%m/%d/%Y %H:%M",
        errors="coerce"
    ) + pd.Timedelta(days=1)
    result = pd.Series(index=series.index, dtype="datetime64[ns]")
    result[~mask] = normal
    result[mask]  = midnight
    return result


def _pad_time(t: str) -> str:
    """'1:00' → '01:00',  '0:15' → '00:15'. Strips ERCOT DST annotations."""
    t = t.split("(")[0].strip()   # remove " (DST)" etc.
    h, m = t.split(":")
    return f"{int(h):02d}:{m}"


# ── Loaders ───────────────────────────────────────────────────────────────────

def load_dam() -> pd.DataFrame:
    """
    Day-Ahead Market hourly prices.
    Returns columns: datetime, settlement_point, dam_price, repeated_hour_flag
    """
    print("Loading DAM files...")
    files = sorted(glob.glob(os.path.join(DAM_DIR, "*.xlsx")))
    dfs = []
    for f in files:
        year = re.search(r"_(\d{4})\.xlsx", f).group(1)
        df = pd.read_excel(f)
        df["datetime"] = _fix_hour24(
            df["Delivery Date"].astype(str) + " " + df["Hour Ending"].astype(str)
        )
        df = df.rename(columns={
            "Settlement Point":       "settlement_point",
            "Settlement Point Price": "dam_price",
            "Repeated Hour Flag":     "repeated_hour_flag",
        })
        df = df[["datetime","settlement_point","dam_price","repeated_hour_flag"]]
        df = df[df["settlement_point"].isin(HB_POINTS)]
        dfs.append(df)
        print(f"  DAM {year}: {len(df):,} rows, "
              f"{df['datetime'].min().date()} → {df['datetime'].max().date()}")

    dam = pd.concat(dfs, ignore_index=True).sort_values("datetime")
    dam["dam_price"] = pd.to_numeric(dam["dam_price"], errors="coerce")
    print(f"  DAM total: {len(dam):,} rows\n")
    return dam


def load_rtm() -> pd.DataFrame:
    """
    Real-Time Market prices averaged from 15-min intervals to hourly.
    RTM Delivery Hour 1 / Interval 1 = 00:00 (start of day).
    Returns columns: datetime, settlement_point, rtm_price_avg, rtm_price_min, rtm_price_max
    """
    print("Loading RTM files...")
    files = sorted(glob.glob(os.path.join(RTM_DIR, "*.xlsx")))
    dfs = []
    for f in files:
        year = re.search(r"_(\d{4})\.xlsx", f).group(1)
        df = pd.read_excel(f)
        date_base = pd.to_datetime(df["Delivery Date"], format="%m/%d/%Y")
        minutes   = (df["Delivery Hour"] - 1) * 60 + (df["Delivery Interval"] - 1) * 15
        df["datetime"] = date_base + pd.to_timedelta(minutes, unit="min")
        df = df.rename(columns={
            "Settlement Point Name":  "settlement_point",
            "Settlement Point Price": "rtm_price",
            "Repeated Hour Flag":     "repeated_hour_flag",
        })
        df = df[["datetime","settlement_point","rtm_price","repeated_hour_flag"]]
        df = df[df["settlement_point"].isin(HB_POINTS)]
        dfs.append(df)
        print(f"  RTM {year}: {len(df):,} rows, "
              f"{df['datetime'].min().date()} → {df['datetime'].max().date()}")

    rtm = pd.concat(dfs, ignore_index=True)
    rtm["rtm_price"] = pd.to_numeric(rtm["rtm_price"], errors="coerce")

    # Aggregate 15-min → hourly
    rtm["hour"] = rtm["datetime"].dt.floor("h")
    rtm_h = (
        rtm.groupby(["hour", "settlement_point"])["rtm_price"]
        .agg(rtm_price_avg="mean", rtm_price_min="min", rtm_price_max="max")
        .reset_index()
        .rename(columns={"hour": "datetime"})
        .sort_values("datetime")
    )
    print(f"  RTM total (hourly): {len(rtm_h):,} rows\n")
    return rtm_h


def load_native_load() -> pd.DataFrame:
    """
    Hourly ERCOT system and zonal load.
    Returns columns: datetime, coast_mw, east_mw, fwest_mw, north_mw,
                     ncent_mw, south_mw, scent_mw, west_mw, ercot_mw
    """
    print("Loading Native Load files...")
    files = sorted(glob.glob(os.path.join(LOAD_DIR, "*.xlsx")))
    dfs = []
    for f in files:
        year = re.search(r"_(\d{4})\.xlsx", f).group(1)
        df = pd.read_excel(f)
        df["datetime"] = _fix_hour24(df["Hour Ending"])
        df = df.drop(columns=["Hour Ending"])
        df.columns = [c.strip() for c in df.columns]
        rename = {
            "COAST": "coast_mw", "EAST": "east_mw",  "FWEST": "fwest_mw",
            "NORTH": "north_mw", "NCENT": "ncent_mw", "SOUTH": "south_mw",
            "SCENT": "scent_mw", "WEST": "west_mw",  "ERCOT": "ercot_mw",
        }
        df = df.rename(columns=rename)
        dfs.append(df)
        print(f"  Load {year}: {len(df):,} rows, "
              f"{df['datetime'].min().date()} → {df['datetime'].max().date()}")

    load = pd.concat(dfs, ignore_index=True).sort_values("datetime")
    for col in [c for c in load.columns if c != "datetime"]:
        load[col] = pd.to_numeric(load[col], errors="coerce")
    print(f"  Load total: {len(load):,} rows\n")
    return load


def load_fuel_mix() -> pd.DataFrame:
    """
    15-min generation by fuel type aggregated to hourly (MWh per hour).
    Returns columns: datetime, Biomass, Coal, Gas, Gas-CC, Hydro,
                     Nuclear, Other, Solar, Wind, WSL
    """
    print("Loading Fuel Mix files...")
    # Only load 2022+ to match the price and load data date range
    all_files = sorted(glob.glob(os.path.join(FUEL_DIR, "IntGenbyFuel*.xlsx")))
    files = [f for f in all_files if int(re.search(r"(\d{4})\.xlsx", f).group(1)) >= 2022]
    all_rows = []

    for f in files:
        year = re.search(r"(\d{4})\.xlsx", f).group(1)
        xl = pd.ExcelFile(f)
        available = [s for s in xl.sheet_names if s in FUEL_MONTH_SHEETS]
        rows_this_file = 0

        for sheet in available:
            df = xl.parse(sheet)
            df = df[df["Settlement Type"] == "FINAL"].copy()
            if df.empty:
                continue

            non_time = {"Date", "Fuel", "Settlement Type", "Total"}
            time_cols = [c for c in df.columns if c not in non_time]

            # Melt wide → long
            df_long = df.melt(
                id_vars=["Date","Fuel"],
                value_vars=time_cols,
                var_name="time_str",
                value_name="generation_mwh"
            )

            # Build datetime: "0:00" column = midnight start of the NEXT day
            def build_dt(row):
                date = pd.Timestamp(row["Date"])
                t    = _pad_time(row["time_str"])
                ts   = pd.Timestamp(f"{date.date()} {t}")
                if row["time_str"] == "0:00":
                    ts += pd.Timedelta(days=1)
                return ts

            df_long["datetime"] = df_long.apply(build_dt, axis=1)
            df_long["generation_mwh"] = pd.to_numeric(df_long["generation_mwh"], errors="coerce")
            all_rows.append(df_long[["datetime","Fuel","generation_mwh"]])
            rows_this_file += len(df_long)

        print(f"  Fuel Mix {year}: {rows_this_file:,} 15-min rows across {len(available)} months")

    fuel_raw = pd.concat(all_rows, ignore_index=True)

    # Aggregate: floor to hour, then sum MWh within the hour per fuel
    fuel_raw["hour"] = fuel_raw["datetime"].dt.floor("h")
    fuel_h = (
        fuel_raw.groupby(["hour","Fuel"])["generation_mwh"]
        .sum()
        .reset_index()
        .rename(columns={"hour": "datetime"})
    )

    # Pivot to wide format (one column per fuel)
    fuel_wide = (
        fuel_h.pivot(index="datetime", columns="Fuel", values="generation_mwh")
        .reset_index()
    )
    fuel_wide.columns.name = None
    fuel_wide = fuel_wide.sort_values("datetime").reset_index(drop=True)
    print(f"  Fuel Mix total (hourly wide): {len(fuel_wide):,} rows\n")
    return fuel_wide


# ── Merge ─────────────────────────────────────────────────────────────────────

def build_merged_dispatch(dam, rtm_h, load, fuel_wide) -> pd.DataFrame:
    """
    Inner-join all datasets on datetime for battery dispatch analysis.
    Uses HB_NORTH and HB_HUBAVG settlement points.
    Adds: price_spread (RTM avg - DAM), rtm_volatility (max - min),
          renewable_mwh, dispatchable_mwh.
    """
    print("Building merged dispatch table...")

    # Pivot DAM to wide: one column per settlement point
    dam_pivot = dam.pivot_table(
        index="datetime", columns="settlement_point", values="dam_price", aggfunc="first"
    ).reset_index()
    dam_pivot.columns.name = None
    dam_pivot = dam_pivot.rename(columns={
        "HB_NORTH":  "dam_hb_north",
        "HB_HUBAVG": "dam_hb_hubavg",
    })
    keep_dam = ["datetime"] + [c for c in ["dam_hb_north","dam_hb_hubavg"] if c in dam_pivot.columns]
    dam_pivot = dam_pivot[keep_dam]

    # Pivot RTM to wide
    rtm_pivot = rtm_h.pivot_table(
        index="datetime", columns="settlement_point",
        values=["rtm_price_avg","rtm_price_min","rtm_price_max"], aggfunc="first"
    )
    rtm_pivot.columns = ["_".join(c).strip() for c in rtm_pivot.columns]
    rtm_pivot = rtm_pivot.reset_index()
    rtm_pivot = rtm_pivot.rename(columns={
        "rtm_price_avg_HB_NORTH":  "rtm_avg_hb_north",
        "rtm_price_min_HB_NORTH":  "rtm_min_hb_north",
        "rtm_price_max_HB_NORTH":  "rtm_max_hb_north",
        "rtm_price_avg_HB_HUBAVG": "rtm_avg_hb_hubavg",
        "rtm_price_min_HB_HUBAVG": "rtm_min_hb_hubavg",
        "rtm_price_max_HB_HUBAVG": "rtm_max_hb_hubavg",
    })
    keep_rtm = ["datetime"] + [c for c in [
        "rtm_avg_hb_north","rtm_min_hb_north","rtm_max_hb_north",
        "rtm_avg_hb_hubavg","rtm_min_hb_hubavg","rtm_max_hb_hubavg",
    ] if c in rtm_pivot.columns]
    rtm_pivot = rtm_pivot[keep_rtm]

    # Fuel mix: rename columns to lowercase with _mwh suffix
    fuel = fuel_wide.copy()
    fuel_rename = {c: c.lower().replace("-","_").replace(" ","_") + "_mwh"
                   for c in fuel.columns if c != "datetime"}
    fuel = fuel.rename(columns=fuel_rename)

    # Sequential inner joins
    merged = (
        dam_pivot
        .merge(rtm_pivot, on="datetime", how="inner")
        .merge(load[["datetime","ercot_mw"]], on="datetime", how="inner")
        .merge(fuel, on="datetime", how="inner")
    )

    # Derived features
    if "rtm_avg_hb_north" in merged.columns and "dam_hb_north" in merged.columns:
        merged["price_spread_north"]    = merged["rtm_avg_hb_north"] - merged["dam_hb_north"]
        merged["rtm_volatility_north"]  = merged["rtm_max_hb_north"] - merged["rtm_min_hb_north"]

    renewable_cols = [c for c in merged.columns if any(
        k in c for k in ["solar","wind","hydro","biomass","wsl"]
    )]
    dispatch_cols  = [c for c in merged.columns if any(
        k in c for k in ["gas","coal","nuclear"]
    )]
    if renewable_cols:
        merged["renewable_mwh"]    = merged[renewable_cols].sum(axis=1)
    if dispatch_cols:
        merged["dispatchable_mwh"] = merged[dispatch_cols].sum(axis=1)

    merged = merged.sort_values("datetime").reset_index(drop=True)
    print(f"  Merged rows: {len(merged):,}, columns: {len(merged.columns)}")
    print(f"  Date range: {merged['datetime'].min().date()} → {merged['datetime'].max().date()}\n")
    return merged


# ── SQLite writer ─────────────────────────────────────────────────────────────

def save_to_sqlite(tables: dict):
    """Write each DataFrame in `tables` as a table in energy.db."""
    print(f"Writing to {DB_PATH} ...")
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    for name, df in tables.items():
        df.to_sql(name, con, if_exists="replace", index=False)
        print(f"  Table '{name}': {len(df):,} rows × {len(df.columns)} columns")
    con.close()
    size_mb = os.path.getsize(DB_PATH) / 1_048_576
    print(f"\n  energy.db size: {size_mb:.1f} MB\n")


# ── Summary ───────────────────────────────────────────────────────────────────

def print_summary(merged: pd.DataFrame):
    """Print a human-readable summary of the merged dispatch dataset."""
    print("=" * 64)
    print("MERGED DISPATCH DATASET SUMMARY")
    print("=" * 64)
    print(f"Shape          : {merged.shape[0]:,} rows × {merged.shape[1]} columns")
    print(f"Date range     : {merged['datetime'].min()} → {merged['datetime'].max()}")
    print(f"Missing values : {merged.isnull().sum().sum():,} total NaNs")
    print()

    price_cols = [c for c in merged.columns if "dam" in c or "rtm_avg" in c]
    if price_cols:
        print("── Price statistics ($/MWh) ──────────────────────────────")
        print(merged[price_cols].describe().round(2).to_string())
        print()

    if "ercot_mw" in merged.columns:
        print("── ERCOT System Load ─────────────────────────────────────")
        s = merged["ercot_mw"]
        print(f"  Mean: {s.mean():,.0f} MW  |  Max: {s.max():,.0f} MW  |  Min: {s.min():,.0f} MW")
        print()

    gen_cols = [c for c in merged.columns if c.endswith("_mwh") and c not in ("renewable_mwh","dispatchable_mwh")]
    if gen_cols:
        print("── Generation by Fuel (avg MWh/hr) ───────────────────────")
        for col in gen_cols:
            print(f"  {col:<20s}: {merged[col].mean():>10,.0f} MWh/hr avg")
        print()

    spread_col = "price_spread_north"
    if spread_col in merged.columns:
        s = merged[spread_col]
        print("── RTM–DAM Price Spread (HB_NORTH) ───────────────────────")
        print(f"  Mean: {s.mean():+.2f}  |  Std: {s.std():.2f}  |  "
              f"Min: {s.min():+.2f}  |  Max: {s.max():+.2f} $/MWh")
        print()

    print("── Columns ───────────────────────────────────────────────")
    for col in merged.columns:
        dtype = str(merged[col].dtype)
        nans  = merged[col].isnull().sum()
        print(f"  {col:<30s} {dtype:<12s} NaN={nans}")
    print("=" * 64)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    dam      = load_dam()
    rtm_h    = load_rtm()
    load_df  = load_native_load()
    fuel_wide = load_fuel_mix()

    merged = build_merged_dispatch(dam, rtm_h, load_df, fuel_wide)

    save_to_sqlite({
        "dam_prices":        dam,
        "rtm_prices_hourly": rtm_h,
        "native_load":       load_df,
        "fuel_mix_hourly":   fuel_wide,
        "merged_dispatch":   merged,
    })

    print_summary(merged)


if __name__ == "__main__":
    main()
