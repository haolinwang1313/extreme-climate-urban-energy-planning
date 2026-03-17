import sys
from pathlib import Path
import numpy as np
import pandas as pd
import datetime as dt
import subprocess

    
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, read_json, write_json, get_mtime              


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
    caps_path = s3_output("S3_0_Inputs", "data", "s3_caps_and_limits.parquet")
    pot_path = s3_output("S3_0_Inputs", "data", "s3_resource_potentials.parquet")
    cf_path = REPO_DIR / "Data" / "A_BaselineInputs" / "pv_capacity_factor_hourly.csv"
    ens_path = s3_output("S3_1_BaselineCheck", "ens_hourly_heatwave_baseline.parquet")

    load_df = read_parquet(load_path)
    caps_df = read_parquet(caps_path)[["node_id", "Cap_grid_existing_kW"]]
    pot_df = read_parquet(pot_path)

    cf_df = read_csv(cf_path)
                      
    cf_vals = cf_df.sort_values(cf_df.columns[0]).iloc[:, 1].values
    if len(cf_vals) != load_df["timestamp"].nunique():
        raise ValueError("PV CF 长度与负荷小时数不一致")

    cf_global = {
        "min": float(cf_vals.min()),
        "mean": float(cf_vals.mean()),
        "max": float(cf_vals.max()),
        "p10": float(np.quantile(cf_vals, 0.1)),
        "p50": float(np.quantile(cf_vals, 0.5)),
        "p90": float(np.quantile(cf_vals, 0.9)),
    }

          
    if ens_path.exists():
        ens_df = read_parquet(ens_path)
        ens_df["timestamp"] = pd.to_datetime(ens_df["timestamp"])
        system_ens = ens_df.groupby("timestamp")["ENS_kW"].sum()
        critical_ts = system_ens[system_ens > 0].sort_values(ascending=False).head(20).index
        critical_source = "ens_baseline"
    else:
        merged = load_df.merge(caps_df, on="node_id", how="left", validate="many_to_one")
        merged["deficit"] = (merged["P_total_s_kW"] - merged["Cap_grid_existing_kW"]).clip(lower=0)
        system_def = merged.groupby("timestamp")["deficit"].sum()
        critical_ts = system_def.sort_values(ascending=False).head(20).index
        critical_source = "deficit"

    critical_ts = pd.to_datetime(critical_ts)
    critical_hours = len(critical_ts)
    critical_sample = [str(t) for t in critical_ts[:10]]

             
    ts_order = load_df["timestamp"].drop_duplicates().sort_values().reset_index(drop=True)
    ts_to_idx = {ts: i for i, ts in enumerate(ts_order)}
    critical_idx = [ts_to_idx[t] for t in critical_ts if t in ts_to_idx]
    cf_critical_vals = cf_vals[critical_idx]
    cf_critical = {
        "min": float(cf_critical_vals.min()) if len(cf_critical_vals) > 0 else float("nan"),
        "mean": float(cf_critical_vals.mean()) if len(cf_critical_vals) > 0 else float("nan"),
        "max": float(cf_critical_vals.max()) if len(cf_critical_vals) > 0 else float("nan"),
    }

            
    pv_potential = pot_df["PV_potential_kW"].sum() if "PV_potential_kW" in pot_df.columns else 0.0
    pv_potential_credit = pv_potential * (cf_critical["mean"] if not np.isnan(cf_critical["mean"]) else 0.0)

          
    if cf_global["max"] < 0.01 or cf_global["mean"] < 0.01 or cf_critical["mean"] < 0.01:
        diagnosis_flag = "CF_INVALID"
        note = "PV CF near zero globally or at critical hours."
    elif cf_critical["mean"] < 0.15:
        diagnosis_flag = "CF_WEAK_AT_PEAK"
        note = "PV CF is weak during critical hours (<0.15)."
    elif pv_potential_credit > 0:
        diagnosis_flag = "CF_OK_ECON_DOMINATED"
        note = "PV CF is decent; zero PV likely due to economics/previous setup."
    else:
        diagnosis_flag = "CF_OK_IMPLEMENTATION_RISK"
        note = "PV CF decent; PV=0 with potential credit >0, check constraints/cost."

    diag = {
        "cf_global": cf_global,
        "critical_hours": {"count": critical_hours, "sample_timestamps": critical_sample, "source": critical_source},
        "cf_at_critical": cf_critical,
        "pv_potential_credit_kW": pv_potential_credit,
        "diagnosis_flag": diagnosis_flag,
        "notes": note,
    }

    diag_json_path = s3_output("S3_4_MiniSupplement", "diagnostics", "pv_cf_diagnostics.json")
    diag_txt_path = s3_output("S3_4_MiniSupplement", "diagnostics", "pv_cf_diagnostics.txt")
    write_json(diag, diag_json_path)
    txt_lines = [
        f"CF global min/mean/max: {cf_global['min']:.4f}/{cf_global['mean']:.4f}/{cf_global['max']:.4f}",
        f"CF p10/p50/p90: {cf_global['p10']:.4f}/{cf_global['p50']:.4f}/{cf_global['p90']:.4f}",
        f"#critical hours: {critical_hours}, sample: {critical_sample}",
        f"CF critical min/mean/max: {cf_critical.get('min', float('nan')):.4f}/{cf_critical.get('mean', float('nan')):.4f}/{cf_critical.get('max', float('nan')):.4f}",
        f"PV potential credit (kW): {pv_potential_credit:.2f}",
        f"diagnosis_flag: {diagnosis_flag}",
        f"note: {note}",
    ]
    diag_txt_path.write_text("\n".join(txt_lines), encoding="utf-8")

                  
    print(f"CF global min/mean/max: {cf_global['min']:.4f}/{cf_global['mean']:.4f}/{cf_global['max']:.4f}")
    print(f"#critical hours: {critical_hours}")
    print(f"CF at critical mean: {cf_critical.get('mean', float('nan')):.4f}")
    print(f"PV potential credit (kW): {pv_potential_credit:.2f}")
    print(f"diagnosis_flag: {diagnosis_flag}")
    print(f"note: {note}")
    print(f"output path: {OUTPUTS_DIR}")
    print("DONE")


if __name__ == "__main__":
    main()
