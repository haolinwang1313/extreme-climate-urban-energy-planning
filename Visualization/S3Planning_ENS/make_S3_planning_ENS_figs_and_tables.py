#!/usr/bin/env python
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
DATA_DIR = OUT_DIR / "Data"

FONT_FAMILY = "DejaVu Serif"


@dataclass
class ScanData:
    df: pd.DataFrame
    source: Path
    cap_unit: str
    cap_source_col: str
    cap_label: str


@dataclass
class BaselineENS:
    value_gwh: float
    source: Path
    notes: str


@dataclass
class EventWindow:
    start: str
    end: str
    source: Path


def _set_style() -> None:
    plt.rcParams.update(
        {
            "font.family": FONT_FAMILY,
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "legend.fontsize": 9,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
        }
    )


def _find_first(paths: List[Path], keyword: Optional[str] = None) -> Optional[Path]:
    if keyword:
        for p in paths:
            if keyword in str(p):
                return p
    return paths[0] if paths else None


def find_planning_scan_file() -> Path:
    candidates = list(ROOT.rglob("pareto_curve.csv"))
    preferred = _find_first(candidates, "S3_3_Pareto_GridExp")
    if preferred:
        return preferred
    if candidates:
        return candidates[0]
    raise RuntimeError("No planning scan (pareto_curve.csv) found under Paper06.")


def load_scan_data() -> ScanData:
    path = find_planning_scan_file()
    df = pd.read_csv(path)
    if "ENS_achieved_GWh" not in df.columns:
        raise RuntimeError("Planning scan missing ENS_achieved_GWh column.")
    if "total_dCap_kW" in df.columns:
        df["capacity_expansion"] = df["total_dCap_kW"] / 1000.0
        cap_unit = "MW (from total_dCap_kW)"
        cap_source_col = "total_dCap_kW"
        cap_label = "MW"
    elif "total_dCap_MW" in df.columns:
        df["capacity_expansion"] = df["total_dCap_MW"]
        cap_unit = "MW"
        cap_source_col = "total_dCap_MW"
        cap_label = "MW"
    elif "capacity_expansion" in df.columns:
        df["capacity_expansion"] = df["capacity_expansion"]
        cap_unit = "as-is"
        cap_source_col = "capacity_expansion"
        cap_label = "Capacity expansion"
    else:
        raise RuntimeError("Planning scan missing capacity expansion column.")
    df["ENS_heatwave_GWh"] = df["ENS_achieved_GWh"]
    df = df.sort_values("capacity_expansion").reset_index(drop=True)
    return ScanData(
        df=df,
        source=path,
        cap_unit=cap_unit,
        cap_source_col=cap_source_col,
        cap_label=cap_label,
    )


def load_baseline_ens() -> BaselineENS:
    s2_path = ROOT / "Visualization" / "S2ENS" / "Data" / "S2ENS_results_eventwindow_system.csv"
    if s2_path.exists():
        df = pd.read_csv(s2_path)
        row = df[df["event_type"] == "heatwave"]
        if row.empty:
            raise RuntimeError("S2ENS_results_eventwindow_system.csv has no heatwave row.")
        value = float(row["ENS_total_GWh"].iloc[0])
        return BaselineENS(value_gwh=value, source=s2_path, notes="from S2 ENS event window")

    fallback = ROOT / "Planning" / "Results_S3" / "S3_1_BaselineCheck" / "ens_summary_heatwave_baseline.csv"
    if fallback.exists():
        df = pd.read_csv(fallback)
        row = df[df["type"] == "scenario_summary"]
        if row.empty:
            raise RuntimeError("Fallback baseline ENS file missing scenario_summary row.")
        value = float(row["ENS_total_GWh"].iloc[0])
        return BaselineENS(value_gwh=value, source=fallback, notes="fallback from S3 baseline check")

    raise RuntimeError("Baseline ENS not found in S2 or S3 baseline check.")


def load_event_window() -> EventWindow:
    s2_path = ROOT / "Visualization" / "S2ENS" / "Data" / "S2ENS_results_eventwindow_system.csv"
    if s2_path.exists():
        df = pd.read_csv(s2_path)
        row = df[df["event_type"] == "heatwave"]
        if row.empty:
            raise RuntimeError("Event window file has no heatwave row.")
        return EventWindow(
            start=str(row["start_datetime"].iloc[0]),
            end=str(row["end_datetime"].iloc[0]),
            source=s2_path,
        )
    raise RuntimeError("Event window source not found (S2ENS results missing).")


def build_capacity_scan(scan: ScanData, baseline: BaselineENS) -> pd.DataFrame:
    df = scan.df.copy()
    df["ENS_reduction_ratio"] = (baseline.value_gwh - df["ENS_heatwave_GWh"]) / baseline.value_gwh
    return df[["capacity_expansion", "ENS_heatwave_GWh", "ENS_reduction_ratio"]]


def build_target_mapping(scan: ScanData) -> pd.DataFrame:
    df = scan.df.copy()
    if "ENS_target_GWh" in df.columns:
        targets = df["ENS_target_GWh"].dropna().unique().tolist()
    else:
        targets = df["ENS_heatwave_GWh"].dropna().unique().tolist()
    targets = sorted(targets, reverse=True)

    df_interp = df.sort_values("ENS_heatwave_GWh")
    x = df_interp["ENS_heatwave_GWh"].to_numpy()
    y = df_interp["capacity_expansion"].to_numpy()

    required = [float(np.interp(t, x, y)) for t in targets]
    out = pd.DataFrame(
        {
            "ENS_target_GWh": targets,
            "required_capacity_expansion": required,
            "interpolation_method": "linear",
        }
    )
    return out


def build_summary(scan: ScanData, baseline: BaselineENS) -> pd.DataFrame:
    df = scan.df
    min_ens = float(df["ENS_heatwave_GWh"].min())
    max_cap = float(df["capacity_expansion"].max())
    max_ratio = (baseline.value_gwh - min_ens) / baseline.value_gwh
    return pd.DataFrame(
        [
            {
                "baseline_ENS_GWh": baseline.value_gwh,
                "min_ENS_GWh": min_ens,
                "max_capacity_expansion": max_cap,
                "max_ENS_reduction_ratio": max_ratio,
            }
        ]
    )


def plot_ens_vs_capacity(scan_df: pd.DataFrame, cap_label: str) -> None:
    fig, ax = plt.subplots(1, 1, figsize=(6.5, 4.2))
    ax.plot(
        scan_df["capacity_expansion"],
        scan_df["ENS_heatwave_GWh"],
        color="#c23b3b",
        marker="o",
        linewidth=1.2,
    )
    ax.set_xlabel(f"Capacity expansion ({cap_label})")
    ax.set_ylabel("System ENS in event window (GWh)")
    ax.set_title("Heatwave: ENS vs capacity expansion")
    ax.grid(alpha=0.2, linewidth=0.4)
    fig.savefig(
        OUT_DIR / "Fig_S3_1_ENS_vs_capacity_expansion_heatwave.png",
        dpi=600,
        bbox_inches="tight",
    )
    plt.close(fig)


def plot_target_mapping(mapping_df: pd.DataFrame, cap_label: str) -> None:
    fig, ax = plt.subplots(1, 1, figsize=(6.5, 4.2))
    ax.plot(
        mapping_df["ENS_target_GWh"],
        mapping_df["required_capacity_expansion"],
        color="#2f5d8a",
        marker="o",
        linewidth=1.2,
    )
    ax.set_xlabel("ENS target (GWh)")
    ax.set_ylabel(f"Required capacity expansion ({cap_label})")
    ax.set_title("Heatwave: ENS target to required capacity")
    ax.invert_xaxis()
    ax.grid(alpha=0.2, linewidth=0.4)
    fig.savefig(
        OUT_DIR / "Fig_S3_2_ENS_target_to_required_capacity_heatwave.png",
        dpi=600,
        bbox_inches="tight",
    )
    plt.close(fig)


def plot_summary(summary_df: pd.DataFrame) -> None:
    baseline = float(summary_df["baseline_ENS_GWh"].iloc[0])
    min_ens = float(summary_df["min_ENS_GWh"].iloc[0])
    fig, ax = plt.subplots(1, 1, figsize=(4.8, 4.2))
    labels = ["Baseline ENS", "Min ENS after planning"]
    values = [baseline, min_ens]
    ax.bar(labels, values, color=["#c23b3b", "#6b7280"], width=0.6)
    ax.set_ylabel("ENS (GWh)")
    ax.set_title("Heatwave planning potential summary")
    ax.grid(axis="y", alpha=0.2, linewidth=0.4)
    fig.savefig(
        OUT_DIR / "Fig_S3_3_resilience_potential_summary_heatwave.png",
        dpi=600,
        bbox_inches="tight",
    )
    plt.close(fig)


def build_inputs_manifest(entries: List[Dict]) -> pd.DataFrame:
    return pd.DataFrame(entries)


def main() -> None:
    parser = argparse.ArgumentParser()
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _set_style()

    scan = load_scan_data()
    baseline = load_baseline_ens()
    event_window = load_event_window()

    scan_df = build_capacity_scan(scan, baseline)
    mapping_df = build_target_mapping(scan)
    summary_df = build_summary(scan, baseline)

    scan_df.to_csv(DATA_DIR / "S3_heatwave_capacity_scan.csv", index=False)
    mapping_df.to_csv(DATA_DIR / "S3_heatwave_ENS_target_mapping.csv", index=False)
    summary_df.to_csv(DATA_DIR / "S3_heatwave_summary.csv", index=False)

    manifest = build_inputs_manifest(
        [
            {
                "item": "planning_scan",
                "filepath": str(scan.source),
                "key_columns": f"ENS_achieved_GWh,{scan.cap_source_col}",
                "notes": f"capacity_expansion derived from {scan.cap_source_col}, unit {scan.cap_unit}",
            },
            {
                "item": "baseline_ENS",
                "filepath": str(baseline.source),
                "key_columns": "event_type,ENS_total_GWh",
                "notes": baseline.notes,
            },
            {
                "item": "event_window",
                "filepath": str(event_window.source),
                "key_columns": "start_datetime,end_datetime",
                "notes": f"heatwave window {event_window.start} to {event_window.end}",
            },
        ]
    )
    manifest.to_csv(DATA_DIR / "S3_inputs_manifest.csv", index=False)

    plot_ens_vs_capacity(scan_df, scan.cap_label)
    plot_target_mapping(mapping_df, scan.cap_label)
    plot_summary(summary_df)

    print("S3 planning ENS outputs generated:")
    print(f"  scan: {scan.source}")
    print(f"  baseline ENS: {baseline.source}")
    print(f"  event window: {event_window.source}")
    print(f"  capacity unit: {scan.cap_unit}")
    print(f"  figs: {OUT_DIR}")
    print(f"  data: {DATA_DIR}")


if __name__ == "__main__":
    main()
