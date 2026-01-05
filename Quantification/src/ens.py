import numpy as np
import pandas as pd
from typing import Iterable


def compute_ens(df_load: pd.DataFrame, cap_df: pd.DataFrame) -> pd.DataFrame:
    """
    输入:
      df_load: 必含 timestamp, node_id, P_total_s_kW
      cap_df:  必含 node_id, Cap_base_kW
    输出:
      DataFrame[timestamp, node_id, P_total_s_kW, Cap_base_kW, ENS_kW]
    """
    required_cols: Iterable[str] = ["timestamp", "node_id", "P_total_s_kW"]
    for col in required_cols:
        if col not in df_load.columns:
            raise ValueError(f"负荷表缺少列: {col}")

    df = df_load.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    merged = df.merge(cap_df, on="node_id", how="left", validate="many_to_one")
    if merged["Cap_base_kW"].isna().any():
        missing = merged.loc[merged["Cap_base_kW"].isna(), "node_id"].unique()
        raise ValueError(f"有节点缺容量: {missing[:5]}")

    merged["ENS_kW"] = (merged["P_total_s_kW"] - merged["Cap_base_kW"]).clip(lower=0)
    return merged[["timestamp", "node_id", "P_total_s_kW", "Cap_base_kW", "ENS_kW"]]
