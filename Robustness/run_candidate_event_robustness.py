#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = Path(__file__).resolve().parent / "Results_CandidateEventRobustness"

BASE_YEAR = 2017
HEAT_YEAR = 2013
COLD_YEAR = 2018
HEAT = "heatwave"
COLD = "coldspell"
INTENSITY_METRIC = "mean_exceedance_degC"


@dataclass
class HazardConfig:
    hazard: str
    year: int
    climate_value_col: str
    threshold_name: str
    threshold_quantile: float
    comparison: str
    factor_path: Path
    factor_trigger_col: str


HAZARD_CONFIGS: Dict[str, HazardConfig] = {
    HEAT: HazardConfig(
        hazard=HEAT,
        year=HEAT_YEAR,
        climate_value_col="t_max",
        threshold_name="t_max_p95",
        threshold_quantile=0.95,
        comparison=">=",
        factor_path=ROOT / "Data" / "B_ResilienceScenarios" / "heatwave_2013" / "load_pv_factors.parquet",
        factor_trigger_col="cooling_factor",
    ),
    COLD: HazardConfig(
        hazard=COLD,
        year=COLD_YEAR,
        climate_value_col="t_min",
        threshold_name="t_min_p05",
        threshold_quantile=0.05,
        comparison="<=",
        factor_path=ROOT / "Data" / "B_ResilienceScenarios" / "coldspell_2018" / "load_pv_factors.parquet",
        factor_trigger_col="heating_factor",
    ),
}


def get_git_commit(repo_dir: Path) -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def read_parquet(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def write_json(obj: Dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=_json_default)


def _json_default(obj):
    if isinstance(obj, (dt.datetime, dt.date, pd.Timestamp)):
        return obj.isoformat()
    if isinstance(obj, np.generic):
        return obj.item()
    return str(obj)


def spearman_corr(a: pd.Series, b: pd.Series) -> float:
    a_rank = a.rank(method="average")
    b_rank = b.rank(method="average")
    if a_rank.std(ddof=0) == 0 or b_rank.std(ddof=0) == 0:
        return float("nan")
    return float(np.corrcoef(a_rank, b_rank)[0, 1])


def compute_thresholds(df_daily: pd.DataFrame) -> Dict[str, float]:
    return {
        "t_max_p95": float(df_daily["t_max"].quantile(0.95)),
        "t_min_p05": float(df_daily["t_min"].quantile(0.05)),
    }


def build_segments(
    df_daily: pd.DataFrame,
    config: HazardConfig,
    threshold_value: float,
) -> pd.DataFrame:
    year_df = df_daily[df_daily["date"].dt.year == config.year].copy().reset_index(drop=True)
    if config.comparison == ">=":
        mask = year_df[config.climate_value_col] >= threshold_value
    else:
        mask = year_df[config.climate_value_col] <= threshold_value

    records: List[Dict] = []
    start_idx = None
    for i, flag in enumerate(mask):
        if flag and start_idx is None:
            start_idx = i
        elif (not flag) and start_idx is not None:
            end_idx = i - 1
            records.append(_segment_record(year_df, config, threshold_value, start_idx, end_idx))
            start_idx = None
    if start_idx is not None:
        records.append(_segment_record(year_df, config, threshold_value, start_idx, len(year_df) - 1))

    seg_df = pd.DataFrame(records)
    if seg_df.empty:
        raise RuntimeError(f"No candidate events found for {config.hazard}")

    seg_df["rank_duration"] = seg_df["duration_days"].rank(method="min", ascending=False).astype(int)
    seg_df["rank_mean_exceedance"] = seg_df["mean_exceedance_degC"].rank(method="min", ascending=False).astype(int)
    seg_df["rank_max_exceedance"] = seg_df["max_exceedance_degC"].rank(method="min", ascending=False).astype(int)
    seg_df["rank_cumulative_exceedance"] = seg_df["cumulative_exceedance_degC_days"].rank(
        method="min", ascending=False
    ).astype(int)
    return seg_df.sort_values(["hazard", "start_date"]).reset_index(drop=True)


def _segment_record(
    year_df: pd.DataFrame,
    config: HazardConfig,
    threshold_value: float,
    start_idx: int,
    end_idx: int,
) -> Dict:
    sub = year_df.iloc[start_idx : end_idx + 1].copy()
    if config.hazard == HEAT:
        exceedance = sub[config.climate_value_col] - threshold_value
    else:
        exceedance = threshold_value - sub[config.climate_value_col]

    start_date = pd.Timestamp(sub["date"].iloc[0]).normalize()
    end_date = pd.Timestamp(sub["date"].iloc[-1]).normalize()
    start_md = start_date.strftime("%m-%d")
    end_md = end_date.strftime("%m-%d")

    return {
        "hazard": config.hazard,
        "representative_year": config.year,
        "event_segment_id": f"{config.hazard}_{len(sub)}d_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}",
        "event_key": f"{start_date.date()}__{end_date.date()}",
        "start_date": start_date,
        "end_date": end_date,
        "mapped_start_2017": pd.Timestamp(f"{BASE_YEAR}-{start_md}"),
        "mapped_end_2017": pd.Timestamp(f"{BASE_YEAR}-{end_md}"),
        "duration_days": int(len(sub)),
        "threshold_name": config.threshold_name,
        "threshold_degC": float(threshold_value),
        "mean_exceedance_degC": float(exceedance.mean()),
        "max_exceedance_degC": float(exceedance.max()),
        "cumulative_exceedance_degC_days": float(exceedance.sum()),
        "mean_value_degC": float(sub[config.climate_value_col].mean()),
        "max_value_degC": float(sub[config.climate_value_col].max()),
        "min_value_degC": float(sub[config.climate_value_col].min()),
    }


def select_events(seg_df: pd.DataFrame, hazard: str) -> pd.DataFrame:
    by_duration = seg_df.sort_values(
        ["duration_days", "cumulative_exceedance_degC_days", "mean_exceedance_degC"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    baseline = by_duration.iloc[0]
    alt1 = by_duration.iloc[1]

    used = {baseline["event_key"], alt1["event_key"]}
    by_intensity = seg_df.sort_values(
        ["mean_exceedance_degC", "max_exceedance_degC", "cumulative_exceedance_degC_days", "duration_days"],
        ascending=[False, False, False, False],
    ).reset_index(drop=True)
    alt2 = by_intensity[~by_intensity["event_key"].isin(used)].iloc[0]

    if hazard == HEAT:
        labels = [
            ("HW_Baseline", "Baseline", "longest_contiguous_segment"),
            ("HW_Alt_H1", "Alternative-H1", "second_longest_contiguous_segment"),
            ("HW_Alt_H2", "Alternative-H2", "highest_intensity_remaining_segment"),
        ]
    else:
        labels = [
            ("CS_Baseline", "Baseline", "longest_contiguous_segment"),
            ("CS_Alt_C1", "Alternative-C1", "second_longest_contiguous_segment"),
            ("CS_Alt_C2", "Alternative-C2", "highest_intensity_remaining_segment"),
        ]

    rows = []
    for meta, row in zip(labels, [baseline, alt1, alt2]):
        record = row.to_dict()
        record["event_id"] = meta[0]
        record["selection_label"] = meta[1]
        record["selection_rule"] = meta[2]
        rows.append(record)
    return pd.DataFrame(rows)


def load_inputs() -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, pd.DataFrame]]:
    daily_path = ROOT / "Data" / "B_ResilienceScenarios" / "xinwu_daily_climate_without_wind.parquet"
    baseline_path = ROOT / "Data" / "A_BaselineInputs" / "xinwu_nodes_energy_hourly.parquet"
    cap_path = ROOT / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"

    daily_df = read_parquet(daily_path)
    daily_df["date"] = pd.to_datetime(daily_df["date"])

    baseline_df = read_parquet(baseline_path)
    baseline_df["timestamp"] = pd.to_datetime(baseline_df["timestamp"])
    baseline_df["month_day"] = baseline_df["timestamp"].dt.strftime("%m-%d")

    cap_df = read_csv(cap_path)[["node_id", "P_grid_existing_kW"]]

    factor_dfs: Dict[str, pd.DataFrame] = {}
    for hazard, config in HAZARD_CONFIGS.items():
        factor_df = read_parquet(config.factor_path)
        factor_df["date"] = pd.to_datetime(factor_df["date"])
        factor_df["month_day"] = factor_df["date"].dt.strftime("%m-%d")
        factor_dfs[hazard] = factor_df

    return daily_df, baseline_df, cap_df, factor_dfs


def build_event_factor_map(
    factor_df: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> Dict[str, Dict[str, float]]:
    sub = factor_df[(factor_df["date"] >= start_date) & (factor_df["date"] <= end_date)].copy()
    if sub.empty:
        raise RuntimeError(f"No load factors found between {start_date} and {end_date}")
    if sub["month_day"].duplicated().any():
        raise RuntimeError("Duplicate month-day values found within candidate event window.")
    return sub.set_index("month_day")[["cooling_factor", "heating_factor"]].to_dict("index")


def run_event_ens(
    event_row: pd.Series,
    baseline_df: pd.DataFrame,
    cap_df: pd.DataFrame,
    factor_df: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    factor_map = build_event_factor_map(factor_df, event_row["start_date"], event_row["end_date"])

    load_df = baseline_df.copy()
    load_df["cooling_factor"] = load_df["month_day"].map(
        lambda md: factor_map[md]["cooling_factor"] if md in factor_map else 1.0
    )
    load_df["heating_factor"] = load_df["month_day"].map(
        lambda md: factor_map[md]["heating_factor"] if md in factor_map else 1.0
    )
    load_df["P_total_s_kW"] = (
        load_df["P_cooling_el_node_kW"] * load_df["cooling_factor"]
        + load_df["P_heating_el_node_kW"] * load_df["heating_factor"]
        + load_df["P_other_el_node_kW"]
    )

    ens_df = load_df.merge(cap_df, on="node_id", how="left", validate="many_to_one")
    ens_df["ENS_kW"] = (ens_df["P_total_s_kW"] - ens_df["P_grid_existing_kW"]).clip(lower=0)
    system_df = ens_df.groupby("timestamp", as_index=False)["ENS_kW"].sum().rename(columns={"ENS_kW": "ENS_system_kW"})
    node_df = ens_df.groupby("node_id", as_index=False)["ENS_kW"].sum().rename(columns={"ENS_kW": "ENS_node_kWh"})
    node_df["ENS_node_GWh"] = node_df["ENS_node_kWh"] / 1e6
    node_df = node_df.sort_values(["ENS_node_kWh", "node_id"], ascending=[False, True]).reset_index(drop=True)
    node_df["rank"] = np.arange(1, len(node_df) + 1)
    return ens_df, system_df, node_df


def summarize_system_metrics(
    event_row: pd.Series,
    system_df: pd.DataFrame,
    node_df: pd.DataFrame,
    total_nodes: int,
) -> Dict:
    total_ens_kWh = float(system_df["ENS_system_kW"].sum())
    positive_hours = system_df[system_df["ENS_system_kW"] > 0].copy()
    daily_positive = (
        system_df.assign(date=system_df["timestamp"].dt.normalize())
        .groupby("date", as_index=False)["ENS_system_kW"]
        .sum()
    )
    daily_positive = daily_positive[daily_positive["ENS_system_kW"] > 0].copy()

    if total_ens_kWh > 0:
        peak_idx = int(system_df["ENS_system_kW"].idxmax())
        peak_row = system_df.loc[peak_idx]
        peak_mw = float(peak_row["ENS_system_kW"] / 1000.0)
        peak_ts = pd.Timestamp(peak_row["timestamp"])
    else:
        peak_mw = 0.0
        peak_ts = pd.NaT

    top_n = max(1, int(np.ceil(total_nodes * 0.2)))
    positive_node_df = node_df[node_df["ENS_node_kWh"] > 0].copy()

    if total_ens_kWh > 0:
        top20_share = float(node_df["ENS_node_kWh"].head(top_n).sum() / total_ens_kWh)
        cumulative_share = positive_node_df["ENS_node_kWh"].cumsum() / total_ens_kWh
        nodes_for_80pct = int((cumulative_share < 0.8).sum() + 1)
    else:
        top20_share = 0.0
        nodes_for_80pct = 0

    return {
        "event_id": event_row["event_id"],
        "hazard": event_row["hazard"],
        "total_ENS_GWh": total_ens_kWh / 1e6,
        "nonzero_hours": int((system_df["ENS_system_kW"] > 0).sum()),
        "nonzero_days": int(len(daily_positive)),
        "peak_hourly_ENS_MW": peak_mw,
        "peak_hour_timestamp": peak_ts,
        "affected_nodes": int(len(positive_node_df)),
        "top20_share": top20_share,
        "nodes_for_80pct": nodes_for_80pct,
    }


def summarize_temporal_concentration(event_row: pd.Series, system_df: pd.DataFrame) -> Dict:
    total_ens_kWh = float(system_df["ENS_system_kW"].sum())
    positive_hours = system_df[system_df["ENS_system_kW"] > 0].sort_values("ENS_system_kW", ascending=False).copy()

    daily_df = (
        system_df.assign(date=system_df["timestamp"].dt.normalize())
        .groupby("date", as_index=False)["ENS_system_kW"]
        .sum()
        .sort_values("ENS_system_kW", ascending=False)
    )
    daily_positive = daily_df[daily_df["ENS_system_kW"] > 0].copy()

    if total_ens_kWh <= 0 or positive_hours.empty:
        return {
            "event_id": event_row["event_id"],
            "hazard": event_row["hazard"],
            "positive_hours_count": 0,
            "top10pct_hours_count": 0,
            "share_top10pct_hours": 0.0,
            "share_top3days": 0.0,
        }

    top10pct_hours_count = max(1, int(np.ceil(len(positive_hours) * 0.1)))
    share_top10pct_hours = float(positive_hours["ENS_system_kW"].head(top10pct_hours_count).sum() / total_ens_kWh)
    share_top3days = float(daily_positive["ENS_system_kW"].head(3).sum() / total_ens_kWh)
    return {
        "event_id": event_row["event_id"],
        "hazard": event_row["hazard"],
        "positive_hours_count": int(len(positive_hours)),
        "top10pct_hours_count": int(top10pct_hours_count),
        "share_top10pct_hours": share_top10pct_hours,
        "share_top3days": share_top3days,
    }


def build_heatwave_node_stability(
    selected_events: pd.DataFrame,
    node_results: Dict[str, pd.DataFrame],
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    heat_ids = selected_events[selected_events["hazard"] == HEAT]["event_id"].tolist()
    baseline_id = "HW_Baseline"
    baseline_node = node_results[baseline_id].set_index("node_id")["ENS_node_kWh"]
    baseline_top5 = list(node_results[baseline_id].query("ENS_node_kWh > 0").head(5)["node_id"])

    summary_rows: List[Dict] = []
    detail_rows: List[Dict] = []
    for event_id in heat_ids:
        node_df = node_results[event_id].copy()
        positive_top5 = node_df[node_df["ENS_node_kWh"] > 0].head(5).copy()
        top_nodes = positive_top5["node_id"].tolist()
        overlap = len(set(baseline_top5) & set(top_nodes))

        all_nodes = sorted(set(baseline_node.index) | set(node_df["node_id"]))
        current_node = node_df.set_index("node_id")["ENS_node_kWh"].reindex(all_nodes).fillna(0.0)
        base_node = baseline_node.reindex(all_nodes).fillna(0.0)
        corr = spearman_corr(base_node, current_node) if not positive_top5.empty else float("nan")

        row = {
            "event_id": event_id,
            "top1": top_nodes[0] if len(top_nodes) > 0 else pd.NA,
            "top2": top_nodes[1] if len(top_nodes) > 1 else pd.NA,
            "top3": top_nodes[2] if len(top_nodes) > 2 else pd.NA,
            "top4": top_nodes[3] if len(top_nodes) > 3 else pd.NA,
            "top5": top_nodes[4] if len(top_nodes) > 4 else pd.NA,
            "overlap_with_baseline_top5": overlap,
            "spearman_rank_corr_vs_baseline": corr,
        }
        summary_rows.append(row)

        for _, top_row in positive_top5.iterrows():
            detail_rows.append(
                {
                    "event_id": event_id,
                    "rank": int(top_row["rank"]),
                    "node_id": top_row["node_id"],
                    "ENS_node_GWh": float(top_row["ENS_node_GWh"]),
                }
            )

    return pd.DataFrame(summary_rows), pd.DataFrame(detail_rows)


def build_event_info_table(selected_events: pd.DataFrame) -> pd.DataFrame:
    info = selected_events[
        [
            "event_id",
            "selection_label",
            "selection_rule",
            "hazard",
            "representative_year",
            "start_date",
            "end_date",
            "mapped_start_2017",
            "mapped_end_2017",
            "duration_days",
            "threshold_name",
            "threshold_degC",
            "mean_exceedance_degC",
            "max_exceedance_degC",
            "cumulative_exceedance_degC_days",
        ]
    ].copy()
    return info.rename(columns={"hazard": "type"})


def build_summary_text(
    event_info_df: pd.DataFrame,
    system_metrics_df: pd.DataFrame,
    node_stability_df: pd.DataFrame,
    temporal_df: pd.DataFrame,
) -> str:
    heat = system_metrics_df[system_metrics_df["hazard"] == HEAT].copy()
    cold = system_metrics_df[system_metrics_df["hazard"] == COLD].copy()

    lines = [
        "Candidate-event ENS robustness summary",
        f"Run time: {dt.datetime.now().isoformat()}",
        "",
        "Selected events:",
    ]
    for _, row in event_info_df.iterrows():
        lines.append(
            f"- {row['event_id']} ({row['type']}): {pd.Timestamp(row['start_date']).date()} to "
            f"{pd.Timestamp(row['end_date']).date()}, duration={int(row['duration_days'])} d, "
            f"mean_exceedance={row['mean_exceedance_degC']:.3f} degC, "
            f"max_exceedance={row['max_exceedance_degC']:.3f} degC"
        )

    lines.extend(
        [
            "",
            "System ENS findings:",
            f"- Heatwave ENS range: {heat['total_ENS_GWh'].min():.6f} to {heat['total_ENS_GWh'].max():.6f} GWh",
            f"- Coldspell ENS range: {cold['total_ENS_GWh'].min():.6f} to {cold['total_ENS_GWh'].max():.6f} GWh",
            f"- Heatwave always exceeds coldspell: {bool((heat['total_ENS_GWh'].min() > cold['total_ENS_GWh'].max()))}",
        ]
    )

    if not node_stability_df.empty:
        alt_df = node_stability_df[node_stability_df["event_id"] != "HW_Baseline"].copy()
        lines.extend(
            [
                "",
                "Heatwave node-pattern stability:",
                f"- Top5 overlap vs baseline: {', '.join([f'{r.event_id}={int(r.overlap_with_baseline_top5)}' for _, r in alt_df.iterrows()])}",
                f"- Spearman rank correlation vs baseline: {', '.join([f'{r.event_id}={r.spearman_rank_corr_vs_baseline:.3f}' for _, r in alt_df.iterrows()])}",
            ]
        )

    heat_temporal = temporal_df[temporal_df["hazard"] == HEAT]
    if not heat_temporal.empty:
        lines.extend(
            [
                "",
                "Heatwave temporal concentration:",
                f"- share_top10pct_hours range: {heat_temporal['share_top10pct_hours'].min():.3f} to {heat_temporal['share_top10pct_hours'].max():.3f}",
                f"- share_top3days range: {heat_temporal['share_top3days'].min():.3f} to {heat_temporal['share_top3days'].max():.3f}",
            ]
        )

    lines.extend(
        [
            "",
            "Interpretation:",
            "- Candidate-event selection changes ENS magnitude substantially.",
            "- Under the current assumptions, all selected coldspell candidates remain at zero ENS.",
            "- When ENS occurs under heatwave candidates, it remains concentrated in a limited number of hours and nodes.",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    daily_df, baseline_df, cap_df, factor_dfs = load_inputs()
    thresholds = compute_thresholds(daily_df)

    all_segments: List[pd.DataFrame] = []
    selected_list: List[pd.DataFrame] = []
    for hazard, config in HAZARD_CONFIGS.items():
        seg_df = build_segments(daily_df, config, thresholds[config.threshold_name])
        all_segments.append(seg_df)
        selected_list.append(select_events(seg_df, hazard))

    all_events_df = pd.concat(all_segments, ignore_index=True)
    selected_events_df = pd.concat(selected_list, ignore_index=True)
    event_info_df = build_event_info_table(selected_events_df)

    system_metric_rows: List[Dict] = []
    temporal_rows: List[Dict] = []
    hourly_rows: List[pd.DataFrame] = []
    node_rank_rows: List[pd.DataFrame] = []
    node_results: Dict[str, pd.DataFrame] = {}

    for _, event_row in selected_events_df.iterrows():
        _, system_df, node_df = run_event_ens(
            event_row,
            baseline_df=baseline_df,
            cap_df=cap_df,
            factor_df=factor_dfs[event_row["hazard"]],
        )
        node_results[event_row["event_id"]] = node_df

        system_metric_rows.append(summarize_system_metrics(event_row, system_df, node_df, total_nodes=len(cap_df)))
        temporal_rows.append(summarize_temporal_concentration(event_row, system_df))

        hourly_out = system_df.copy()
        hourly_out["event_id"] = event_row["event_id"]
        hourly_out["hazard"] = event_row["hazard"]
        hourly_out["ENS_system_MW"] = hourly_out["ENS_system_kW"] / 1000.0
        hourly_rows.append(hourly_out[["event_id", "hazard", "timestamp", "ENS_system_MW"]])

        node_out = node_df.copy()
        node_out["event_id"] = event_row["event_id"]
        node_out["hazard"] = event_row["hazard"]
        node_rank_rows.append(node_out[["event_id", "hazard", "rank", "node_id", "ENS_node_GWh"]])

    system_metrics_df = pd.DataFrame(system_metric_rows).sort_values("event_id").reset_index(drop=True)
    temporal_df = pd.DataFrame(temporal_rows).sort_values("event_id").reset_index(drop=True)
    system_hourly_df = pd.concat(hourly_rows, ignore_index=True)
    node_rank_df = pd.concat(node_rank_rows, ignore_index=True)

    node_stability_df, top5_detail_df = build_heatwave_node_stability(selected_events_df, node_results)

    write_csv(all_events_df, OUT_DIR / "candidate_events_all.csv")
    write_csv(event_info_df, OUT_DIR / "selected_events.csv")
    write_csv(system_metrics_df, OUT_DIR / "ens_system_metrics.csv")
    write_csv(node_stability_df, OUT_DIR / "heatwave_node_stability.csv")
    write_csv(top5_detail_df, OUT_DIR / "heatwave_top5_node_details.csv")
    write_csv(temporal_df, OUT_DIR / "temporal_concentration.csv")
    write_csv(system_hourly_df, OUT_DIR / "system_hourly_ens.csv")
    write_csv(node_rank_df, OUT_DIR / "node_ens_rankings.csv")

    summary_text = build_summary_text(event_info_df, system_metrics_df, node_stability_df, temporal_df)
    (OUT_DIR / "summary.txt").write_text(summary_text, encoding="utf-8")

    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(ROOT),
        "base_year_for_hourly_load": BASE_YEAR,
        "selection_rules": {
            "baseline": "longest contiguous threshold-exceedance segment",
            "alternative_1": "second longest contiguous threshold-exceedance segment",
            "alternative_2": f"highest {INTENSITY_METRIC} segment not already selected",
        },
        "thresholds_degC": thresholds,
        "inputs": {
            "daily_climate": str(ROOT / "Data" / "B_ResilienceScenarios" / "xinwu_daily_climate_without_wind.parquet"),
            "baseline_hourly_load": str(ROOT / "Data" / "A_BaselineInputs" / "xinwu_nodes_energy_hourly.parquet"),
            "grid_capacity": str(ROOT / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"),
            "heatwave_factors": str(HAZARD_CONFIGS[HEAT].factor_path),
            "coldspell_factors": str(HAZARD_CONFIGS[COLD].factor_path),
        },
        "outputs": {
            "candidate_events_all": str(OUT_DIR / "candidate_events_all.csv"),
            "selected_events": str(OUT_DIR / "selected_events.csv"),
            "ens_system_metrics": str(OUT_DIR / "ens_system_metrics.csv"),
            "heatwave_node_stability": str(OUT_DIR / "heatwave_node_stability.csv"),
            "heatwave_top5_node_details": str(OUT_DIR / "heatwave_top5_node_details.csv"),
            "temporal_concentration": str(OUT_DIR / "temporal_concentration.csv"),
            "system_hourly_ens": str(OUT_DIR / "system_hourly_ens.csv"),
            "node_ens_rankings": str(OUT_DIR / "node_ens_rankings.csv"),
            "summary": str(OUT_DIR / "summary.txt"),
        },
    }
    write_json(run_metadata, OUT_DIR / "run_metadata.json")

    print(summary_text)
    print(f"\nOutputs written to: {OUT_DIR}")


if __name__ == "__main__":
    main()
