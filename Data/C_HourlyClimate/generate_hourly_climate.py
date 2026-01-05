"""
Generate hourly climate scenarios for heatwave_2013 and coldspell_2018 with fixed 4-month windows.
Rule:
- Heatwave window months: {6,7,8,9}; outside window set cooling_factor=heating_factor=1.
- Coldspell window months: {11,12,1,2}; outside window set cooling_factor=heating_factor=1.
Inputs (relative to repo root):
  Data/A_BaselineInputs/xinwu_nodes_energy_hourly.parquet
  Data/B_ResilienceScenarios/heatwave_2013/load_pv_factors.parquet
  Data/B_ResilienceScenarios/coldspell_2018/load_pv_factors.parquet
Outputs (overwrite):
  Data/C_HourlyClimate/scenario_load_heatwave_2013.parquet
  Data/C_HourlyClimate/hourly_multiplier_heatwave_2013.parquet
  Data/C_HourlyClimate/scenario_load_coldspell_2018.parquet
  Data/C_HourlyClimate/hourly_multiplier_coldspell_2018.parquet
"""

from pathlib import Path
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]  # /home/.../Paper06Base
DATA_DIR = ROOT / "Data"
OUT_DIR = DATA_DIR / "C_HourlyClimate"


def load_base():
    path = DATA_DIR / "A_BaselineInputs" / "xinwu_nodes_energy_hourly.parquet"
    df = pd.read_parquet(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    # drop Feb 29 if exists
    mask_leap = (df["timestamp"].dt.month == 2) & (df["timestamp"].dt.day == 29)
    if mask_leap.any():
        df = df.loc[~mask_leap].copy()
    df["day_of_year"] = df["timestamp"].dt.dayofyear
    df["month"] = df["timestamp"].dt.month
    return df


def load_factors(path: Path):
    df = pd.read_parquet(path)[["cooling_factor", "heating_factor"]].reset_index(drop=True)
    df["day_of_year"] = np.arange(1, len(df) + 1)
    return df


def process_scenario(name: str, factors: pd.DataFrame, base: pd.DataFrame, mask_months: set):
    df = base.merge(factors, on="day_of_year", how="left", validate="many_to_one")
    if df[["cooling_factor", "heating_factor"]].isna().any().any():
        raise ValueError(f"{name}: missing factors after merge")

    in_window = df["month"].isin(mask_months)
    df["cooling_factor"] = np.where(in_window, df["cooling_factor"], 1.0)
    df["heating_factor"] = np.where(in_window, df["heating_factor"], 1.0)

    df["P_cooling_s_kW"] = df["P_cooling_el_node_kW"] * df["cooling_factor"]
    df["P_heating_s_kW"] = df["P_heating_el_node_kW"] * df["heating_factor"]
    df["P_other_s_kW"] = df["P_other_el_node_kW"]
    df["P_total_s_kW"] = df["P_cooling_s_kW"] + df["P_heating_s_kW"] + df["P_other_s_kW"]

    base_total = df["P_total_el_node_kW"]
    df["multiplier_total"] = np.where(base_total > 0, df["P_total_s_kW"] / base_total, 1.0)

    # checks
    n_nodes = df["node_id"].nunique()
    expected_rows = 8760 * n_nodes
    assert len(df) == expected_rows, f"{name}: row mismatch {len(df)} vs {expected_rows}"
    for col in ["P_total_s_kW", "P_cooling_s_kW", "P_heating_s_kW", "P_other_s_kW", "multiplier_total"]:
        if not np.isfinite(df[col]).all():
            raise ValueError(f"{name}: non-finite in {col}")

    # ratios
    ratio_all = df["P_total_s_kW"].sum() / base_total.sum()
    ratio_in = df.loc[in_window, "P_total_s_kW"].sum() / base_total.loc[in_window].sum()
    ratio_out = df.loc[~in_window, "P_total_s_kW"].sum() / base_total.loc[~in_window].sum()

    peak_idx = df["P_total_s_kW"].idxmax()
    peak_row = df.loc[peak_idx, ["timestamp", "node_id", "P_total_s_kW"]]

    # August baseline assertion for coldspell
    if name.startswith("coldspell"):
        aug_mask = df["month"] == 8
        diff_aug = (df.loc[aug_mask, "P_total_s_kW"] - df.loc[aug_mask, "P_total_el_node_kW"]).abs().sum()
        tol = base_total.sum() * 1e-6
        if diff_aug > tol:
            raise RuntimeError("Coldspell window mask error: August must be baseline.")

    print(f"\n[{name}] rows: {len(df)}, nodes: {n_nodes}")
    print(f"[{name}] multiplier min/mean/max: {df['multiplier_total'].min():.4f} / {df['multiplier_total'].mean():.4f} / {df['multiplier_total'].max():.4f}")
    print(f"[{name}] total ratio all: {ratio_all:.4f}")
    print(f"[{name}] total ratio in-window: {ratio_in:.4f}")
    print(f"[{name}] total ratio out-window: {ratio_out:.4f}")
    print(f"[{name}] peak load: ts={peak_row['timestamp']}, node={peak_row['node_id']}, P_total_s_kW={peak_row['P_total_s_kW']:.2f}")

    scenario_out = df[["timestamp", "node_id", "P_total_s_kW", "P_cooling_s_kW", "P_heating_s_kW", "P_other_s_kW"]]
    mult_out = df[["timestamp", "node_id", "multiplier_total"]]

    scenario_file = OUT_DIR / f"scenario_load_{name}.parquet"
    multiplier_file = OUT_DIR / f"hourly_multiplier_{name}.parquet"
    scenario_out.to_parquet(scenario_file, index=False)
    mult_out.to_parquet(multiplier_file, index=False)
    print(f"[{name}] written: {scenario_file}")
    print(f"[{name}] written: {multiplier_file}")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base = load_base()
    factors = {
        "heatwave_2013": load_factors(DATA_DIR / "B_ResilienceScenarios" / "heatwave_2013" / "load_pv_factors.parquet"),
        "coldspell_2018": load_factors(DATA_DIR / "B_ResilienceScenarios" / "coldspell_2018" / "load_pv_factors.parquet"),
    }
    masks = {
        "heatwave_2013": {6, 7, 8, 9},
        "coldspell_2018": {11, 12, 1, 2},
    }

    for name in ["heatwave_2013", "coldspell_2018"]:
        process_scenario(name, factors[name], base, masks[name])

    print("\nGeneration completed.")


if __name__ == "__main__":
    main()
