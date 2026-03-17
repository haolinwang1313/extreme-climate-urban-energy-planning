from pathlib import Path
import pandas as pd


def load_expansion_costs(conn_path: Path, limits_path: Path, nodes):
    conn = pd.read_csv(conn_path)
    node_level_cols = [
        "cost_grid_add_yuan_per_kW",
        "grid_add_cost_yuan_per_kW",
        "P_grid_add_cost_yuan_per_kW",
        "grid_connection_cost_yuan_per_kW",                
    ]
    limits = pd.read_csv(limits_path)
    global_cols = [
        "Cap_grid_add_cost_yuan_per_MW",
        "grid_add_cost_yuan_per_MW",
        "cost_yuan_per_MW",
    ]

                
    for col in node_level_cols:
        if col in conn.columns:
            c_df = conn[["node_id", col]].rename(columns={col: "cost_yuan_per_kW"})
            return c_df[["node_id", "cost_yuan_per_kW"]], f"node-level:{col}"

            
    for col in global_cols:
        if col in limits.columns:
            val = float(limits[col].iloc[0]) / 1000.0
            c_df = pd.DataFrame({"node_id": nodes, "cost_yuan_per_kW": val})
            return c_df, f"global:{col}"

    raise RuntimeError("未找到扩容成本字段")
