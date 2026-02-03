#!/usr/bin/env python
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

try:
    import geopandas as gpd
except Exception:
    gpd = None


ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent
OUT_FILE = OUT_DIR / "Fig_S1_6_energy_spatial_map_baseline.png"

ID_CANDIDATES = [
    "node_id",
    "NODE_ID",
    "node",
    "NODE",
    "id",
    "ID",
    "planning_id",
    "k100_id",
]

LOAD_TOTAL_CANDIDATES = [
    "P_total_el_node_kW",
    "P_total_s_kW",
    "load_kW",
    "load_kw",
    "demand_kW",
    "demand_kw",
    "P_total_kW",
]

LOAD_COMPONENTS = {
    "cooling": ["P_cooling_el_node_kW", "P_cooling_kW", "cooling_kW", "cooling_kw"],
    "heating": ["P_heating_el_node_kW", "P_heating_kW", "heating_kW", "heating_kw"],
    "other": ["P_other_el_node_kW", "P_other_kW", "other_kW", "other_kw"],
}

TIME_CANDIDATES = ["timestamp", "datetime", "date", "time"]


@dataclass
class NodesGeo:
    gdf: "gpd.GeoDataFrame"
    id_col: str
    source: Path


@dataclass
class EnergyData:
    df: pd.DataFrame
    id_col: str
    value_col: str
    is_kwh: bool
    source: Path


def _set_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "Times", "Liberation Serif", "DejaVu Serif"],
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


def _find_id_col(columns: Iterable[str]) -> Optional[str]:
    cols = {c.lower(): c for c in columns}
    for cand in ID_CANDIDATES:
        if cand.lower() in cols:
            return cols[cand.lower()]
    return None


def _score_nodes_gdf(path: Path, gdf: "gpd.GeoDataFrame", id_col: str) -> int:
    score = 0
    name = path.name.lower()
    if "planning_nodes" in name:
        score += 6
    if "nodes" in name:
        score += 2
    unique_count = gdf[id_col].nunique()
    if unique_count == 100:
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

    patterns = ["*.gpkg", "*.shp", "*.geojson", "*.json"]
    candidates = _find_files(patterns, skip_dirs=["Results_S2", "Results_S3"])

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
        score = _score_nodes_gdf(path, gdf, id_col)
        if best is None or score > best[0]:
            best = (score, gdf, id_col, path)

    if best is None:
        raise RuntimeError("No suitable planning nodes vector found under Paper06.")

    _, gdf, id_col, path = best
    return NodesGeo(gdf=gdf, id_col=id_col, source=path)


def _is_hourly_table(df: pd.DataFrame) -> bool:
    return any(c in df.columns for c in TIME_CANDIDATES)


def _find_energy_table_candidates() -> List[Path]:
    patterns = ["*.parquet", "*.csv"]
    candidates = _find_files(patterns, skip_dirs=["Results_S2", "Results_S3"])
    filtered = []
    for p in candidates:
        name = p.name.lower()
        if any(k in name for k in ["ens", "scenario_load", "hourly_multiplier", "pareto", "solution"]):
            continue
        filtered.append(p)
    return filtered


def _detect_value_column(df: pd.DataFrame) -> Tuple[str, bool, str]:
    # Return (value_col, is_kwh, rule)
    for col in LOAD_TOTAL_CANDIDATES:
        if col in df.columns:
            return col, ("kwh" in col.lower()), "total_col"

    # components
    comp_cols = {}
    for key, names in LOAD_COMPONENTS.items():
        for col in names:
            if col in df.columns:
                comp_cols[key] = col
                break
    if comp_cols:
        return "__sum_components__", False, f"components:{'+'.join(comp_cols.values())}"

    # annual column
    for col in df.columns:
        if "annual" in col.lower() and ("load" in col.lower() or "energy" in col.lower()):
            return col, ("kwh" in col.lower()), "annual_col"

    raise RuntimeError("No valid load column found.")


def _read_table(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path)


def find_energy_data() -> EnergyData:
    preferred = ROOT / "Data" / "A_BaselineInputs" / "xinwu_nodes_energy_hourly.parquet"
    candidates = []
    if preferred.exists():
        candidates.append(preferred)
    candidates.extend(_find_energy_table_candidates())

    for path in candidates:
        try:
            df = _read_table(path)
        except Exception:
            continue
        id_col = _find_id_col(df.columns)
        if id_col is None:
            continue
        try:
            value_col, is_kwh, _ = _detect_value_column(df)
        except Exception:
            continue
        return EnergyData(df=df, id_col=id_col, value_col=value_col, is_kwh=is_kwh, source=path)

    raise RuntimeError("No suitable energy table found under Paper06.")


def compute_annual_energy(energy: EnergyData) -> Tuple[pd.DataFrame, str, str]:
    df = energy.df.copy()
    id_col = energy.id_col
    value_col = energy.value_col

    if value_col == "__sum_components__":
        comp_cols = {}
        for key, names in LOAD_COMPONENTS.items():
            for col in names:
                if col in df.columns:
                    comp_cols[key] = col
                    break
        if not comp_cols:
            raise RuntimeError("Component columns missing for energy aggregation.")
        df["_load_total"] = 0.0
        for col in comp_cols.values():
            df["_load_total"] += df[col]
        value_col = "_load_total"
        is_kwh = False
        rule = f"total={'+'.join(comp_cols.values())}"
    else:
        is_kwh = energy.is_kwh
        rule = value_col

    if _is_hourly_table(df):
        # hourly sum
        if is_kwh:
            annual = df.groupby(id_col)[value_col].sum()
            unit_rule = f"annual=sum({rule})"
        else:
            annual = df.groupby(id_col)[value_col].sum()  # kW * 1h
            unit_rule = f"annual=sum({rule})*1h"
    else:
        annual = df.groupby(id_col)[value_col].sum()
        unit_rule = f"annual={rule}"

    out = annual.reset_index().rename(columns={annual.name: "annual_kWh"})
    out["annual_kWh"] = out["annual_kWh"].astype(float)
    return out, unit_rule, rule


def _project_to_metric(gdf: "gpd.GeoDataFrame") -> Tuple["gpd.GeoDataFrame", str]:
    if gdf.crs is None:
        return gdf, "unknown"
    try:
        if gdf.crs.is_geographic:
            return gdf.to_crs("EPSG:3857"), "EPSG:3857"
    except Exception:
        pass
    return gdf, str(gdf.crs)


def _load_boundary(nodes: NodesGeo) -> Optional[Tuple["gpd.GeoDataFrame", Path]]:
    if gpd is None:
        return None
    patterns = ["*.gpkg", "*.shp", "*.geojson", "*.json"]
    candidates = _find_files(patterns, skip_dirs=["Results_S2", "Results_S3"])
    for p in candidates:
        name = p.name.lower()
        if "xinwu" in name or "boundary" in name:
            try:
                gdf = gpd.read_file(p)
            except Exception:
                continue
            if not gdf.empty and gdf.geometry.notna().any():
                return gdf, p
    return None


def _nice_scale_length(width: float) -> float:
    if width <= 0:
        return 0.0
    target = width * 0.25
    power = 10 ** np.floor(np.log10(target))
    for factor in [1, 2, 5]:
        length = factor * power
        if length >= target:
            return length
    return 10 * power


def _add_scale_bar(ax, bounds, units: str) -> None:
    xmin, ymin, xmax, ymax = bounds
    width = xmax - xmin
    height = ymax - ymin
    if width <= 0 or height <= 0:
        return

    length = _nice_scale_length(width)
    if length <= 0:
        return

    x0 = xmin + width * 0.62
    x1 = x0 + length
    y0 = ymin + height * 0.06

    ax.plot([x0, x1], [y0, y0], color="black", linewidth=1.2)
    ax.plot([x0, x0], [y0 - height * 0.01, y0 + height * 0.01], color="black", linewidth=1.2)
    ax.plot([x1, x1], [y0 - height * 0.01, y0 + height * 0.01], color="black", linewidth=1.2)

    if units == "meters":
        if length >= 1000:
            label = f"{length/1000:.0f} km"
        else:
            label = f"{length:.0f} m"
    else:
        label = f"{length:.2f}"
    ax.text((x0 + x1) / 2, y0 + height * 0.02, label, ha="center", va="bottom", fontsize=9)


def _add_north_arrow(ax) -> None:
    ax.annotate(
        "N",
        xy=(0.93, 0.16),
        xytext=(0.93, 0.07),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=10,
        arrowprops=dict(arrowstyle="-|>", color="black", linewidth=1.0),
    )


def plot_energy_map(nodes: NodesGeo, energy_df: pd.DataFrame, boundary_info: Optional[Tuple["gpd.GeoDataFrame", Path]], unit: str) -> None:
    gdf = nodes.gdf.copy()
    gdf = gdf.rename(columns={nodes.id_col: "node_id"})
    gdf["node_id"] = gdf["node_id"].astype(str)

    if boundary_info is not None:
        boundary_gdf, boundary_path = boundary_info
    else:
        boundary_gdf, boundary_path = None, None

    gdf = gdf.merge(energy_df, on="node_id", how="left", validate="one_to_one")
    if gdf["annual_value"].isna().any():
        missing = gdf.loc[gdf["annual_value"].isna(), "node_id"].tolist()
        raise RuntimeError(f"Missing energy for nodes: {missing}")

    gdf_plot, crs_used = _project_to_metric(gdf)
    if boundary_gdf is not None:
        boundary_gdf = boundary_gdf.to_crs(gdf_plot.crs) if boundary_gdf.crs is not None else boundary_gdf
    else:
        # build boundary from nodes
        boundary_gdf = gpd.GeoDataFrame(geometry=[gdf_plot.unary_union.convex_hull], crs=gdf_plot.crs)
    # dissolve to outer boundary only (avoid plotting internal grid lines)
    boundary_gdf = gpd.GeoDataFrame(geometry=[boundary_gdf.unary_union], crs=boundary_gdf.crs)

    fig, ax = plt.subplots(1, 1, figsize=(7.2, 6.4))
    ax.set_aspect("equal")

    geom_types = set(gdf_plot.geometry.geom_type)
    cmap = "YlOrRd"
    vmin = float(gdf_plot["annual_value"].min())
    vmax = float(gdf_plot["annual_value"].max())

    if any(t in {"Polygon", "MultiPolygon"} for t in geom_types):
        gdf_plot.plot(
            column="annual_value",
            cmap=cmap,
            linewidth=0.05,
            edgecolor="#8a8a8a",
            ax=ax,
        )
    else:
        coords = np.array([[geom.x, geom.y] for geom in gdf_plot.geometry])
        sc = ax.scatter(
            coords[:, 0],
            coords[:, 1],
            c=gdf_plot["annual_value"],
            cmap=cmap,
            s=26,
            linewidths=0.2,
            edgecolors="#444444",
        )

    # boundary_gdf.boundary.plot(ax=ax, color="black", linewidth=0.4)

    bounds = boundary_gdf.total_bounds
    ax.set_xlim(bounds[0], bounds[2])
    ax.set_ylim(bounds[1], bounds[3])

    ax.set_axis_off()

    mappable = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin=vmin, vmax=vmax))
    mappable._A = []
    cbar = fig.colorbar(mappable, ax=ax, shrink=0.45)
    cbar.set_label(f"Annual electricity demand ({unit})")

    units = "meters"
    if crs_used == "unknown":
        # heuristic: large coordinate span likely meters
        if max(bounds[2] - bounds[0], bounds[3] - bounds[1]) < 5:
            units = "unknown"
        else:
            units = "meters"
    # Scale bar and north arrow removed per requirement

    fig.savefig(OUT_FILE, dpi=600, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", action="store_true", help="Generate the single energy map (default).")
    args = parser.parse_args()

    _set_style()

    nodes = find_nodes()
    energy = find_energy_data()
    annual_df, unit_rule, rule = compute_annual_energy(energy)

    # merge check
    node_ids = set(nodes.gdf[nodes.id_col].astype(str))
    annual_df = annual_df.rename(columns={annual_df.columns[0]: "node_id"})
    annual_df["node_id"] = annual_df["node_id"].astype(str)
    energy_ids = set(annual_df["node_id"])
    missing = sorted(node_ids - energy_ids)
    if missing:
        raise RuntimeError(f"Energy table missing node_id: {missing}")

    # unit conversion
    max_kwh = annual_df["annual_kWh"].max()
    if max_kwh >= 1e6:
        annual_df["annual_value"] = annual_df["annual_kWh"] / 1e6
        unit = "GWh"
    elif max_kwh >= 1e3:
        annual_df["annual_value"] = annual_df["annual_kWh"] / 1e3
        unit = "MWh"
    else:
        annual_df["annual_value"] = annual_df["annual_kWh"]
        unit = "kWh"

    boundary_info = _load_boundary(nodes)

    plot_energy_map(nodes, annual_df[["node_id", "annual_value"]], boundary_info, unit)

    print("Energy map generated:")
    print(f"  output: {OUT_FILE}")
    print(f"  nodes: {nodes.source} (id={nodes.id_col})")
    print(f"  energy: {energy.source} (id={energy.id_col}, load={rule}, rule={unit_rule})")
    if boundary_info is not None:
        print(f"  boundary: {boundary_info[1]}")
    else:
        print("  boundary: derived from nodes")


if __name__ == "__main__":
    main()
