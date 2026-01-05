from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


@dataclass
class ScenarioENS:
    name: str
    df: pd.DataFrame  # columns: timestamp, node_id, ENS_kW
    system_ens_t: pd.Series  # index timestamp, values kW
    node_ens_n: pd.Series  # index node_id, values kW
    total_gwh: float
    peak_kw: float
    peak_time: pd.Timestamp
    peak_node: str


def prepare_scenario(name: str, df: pd.DataFrame) -> ScenarioENS:
    df_use = df[["timestamp", "node_id", "ENS_kW"]].copy()
    df_use["timestamp"] = pd.to_datetime(df_use["timestamp"])

    system_ens_t = df_use.groupby("timestamp")["ENS_kW"].sum()
    node_ens_n = df_use.groupby("node_id")["ENS_kW"].sum()

    total_kwh = df_use["ENS_kW"].sum()
    total_gwh = total_kwh / 1e6
    peak_idx = df_use["ENS_kW"].idxmax()
    peak_row = df_use.loc[peak_idx]

    return ScenarioENS(
        name=name,
        df=df_use,
        system_ens_t=system_ens_t,
        node_ens_n=node_ens_n,
        total_gwh=total_gwh,
        peak_kw=peak_row["ENS_kW"],
        peak_time=peak_row["timestamp"],
        peak_node=peak_row["node_id"],
    )


def scenario_level_comparison(a: ScenarioENS, b: ScenarioENS) -> pd.DataFrame:
    rows = [
        {
            "scenario": a.name,
            "ENS_total_GWh": a.total_gwh,
            "ENS_peak_kW": a.peak_kw,
            "ENS_peak_time": a.peak_time,
            "ENS_peak_node": a.peak_node,
        },
        {
            "scenario": b.name,
            "ENS_total_GWh": b.total_gwh,
            "ENS_peak_kW": b.peak_kw,
            "ENS_peak_time": b.peak_time,
            "ENS_peak_node": b.peak_node,
        },
    ]
    ratio = safe_div(a.total_gwh, b.total_gwh)
    diff = a.total_gwh - b.total_gwh
    rows.append(
        {
            "scenario": f"{a.name}_vs_{b.name}",
            "ENS_total_GWh_ratio": ratio,
            "ENS_total_GWh_diff": diff,
            "ENS_peak_kW_ratio": safe_div(a.peak_kw, b.peak_kw),
            "ENS_peak_kW_diff": a.peak_kw - b.peak_kw,
        }
    )
    return pd.DataFrame(rows)


def temporal_concentration(s: ScenarioENS) -> pd.Series:
    total = s.system_ens_t.sum()
    sorted_vals = s.system_ens_t.sort_values(ascending=False)
    top1 = sorted_vals.iloc[0] if len(sorted_vals) > 0 else 0.0
    top10 = sorted_vals.head(10).sum()
    top100 = sorted_vals.head(100).sum()
    return pd.Series(
        {
            "scenario": s.name,
            "Top1_share": safe_div(top1, total),
            "Top10_share": safe_div(top10, total),
            "Top100_share": safe_div(top100, total),
            "ENS_hours_positive": int((s.system_ens_t > 0).sum()),
        }
    )


def spatial_concentration(s: ScenarioENS) -> pd.Series:
    total = s.node_ens_n.sum()
    sorted_vals = s.node_ens_n.sort_values(ascending=False)
    top1 = sorted_vals.iloc[0] if len(sorted_vals) > 0 else 0.0
    top5 = sorted_vals.head(5).sum()
    top10 = sorted_vals.head(10).sum()
    return pd.Series(
        {
            "scenario": s.name,
            "Top1_share": safe_div(top1, total),
            "Top5_share": safe_div(top5, total),
            "Top10_share": safe_div(top10, total),
            "ENS_nodes_positive": int((s.node_ens_n > 0).sum()),
        }
    )


def top_nodes_comparison(a: ScenarioENS, b: ScenarioENS, top_n: int = 20) -> pd.DataFrame:
    a_nodes = a.node_ens_n.sort_values(ascending=False)
    b_nodes = b.node_ens_n
    rows = []
    for rank, (node, ens_a) in enumerate(a_nodes.head(top_n).items(), start=1):
        ens_b = b_nodes.get(node, 0.0)
        diff = ens_a - ens_b
        rows.append(
            {
                "rank": rank,
                "node_id": node,
                "ENS_heatwave_GWh": ens_a / 1e6,
                "ENS_coldspell_GWh": ens_b / 1e6,
                "diff_GWh": diff / 1e6,
                "ratio": safe_div(ens_a, ens_b),
            }
        )
    return pd.DataFrame(rows)


def top_hours_comparison(a: ScenarioENS, b: ScenarioENS, top_n: int = 20) -> pd.DataFrame:
    a_hours = a.system_ens_t.sort_values(ascending=False)
    b_hours = b.system_ens_t
    rows = []
    for rank, (ts, ens_a) in enumerate(a_hours.head(top_n).items(), start=1):
        ens_b = b_hours.get(ts, 0.0)
        diff = ens_a - ens_b
        rows.append(
            {
                "rank": rank,
                "timestamp": ts,
                "ENS_heatwave_kW": ens_a,
                "ENS_coldspell_kW": ens_b,
                "diff_kW": diff,
                "ratio": safe_div(ens_a, ens_b),
            }
        )
    return pd.DataFrame(rows)


def overlap_and_jaccard(set_a: List, set_b: List) -> Tuple[int, float]:
    A, B = set(set_a), set(set_b)
    inter = len(A & B)
    union = len(A | B)
    jaccard = safe_div(inter, union)
    return inter, jaccard


def compare_key_metrics(a: ScenarioENS, b: ScenarioENS) -> Dict:
    # A. 场景级严重度
    severity = {
        "heatwave_ENS_total_GWh": a.total_gwh,
        "coldspell_ENS_total_GWh": b.total_gwh,
        "heatwave_ENS_peak_kW": a.peak_kw,
        "coldspell_ENS_peak_kW": b.peak_kw,
        "heatwave_ENS_peak_time": str(a.peak_time),
        "coldspell_ENS_peak_time": str(b.peak_time),
        "heatwave_ENS_peak_node": a.peak_node,
        "coldspell_ENS_peak_node": b.peak_node,
        "ENS_total_ratio": safe_div(a.total_gwh, b.total_gwh),
        "ENS_total_diff_GWh": a.total_gwh - b.total_gwh,
    }

    # B. 时间集中度
    temp_a = temporal_concentration(a)
    temp_b = temporal_concentration(b)
    temporal = {
        "heatwave_top1_share": temp_a["Top1_share"],
        "heatwave_top10_share": temp_a["Top10_share"],
        "heatwave_top100_share": temp_a["Top100_share"],
        "heatwave_ENS_hours_positive": int(temp_a["ENS_hours_positive"]),
        "coldspell_top1_share": temp_b["Top1_share"],
        "coldspell_top10_share": temp_b["Top10_share"],
        "coldspell_top100_share": temp_b["Top100_share"],
        "coldspell_ENS_hours_positive": int(temp_b["ENS_hours_positive"]),
    }

    # C. 空间集中度
    spat_a = spatial_concentration(a)
    spat_b = spatial_concentration(b)
    spatial = {
        "heatwave_top1_node_share": spat_a["Top1_share"],
        "heatwave_top5_node_share": spat_a["Top5_share"],
        "heatwave_top10_node_share": spat_a["Top10_share"],
        "heatwave_ENS_nodes_positive": int(spat_a["ENS_nodes_positive"]),
        "coldspell_top1_node_share": spat_b["Top1_share"],
        "coldspell_top5_node_share": spat_b["Top5_share"],
        "coldspell_top10_node_share": spat_b["Top10_share"],
        "coldspell_ENS_nodes_positive": int(spat_b["ENS_nodes_positive"]),
    }

    # D. 脆弱节点一致性
    a_top10_nodes = list(a.node_ens_n.sort_values(ascending=False).head(10).index)
    b_top10_nodes = list(b.node_ens_n.sort_values(ascending=False).head(10).index)
    a_top20_nodes = list(a.node_ens_n.sort_values(ascending=False).head(20).index)
    b_top20_nodes = list(b.node_ens_n.sort_values(ascending=False).head(20).index)
    overlap10, j10 = overlap_and_jaccard(a_top10_nodes, b_top10_nodes)
    overlap20, j20 = overlap_and_jaccard(a_top20_nodes, b_top20_nodes)
    # Spearman 相关
    all_nodes = sorted(set(a.node_ens_n.index) | set(b.node_ens_n.index))
    a_vec = pd.Series(a.node_ens_n, index=all_nodes).fillna(0.0)
    b_vec = pd.Series(b.node_ens_n, index=all_nodes).fillna(0.0)
    spearman = spearman_corr(a_vec, b_vec)

    overlap_nodes = {
        "top10_overlap_count": overlap10,
        "top10_jaccard": j10,
        "top20_overlap_count": overlap20,
        "top20_jaccard": j20,
        "spearman_node_ENS": spearman,
    }

    # E. 极端时刻一致性
    a_top10_hours = list(a.system_ens_t.sort_values(ascending=False).head(10).index)
    b_top10_hours = list(b.system_ens_t.sort_values(ascending=False).head(10).index)
    overlap_hours, j_hours = overlap_and_jaccard(a_top10_hours, b_top10_hours)
    hours_consistency = {
        "top10_hours_overlap_count": overlap_hours,
        "top10_hours_jaccard": j_hours,
    }

    return {
        "severity": severity,
        "temporal_concentration": temporal,
        "spatial_concentration": spatial,
        "node_overlap": overlap_nodes,
        "hour_overlap": hours_consistency,
    }


def safe_div(a: float, b: float) -> float:
    if b == 0:
        return np.nan
    return a / b


def spearman_corr(a: pd.Series, b: pd.Series) -> float:
    """简易 Spearman 相关实现，避免 SciPy 依赖。"""
    a_rank = a.rank(method="average")
    b_rank = b.rank(method="average")
    if a_rank.std(ddof=0) == 0 or b_rank.std(ddof=0) == 0:
        return np.nan
    return float(np.corrcoef(a_rank, b_rank)[0, 1])
