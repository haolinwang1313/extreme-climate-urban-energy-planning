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

from src.io import read_parquet, write_json, get_mtime              
from src.cost_model import load_expansion_costs              
from src.pareto_gridexp import (              
    compute_baseline_deficits,
    build_all_segments,
    allocate_to_target,
    compute_ens_after,
    ensure_monotonic,
)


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
    conn_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"
    limits_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_limits.csv"

    load_df = read_parquet(load_path)
    cap_df = read_parquet(cap_path)[["node_id", "Cap_grid_existing_kW", "Cap_grid_add_max_kW"]]

          
    cost_df, cost_model_info = load_expansion_costs(conn_path, limits_path, nodes=cap_df["node_id"])

          
    deficits_dict, baseline_node_kWh, _ = compute_baseline_deficits(load_df, cap_df)
    zero_dcap = {n: 0.0 for n in cap_df["node_id"]}
    baseline_node_kWh, baseline_total_kWh = compute_ens_after(deficits_dict, zero_dcap)
    baseline_total_GWh = baseline_total_kWh / 1e6

                 
    targets_kWh = [baseline_total_kWh * (1 - i / 9) for i in range(10)]             

        
    segments = build_all_segments(deficits_dict, cap_df, cost_df)
    add_map = cap_df.set_index("node_id")["Cap_grid_add_max_kW"].to_dict()

    pareto_rows = []
    ens_list = []
    cost_list = []
    summaries = []

    for i, target_kWh in enumerate(targets_kWh):
        eps_id = f"eps_{i:02d}"
        dcap, ens_achieved_kWh = allocate_to_target(segments, baseline_total_kWh, target_kWh, add_map)
        node_ens_after, ENS_total_kWh_after = compute_ens_after(deficits_dict, dcap)
            
        if ENS_total_kWh_after - target_kWh > 1e-1:
            raise AssertionError(f"{eps_id}: ENS 未满足目标")
                     
        cap_bounds = cap_df.set_index("node_id")["Cap_grid_add_max_kW"]
        dcap_series = pd.Series(dcap)
        if ((dcap_series < -1e-6) | (dcap_series - cap_bounds > 1e-6)).any():
            raise AssertionError(f"{eps_id}: dCap 越界")

            
        cost_map = cost_df.set_index("node_id")["cost_yuan_per_kW"]
        cost_per_node = dcap_series * cost_map
        total_cost = cost_per_node.sum()
        total_dcap = dcap_series.sum()

        ens_GWh = ENS_total_kWh_after / 1e6
        pareto_rows.append(
            {
                "eps_id": eps_id,
                "ENS_target_GWh": target_kWh / 1e6,
                "ENS_achieved_GWh": ens_GWh,
                "total_dCap_kW": total_dcap,
                "total_cost_yuan": total_cost,
                "avg_cost_yuan_per_kW": total_cost / total_dcap if total_dcap > 0 else np.nan,
                "max_node_dCap_kW": dcap_series.max(),
                "max_node_id": dcap_series.idxmax(),
                "num_nodes_dCap_gt_0": int((dcap_series > 1e-6).sum()),
                "cost_model_used": cost_model_info,
            }
        )

              
        node_expansion_path = s3_output("S3_3_Pareto_GridExp", "solutions", eps_id, "node_expansion.csv")
        solution_summary_path = s3_output("S3_3_Pareto_GridExp", "solutions", eps_id, "solution_summary.json")
        node_expansion = pd.DataFrame(
            {
                "node_id": dcap_series.index,
                "Cap_grid_existing_kW": cap_df.set_index("node_id")["Cap_grid_existing_kW"],
                "Cap_grid_add_max_kW": cap_df.set_index("node_id")["Cap_grid_add_max_kW"],
                "dCap_kW": dcap_series,
                "Cap_new_kW": cap_df.set_index("node_id")["Cap_grid_existing_kW"] + dcap_series,
                "ENS_GWh_after_node": node_ens_after / 1e6,
                "cost_yuan_node": cost_per_node,
            }
        ).reset_index(drop=True)
        node_expansion.to_csv(node_expansion_path, index=False)

        solution_summary = {
            "ENS_target_GWh": target_kWh / 1e6,
            "ENS_achieved_GWh": ens_GWh,
            "baseline_ENS_GWh": baseline_total_GWh,
            "total_cost_yuan": total_cost,
            "total_dCap_kW": total_dcap,
            "num_nodes_dCap_gt_0": int((dcap_series > 1e-6).sum()),
            "max_dCap_node": dcap_series.idxmax(),
            "max_dCap_value": float(dcap_series.max()),
            "num_nodes_at_addmax": int((dcap_series >= cap_bounds - 1e-6).sum()),
        }
        write_json(solution_summary, solution_summary_path)

        ens_list.append(ens_GWh)
        cost_list.append(total_cost)
        summaries.append(solution_summary)

           
    mono_ens = ensure_monotonic(ens_list, nonincreasing=True)
    mono_cost = ensure_monotonic(cost_list, nonincreasing=False)

                     
    zero_feasible = ens_list[-1] <= 1e-9
    if not zero_feasible:
        raise AssertionError("add_max 不足以清零 ENS（eps_09 未到 0）")

    pareto_curve_path = s3_output("S3_3_Pareto_GridExp", "pareto_curve.csv")
    run_metadata_path = s3_output("S3_3_Pareto_GridExp", "run_metadata.json")
    summary_txt_path = s3_output("S3_3_Pareto_GridExp", "summary_s3_3.txt")
    pareto_df = pd.DataFrame(pareto_rows)
    pareto_df.to_csv(pareto_curve_path, index=False)

           
    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "inputs": {
            "load": {"path": str(load_path), "mtime": get_mtime(load_path)},
            "caps": {"path": str(cap_path), "mtime": get_mtime(cap_path)},
            "conn_cost": {"path": str(conn_path), "mtime": get_mtime(conn_path)},
            "limits_cost": {"path": str(limits_path), "mtime": get_mtime(limits_path)},
        },
        "cost_model": cost_model_info,
        "outputs": {
            "pareto_curve": str(pareto_curve_path),
            "solutions_prefix": str(OUTPUTS_DIR / "Planning__Results_S3__S3_3_Pareto_GridExp__solutions__"),
        },
        "monotonic": {"ENS_nonincreasing": mono_ens, "cost_nondecreasing": mono_cost},
        "zero_feasible": zero_feasible,
    }
    write_json(run_metadata, run_metadata_path)

                 
    lines = [
        f"baseline ENS_GWh={baseline_total_GWh:.6f}",
        f"cost model used={cost_model_info}",
    ]
    for idx in [0, 4, 8, 9]:
        lines.append(
            f"eps_{idx:02d}: ENS_target={targets_kWh[idx]/1e6:.6f}, ENS_achieved={ens_list[idx]:.6f}, cost={cost_list[idx]:.2f}, total_dCap={pareto_rows[idx]['total_dCap_kW']:.2f}"
        )
    lines.append(f"monotonic check {'PASS' if (mono_ens and mono_cost) else 'FAIL'}")
    lines.append(f"zero-ENS feasibility {'PASS' if zero_feasible else 'FAIL'}")
    lines.append(f"output path: {OUTPUTS_DIR}")
    summary_txt_path.write_text("\n".join(lines), encoding="utf-8")

                   
    for l in lines:
        print(l)


if __name__ == "__main__":
    main()
