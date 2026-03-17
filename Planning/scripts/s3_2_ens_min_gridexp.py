import sys
from pathlib import Path
import pandas as pd
import numpy as np
import datetime as dt
import subprocess

      
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, write_parquet, write_json, get_mtime              
from src.opt_gridexp import solve_gridexp_ens_min              
from src.postprocess import summarize_after, build_node_expansion              


def s3_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Planning", "Results_S3", *parts))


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
    baseline_summary_path = s3_output("S3_1_BaselineCheck", "ens_summary_heatwave_baseline.csv")
    baseline_hourly_path = s3_output("S3_1_BaselineCheck", "ens_hourly_heatwave_baseline.parquet")

          
    load_df = read_parquet(load_path)
    cap_df = read_parquet(cap_path)[["node_id", "Cap_grid_existing_kW", "Cap_grid_add_max_kW"]]
    baseline_summary = pd.read_csv(baseline_summary_path)
    baseline_hourly = read_parquet(baseline_hourly_path)

                 
    baseline_row = baseline_summary.loc[baseline_summary["type"] == "scenario_summary"].iloc[0]
    ENS_total_baseline = float(baseline_row["ENS_total_GWh"])

                     
    baseline_node_ens = baseline_hourly.groupby("node_id")["ENS_kW"].sum()

        
    ens_after_df, solve_info = solve_gridexp_ens_min(load_df, cap_df, solver_name="HiGHS")

        
    expected_rows = 8760 * 100
    assert len(ens_after_df) == expected_rows, f"行数不符 {len(ens_after_df)} != {expected_rows}"
    if not np.isfinite(ens_after_df["ENS_kW_after"]).all():
        raise AssertionError("ENS_kW_after 存在 NaN/inf")
    if (ens_after_df["ENS_kW_after"] < 0).any():
        raise AssertionError("ENS_kW_after 存在负值")
                 
    cap_bounds = cap_df.set_index("node_id")["Cap_grid_add_max_kW"]
    dcap_series = ens_after_df.groupby("node_id")["dCap_opt_kW"].first()
    if ((dcap_series < -1e-6) | (dcap_series - cap_bounds > 1e-6)).any():
        raise AssertionError("dCap 超出界")

        
    ENS_total_after = ens_after_df["ENS_kW_after"].sum() / 1e6
    assert ENS_total_after <= ENS_total_baseline + 1e-9, "ENS 未减少"

    ENS_min_is_zero = ENS_total_after <= 1e-9
    if ENS_min_is_zero:
        if ens_after_df["ENS_kW_after"].max() > 1e-6:
            raise AssertionError("ENS_min_is_zero 但存在大于 1e-6 的 ENS_kW_after")

        
    scenario_summary_after, top_nodes_after, top_hours_after = summarize_after(ens_after_df)
    scenario_summary_after = scenario_summary_after.rename(
        columns={
            "ENS_total_GWh": "ENS_total_GWh_after",
            "ENS_peak_kW": "ENS_peak_kW_after",
            "ENS_peak_time": "peak_time_after",
            "ENS_peak_node": "peak_node_after",
        }
    )
    top_nodes_after = top_nodes_after.rename(columns={"ENS_GWh": "ENS_GWh_after"})
    top_hours_after = top_hours_after.rename(columns={"ENS_kW_system": "ENS_kW_system_after"})

                    
    node_expansion = build_node_expansion(ens_after_df, cap_df, baseline_node_ens=baseline_node_ens)
    node_expansion["Cap_new_kW"] = node_expansion["Cap_grid_existing_kW"] + node_expansion["dCap_opt_kW"]
    node_expansion = node_expansion[
        [
            "node_id",
            "Cap_grid_existing_kW",
            "Cap_grid_add_max_kW",
            "dCap_opt_kW",
            "Cap_new_kW",
            "ENS_GWh_after",
            "ENS_GWh_baseline",
        ]
    ]

         
    ens_hourly_after_path = s3_output("S3_2_ENSMin_GridExp", "ens_hourly_after.parquet")
    ens_summary_after_path = s3_output("S3_2_ENSMin_GridExp", "ens_summary_after.csv")
    node_expansion_path = s3_output("S3_2_ENSMin_GridExp", "node_expansion.csv")
    solution_summary_path = s3_output("S3_2_ENSMin_GridExp", "solution_summary.json")
    run_metadata_path = s3_output("S3_2_ENSMin_GridExp", "run_metadata.json")
    summary_txt_path = s3_output("S3_2_ENSMin_GridExp", "summary_s3_2.txt")
    write_parquet(ens_after_df, ens_hourly_after_path)
    summary_df = pd.concat([scenario_summary_after, top_nodes_after, top_hours_after], ignore_index=True)
    summary_df.to_csv(ens_summary_after_path, index=False)
    node_expansion.to_csv(node_expansion_path, index=False)

    solution_summary = {
        "ENS_total_GWh_baseline": ENS_total_baseline,
        "ENS_total_GWh_min": ENS_total_after,
        "ENS_reduction_GWh": ENS_total_baseline - ENS_total_after,
        "ENS_min_is_zero": bool(ENS_min_is_zero),
        "total_dCap_kW": float(dcap_series.sum()),
        "max_dCap_kW": float(dcap_series.max()),
        "max_dCap_node": dcap_series.idxmax(),
        "num_nodes_dCap_gt_0": int((dcap_series > 1e-6).sum()),
        "solver_name": solve_info.get("solver_name"),
        "solver_status": solve_info.get("status"),
        "termination_condition": solve_info.get("status"),
        "objective_value_raw": solve_info.get("objective_value_raw"),
    }
    write_json(solution_summary, solution_summary_path)

    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "inputs": {
            "load": {"path": str(load_path), "mtime": get_mtime(load_path)},
            "caps": {"path": str(cap_path), "mtime": get_mtime(cap_path)},
            "baseline_summary": {"path": str(baseline_summary_path), "mtime": get_mtime(baseline_summary_path)},
            "baseline_hourly": {"path": str(baseline_hourly_path), "mtime": get_mtime(baseline_hourly_path)},
        },
        "outputs": {
            "ens_hourly_after": str(ens_hourly_after_path),
            "ens_summary_after": str(ens_summary_after_path),
            "node_expansion": str(node_expansion_path),
            "solution_summary": str(solution_summary_path),
            "summary_txt": str(summary_txt_path),
        },
    }
    write_json(run_metadata, run_metadata_path)

    summary_lines = [
        f"baseline ENS_total_GWh={ENS_total_baseline:.6f}",
        f"min ENS_total_GWh={ENS_total_after:.6f}",
        f"ENS reduction={ENS_total_baseline - ENS_total_after:.6f}",
        f"total dCap kW={dcap_series.sum():.2f}",
        f"num nodes expanded={(dcap_series > 1e-6).sum()}",
        f"max dCap: node={dcap_series.idxmax()}, value={dcap_series.max():.2f}",
        f"solver status={solve_info.get('status')}",
    ]
    summary_txt_path.write_text("\n".join(summary_lines), encoding="utf-8")

            
    print(f"baseline ENS_total_GWh={ENS_total_baseline:.6f}")
    print(f"min ENS_total_GWh={ENS_total_after:.6f}")
    print(f"ENS reduction={ENS_total_baseline - ENS_total_after:.6f}")
    print(f"total dCap (kW)={dcap_series.sum():.2f}")
    print(f"num nodes expanded={(dcap_series > 1e-6).sum()}")
    print(f"max dCap node and value: {dcap_series.idxmax()}, {dcap_series.max():.2f}")
    print(f"solver status={solve_info.get('status')}")
    print("PASS")


if __name__ == "__main__":
    main()
