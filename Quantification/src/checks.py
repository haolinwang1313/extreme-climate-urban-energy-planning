import numpy as np
import pandas as pd


def check_ens(df_ens: pd.DataFrame, scenario: str, expected_rows: int) -> None:
    """强制校验：行数、非负、无 NaN/inf，并打印关键统计。"""
    actual_rows = len(df_ens)
    assert (
        actual_rows == expected_rows
    ), f"{scenario}: 行数不符 {actual_rows} != {expected_rows}"

    numeric_cols = ["P_total_s_kW", "Cap_base_kW", "ENS_kW"]
    for col in numeric_cols:
        if not np.isfinite(df_ens[col]).all():
            raise ValueError(f"{scenario}: 列 {col} 存在 NaN/inf")

    assert (df_ens["ENS_kW"] >= 0).all(), f"{scenario}: 存在负 ENS"

    ENS_total_kWh = df_ens["ENS_kW"].sum()
    ENS_total_GWh = ENS_total_kWh / 1e6
    peak_idx = df_ens["ENS_kW"].idxmax()
    peak_row = df_ens.loc[peak_idx]
    ENS_peak_kW = peak_row["ENS_kW"]
    ENS_peak_time = peak_row["timestamp"]
    peak_node = peak_row["node_id"]

    print(f"[{scenario}] 行数校验通过: {actual_rows}")
    print(f"[{scenario}] ENS_total_GWh: {ENS_total_GWh:.4f}")
    if ENS_total_GWh == 0:
        print(f"[{scenario}] 提示：ENS_total_GWh 为 0")
    print(
        f"[{scenario}] ENS_peak_kW: {ENS_peak_kW:.2f} at {ENS_peak_time} node {peak_node}"
    )
