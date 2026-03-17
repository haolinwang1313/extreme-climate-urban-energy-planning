import sys
from pathlib import Path
import numpy as np
import pandas as pd
import json
import datetime as dt
import subprocess

# 路径
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_csv, read_json, write_json, get_mtime  # noqa: E402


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

    conn_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"
    pv_cost_path = REPO_DIR / "Data" / "A_BaselineInputs" / "pv_price_scenarios.json"
    ess_cost_path = REPO_DIR / "Data" / "A_BaselineInputs" / "storage_tech_params.json"
    cf_diag_path = s3_output("S3_4_MiniSupplement", "diagnostics", "pv_cf_diagnostics.json")

    conn_df = read_csv(conn_path)
    grid_col = None
    for col in [
        "cost_grid_add_yuan_per_kW",
        "grid_add_cost_yuan_per_kW",
        "P_grid_add_cost_yuan_per_kW",
        "grid_connection_cost_yuan_per_kW",
    ]:
        if col in conn_df.columns:
            grid_col = col
            break
    if grid_col is None:
        raise RuntimeError("未找到接口成本字段")
    grid_cost = conn_df[grid_col]
    cost_grid = {"unit": "yuan_per_kW", "min": float(grid_cost.min()), "mean": float(grid_cost.mean()), "max": float(grid_cost.max()), "field": grid_col}

    pv_cost_json = read_json(pv_cost_path)
    cost_pv_val = float(pv_cost_json["scenarios"]["base"]["capex_yuan_per_kW"])
    cost_pv = {"unit": "yuan_per_kW", "value": cost_pv_val}

    ess_cost_json = read_json(ess_cost_path)
    ess_cost_val = float(ess_cost_json["battery"]["capex_power_yuan_per_kW"])
    cost_ess = {"unit": "yuan_per_kW (power)", "value": ess_cost_val}

    cf_diag = read_json(cf_diag_path)
    cf_critical_mean = float(cf_diag["cf_at_critical"]["mean"])

    pv_cost_threshold = cost_grid["mean"] / cf_critical_mean if cf_critical_mean > 0 else np.inf
    pv_economic = cost_pv_val <= pv_cost_threshold

    conclusion = ""
    if cf_critical_mean < 0.01:
        conclusion = "CF near zero; PV ineffective regardless of cost."
    elif pv_economic:
        conclusion = "PV cost is below grid/CF threshold; PV could be economic."
    else:
        conclusion = "PV cost exceeds grid/CF threshold; PV likely not economic vs grid expansion."

    diag = {
        "cost_grid": cost_grid,
        "cost_pv": cost_pv,
        "cost_ess": cost_ess,
        "cf_critical_mean": cf_critical_mean,
        "pv_cost_threshold_yuan_per_kW": pv_cost_threshold,
        "pv_economic": pv_economic,
        "conclusion": conclusion,
    }
    diag_json_path = s3_output("S3_4_MiniSupplement", "diagnostics", "cost_economics_diagnostics.json")
    diag_txt_path = s3_output("S3_4_MiniSupplement", "diagnostics", "cost_economics_diagnostics.txt")
    write_json(diag, diag_json_path)

    lines = [
        f"Grid expansion cost ({grid_col}) [¥/kW]: min={cost_grid['min']:.2f}, mean={cost_grid['mean']:.2f}, max={cost_grid['max']:.2f}",
        f"PV cost base [¥/kW]: {cost_pv_val:.2f}",
        f"ESS cost base (power) [¥/kW]: {ess_cost_val:.2f}",
        f"CF_critical_mean: {cf_critical_mean:.4f}",
        f"PV cost threshold [¥/kW] = grid_mean / CF_critical = {pv_cost_threshold:.2f}",
        f"pv_economic: {pv_economic}",
        f"Conclusion: {conclusion}",
    ]
    diag_txt_path.write_text("\n".join(lines), encoding="utf-8")

    print("\n".join(lines))
    print(f"output path: {OUTPUTS_DIR}")
    print("DONE")


if __name__ == "__main__":
    main()
