from pathlib import Path
import pandas as pd
from .io import read_csv


def load_capacities(data_dir: Path, field: str = "P_grid_existing_kW") -> pd.DataFrame:
    """
    读取节点现有接口容量，返回列：node_id, Cap_base_kW。
    仅支持 node_grid_connection.csv 中的 P_grid_existing_kW。
    """
    conn_path = data_dir / "A_BaselineInputs" / "node_grid_connection.csv"
    df = read_csv(conn_path)
    if field not in df.columns:
        raise ValueError(f"容量字段 {field} 不存在于 {conn_path}")
    cap_df = df[["node_id", field]].rename(columns={field: "Cap_base_kW"})
    if cap_df["Cap_base_kW"].isna().any():
        missing = cap_df.loc[cap_df["Cap_base_kW"].isna(), "node_id"].unique()
        raise ValueError(f"容量表存在缺失值，节点: {missing[:5]}")
    return cap_df
