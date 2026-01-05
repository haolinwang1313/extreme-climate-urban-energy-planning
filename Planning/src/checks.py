import numpy as np
import pandas as pd


def assert_node_consistency(load_nodes, cap_nodes, pot_nodes, expected_count=100):
    assert load_nodes == cap_nodes == pot_nodes, "node_id 集合不一致"
    assert len(load_nodes) == expected_count, f"节点数 {len(load_nodes)} != {expected_count}"


def assert_time_axis(load_ts: pd.Series, baseline_ts: pd.Series):
    assert len(load_ts.unique()) == 8760, "timestamp 唯一值数不为 8760"
    if load_ts.min() != pd.Timestamp("2017-01-01 00:00:00") or load_ts.max() != pd.Timestamp(
        "2017-12-31 23:00:00"
    ):
        raise AssertionError("timestamp 覆盖范围不完整（需 2017 全年）")
    if set(load_ts) != set(pd.to_datetime(baseline_ts)):
        raise AssertionError("timestamp 集合与基准负荷不一致")


def assert_nonnegative(df: pd.DataFrame, cols):
    for c in cols:
        if not np.isfinite(df[c]).all():
            raise AssertionError(f"{c} 存在 NaN/inf")
        if (df[c] < 0).any():
            raise AssertionError(f"{c} 存在负值")


def check_capacity(cap_df: pd.DataFrame):
    if (cap_df["Cap_grid_existing_kW"] <= 0).any():
        zero_nodes = cap_df.loc[cap_df["Cap_grid_existing_kW"] <= 0, "node_id"].tolist()
        print(f"警告：Cap_grid_existing_kW 非正节点: {zero_nodes}")
    if (cap_df["Cap_grid_add_max_kW"] < 0).any():
        raise AssertionError("Cap_grid_add_max_kW 存在负值")
