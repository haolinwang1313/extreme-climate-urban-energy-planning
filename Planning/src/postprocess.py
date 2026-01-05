import numpy as np
import pandas as pd
from typing import Tuple


def summarize_after(ens_after_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    与 baseline 摘要一致：scenario_summary + top_nodes + top_hours
    """
    ENS_total_kWh = ens_after_df["ENS_kW_after"].sum()
    ENS_total_GWh = ENS_total_kWh / 1e6

    node_agg = (
        ens_after_df.groupby("node_id")["ENS_kW_after"]
        .agg(["sum", "max"])
        .rename(columns={"sum": "ENS_kWh_node", "max": "ENS_peak_kW_node"})
    )
    node_agg["ENS_GWh"] = node_agg["ENS_kWh_node"] / 1e6
    top_nodes = node_agg.sort_values("ENS_kWh_node", ascending=False).head(20).reset_index()
    top_nodes.insert(0, "rank", range(1, len(top_nodes) + 1))
    top_nodes["type"] = "top_nodes"

    time_agg = ens_after_df.groupby("timestamp")["ENS_kW_after"].sum().rename("ENS_kW_system")
    top_hours = time_agg.sort_values(ascending=False).head(20).reset_index()
    top_hours.insert(0, "rank", range(1, len(top_hours) + 1))
    top_hours["type"] = "top_hours"

    peak_idx = ens_after_df["ENS_kW_after"].idxmax()
    peak_row = ens_after_df.loc[peak_idx]
    ENS_peak_kW = peak_row["ENS_kW_after"]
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
    return scenario_summary, top_nodes, top_hours


def build_node_expansion(ens_after_df: pd.DataFrame, cap_df: pd.DataFrame, baseline_node_ens: pd.Series = None) -> pd.DataFrame:
    """
    baseline_node_ens: Series indexed by node_id, values=ENS_kWh baseline；若提供则写 ENS_GWh_baseline
    """
    node_group = ens_after_df.groupby("node_id").agg(
        Cap_grid_existing_kW=("Cap_grid_existing_kW", "first"),
        dCap_opt_kW=("dCap_opt_kW", "first"),
        Cap_new_kW=("Cap_new_kW", "first"),
        ENS_kWh_after=("ENS_kW_after", "sum"),
    )
    cap_add_map = cap_df.set_index("node_id")["Cap_grid_add_max_kW"]
    node_group["Cap_grid_add_max_kW"] = cap_add_map.reindex(node_group.index)
    node_group["ENS_GWh_after"] = node_group["ENS_kWh_after"] / 1e6
    if baseline_node_ens is not None:
        node_group["ENS_GWh_baseline"] = baseline_node_ens.reindex(node_group.index).fillna(0) / 1e6
    return node_group.reset_index()
