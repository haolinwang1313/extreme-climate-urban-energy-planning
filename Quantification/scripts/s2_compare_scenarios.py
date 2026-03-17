import sys
import subprocess
import datetime as dt
from pathlib import Path
from typing import Dict

import pandas as pd
import numpy as np

                                
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, write_json, get_mtime              
from src.compare import (              
    prepare_scenario,
    scenario_level_comparison,
    temporal_concentration,
    spatial_concentration,
    top_nodes_comparison,
    top_hours_comparison,
    compare_key_metrics,
)
from src.report import save_metrics_json              


def get_git_commit(base_dir: Path) -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "-C", str(base_dir), "rev-parse", "HEAD"],
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def s2_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Quantification", "Results_S2", *parts))


def assert_consistency(df_h: pd.DataFrame, df_c: pd.DataFrame, summary_h: pd.DataFrame, summary_c: pd.DataFrame):
        
    expected_rows = 8760 * 100
    assert len(df_h) == expected_rows, f"heatwave 行数不符 {len(df_h)} != {expected_rows}"
    assert len(df_c) == expected_rows, f"coldspell 行数不符 {len(df_c)} != {expected_rows}"
          
    df_h["timestamp"] = pd.to_datetime(df_h["timestamp"])
    df_c["timestamp"] = pd.to_datetime(df_c["timestamp"])
    assert set(df_h["timestamp"]) == set(df_c["timestamp"]), "timestamp 集合不一致"
    assert set(df_h["node_id"]) == set(df_c["node_id"]), "node_id 集合不一致"
           
    for name, df in [("heatwave", df_h), ("coldspell", df_c)]:
        if not pd.api.types.is_numeric_dtype(df["ENS_kW"]):
            raise ValueError(f"{name}: ENS_kW 非数值类型")
        if not pd.Series(pd.notna(df["ENS_kW"])).all():
            raise ValueError(f"{name}: ENS_kW 存在 NaN")
        if not pd.Series(np.isfinite(df["ENS_kW"])).all():                
            raise ValueError(f"{name}: ENS_kW 存在 inf")
        if (df["ENS_kW"] < 0).any():
            raise ValueError(f"{name}: ENS_kW 存在负值")

                         
    def summary_total(summary_df: pd.DataFrame) -> float:
        row = summary_df.loc[summary_df["type"] == "scenario_summary"].iloc[0]
        return float(row["ENS_total_GWh"])

    total_h = df_h["ENS_kW"].sum() / 1e6
    total_c = df_c["ENS_kW"].sum() / 1e6
    assert abs(total_h - summary_total(summary_h)) <= 1e-6, "heatwave ENS_total 与 summary 不一致"
    assert abs(total_c - summary_total(summary_c)) <= 1e-6, "coldspell ENS_total 与 summary 不一致"


def main() -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

          
    ens_files = {
        "heatwave": s2_output("ens_hourly_heatwave_2013.parquet"),
        "coldspell": s2_output("ens_hourly_coldspell_2018.parquet"),
    }
    summary_files = {
        "heatwave": s2_output("ens_summary_heatwave_2013.csv"),
        "coldspell": s2_output("ens_summary_coldspell_2018.csv"),
    }

    df_h = read_parquet(ens_files["heatwave"])
    df_c = read_parquet(ens_files["coldspell"])
    summary_h = read_csv(summary_files["heatwave"])
    summary_c = read_csv(summary_files["coldspell"])

    assert_consistency(df_h, df_c, summary_h, summary_c)

            
    scenario_h = prepare_scenario("heatwave", df_h)
    scenario_c = prepare_scenario("coldspell", df_c)

            
    scenario_cmp = scenario_level_comparison(scenario_h, scenario_c)
    temporal_df = pd.DataFrame([temporal_concentration(scenario_h), temporal_concentration(scenario_c)])
    spatial_df = pd.DataFrame([spatial_concentration(scenario_h), spatial_concentration(scenario_c)])
    top_nodes_df = top_nodes_comparison(scenario_h, scenario_c, top_n=20)
    top_hours_df = top_hours_comparison(scenario_h, scenario_c, top_n=20)

          
    tables = {
        "scenario_level_comparison": scenario_cmp,
        "temporal_concentration": temporal_df,
        "spatial_concentration": spatial_df,
        "top_nodes_comparison_top20": top_nodes_df,
        "top_hours_comparison_top20": top_hours_df,
    }
    table_paths = {k: s2_output("Compare_S2_3", "tables", f"{k}.csv") for k in tables}
    for name, df in tables.items():
        df.to_csv(table_paths[name], index=False)

               
    metrics = compare_key_metrics(scenario_h, scenario_c)
    metrics_path = s2_output("Compare_S2_3", "s2_3_key_metrics.json")
    save_metrics_json(metrics, metrics_path)

           
    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(BASE_DIR.parent),
        "inputs": {
            "ens_hourly_heatwave": {
                "path": str(ens_files["heatwave"]),
                "mtime": get_mtime(ens_files["heatwave"]),
            },
            "ens_hourly_coldspell": {
                "path": str(ens_files["coldspell"]),
                "mtime": get_mtime(ens_files["coldspell"]),
            },
            "summary_heatwave": {
                "path": str(summary_files["heatwave"]),
                "mtime": get_mtime(summary_files["heatwave"]),
            },
            "summary_coldspell": {
                "path": str(summary_files["coldspell"]),
                "mtime": get_mtime(summary_files["coldspell"]),
            },
        },
        "outputs": {
            "tables": {k: str(table_paths[k]) for k in tables},
            "key_metrics_json": str(metrics_path),
        },
    }
    write_json(run_metadata, s2_output("Compare_S2_3", "run_metadata.json"))

                    
    print(f"heatwave: ENS_total_GWh={scenario_h.total_gwh:.4f}, ENS_peak_kW={scenario_h.peak_kw:.2f}, peak_time={scenario_h.peak_time}, peak_node={scenario_h.peak_node}")
    print(f"coldspell: ENS_total_GWh={scenario_c.total_gwh:.4f}, ENS_peak_kW={scenario_c.peak_kw:.2f}, peak_time={scenario_c.peak_time}, peak_node={scenario_c.peak_node}")

                 
    top_nodes_heat = list(scenario_h.node_ens_n.sort_values(ascending=False).head(10).index)
    top_nodes_cold = list(scenario_c.node_ens_n.sort_values(ascending=False).head(10).index)
    top_hours_heat = list(scenario_h.system_ens_t.sort_values(ascending=False).head(10).index)
    top_hours_cold = list(scenario_c.system_ens_t.sort_values(ascending=False).head(10).index)
    top_nodes_overlap = len(set(top_nodes_heat) & set(top_nodes_cold))
    top_nodes_j = top_nodes_overlap / len(set(top_nodes_heat) | set(top_nodes_cold))
    top_hours_overlap = len(set(top_hours_heat) & set(top_hours_cold))
    top_hours_j = top_hours_overlap / len(set(top_hours_heat) | set(top_hours_cold))

    print(f"Top10 nodes overlap: {top_nodes_overlap}")
    print(f"Top10 nodes Jaccard: {top_nodes_j:.4f}")
    print(f"Top10 hours overlap: {top_hours_overlap}")
    print(f"Top10 hours Jaccard: {top_hours_j:.4f}")
    print(f"Top10 hours share heatwave: {metrics['temporal_concentration']['heatwave_top10_share']:.4f}")
    print(f"Top10 hours share coldspell: {metrics['temporal_concentration']['coldspell_top10_share']:.4f}")


if __name__ == "__main__":
    main()
