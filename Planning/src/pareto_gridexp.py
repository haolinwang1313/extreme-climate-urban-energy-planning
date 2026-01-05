from typing import Dict, List, Tuple
import numpy as np
import pandas as pd


def compute_baseline_deficits(load_df: pd.DataFrame, cap_df: pd.DataFrame):
    """
    返回：
      deficits_dict: node_id -> Series of deficits (kW, length=hours)
      baseline_node_kWh: Series node -> kWh
      baseline_total_kWh: float
    """
    load_df = load_df.copy()
    load_df["timestamp"] = pd.to_datetime(load_df["timestamp"])
    cap_map = cap_df.set_index("node_id")["Cap_grid_existing_kW"]
    deficits_dict = {}
    baseline_node_kWh = {}
    for node, grp in load_df.groupby("node_id"):
        cap = cap_map[node]
        deficit = (grp["P_total_s_kW"] - cap).clip(lower=0)
        deficits_dict[node] = deficit.reset_index(drop=True)
        baseline_node_kWh[node] = deficit.sum()
    baseline_node_kWh = pd.Series(baseline_node_kWh)
    baseline_total_kWh = baseline_node_kWh.sum()
    return deficits_dict, baseline_node_kWh, baseline_total_kWh


def build_segments_for_node(deficits: pd.Series, add_max: float, cost_per_kw: float):
    """生成 (start, end, m, cost_per_reduction, node_id) 段。"""
    positives = deficits[deficits > 0]
    if positives.empty:
        return []
    unique_x = np.sort(positives.unique())
    segments = []
    d_prev = 0.0
    # breakpoints为 unique_x 以及 add_max 但不超过 add_max
    breakpoints = [x for x in unique_x if x <= add_max] + [add_max]
    for bp in breakpoints:
        d_next = min(bp, add_max)
        if d_next <= d_prev + 1e-12:
            d_prev = d_next
            continue
        m = int((positives > d_prev).sum())
        if m <= 0:
            break
        delta = d_next - d_prev
        reduction_capacity = m * delta  # kWh (1h steps)
        cost_per_reduction = cost_per_kw / m
        segments.append(
            {
                "start": d_prev,
                "end": d_next,
                "m": m,
                "reduction_capacity": reduction_capacity,
                "cost_per_reduction": cost_per_reduction,
                "cost_per_kw": cost_per_kw,
            }
        )
        d_prev = d_next
        if d_prev >= add_max - 1e-12:
            break
    return segments


def build_all_segments(deficits_dict: Dict[str, pd.Series], cap_df: pd.DataFrame, cost_df: pd.DataFrame):
    segments = []
    cost_map = cost_df.set_index("node_id")["cost_yuan_per_kW"].to_dict()
    add_map = cap_df.set_index("node_id")["Cap_grid_add_max_kW"].to_dict()
    for node, deficits in deficits_dict.items():
        segs = build_segments_for_node(deficits, add_map[node], cost_map[node])
        for s in segs:
            s["node_id"] = node
        segments.extend(segs)
    # 按 cost_per_reduction 升序
    segments.sort(key=lambda x: x["cost_per_reduction"])
    return segments


def allocate_to_target(segments: List[Dict], baseline_total_kWh: float, target_kWh: float, add_map: Dict[str, float]):
    reduction_needed = baseline_total_kWh - target_kWh
    reduction_done = 0.0
    dcap = {n: 0.0 for n in add_map.keys()}

    for seg in segments:
        if reduction_needed - reduction_done <= 1e-12:
            break
        rem = reduction_needed - reduction_done
        take = min(rem, seg["reduction_capacity"])
        delta_d = take / seg["m"]
        dcap[seg["node_id"]] += delta_d
        reduction_done += take
        if take < seg["reduction_capacity"] - 1e-12:
            break

    # clamp to add_max
    for n in dcap:
        if dcap[n] > add_map[n]:
            dcap[n] = add_map[n]

    ENS_achieved_kWh = baseline_total_kWh - reduction_done
    return dcap, ENS_achieved_kWh


def compute_ens_after(deficits_dict: Dict[str, pd.Series], dcap: Dict[str, float]):
    node_ens_kWh = {}
    for n, deficits in deficits_dict.items():
        d = dcap.get(n, 0.0)
        node_ens_kWh[n] = float(np.maximum(0, deficits - d).sum())
    ENS_total_kWh = sum(node_ens_kWh.values())
    return pd.Series(node_ens_kWh), ENS_total_kWh


def ensure_monotonic(values: List[float], nonincreasing=True, tol=1e-9):
    for i in range(1, len(values)):
        if nonincreasing and values[i] - values[i - 1] > tol:
            return False
        if not nonincreasing and values[i - 1] - values[i] > tol:
            return False
    return True
