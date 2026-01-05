import numpy as np
import pandas as pd
from typing import Tuple, Dict


def solve_gridexp_ens_min(load_df: pd.DataFrame, cap_df: pd.DataFrame, solver_name: str = "analytical") -> Tuple[pd.DataFrame, Dict]:
    """
    解析解（因目标为 ΣENS + 极小惩罚 ΣdCap）：
      对每个节点，最优 dCap = clip(peak_deficit, 0, add_max)，其中 peak_deficit = max_t(P_total_s - Cap_exist)。
      这样 ENS 最小；若 add_max 足够大则完全消除 ENS，额外 dCap 只增加 1e-6 惩罚，因此不会超过 peak_deficit。
    """
    load_df = load_df.copy()
    load_df["timestamp"] = pd.to_datetime(load_df["timestamp"])

    # 峰值缺口
    peak_per_node = load_df.groupby("node_id")["P_total_s_kW"].max()
    cap_existing = cap_df.set_index("node_id")["Cap_grid_existing_kW"]
    cap_addmax = cap_df.set_index("node_id")["Cap_grid_add_max_kW"]

    peak_deficit = (peak_per_node - cap_existing).clip(lower=0)
    dcap_opt = peak_deficit.clip(upper=cap_addmax)

    # 构建逐时 ENS_after
    merged = load_df.merge(cap_df, on="node_id", how="left", validate="many_to_one")
    merged["dCap_opt_kW"] = merged["node_id"].map(dcap_opt)
    merged["Cap_new_kW"] = merged["Cap_grid_existing_kW"] + merged["dCap_opt_kW"]
    merged["ENS_kW_after"] = (merged["P_total_s_kW"] - merged["Cap_new_kW"]).clip(lower=0)

    info = {
        "solver_name": solver_name,
        "status": "Optimal (analytical)",
        "objective_value_raw": merged["ENS_kW_after"].sum() + 1e-6 * dcap_opt.sum(),
    }
    return merged[["timestamp", "node_id", "P_total_s_kW", "Cap_grid_existing_kW", "dCap_opt_kW", "Cap_new_kW", "ENS_kW_after"]], info
