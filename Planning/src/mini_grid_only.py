import pandas as pd
import numpy as np
from typing import Dict, List, Tuple


def build_grid_segments(deficits: pd.Series, add_max: float, cost_per_kw: float) -> List[Dict]:
    positives = deficits[deficits > 0]
    if positives.empty:
        return []
    unique_x = np.sort(positives.unique())
    segments = []
    d_prev = 0.0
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
        reduction_capacity = m * delta
        cost_per_reduction = cost_per_kw / m
        segments.append(
            {
                "start": d_prev,
                "end": d_next,
                "m": m,
                "reduction_capacity": reduction_capacity,
                "cost_per_reduction": cost_per_reduction,
                "node_id": None,              
                "type": "grid",
            }
        )
        d_prev = d_next
        if d_prev >= add_max - 1e-12:
            break
    return segments


def solve_grid_only(deficits_dict: Dict[str, pd.Series], cap_df: pd.DataFrame, cost_df: pd.DataFrame, target_kWh: float):
    baseline_total_kWh = sum([v.sum() for v in deficits_dict.values()])
    reduction_needed = baseline_total_kWh - target_kWh
    reduction_done = 0.0

    cost_map = cost_df.set_index("node_id")["cost_yuan_per_kW"].to_dict()
    add_map = cap_df.set_index("node_id")["Cap_grid_add_max_kW"].to_dict()

    segments = []
    for node, deficits in deficits_dict.items():
        segs = build_grid_segments(deficits, add_map[node], cost_map[node])
        for s in segs:
            s["node_id"] = node
        segments.extend(segs)
    segments.sort(key=lambda x: x["cost_per_reduction"])

    dcap = {n: 0.0 for n in deficits_dict.keys()}

    for seg in segments:
        if reduction_needed - reduction_done <= 1e-9:
            break
        rem = reduction_needed - reduction_done
        take = min(rem, seg["reduction_capacity"])
        delta_d = take / seg["m"]
        dcap[seg["node_id"]] += delta_d
        reduction_done += take
        if take < seg["reduction_capacity"] - 1e-9:
            break

           
    for n in dcap:
        if dcap[n] > add_map[n]:
            dcap[n] = add_map[n]

              
    node_ens_after = {}
    for n, deficits in deficits_dict.items():
        node_ens_after[n] = float(np.maximum(0, deficits - dcap[n]).sum())
    ENS_total_kWh_after = sum(node_ens_after.values())

    cost_per_node = {n: dcap[n] * cost_map[n] for n in dcap}
    total_cost = sum(cost_per_node.values())

    return dcap, ENS_total_kWh_after, total_cost, node_ens_after
