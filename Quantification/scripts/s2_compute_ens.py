import sys
import subprocess
import datetime as dt
from pathlib import Path
from typing import Dict

import pandas as pd

                                                   
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, write_parquet, write_csv, write_json, get_mtime              
from src.capacity import load_capacities              
from src.ens import compute_ens              
from src.aggregate import build_summary              
from src.checks import check_ens              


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


def main() -> None:
    data_dir = BASE_DIR.parent / "Data"
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    scenario_files: Dict[str, Path] = {
        "heatwave_2013": data_dir / "C_HourlyClimate" / "scenario_load_heatwave_2013.parquet",
        "coldspell_2018": data_dir / "C_HourlyClimate" / "scenario_load_coldspell_2018.parquet",
    }

    cap_df = load_capacities(data_dir, field="P_grid_existing_kW")
    n_nodes = cap_df["node_id"].nunique()

    metadata_inputs = {}

    for scenario, load_path in scenario_files.items():
        print(f"\n处理情景: {scenario}")
        df_load = read_parquet(load_path)[["timestamp", "node_id", "P_total_s_kW"]]
        hours = df_load["timestamp"].nunique()
        expected_rows = n_nodes * hours

        df_ens = compute_ens(df_load, cap_df)
        check_ens(df_ens, scenario, expected_rows)

        out_parquet = s2_output(f"ens_hourly_{scenario}.parquet")
        write_parquet(df_ens, out_parquet)

        summary_df = build_summary(df_ens, scenario)
        out_csv = s2_output(f"ens_summary_{scenario}.csv")
        write_csv(summary_df, out_csv)

        metadata_inputs[scenario] = {
            "load_path": str(load_path),
            "load_mtime": get_mtime(load_path),
            "hours": int(hours),
        }

    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(BASE_DIR.parent),
        "capacity": {
            "path": str(data_dir / "A_BaselineInputs" / "node_grid_connection.csv"),
            "mtime": get_mtime(data_dir / "A_BaselineInputs" / "node_grid_connection.csv"),
            "field": "P_grid_existing_kW",
            "nodes": int(n_nodes),
        },
        "inputs": metadata_inputs,
        "outputs": {
            "ens_hourly": [str(s2_output(f"ens_hourly_{k}.parquet")) for k in scenario_files],
            "ens_summary": [str(s2_output(f"ens_summary_{k}.csv")) for k in scenario_files],
        },
    }
    write_json(run_metadata, s2_output("run_metadata.json"))
    print("\n全部情景完成，结果已写入 Outputs/ 并记录元数据。")


if __name__ == "__main__":
    main()
