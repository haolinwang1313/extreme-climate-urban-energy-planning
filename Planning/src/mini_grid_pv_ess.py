import pandas as pd
import numpy as np
from typing import Dict, List


def build_grid_segments(deficits: pd.Series, add_max: float, cost_per_kw: float):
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
                "type": "grid",
            }
        )
        d_prev = d_next
        if d_prev >= add_max - 1e-12:
            break
    return segments


def build_pv_segments(deficits: pd.Series, cf: np.ndarray, pv_max: float, cost_per_kw: float):
    positives = deficits[deficits > 0]
    if positives.empty or pv_max <= 1e-12:
        return []
    cf_pos = cf[positives.index]
    mask = cf_pos > 0
    cf_pos = cf_pos[mask]
    x = positives[mask]
    if len(cf_pos) == 0:
        return []
    breakpoints = np.sort((x / cf_pos).unique())
    segments = []
    p_prev = 0.0
    for bp in breakpoints:
        p_next = min(bp, pv_max)
        if p_next <= p_prev + 1e-12:
            p_prev = p_next
            continue
        active = cf_pos[x > p_prev * cf_pos]
        m = active.sum()
        if m <= 0:
            break
        delta = p_next - p_prev
        reduction_capacity = m * delta
        cost_per_reduction = cost_per_kw / m
        segments.append(
            {
                "start": p_prev,
                "end": p_next,
                "m": m,
                "reduction_capacity": reduction_capacity,
                "cost_per_reduction": cost_per_reduction,
                "type": "pv",
            }
        )
        p_prev = p_next
        if p_prev >= pv_max - 1e-12:
            break
    return segments


def build_ess_segments(deficits: pd.Series, top20_idx: List[int], ess_max: float, cost_per_kw: float):
    if ess_max <= 1e-12 or len(top20_idx) == 0:
        return []
    subset = deficits.iloc[top20_idx]
    positives = subset[subset > 0]
    if positives.empty:
        return []
    unique_x = np.sort(positives.unique())
    segments = []
    d_prev = 0.0
    breakpoints = [x for x in unique_x if x <= ess_max] + [ess_max]
    for bp in breakpoints:
        d_next = min(bp, ess_max)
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
                "type": "ess",
            }
        )
        d_prev = d_next
        if d_prev >= ess_max - 1e-12:
            break
    return segments


def solve_grid_pv_ess(deficits_dict: Dict[str, pd.Series], cap_df: pd.DataFrame, cf_series: np.ndarray, pot_df: pd.DataFrame, ess_cost_per_kw: float, cost_grid: pd.DataFrame, cost_pv_per_kw: float, target_kWh: float, top20_idx: List[int]):
    baseline_total_kWh = sum([v.sum() for v in deficits_dict.values()])
    reduction_needed = baseline_total_kWh - target_kWh
    reduction_done = 0.0

    add_map = cap_df.set_index("node_id")["Cap_grid_add_max_kW"].to_dict()
    cost_grid_map = cost_grid.set_index("node_id")["cost_yuan_per_kW"].to_dict()
    pv_pot_map = pot_df.set_index("node_id")["PV_potential_kW"].to_dict()
    ess_pot_map = pot_df.set_index("node_id")["ESS_power_max_kW"].to_dict()

    segments = []
    for node, deficits in deficits_dict.items():
        seg_g = build_grid_segments(deficits, add_map[node], cost_grid_map[node])
        for s in seg_g:
            s["node_id"] = node
        segments.extend(seg_g)
        pv_max = pv_pot_map.get(node, 0.0)
        seg_pv = build_pv_segments(deficits, cf_series, pv_max, cost_pv_per_kw)
        for s in seg_pv:
            s["node_id"] = node
        segments.extend(seg_pv)
        ess_max = ess_pot_map.get(node, 0.0)
        seg_ess = build_ess_segments(deficits, top20_idx, ess_max, ess_cost_per_kw)
        for s in seg_ess:
            s["node_id"] = node
        segments.extend(seg_ess)

    segments.sort(key=lambda x: x["cost_per_reduction"])

    dcap = {n: 0.0 for n in deficits_dict.keys()}
    pv_cap = {n: 0.0 for n in deficits_dict.keys()}
    ess_cap = {n: 0.0 for n in deficits_dict.keys()}

    for seg in segments:
        if reduction_needed - reduction_done <= 1e-9:
            break
        rem = reduction_needed - reduction_done
        take = min(rem, seg["reduction_capacity"])
        delta = take / seg["m"]
        if seg["type"] == "grid":
            dcap[seg["node_id"]] += delta
        elif seg["type"] == "pv":
            pv_cap[seg["node_id"]] += delta
        else:
            ess_cap[seg["node_id"]] += delta
        reduction_done += take
        if take < seg["reduction_capacity"] - 1e-9:
            break

    # clamp
    for n in dcap:
        if dcap[n] > add_map[n]:
            dcap[n] = add_map[n]
    for n in pv_cap:
        if pv_cap[n] > pv_pot_map.get(n, 0.0):
            pv_cap[n] = pv_pot_map[n]
    for n in ess_cap:
        if ess_cap[n] > ess_pot_map.get(n, 0.0):
            ess_cap[n] = ess_pot_map[n]

    node_ens_after = {}
    for n, deficits in deficits_dict.items():
        cf = cf_series
        deficit_after_pv = np.maximum(0, deficits.values - pv_cap[n] * cf)
        # ESS 仅作用于 top20 缺口小时
        ess_effect = np.zeros_like(deficit_after_pv)
        ess_effect[top20_idx] = ess_cap[n]
        deficit_after = np.maximum(0, deficit_after_pv - ess_effect)
        node_ens_after[n] = float(np.maximum(0, deficit_after - dcap[n]).sum())
    ENS_total_kWh_after = sum(node_ens_after.values())

    cost_grid_map = cost_grid_map
    cost_per_node_grid = {n: dcap[n] * cost_grid_map[n] for n in dcap}
    cost_per_node_pv = {n: pv_cap[n] * cost_pv_per_kw for n in pv_cap}
    cost_per_node_ess = {n: ess_cap[n] * ess_cost_per_kw for n in ess_cap}
    total_cost = sum(cost_per_node_grid.values()) + sum(cost_per_node_pv.values()) + sum(cost_per_node_ess.values())

    return dcap, pv_cap, ess_cap, ENS_total_kWh_after, total_cost, node_ens_after
