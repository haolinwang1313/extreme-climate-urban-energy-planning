import pandas as pd


def build_summary(df_ens: pd.DataFrame, scenario: str) -> pd.DataFrame:
    """
    基于逐时逐节点 ENS 结果生成汇总表，包含：
    - scenario_summary 一行
    - top_node 前 20 行
    - top_hour 前 20 行
    """
    ENS_total_kWh = df_ens["ENS_kW"].sum()
    ENS_total_GWh = ENS_total_kWh / 1e6
    peak_idx = df_ens["ENS_kW"].idxmax()
    peak_row = df_ens.loc[peak_idx]
    ENS_peak_kW = peak_row["ENS_kW"]
    ENS_peak_time = peak_row["timestamp"]
    peak_node = peak_row["node_id"]

    # 节点聚合
    node_agg = (
        df_ens.groupby("node_id")
        .agg(ENS_kWh=("ENS_kW", "sum"), ENS_peak_kW=("ENS_kW", "max"))
        .reset_index()
    )
    node_agg["ENS_GWh"] = node_agg["ENS_kWh"] / 1e6
    top_nodes = node_agg.sort_values("ENS_kWh", ascending=False).head(20)

    # 时间聚合
    time_agg = (
        df_ens.groupby("timestamp")
        .agg(ENS_total_kW=("ENS_kW", "sum"))
        .reset_index()
    )
    top_hours = time_agg.sort_values("ENS_total_kW", ascending=False).head(20)

    rows = [
        {
            "scenario": scenario,
            "type": "scenario_summary",
            "ENS_total_GWh": ENS_total_GWh,
            "ENS_total_kWh": ENS_total_kWh,
            "ENS_peak_kW": ENS_peak_kW,
            "ENS_peak_time": ENS_peak_time,
            "top1_node": peak_node,
            "top1_node_ENS_GWh": top_nodes.iloc[0]["ENS_GWh"]
            if not top_nodes.empty
            else 0.0,
        }
    ]

    for rank, row in top_nodes.reset_index(drop=True).iterrows():
        rows.append(
            {
                "scenario": scenario,
                "type": "top_node",
                "rank": rank + 1,
                "node_id": row["node_id"],
                "ENS_kWh": row["ENS_kWh"],
                "ENS_GWh": row["ENS_GWh"],
                "ENS_peak_kW": row["ENS_peak_kW"],
            }
        )

    for rank, row in top_hours.reset_index(drop=True).iterrows():
        rows.append(
            {
                "scenario": scenario,
                "type": "top_hour",
                "rank": rank + 1,
                "timestamp": row["timestamp"],
                "ENS_total_kW": row["ENS_total_kW"],
            }
        )

    return pd.DataFrame(rows)
