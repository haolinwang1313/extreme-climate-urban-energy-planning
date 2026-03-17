import sys
import subprocess
import datetime as dt
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

      
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, write_csv, write_json, get_mtime              


def get_git_commit(repo_dir: Path) -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "-C", str(repo_dir), "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def s2_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Quantification", "Results_S2", *parts))


def has_columns(df: pd.DataFrame, cols) -> bool:
    return all(c in df.columns for c in cols)


def main() -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    load_path = REPO_DIR / "Data" / "C_HourlyClimate" / "scenario_load_coldspell_2018.parquet"
    cap_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"

    df_load = read_parquet(load_path)
    df_load["timestamp"] = pd.to_datetime(df_load["timestamp"])
    df_load["month"] = df_load["timestamp"].dt.month

    cap_df = read_csv(cap_path)[["node_id", "P_grid_existing_kW"]].rename(
        columns={"P_grid_existing_kW": "Cap_base_kW"}
    )

                               
    window_mask = df_load["month"].isin({11, 12, 1, 2})
    df_win = df_load.loc[window_mask].copy()

          
    df_win = df_win.merge(cap_df, on="node_id", how="left", validate="many_to_one")
    if df_win["Cap_base_kW"].isna().any():
        missing = df_win.loc[df_win["Cap_base_kW"].isna(), "node_id"].unique()
        raise ValueError(f"缺少容量数据: {missing[:5]}")

                     
    if "P_total_s_kW" not in df_win.columns:
        raise ValueError("缺少 P_total_s_kW 列")

               
    agg = (
        df_win.groupby("node_id")
        .agg(
            Pmax_window_kW=("P_total_s_kW", "max"),
            Pmax_time=("timestamp", lambda x: x.iloc[int(np.argmax(df_win.loc[x.index, 'P_total_s_kW']))]),
            Cap_base_kW=("Cap_base_kW", "first"),
        )
        .reset_index()
    )
                        
    idxmax = (
        df_win.groupby("node_id")["P_total_s_kW"].idxmax()
    )
    agg["Pmax_time"] = df_win.loc[idxmax.values, "timestamp"].values

    agg["margin_kW"] = agg["Pmax_window_kW"] - agg["Cap_base_kW"]
    agg["margin_ratio"] = agg["Pmax_window_kW"] / agg["Cap_base_kW"]

                
    has_heating = "P_heating_s_kW" in df_win.columns
    if has_heating:
              
        ratio = df_win["P_heating_s_kW"] / df_win["P_total_s_kW"].replace(0, np.nan)
        ratio = ratio.fillna(0)
        node_heat_mean = ratio.groupby(df_win["node_id"]).mean()
        node_heat_peak = ratio.groupby(df_win["node_id"]).max()
        agg["heating_share_mean"] = agg["node_id"].map(node_heat_mean)
        agg["heating_share_peak"] = agg["node_id"].map(node_heat_peak)
    else:
        agg["heating_share_mean"] = np.nan
        agg["heating_share_peak"] = np.nan

                                          
    agg_sorted = agg.sort_values("margin_kW")
    top_nodes = agg_sorted.head(30).reset_index(drop=True)
    top_nodes["rank"] = top_nodes.index + 1

           
    write_csv(
        top_nodes[
            [
                "rank",
                "node_id",
                "Cap_base_kW",
                "Pmax_window_kW",
                "Pmax_time",
                "margin_kW",
                "margin_ratio",
                "heating_share_mean",
                "heating_share_peak",
            ]
        ],
        s2_output("Diagnostics_ColdspellZeroENS", "coldspell_window_capacity_margin_topnodes.csv"),
    )

          
    margins = agg["margin_kW"]
    num_nodes_margin_gt_0 = int((margins > 0).sum())
    summary: Dict[str, Optional[float]] = {
        "window_months": [11, 12, 1, 2],
        "num_nodes": int(agg.shape[0]),
        "num_nodes_margin_gt_0": num_nodes_margin_gt_0,
        "max_margin_kW": float(margins.max()),
        "p50_margin_kW": float(margins.quantile(0.5)),
        "p90_margin_kW": float(margins.quantile(0.9)),
        "p99_margin_kW": float(margins.quantile(0.99)),
    }

            
    system_agg = df_win.groupby("timestamp")["P_total_s_kW"].sum()
    system_peak_idx = system_agg.idxmax()
    system_peak_val = system_agg.max()
    summary.update(
        {
            "system_peak_window_load_kW": float(system_peak_val),
            "system_peak_window_time": str(system_peak_idx),
        }
    )

    if has_heating:
        system_heat_ratio = (df_win["P_heating_s_kW"] / df_win["P_total_s_kW"].replace(0, np.nan)).fillna(0)
        summary.update(
            {
                "system_heating_share_mean": float(system_heat_ratio.mean()),
                "system_heating_share_p90": float(system_heat_ratio.quantile(0.9)),
                "system_heating_share_p99": float(system_heat_ratio.quantile(0.99)),
            }
        )

    write_json(summary, s2_output("Diagnostics_ColdspellZeroENS", "coldspell_window_summary.json"))

         
    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "inputs": {
            "scenario_load_coldspell": {"path": str(load_path), "mtime": get_mtime(load_path)},
            "capacity": {"path": str(cap_path), "mtime": get_mtime(cap_path), "field": "P_grid_existing_kW"},
        },
        "outputs": {
            "topnodes_csv": str(s2_output("Diagnostics_ColdspellZeroENS", "coldspell_window_capacity_margin_topnodes.csv")),
            "summary_json": str(s2_output("Diagnostics_ColdspellZeroENS", "coldspell_window_summary.json")),
        },
    }
    write_json(run_metadata, s2_output("Diagnostics_ColdspellZeroENS", "run_metadata.json"))

                  
    max_margin_idx = agg["margin_kW"].idxmax()
    max_margin_node = agg.loc[max_margin_idx, "node_id"]
    max_margin_val = agg.loc[max_margin_idx, "margin_kW"]
    top5 = agg_sorted.head(5)

    system_heat_info = (
        f"system heating share mean/p90/p99: "
        f"{summary.get('system_heating_share_mean', np.nan):.4f}/"
        f"{summary.get('system_heating_share_p90', np.nan):.4f}/"
        f"{summary.get('system_heating_share_p99', np.nan):.4f}"
        if has_heating
        else "system heating share: NA"
    )

    print(f"nodes with margin_kW>0: {num_nodes_margin_gt_0} / {agg.shape[0]}")
    print(f"max margin_kW: {max_margin_val:.2f} (node_id={max_margin_node})")
    print(
        "top-5 margin_kW nodes: "
        + "; ".join(
            [
                f"{r.node_id},{r.margin_kW:.2f},{r.margin_ratio:.4f}"
                for _, r in top5.iterrows()
            ]
        )
    )
    print(f"system peak (window) kW: {system_peak_val:.2f} at {system_peak_idx}")
    print(system_heat_info)
    if num_nodes_margin_gt_0 == 0:
        print("Conclusion: Capacity fully covers coldspell window peak load; ENS=0 is expected.")
    else:
        print("Conclusion: Some nodes have positive margin_kW; inspect CSV for details.")


if __name__ == "__main__":
    main()
