#!/usr/bin/env python
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

try:
    import geopandas as gpd
except Exception:
    gpd = None


ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
DATA_DIR = OUT_DIR / "Data"

HEAT = "heatwave"
COLD = "coldspell"
HEAT_YEAR = 2013
COLD_YEAR = 2018
BASE_YEAR = 2017
TOPK = 10

FONT_FAMILY = "DejaVu Serif"


ENS_FILENAME = {
    HEAT: "ens_hourly_heatwave_2013.parquet",
    COLD: "ens_hourly_coldspell_2018.parquet",
}

FACTOR_FILENAME = {
    HEAT: "Data/B_ResilienceScenarios/heatwave_2013/load_pv_factors.parquet",
    COLD: "Data/B_ResilienceScenarios/coldspell_2018/load_pv_factors.parquet",
}


@dataclass
class EnsData:
    df: pd.DataFrame
    source: Path


@dataclass
class EventWindow:
    event_type: str
    dates_2017: List[pd.Timestamp]
    start_dt: pd.Timestamp
    end_dt: pd.Timestamp
    hours: int
    source: Path
    rule: str


@dataclass
class NodesGeo:
    gdf: "gpd.GeoDataFrame"
    id_col: str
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


def _find_files(patterns: Iterable[str], skip_dirs: Optional[Iterable[str]] = None) -> List[Path]:
    skip_dirs = set(skip_dirs or [])
    files: List[Path] = []
    for pat in patterns:
        for p in ROOT.rglob(pat):
            if any(sd in p.parts for sd in skip_dirs):
                continue
            files.append(p)
    return files


def _read_parquet_or_csv(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path)


def find_ens_file(event_type: str) -> Path:
    target = ENS_FILENAME[event_type]
    preferred = ROOT / "Quantification" / "Results_S2" / target
    if preferred.exists():
        return preferred
    matches = [p for p in ROOT.rglob(target)]
    if matches:
        return matches[0]
    raise RuntimeError(f"ENS file not found for {event_type}: {target}")


def load_ens(event_type: str) -> EnsData:
    path = find_ens_file(event_type)
    df = pd.read_parquet(path)
    required = {"timestamp", "node_id", "ENS_kW"}
    if not required.issubset(df.columns):
        raise RuntimeError(f"ENS file missing columns: {required - set(df.columns)}")
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["node_id"] = df["node_id"].astype(str)
    return EnsData(df=df, source=path)


def _load_factors(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    if "date" not in df.columns:
        raise RuntimeError("Factor file missing date column")
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def _longest_true_segment(dates: List[pd.Timestamp]) -> Tuple[pd.Timestamp, pd.Timestamp]:
    if not dates:
        raise RuntimeError("No event days found in factor file.")
    dates = sorted(dates)
    best_start = best_end = dates[0]
    start = prev = dates[0]
    best_len = 1
    for d in dates[1:]:
        if (d - prev).days == 1:
            prev = d
            continue
        length = (prev - start).days + 1
        if length > best_len:
            best_len = length
            best_start, best_end = start, prev
        start = prev = d
    length = (prev - start).days + 1
    if length > best_len:
        best_start, best_end = start, prev
    return best_start, best_end


def derive_event_window(event_type: str) -> EventWindow:
    path = ROOT / FACTOR_FILENAME[event_type]
    if not path.exists():
        raise RuntimeError(f"Factor file not found: {path}")
    df = _load_factors(path)

    if event_type == HEAT:
        factor_col = "cooling_factor"
        rule = "cooling_factor>1"
    else:
        factor_col = "heating_factor"
        rule = "heating_factor>1"

    if factor_col not in df.columns:
        raise RuntimeError(f"Factor column missing: {factor_col}")

    mask = df[factor_col] > 1.0
    dates = df.loc[mask, "date"].tolist()
    start, end = _longest_true_segment(dates)

    event_dates = pd.date_range(start, end, freq="D")
    mapped = [pd.Timestamp(BASE_YEAR, d.month, d.day) for d in event_dates]
    start_dt = pd.Timestamp(BASE_YEAR, start.month, start.day, 0, 0)
    end_dt = pd.Timestamp(BASE_YEAR, end.month, end.day, 23, 0)
    hours = len(mapped) * 24

    return EventWindow(
        event_type=event_type,
        dates_2017=mapped,
        start_dt=start_dt,
        end_dt=end_dt,
        hours=hours,
        source=path,
        rule=rule,
    )


def build_system_hourly(ens: EnsData, event_window: EventWindow) -> pd.DataFrame:
    df = ens.df
    system = df.groupby("timestamp")["ENS_kW"].sum().reset_index()
    system["ENS_system_MWh"] = system["ENS_kW"] / 1000.0
    system = system[["timestamp", "ENS_system_MWh"]]
    dates_set = {d.normalize() for d in event_window.dates_2017}
    system["event_type"] = event_window.event_type
    system["is_event_window"] = system["timestamp"].dt.normalize().isin(dates_set).astype(int)
    system = system.rename(columns={"timestamp": "datetime"})
    return system


def compute_eventwindow_stats(system_df: pd.DataFrame, event_window: EventWindow) -> Dict:
    mask = system_df["is_event_window"] == 1
    data = system_df.loc[mask, "ENS_system_MWh"]
    if data.empty:
        raise RuntimeError(f"No system ENS found inside event window for {event_window.event_type}")
    total_gwh = data.sum() / 1000.0
    peak = data.max()
    p95 = float(np.quantile(data, 0.95))

    return {
        "event_type": event_window.event_type,
        "start_datetime": event_window.start_dt,
        "end_datetime": event_window.end_dt,
        "hours": int(event_window.hours),
        "ENS_total_GWh": float(total_gwh),
        "ENS_peak_MWh_per_h": float(peak),
        "ENS_p95_MWh_per_h": float(p95),
    }


def compute_node_totals(ens_heat: EnsData, ens_cold: EnsData) -> pd.DataFrame:
    heat = ens_heat.df.groupby("node_id")["ENS_kW"].sum() / 1000.0
    cold = ens_cold.df.groupby("node_id")["ENS_kW"].sum() / 1000.0
    df = pd.DataFrame({
        "node_id": heat.index,
        "ENS_heatwave_MWh": heat.values,
        "ENS_coldspell_MWh": cold.reindex(heat.index).values,
    })
    df["ENS_heatwave_rank"] = df["ENS_heatwave_MWh"].rank(ascending=False, method="min").astype(int)
    df["ENS_coldspell_rank"] = df["ENS_coldspell_MWh"].rank(ascending=False, method="min").astype(int)
    return df


def compute_node_topk_hourly(ens_heat: EnsData, ens_cold: EnsData, top_nodes: List[str]) -> pd.DataFrame:
    records = []
    for event_type, ens in [(HEAT, ens_heat), (COLD, ens_cold)]:
        df = ens.df
        df = df[df["node_id"].isin(top_nodes)].copy()
        df["ENS_MWh"] = df["ENS_kW"] / 1000.0
        df = df[["timestamp", "node_id", "ENS_MWh"]].rename(columns={"timestamp": "datetime"})
        df["event_type"] = event_type
        records.append(df)
    return pd.concat(records, ignore_index=True)


def _find_id_col(columns: Iterable[str]) -> Optional[str]:
    for cand in ["node_id", "NODE_ID", "node", "NODE", "id", "ID"]:
        if cand in columns:
            return cand
    return None


def _score_nodes(path: Path, gdf: "gpd.GeoDataFrame", id_col: str) -> int:
    score = 0
    name = path.name.lower()
    if "planning_nodes" in name:
        score += 6
    if "nodes" in name:
        score += 2
    if gdf[id_col].nunique() == 100:
        score += 6
    geom_types = set(gdf.geometry.geom_type)
    if any(t in {"Polygon", "MultiPolygon"} for t in geom_types):
        score += 3
    if any(t in {"Point", "MultiPoint"} for t in geom_types):
        score += 1
    return score


def find_nodes() -> NodesGeo:
    if gpd is None:
        raise RuntimeError("geopandas is required for spatial plotting.")
    candidates = _find_files(["*.gpkg", "*.shp", "*.geojson", "*.json"], skip_dirs=["Results_S2", "Results_S3"])
    best = None
    for path in candidates:
        try:
            gdf = gpd.read_file(path)
        except Exception:
            continue
        if gdf.empty or gdf.geometry.isna().all():
            continue
        id_col = _find_id_col(gdf.columns)
        if id_col is None:
            continue
        score = _score_nodes(path, gdf, id_col)
        if best is None or score > best[0]:
            best = (score, gdf, id_col, path)
    if best is None:
        raise RuntimeError("No suitable planning nodes vector found under Paper06.")
    _, gdf, id_col, path = best
    gdf = gdf.copy()
    gdf[id_col] = gdf[id_col].astype(str)
    return NodesGeo(gdf=gdf, id_col=id_col, source=path)


def _load_boundary() -> Optional[Tuple["gpd.GeoDataFrame", Path]]:
    if gpd is None:
        return None
    candidates = _find_files(["*.gpkg", "*.shp", "*.geojson", "*.json"], skip_dirs=["Results_S2", "Results_S3"])
    for path in candidates:
        name = path.name.lower()
        if "xinwu" in name or "boundary" in name or "grid" in name:
            try:
                gdf = gpd.read_file(path)
            except Exception:
                continue
            if gdf.empty or gdf.geometry.isna().all():
                continue
            # dissolve to outer boundary
            if hasattr(gdf, "union_all"):
                geom = gdf.union_all()
            else:
                geom = gdf.unary_union
            gdf_out = gpd.GeoDataFrame(geometry=[geom], crs=gdf.crs)
            return gdf_out, path
    return None


def _project_to_metric(gdf: "gpd.GeoDataFrame") -> Tuple["gpd.GeoDataFrame", str]:
    if gdf.crs is None:
        return gdf, "unknown"
    try:
        if gdf.crs.is_geographic:
            return gdf.to_crs("EPSG:3857"), "EPSG:3857"
    except Exception:
        pass
    return gdf, str(gdf.crs)


def plot_system_timeseries(sys_heat: pd.DataFrame, sys_cold: pd.DataFrame, win_heat: EventWindow, win_cold: EventWindow) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(9.0, 6.0), constrained_layout=True)

    def _replace_year(series: pd.Series, year: int) -> pd.Series:
        return series.apply(lambda x: x.replace(year=year))

    def _plot(ax, df, window, color, title, year):
        df_plot = df.copy()
        df_plot["datetime_plot"] = _replace_year(df_plot["datetime"], year)
        win_start = window.start_dt.replace(year=year)
        win_end = window.end_dt.replace(year=year)
        ax.plot(df_plot["datetime_plot"], df_plot["ENS_system_MWh"], color=color, linewidth=0.9)
        ax.axvspan(win_start, win_end, color=color, alpha=0.18, linewidth=0)
        ax.set_title(title)
        ax.set_ylabel("ENS (MWh/h)")
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))

    _plot(axes[0], sys_heat, win_heat, "#d84c4c", f"Heatwave system ENS ({HEAT_YEAR})", HEAT_YEAR)
    _plot(axes[1], sys_cold, win_cold, "#3a7bd5", f"Coldspell system ENS ({COLD_YEAR})", COLD_YEAR)

    fig.savefig(OUT_DIR / "Fig_S2_1_system_ENS_timeseries.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def _node_sort_key(node_id: str) -> Tuple[int, str]:
    try:
        digits = "".join([c for c in node_id if c.isdigit()])
        return int(digits), node_id
    except Exception:
        return 999999, node_id


def plot_total_comparison(node_totals: pd.DataFrame) -> None:
    df = node_totals.copy()
    df["node_id"] = df["node_id"].astype(str)
    df = df.sort_values("node_id", key=lambda s: s.map(_node_sort_key))
    df["node_index"] = np.arange(1, len(df) + 1)

    fig, ax = plt.subplots(1, 1, figsize=(9.0, 4.0))
    ax.bar(df["node_index"], df["ENS_heatwave_MWh"], color="#d84c4c", width=0.85)
    ax.set_ylabel("Heatwave ENS (MWh)")
    ax.set_xlabel("Node index (1-100)")
    ax.set_title("Heatwave ENS by node")
    xticks = list(range(1, len(df) + 1, 10))
    if len(df) not in xticks:
        xticks.append(len(df))
    ax.set_xticks(xticks)

    fig.savefig(OUT_DIR / "Fig_S2_2_total_ENS_comparison.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_node_spatial(nodes: NodesGeo, node_totals: pd.DataFrame, boundary_info: Optional[Tuple["gpd.GeoDataFrame", Path]]) -> None:
    gdf = nodes.gdf.rename(columns={nodes.id_col: "node_id"}).copy()
    gdf["node_id"] = gdf["node_id"].astype(str)
    node_totals = node_totals.copy()
    node_totals["node_id"] = node_totals["node_id"].astype(str)

    gdf = gdf.merge(node_totals, on="node_id", how="left", validate="one_to_one")
    if gdf["ENS_heatwave_MWh"].isna().any() or gdf["ENS_coldspell_MWh"].isna().any():
        missing = gdf.loc[gdf["ENS_heatwave_MWh"].isna() | gdf["ENS_coldspell_MWh"].isna(), "node_id"].tolist()
        raise RuntimeError(f"Missing node ENS values: {missing}")

    gdf_plot, _ = _project_to_metric(gdf)
    boundary_gdf = None
    if boundary_info is not None:
        boundary_gdf, _ = boundary_info
        if boundary_gdf.crs is not None:
            boundary_gdf = boundary_gdf.to_crs(gdf_plot.crs)
    else:
        boundary_gdf = gpd.GeoDataFrame(geometry=[gdf_plot.unary_union.convex_hull], crs=gdf_plot.crs)

    vmin = float(min(gdf_plot["ENS_heatwave_MWh"].min(), gdf_plot["ENS_coldspell_MWh"].min()))
    vmax = float(max(gdf_plot["ENS_heatwave_MWh"].max(), gdf_plot["ENS_coldspell_MWh"].max()))
    cmap = "YlOrRd"

    fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.6), constrained_layout=True)
    geom_types = set(gdf_plot.geometry.geom_type)

    def _plot_panel(ax, col, title):
        if any(t in {"Polygon", "MultiPolygon"} for t in geom_types):
            gdf_plot.plot(
                column=col,
                cmap=cmap,
                linewidth=0.05,
                edgecolor="#888888",
                ax=ax,
                vmin=vmin,
                vmax=vmax,
            )
        else:
            coords = np.array([[geom.x, geom.y] for geom in gdf_plot.geometry])
            ax.scatter(
                coords[:, 0],
                coords[:, 1],
                c=gdf_plot[col],
                cmap=cmap,
                s=24,
                linewidths=0.2,
                edgecolors="#444444",
                vmin=vmin,
                vmax=vmax,
            )
        boundary_gdf.boundary.plot(ax=ax, color="black", linewidth=0.4)
        bounds = boundary_gdf.total_bounds
        ax.set_xlim(bounds[0], bounds[2])
        ax.set_ylim(bounds[1], bounds[3])
        ax.set_title(title)
        ax.set_axis_off()

    _plot_panel(axes[0], "ENS_heatwave_MWh", "Heatwave ENS")
    _plot_panel(axes[1], "ENS_coldspell_MWh", "Coldspell ENS")

    mappable = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin=vmin, vmax=vmax))
    mappable._A = []
    cbar = fig.colorbar(mappable, ax=axes.ravel().tolist(), shrink=0.6)
    cbar.set_label("ENS (MWh)")

    fig.savefig(OUT_DIR / "Fig_S2_3_node_ENS_spatial_map.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_node_example(ens_heat: EnsData, window: EventWindow, node_id: str) -> pd.DataFrame:
    df = ens_heat.df.copy()
    df = df[df["node_id"] == node_id].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp")

    dates_set = {d.normalize() for d in window.dates_2017}
    df["is_event_window"] = df["timestamp"].dt.normalize().isin(dates_set)

    # focus on event window
    mask = df["is_event_window"]
    if not mask.any():
        raise RuntimeError("No event window hours for selected node.")

    start = df.loc[mask, "timestamp"].min() - pd.Timedelta(days=2)
    end = df.loc[mask, "timestamp"].max() + pd.Timedelta(days=2)
    df = df[(df["timestamp"] >= start) & (df["timestamp"] <= end)].copy()

    load = df["P_total_s_kW"]
    cap = df["Cap_base_kW"]
    ens = (load - cap).clip(lower=0)
    if not (ens > 0).any():
        raise RuntimeError("Selected node has no ENS in the window.")
    peak_idx = ens.idxmax()
    peak_time = df.loc[peak_idx, "timestamp"]
    zoom_start = peak_time - pd.Timedelta(hours=12)
    zoom_end = peak_time + pd.Timedelta(hours=12)
    df_zoom = df[(df["timestamp"] >= zoom_start) & (df["timestamp"] <= zoom_end)].copy()

    fig, ax = plt.subplots(1, 1, figsize=(9.0, 3.6))
    ens = (load - cap).clip(lower=0)
    mask = ens > 0
    ax.fill_between(
        df["timestamp"],
        cap,
        load,
        where=mask,
        color="#f59e0b",
        alpha=0.6,
        label="ENS",
        zorder=1,
    )
    ax.plot(df["timestamp"], load, color="#d84c4c", linewidth=0.8, label="Load", zorder=2)
    ax.plot(df["timestamp"], cap, color="#333333", linewidth=0.8, label="Capacity", zorder=2)

    ax.set_ylabel("Power (kW)")
    ax.set_title(f"Node {node_id} (Heatwave event window)")
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=7))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    ax.tick_params(axis="x", labelrotation=45)
    ax.legend(frameon=False, ncol=3, loc="upper left")

    fig.savefig(OUT_DIR / "Fig_S2_4_node_load_capacity_ENS_example.png", dpi=600, bbox_inches="tight")
    plt.close(fig)
    return df


def plot_node_example_zoom(df_full: pd.DataFrame) -> None:
    year = int(df_full["timestamp"].dt.year.mode()[0])
    zoom_start = pd.Timestamp(year=year, month=8, day=10)
    zoom_end = pd.Timestamp(year=year, month=8, day=20, hour=23)
    df_zoom = df_full[
        (df_full["timestamp"] >= zoom_start)
        & (df_full["timestamp"] <= zoom_end)
    ].copy()
    if df_zoom.empty:
        raise RuntimeError("Zoom dataframe is empty for requested date range.")
    # apply threshold by clipping values below 100,000 kW
    load_raw = df_zoom["P_total_s_kW"]
    cap = df_zoom["Cap_base_kW"]
    load = load_raw.clip(lower=100000)
    mask = load_raw > cap

    fig, ax = plt.subplots(1, 1, figsize=(3.6, 1.2))
    for spine in ax.spines.values():
        spine.set_linewidth(0.3)
    ax.fill_between(
        df_zoom["timestamp"],
        cap,
        load_raw,
        where=mask,
        color="#f59e0b",
        alpha=0.6,
        zorder=1,
    )
    ax.plot(df_zoom["timestamp"], load, color="#d84c4c", linewidth=0.7, zorder=2)
    ax.plot(df_zoom["timestamp"], cap, color="#333333", linewidth=0.5, zorder=2)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    fig.savefig(OUT_DIR / "Fig_S2_4_node_load_capacity_ENS_example_zoom.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def build_inputs_manifest(entries: List[Dict]) -> pd.DataFrame:
    return pd.DataFrame(entries)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-fig4", action="store_true", help="Skip optional Fig_S2_4.")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _set_style()

    # ENS inputs
    ens_heat = load_ens(HEAT)
    ens_cold = load_ens(COLD)

    # event windows from existing factors
    win_heat = derive_event_window(HEAT)
    win_cold = derive_event_window(COLD)

    # system hourly
    sys_heat = build_system_hourly(ens_heat, win_heat)
    sys_cold = build_system_hourly(ens_cold, win_cold)
    sys_all = pd.concat([sys_heat, sys_cold], ignore_index=True)

    # event window stats
    stats = [
        compute_eventwindow_stats(sys_heat, win_heat),
        compute_eventwindow_stats(sys_cold, win_cold),
    ]

    # node totals and ranks
    node_totals = compute_node_totals(ens_heat, ens_cold)

    # topK nodes by heatwave ENS
    top_nodes = (
        node_totals.sort_values("ENS_heatwave_MWh", ascending=False)
        .head(TOPK)["node_id"].tolist()
    )

    node_hourly_topk = compute_node_topk_hourly(ens_heat, ens_cold, top_nodes)

    # input manifest
    manifest_entries = [
        {
            "item": "ens_hourly_heatwave",
            "filepath": str(ens_heat.source),
            "key_columns": "timestamp,node_id,ENS_kW",
            "notes": "S2 ENS output",
        },
        {
            "item": "ens_hourly_coldspell",
            "filepath": str(ens_cold.source),
            "key_columns": "timestamp,node_id,ENS_kW",
            "notes": "S2 ENS output",
        },
        {
            "item": "event_factor_heatwave",
            "filepath": str(win_heat.source),
            "key_columns": "date,cooling_factor",
            "notes": win_heat.rule,
        },
        {
            "item": "event_factor_coldspell",
            "filepath": str(win_cold.source),
            "key_columns": "date,heating_factor",
            "notes": win_cold.rule,
        },
    ]

    # write CSVs
    sys_all.to_csv(DATA_DIR / "S2ENS_results_hourly_system.csv", index=False)
    pd.DataFrame(stats).to_csv(DATA_DIR / "S2ENS_results_eventwindow_system.csv", index=False)
    node_totals.to_csv(DATA_DIR / "S2ENS_results_node_annual.csv", index=False)
    node_hourly_topk.to_csv(DATA_DIR / "S2ENS_results_node_hourly_topK.csv", index=False)

    # spatial data
    nodes = find_nodes()
    node_ids = set(nodes.gdf[nodes.id_col].astype(str))
    ens_heat_ids = set(ens_heat.df["node_id"])
    ens_cold_ids = set(ens_cold.df["node_id"])
    if node_ids != ens_heat_ids:
        missing = sorted(node_ids - ens_heat_ids)
        extra = sorted(ens_heat_ids - node_ids)
        raise RuntimeError(f"Node ID mismatch (heatwave). Missing: {missing}. Extra: {extra}")
    if node_ids != ens_cold_ids:
        missing = sorted(node_ids - ens_cold_ids)
        extra = sorted(ens_cold_ids - node_ids)
        raise RuntimeError(f"Node ID mismatch (coldspell). Missing: {missing}. Extra: {extra}")
    boundary_info = _load_boundary()
    manifest_entries.append(
        {
            "item": "nodes_vector",
            "filepath": str(nodes.source),
            "key_columns": f"{nodes.id_col},geometry",
            "notes": "planning nodes geometry",
        }
    )
    if boundary_info is not None:
        manifest_entries.append(
            {
                "item": "boundary",
                "filepath": str(boundary_info[1]),
                "key_columns": "geometry",
                "notes": "study area boundary (dissolved)",
            }
        )

    # plots
    plot_system_timeseries(sys_heat, sys_cold, win_heat, win_cold)
    plot_total_comparison(node_totals)
    plot_node_spatial(nodes, node_totals, boundary_info)

    # optional fig4
    if not args.skip_fig4:
        try:
            # node with max ENS in heatwave event window
            df_heat = ens_heat.df.copy()
            dates_set = {d.normalize() for d in win_heat.dates_2017}
            mask = df_heat["timestamp"].dt.normalize().isin(dates_set)
            node_event = (
                df_heat.loc[mask]
                .groupby("node_id")["ENS_kW"].sum()
                .sort_values(ascending=False)
            )
            node_id = node_event.index[0]
            df_full = plot_node_example(ens_heat, win_heat, node_id)
            plot_node_example_zoom(df_full)
        except Exception:
            pass

    manifest = build_inputs_manifest(manifest_entries)
    manifest.to_csv(DATA_DIR / "S2ENS_inputs_manifest.csv", index=False)

    print("S2ENS outputs generated:")
    print(f"  figs: {OUT_DIR}")
    print(f"  data: {DATA_DIR}")


if __name__ == "__main__":
    main()
