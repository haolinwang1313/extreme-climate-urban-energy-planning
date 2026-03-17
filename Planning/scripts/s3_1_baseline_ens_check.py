import sys
from pathlib import Path
import pandas as pd
import numpy as np
import datetime as dt
import subprocess
import json

      
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, write_parquet, write_json              
from src.baseline_ens import compute_baseline_ens, summarize_ens              


def s3_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Planning", "Results_S3", *parts))


def s2_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Quantification", "Results_S2", *parts))


def get_git_commit(repo_dir: Path) -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def main():
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

        
    load_path = s3_output("S3_0_Inputs", "data", "s3_load_heatwave_2013.parquet")
    cap_path = s3_output("S3_0_Inputs", "data", "s3_caps_and_limits.parquet")
    s2_summary_path = s2_output("ens_summary_heatwave_2013.csv")
                  
    s2_hourly_path = s2_output("ens_hourly_heatwave_2013.parquet")

    load_df = read_parquet(load_path)
    cap_df = read_parquet(cap_path)[["node_id", "Cap_grid_existing_kW"]]

            
    ens_df = compute_baseline_ens(load_df, cap_df)

                  
    expected_rows = 8760 * 100
    assert len(ens_df) == expected_rows, f"行数不符 {len(ens_df)} != {expected_rows}"
    if not np.isfinite(ens_df["ENS_kW"]).all():
        raise AssertionError("ENS_kW 存在 NaN/inf")
    if (ens_df["ENS_kW"] < 0).any():
        raise AssertionError("ENS_kW 存在负值")
    assert set(ens_df["node_id"]) == set(load_df["node_id"]), "node_id 集合不一致"
    assert set(pd.to_datetime(ens_df["timestamp"])) == set(pd.to_datetime(load_df["timestamp"])), "timestamp 集合不一致"

        
    scenario_summary, top_nodes, top_hours = summarize_ens(ens_df)

         
    ens_hourly_path = s3_output("S3_1_BaselineCheck", "ens_hourly_heatwave_baseline.parquet")
    ens_summary_path = s3_output("S3_1_BaselineCheck", "ens_summary_heatwave_baseline.csv")
    crosscheck_path = s3_output("S3_1_BaselineCheck", "crosscheck_with_S2.json")
    run_metadata_path = s3_output("S3_1_BaselineCheck", "run_metadata.json")
    summary_txt_path = s3_output("S3_1_BaselineCheck", "summary_s3_1.txt")
    write_parquet(ens_df, ens_hourly_path)
    summary_df = pd.concat([scenario_summary, top_nodes, top_hours], ignore_index=True)
    summary_df.to_csv(ens_summary_path, index=False)

                      
    s2_summary = read_csv(s2_summary_path)
    s2_total = float(s2_summary.loc[s2_summary["type"] == "scenario_summary", "ENS_total_GWh"].iloc[0])
    s3_total = float(scenario_summary["ENS_total_GWh"].iloc[0])
    abs_diff = abs(s3_total - s2_total)
    pass_tol = abs_diff <= 1e-6

                
    s2_peak_row = s2_summary.loc[s2_summary["type"] == "scenario_summary"].iloc[0]
    s2_peak_kW = float(s2_peak_row["ENS_peak_kW"])
    s2_peak_time = str(s2_peak_row["ENS_peak_time"])
    s2_peak_node = str(s2_peak_row.get("ENS_peak_node", s2_peak_row.get("top1_node", "")))

    s3_peak_kW = float(scenario_summary["ENS_peak_kW"].iloc[0])
    s3_peak_time = str(scenario_summary["ENS_peak_time"].iloc[0])
    s3_peak_node = str(scenario_summary["ENS_peak_node"].iloc[0])

    if not (
        abs(s3_peak_kW - s2_peak_kW) <= 1e-6
        and s3_peak_time == s2_peak_time
        and s3_peak_node == s2_peak_node
    ):
        raise AssertionError(f"峰值不一致: S3 {s3_peak_kW},{s3_peak_time},{s3_peak_node} vs S2 {s2_peak_kW},{s2_peak_time},{s2_peak_node}")

    cross = {
        "S3_1_ENS_total_GWh": s3_total,
        "S2_ENS_total_GWh": s2_total,
        "abs_diff": abs_diff,
        "pass_tol": pass_tol,
        "peak_compare": {
            "S3": {"peak_kW": s3_peak_kW, "peak_time": s3_peak_time, "peak_node": s3_peak_node},
            "S2": {"peak_kW": s2_peak_kW, "peak_time": s2_peak_time, "peak_node": s2_peak_node},
        },
    }
    write_json(cross, crosscheck_path)

           
    outputs = {
        "ens_hourly": str(ens_hourly_path),
        "ens_summary": str(ens_summary_path),
        "crosscheck": str(crosscheck_path),
    }
    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "inputs": {
            "load": {"path": str(load_path)},
            "caps": {"path": str(cap_path)},
            "s2_summary": {"path": str(s2_summary_path)},
            "s2_hourly": {"path": str(s2_hourly_path)},
        },
        "outputs": outputs,
    }
    write_json(run_metadata, run_metadata_path)

                 
    summary_lines = [
        f"S3 ENS_total_GWh={s3_total:.6f}, ENS_peak_kW={s3_peak_kW:.2f}, peak_time={s3_peak_time}, peak_node={s3_peak_node}",
        f"S2 ENS_total_GWh={s2_total:.6f}",
        f"abs diff={abs_diff:.6e}, pass_tol={pass_tol}",
        f"Top1 node: {top_nodes.iloc[0]['node_id']} ENS_GWh={top_nodes.iloc[0]['ENS_GWh']:.6f}" if len(top_nodes) > 0 else "Top1 node: NA",
        f"Top1 hour: {top_hours.iloc[0]['timestamp']} ENS_kW_system={top_hours.iloc[0]['ENS_kW_system']:.2f}" if len(top_hours) > 0 else "Top1 hour: NA",
    ]
    summary_txt_path.write_text("\n".join(summary_lines), encoding="utf-8")

            
    print(f"S3 baseline ENS_total_GWh={s3_total:.6f}, ENS_peak_kW={s3_peak_kW:.2f}, peak_time={s3_peak_time}, peak_node={s3_peak_node}")
    print(f"S2 ENS_total_GWh={s2_total:.6f}")
    print(f"abs diff={abs_diff:.6e}")
    print("PASS" if pass_tol else "FAIL")


if __name__ == "__main__":
    main()
