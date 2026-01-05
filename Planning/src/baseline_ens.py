import numpy as np
import pandas as pd
from typing import Tuple


def compute_baseline_ens(load_df: pd.DataFrame, cap_df: pd.DataFrame) -> pd.DataFrame:
    """
    输入:
      load_df: 必含 timestamp, node_id, P_total_s_kW
      cap_df:  必含 node_id, Cap_grid_existing_kW
    输出:
      DataFrame[timestamp, node_id, P_total_s_kW, Cap_grid_existing_kW, ENS_kW]
    """
    required_load = ["timestamp", "node_id", "P_total_s_kW"]
    required_cap = ["node_id", "Cap_grid_existing_kW"]
    for col in required_load:
        if col not in load_df.columns:
            raise ValueError(f"load_df 缺少列 {col}")
    for col in required_cap:
        if col not in cap_df.columns:
            raise ValueError(f"cap_df 缺少列 {col}")

    df = load_df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    merged = df.merge(cap_df[["node_id", "Cap_grid_existing_kW"]], on="node_id", how="left", validate="many_to_one")
    if merged["Cap_grid_existing_kW"].isna().any():
        missing = merged.loc[merged["Cap_grid_existing_kW"].isna(), "node_id"].unique()
        raise ValueError(f"缺少容量数据: {missing[:5]}")

    merged["ENS_kW"] = (merged["P_total_s_kW"] - merged["Cap_grid_existing_kW"]).clip(lower=0)
    return merged[["timestamp", "node_id", "P_total_s_kW", "Cap_grid_existing_kW", "ENS_kW"]]


def summarize_ens(df_ens: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    返回:
      scenario_summary_df (1 行)
      top_nodes_df (Top-20)
      top_hours_df (Top-20)
    """
    ENS_total_kWh = df_ens["ENS_kW"].sum()
    ENS_total_GWh = ENS_total_kWh / 1e6

    # 节点聚合
    node_agg = df_ens.groupby("node_id")["ENS_kW"].agg(["sum", "max"]).rename(columns={"sum": "ENS_kWh_node", "max": "ENS_peak_kW_node"})
    node_agg["ENS_GWh"] = node_agg["ENS_kWh_node"] / 1e6
    top_nodes = node_agg.sort_values("ENS_kWh_node", ascending=False).head(20).reset_index()
    top_nodes.insert(0, "rank", range(1, len(top_nodes) + 1))

    # 时间聚合
    time_agg = df_ens.groupby("timestamp")["ENS_kW"].sum().rename("ENS_kW_system")
    top_hours = time_agg.sort_values(ascending=False).head(20).reset_index()
    top_hours.insert(0, "rank", range(1, len(top_hours) + 1))

    # 峰值
    peak_idx = df_ens["ENS_kW"].idxmax()
    peak_row = df_ens.loc[peak_idx]
    ENS_peak_kW = peak_row["ENS_kW"]
    ENS_peak_time = peak_row["timestamp"]
    ENS_peak_node = peak_row["node_id"]

    ENS_hours_positive_system = int((time_agg > 0).sum())
    ENS_nodes_positive = int((node_agg["ENS_kWh_node"] > 0).sum())

    scenario_summary = pd.DataFrame(
        [
            {
                "type": "scenario_summary",
                "ENS_total_GWh": ENS_total_GWh,
                "ENS_peak_kW": ENS_peak_kW,
                "ENS_peak_time": ENS_peak_time,
                "ENS_peak_node": ENS_peak_node,
                "ENS_hours_positive_system": ENS_hours_positive_system,
                "ENS_nodes_positive": ENS_nodes_positive,
            }
        ]
    )

    # 为 CSV 区分类型
    top_nodes = top_nodes.rename(columns={"ENS_GWh": "ENS_GWh"})
    top_nodes["type"] = "top_nodes"
    top_hours["type"] = "top_hours"

    return scenario_summary, top_nodes, top_hours
