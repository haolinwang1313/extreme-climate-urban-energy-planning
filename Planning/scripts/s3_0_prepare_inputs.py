import sys
from pathlib import Path
import json
import pandas as pd
import numpy as np

      
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, write_parquet, write_json              
from src.checks import (              
    assert_node_consistency,
    assert_time_axis,
    assert_nonnegative,
    check_capacity,
)
from src.snapshot import build_inputs_snapshot, build_run_metadata              


def s3_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Planning", "Results_S3", *parts))


def load_heatwave() -> pd.DataFrame:
    path = REPO_DIR / "Data" / "C_HourlyClimate" / "scenario_load_heatwave_2013.parquet"
    df = read_parquet(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df, path


def load_baseline() -> pd.DataFrame:
    path = REPO_DIR / "Data" / "A_BaselineInputs" / "xinwu_nodes_energy_hourly.parquet"
    df = read_parquet(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df, path


def load_capacities():
    conn_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"
    limits_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_limits.csv"
    conn = read_csv(conn_path)
    if "P_grid_existing_kW" not in conn.columns:
        raise ValueError("node_grid_connection.csv 缺少 P_grid_existing_kW")
    cap_df = conn[["node_id", "P_grid_existing_kW"]].rename(columns={"P_grid_existing_kW": "Cap_grid_existing_kW"})

    if "P_grid_max_kW" in conn.columns:
        cap_df["Cap_grid_add_max_kW"] = conn["P_grid_max_kW"] - cap_df["Cap_grid_existing_kW"]
    else:
        limits = read_csv(limits_path)
        if "Cap_grid_add_max_MW" in limits.columns:
            limits_use = limits.rename(columns={"node": "node_id"})
            cap_df = cap_df.merge(limits_use[["node_id", "Cap_grid_add_max_MW"]], on="node_id", how="left")
            cap_df["Cap_grid_add_max_kW"] = cap_df["Cap_grid_add_max_MW"].fillna(0) * 1000
            cap_df.drop(columns=["Cap_grid_add_max_MW"], inplace=True)
        else:
            cap_df["Cap_grid_add_max_kW"] = 0.0

    cap_df["Cap_grid_add_max_kW"] = cap_df["Cap_grid_add_max_kW"].fillna(0)
    cap_df["Cap_grid_max_kW"] = cap_df["Cap_grid_existing_kW"] + cap_df["Cap_grid_add_max_kW"]
    return cap_df, conn_path, limits_path


def load_potentials():
    pv_path = REPO_DIR / "Data" / "A_BaselineInputs" / "k100_node_pv_potential.csv"
    wind_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_wind_potential.csv"
    ess_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_battery_limits.csv"

    pv = read_csv(pv_path).rename(columns={"pv_potential_kwp": "PV_potential_kW"})
    wind = read_csv(wind_path).rename(columns={"wind_cap_max_kW": "Wind_potential_kW"})
    ess = read_csv(ess_path).rename(columns={"Cap_batP_max_MW": "ESS_power_max_MW", "Cap_batE_max_MWh": "ESS_energy_max_MWh"})

    ess["ESS_power_max_kW"] = ess["ESS_power_max_MW"] * 1000
    ess["ESS_energy_max_kWh"] = ess["ESS_energy_max_MWh"] * 1000

    pot = (
        pv[["node_id", "PV_potential_kW"]]
        .merge(wind[["node_id", "Wind_potential_kW"]], on="node_id", how="left")
        .merge(ess[["node", "ESS_power_max_kW", "ESS_energy_max_kWh"]].rename(columns={"node": "node_id"}), on="node_id", how="left")
    )
    pot[["ESS_power_max_kW", "ESS_energy_max_kWh"]] = pot[
        ["ESS_power_max_kW", "ESS_energy_max_kWh"]
    ].fillna(0)
    return pot, pv_path, wind_path, ess_path


def main():
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

          
    load_df, load_path = load_heatwave()
    baseline_df, baseline_path = load_baseline()
    cap_df, conn_path, limits_path = load_capacities()
    pot_df, pv_path, wind_path, ess_path = load_potentials()

            
    assert_node_consistency(set(load_df["node_id"]), set(cap_df["node_id"]), set(pot_df["node_id"]), expected_count=100)

         
    assert_time_axis(load_df["timestamp"], baseline_df["timestamp"])

          
    assert_nonnegative(load_df, ["P_total_s_kW"])
                
    for col in ["P_cooling_s_kW", "P_heating_s_kW", "P_other_s_kW"]:
        if col in load_df.columns:
            assert_nonnegative(load_df, [col])
    assert_nonnegative(cap_df, ["Cap_grid_existing_kW", "Cap_grid_add_max_kW", "Cap_grid_max_kW"])
    assert_nonnegative(pot_df, ["PV_potential_kW", "Wind_potential_kW", "ESS_power_max_kW", "ESS_energy_max_kWh"])
    check_capacity(cap_df)

                        
    load_out = load_df[
        [c for c in ["timestamp", "node_id", "P_total_s_kW", "P_cooling_s_kW", "P_heating_s_kW", "P_other_s_kW"] if c in load_df.columns]
    ]
    load_out_path = s3_output("S3_0_Inputs", "data", "s3_load_heatwave_2013.parquet")
    caps_out_path = s3_output("S3_0_Inputs", "data", "s3_caps_and_limits.parquet")
    pot_out_path = s3_output("S3_0_Inputs", "data", "s3_resource_potentials.parquet")
    write_parquet(load_out, load_out_path)
    write_parquet(cap_df[["node_id", "Cap_grid_existing_kW", "Cap_grid_add_max_kW", "Cap_grid_max_kW"]], caps_out_path)
    write_parquet(
        pot_df[["node_id", "PV_potential_kW", "Wind_potential_kW", "ESS_power_max_kW", "ESS_energy_max_kWh"]],
        pot_out_path,
    )

                      
    summary_lines = []
    node_peak = (
        load_df.groupby("node_id")
        .agg(Pmax=("P_total_s_kW", "max"), Pmax_time=("timestamp", lambda x: x.iloc[int(np.argmax(load_df.loc[x.index, 'P_total_s_kW']))]))
        .reset_index()
    )
    idxmax = load_df.groupby("node_id")["P_total_s_kW"].idxmax()
    node_peak["Pmax_time"] = load_df.loc[idxmax.values, "timestamp"].values
    node_peak = node_peak.merge(cap_df[["node_id", "Cap_grid_existing_kW"]], on="node_id", how="left")
    node_peak["margin_kW"] = node_peak["Cap_grid_existing_kW"] - node_peak["Pmax"]
    top5 = node_peak.sort_values("Pmax", ascending=False).head(5)
    summary_lines.append("Top-5 node peaks (Pmax, time, Cap_existing, margin):")
    for _, r in top5.iterrows():
        summary_lines.append(
            f"{r.node_id}: Pmax={r.Pmax:.2f}, time={r.Pmax_time}, Cap_exist={r.Cap_grid_existing_kW:.2f}, margin={r.margin_kW:.2f}"
        )

    system_ts = load_df.groupby("timestamp")["P_total_s_kW"].sum()
    sys_peak_time = system_ts.idxmax()
    sys_peak_val = system_ts.max()
    summary_lines.append(f"System peak load: {sys_peak_val:.2f} kW at {sys_peak_time}")

    summary_path = s3_output("S3_0_Inputs", "summary_s3_0.txt")
    summary_path.write_text("\n".join(summary_lines), encoding="utf-8")

                     
    cost_files = [
        REPO_DIR / "Data" / "A_BaselineInputs" / "resilience_cost_settings.json",
        REPO_DIR / "Data" / "A_BaselineInputs" / "pv_price_scenarios.json",
        REPO_DIR / "Data" / "A_BaselineInputs" / "wind_tech_params.json",
        REPO_DIR / "Data" / "A_BaselineInputs" / "storage_tech_params.json",
        REPO_DIR / "Data" / "A_BaselineInputs" / "price_settings.json",
    ]
    snapshot_paths = [load_path, baseline_path, conn_path, limits_path, pv_path, wind_path, ess_path] + cost_files
    field_map = {
        "load": {"P_total_s_kW": "load_kw"},
        "capacity": {"P_grid_existing_kW": "Cap_grid_existing_kW", "Cap_grid_add_max_MW": "Cap_grid_add_max_kW (if used)"},
        "potentials": {
            "pv_potential_kwp": "PV_potential_kW",
            "wind_cap_max_kW": "Wind_potential_kW",
            "Cap_batP_max_MW": "ESS_power_max_kW",
            "Cap_batE_max_MWh": "ESS_energy_max_kWh",
        },
    }
    unit_rules = {"MW_to_kW": ["Cap_grid_add_max_MW", "Cap_batP_max_MW -> ESS_power_max_kW", "Cap_batE_max_MWh -> ESS_energy_max_kWh"]}
    inputs_snapshot = build_inputs_snapshot(snapshot_paths, field_map, unit_rules)
    inputs_snapshot_path = s3_output("S3_0_Inputs", "inputs_snapshot.json")
    write_json(inputs_snapshot, inputs_snapshot_path)

    outputs = {
        "planning_ready": [
            str(load_out_path),
            str(caps_out_path),
            str(pot_out_path),
        ],
        "summary": str(summary_path),
        "inputs_snapshot": str(inputs_snapshot_path),
    }
    run_metadata = build_run_metadata(REPO_DIR, outputs, inputs_snapshot_path)
    write_json(run_metadata, s3_output("S3_0_Inputs", "run_metadata.json"))

    print(f"S3-0 inputs prepared. Outputs at: {OUTPUTS_DIR}")


if __name__ == "__main__":
    main()
