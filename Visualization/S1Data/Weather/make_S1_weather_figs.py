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
    import xarray as xr
except Exception:
    xr = None

try:
    import geopandas as gpd
except Exception:
    gpd = None


ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent

HEAT_YEAR = 2013
COLD_YEAR = 2018

TEMP_COLS = {
    "t_max": ["t_max", "tmax", "tasmax", "tmax_c", "tmax_celsius"],
    "t_min": ["t_min", "tmin", "tasmin", "tmin_c", "tmin_celsius"],
    "t_mean": ["t_mean", "tmean", "tas", "tavg", "tavg_c", "tmean_c"],
}

DATE_COLS = ["date", "time", "timestamp", "datetime"]
LAT_COLS = ["lat", "latitude", "y"]
LON_COLS = ["lon", "longitude", "x"]


@dataclass
class GridData:
    tmax: "xr.DataArray"
    tmin: "xr.DataArray"
    tmean: "xr.DataArray"
    source: Path
    lat_name: str
    lon_name: str


@dataclass
class RegionDaily:
    df: pd.DataFrame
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
            "axes.spines.top": True,
            "axes.spines.right": True,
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


def _first_matching_column(columns: Iterable[str], candidates: List[str]) -> Optional[str]:
    cols_lower = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand in cols_lower:
            return cols_lower[cand]
    return None


def _normalize_temperature_unit(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convert Kelvin to Celsius when the detected temperature scale is Kelvin.
    For anomaly series (typically centered around 0), values are left unchanged.
    """
    df = df.copy()
    temp_cols = [c for c in ["t_max", "t_min", "t_mean"] if c in df.columns]
    if not temp_cols:
        return df

    values = np.concatenate([df[c].to_numpy(dtype=float) for c in temp_cols])
    finite_vals = values[np.isfinite(values)]
    if finite_vals.size == 0:
        return df

    # Daily air temperatures in Kelvin are usually around 260-320.
    if float(np.median(finite_vals)) > 150.0:
        for c in temp_cols:
            df[c] = df[c] - 273.15

    return df


def _normalize_daily_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    date_col = _first_matching_column(df.columns, DATE_COLS)
    if date_col is None:
        raise ValueError("No date column found for daily climate data.")
    df[date_col] = pd.to_datetime(df[date_col])
    df = df.rename(columns={date_col: "date"})

    for target, names in TEMP_COLS.items():
        col = _first_matching_column(df.columns, names)
        if col is not None:
            df = df.rename(columns={col: target})

    required = ["t_max", "t_min", "t_mean"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        # Try to derive t_mean
        if "t_mean" in missing and "t_max" in df.columns and "t_min" in df.columns:
            df["t_mean"] = (df["t_max"] + df["t_min"]) / 2.0
            missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Daily climate data missing columns: {missing}")

    out_df = df[["date", "t_max", "t_min", "t_mean"]].sort_values("date")
    out_df = _normalize_temperature_unit(out_df)
    return out_df


def _load_daily_climate(path: Path) -> RegionDaily:
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path)
    df = _normalize_daily_columns(df)
    return RegionDaily(df=df, source=path)


def find_region_daily() -> RegionDaily:
    candidates = []
    preferred = [
        ROOT / "Data" / "B_ResilienceScenarios" / "xinwu_daily_climate_without_wind.parquet",
        ROOT / "Data" / "B_ResilienceScenarios" / "xinwu_daily_climate.parquet",
    ]
    for p in preferred:
        if p.exists():
            candidates.append(p)

    if not candidates:
        candidates = _find_files(
            ["*daily*climate*.parquet", "*daily*climate*.csv"],
            skip_dirs=["Results_S2", "Results_S3"],
        )

    for path in candidates:
        try:
            return _load_daily_climate(path)
        except Exception:
            continue

    raise RuntimeError("No suitable daily climate file found under Paper06.")


def _select_var(ds: "xr.Dataset", names: List[str]) -> Optional[str]:
    for name in names:
        if name in ds.data_vars:
            return name
    return None


def _discover_grid_netcdf() -> Optional[Path]:
    files = _find_files(["*.nc", "*.nc4", "*.netcdf"], skip_dirs=["Results_S2", "Results_S3"])
    return files[0] if files else None


def _load_grid_netcdf(path: Path) -> GridData:
    if xr is None:
        raise RuntimeError("xarray is required to read NetCDF grid climate data.")

    ds = xr.open_dataset(path)
    tmax_name = _select_var(ds, ["tmax", "tasmax", "TMAX", "t_max", "tmax_c"])
    tmin_name = _select_var(ds, ["tmin", "tasmin", "TMIN", "t_min", "tmin_c"])
    tmean_name = _select_var(ds, ["tmean", "tas", "T2M", "t_mean", "tavg"])

    if tmax_name is None or tmin_name is None:
        raise RuntimeError("Grid climate NetCDF missing tmax/tmin variables.")

    tmax = ds[tmax_name]
    tmin = ds[tmin_name]
    if tmean_name is None:
        tmean = (tmax + tmin) / 2.0
    else:
        tmean = ds[tmean_name]

    lat_name = "lat" if "lat" in ds.coords else ("latitude" if "latitude" in ds.coords else None)
    lon_name = "lon" if "lon" in ds.coords else ("longitude" if "longitude" in ds.coords else None)
    if lat_name is None or lon_name is None:
        # try x/y
        lat_name = "y" if "y" in ds.coords else None
        lon_name = "x" if "x" in ds.coords else None

    if lat_name is None or lon_name is None:
        raise RuntimeError("Grid climate NetCDF missing lat/lon or x/y coordinates.")

    return GridData(tmax=tmax, tmin=tmin, tmean=tmean, source=path, lat_name=lat_name, lon_name=lon_name)


def _discover_grid_table() -> Optional[Path]:
    files = _find_files(["*.parquet", "*.csv"], skip_dirs=["Results_S2", "Results_S3"])
    for path in files:
        try:
            if path.suffix == ".parquet":
                import pyarrow.parquet as pq

                cols = [c.lower() for c in pq.read_schema(path).names]
            else:
                cols = [c.lower() for c in pd.read_csv(path, nrows=0).columns]
        except Exception:
            continue
        if any(c in cols for c in LAT_COLS) and any(c in cols for c in LON_COLS):
            if any(c in cols for c in ["tmax", "t_max", "tasmax", "tmin", "t_min", "tasmin", "tmean", "t_mean", "tas"]):
                return path
    return None


def _load_grid_table(path: Path) -> GridData:
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path)

    lat_col = _first_matching_column(df.columns, LAT_COLS)
    lon_col = _first_matching_column(df.columns, LON_COLS)
    date_col = _first_matching_column(df.columns, DATE_COLS)
    if lat_col is None or lon_col is None or date_col is None:
        raise RuntimeError("Grid climate table missing lat/lon/date columns.")

    df[date_col] = pd.to_datetime(df[date_col])
    df = df.rename(columns={lat_col: "lat", lon_col: "lon", date_col: "date"})

    for target, names in TEMP_COLS.items():
        col = _first_matching_column(df.columns, names)
        if col is not None:
            df = df.rename(columns={col: target})

    if "t_max" not in df.columns or "t_min" not in df.columns:
        raise RuntimeError("Grid climate table missing t_max/t_min columns.")
    if "t_mean" not in df.columns:
        df["t_mean"] = (df["t_max"] + df["t_min"]) / 2.0

    ds = df.set_index(["date", "lat", "lon"]).sort_index()
    tmax = ds["t_max"].to_xarray()
    tmin = ds["t_min"].to_xarray()
    tmean = ds["t_mean"].to_xarray()

    return GridData(tmax=tmax, tmin=tmin, tmean=tmean, source=path, lat_name="lat", lon_name="lon")


def find_grid_climate() -> Optional[GridData]:
    nc_path = _discover_grid_netcdf()
    if nc_path is not None:
        try:
            return _load_grid_netcdf(nc_path)
        except Exception:
            pass

    tbl_path = _discover_grid_table()
    if tbl_path is not None:
        try:
            return _load_grid_table(tbl_path)
        except Exception:
            pass

    return None


def region_daily_from_grid(grid: GridData) -> RegionDaily:
    tmax = grid.tmax
    tmin = grid.tmin
    tmean = grid.tmean

    for da in [tmax, tmin, tmean]:
        if "time" not in da.dims:
            raise RuntimeError("Grid climate data missing time dimension.")

    tmax_ts = tmax.mean(dim=[grid.lat_name, grid.lon_name])
    tmin_ts = tmin.mean(dim=[grid.lat_name, grid.lon_name])
    tmean_ts = tmean.mean(dim=[grid.lat_name, grid.lon_name])

    dates = pd.to_datetime(tmax_ts["time"].values)
    df = pd.DataFrame(
        {
            "date": dates,
            "t_max": tmax_ts.values,
            "t_min": tmin_ts.values,
            "t_mean": tmean_ts.values,
        }
    ).sort_values("date")
    df = _normalize_temperature_unit(df)

    return RegionDaily(df=df, source=grid.source)


def _compute_thresholds(df: pd.DataFrame) -> Dict[str, float]:
    return {
        "t_mean_p95": float(df["t_mean"].quantile(0.95)),
        "t_mean_p05": float(df["t_mean"].quantile(0.05)),
        "t_max_p95": float(df["t_max"].quantile(0.95)),
        "t_min_p05": float(df["t_min"].quantile(0.05)),
    }


def _contiguous_segments(dates: pd.Series, mask: pd.Series) -> List[Tuple[pd.Timestamp, pd.Timestamp]]:
    segments = []
    start = None
    for idx, flag in enumerate(mask.values):
        if flag and start is None:
            start = dates.iloc[idx]
        elif (not flag) and start is not None:
            end = dates.iloc[idx - 1]
            segments.append((start, end))
            start = None
    if start is not None:
        segments.append((start, dates.iloc[-1]))
    return segments


def _select_longest_segment(segments: List[Tuple[pd.Timestamp, pd.Timestamp]]) -> Tuple[pd.Timestamp, pd.Timestamp]:
    if not segments:
        raise RuntimeError("No extreme segments found to define event window.")
    return max(segments, key=lambda s: (s[1] - s[0]).days)


def _year_df(df: pd.DataFrame, year: int) -> pd.DataFrame:
    return df[df["date"].dt.year == year].copy()


def plot_meteo_distributions(df: pd.DataFrame, thresholds: Dict[str, float], out_path: Path) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(7.2, 7.2), constrained_layout=True)

    bins = 40
    axes[0].hist(df["t_max"].values, bins=bins, density=True, color="#d84c4c", alpha=0.85)
    axes[0].axvline(thresholds["t_max_p95"], color="#8b0000", linestyle="--", linewidth=1.4, label="95% (heat)")
    axes[0].set_xlabel("Tmax (degC)")
    axes[0].set_ylabel("Density")
    axes[0].legend(loc="upper left", frameon=True)

    axes[1].hist(df["t_mean"].values, bins=bins, density=True, color="#f08a24", alpha=0.85)
    axes[1].axvline(thresholds["t_mean_p95"], color="#8b0000", linestyle="--", linewidth=1.2, label="95% (heat)")
    axes[1].axvline(thresholds["t_mean_p05"], color="#1f4e8c", linestyle="--", linewidth=1.2, label="5% (cold)")
    axes[1].set_xlabel("Tmean (degC)")
    axes[1].set_ylabel("Density")
    axes[1].legend(loc="upper left", frameon=True)

    axes[2].hist(df["t_min"].values, bins=bins, density=True, color="#3a7bd5", alpha=0.85)
    axes[2].axvline(thresholds["t_min_p05"], color="#1f4e8c", linestyle="--", linewidth=1.4, label="5% (cold)")
    axes[2].set_xlabel("Tmin (degC)")
    axes[2].set_ylabel("Density")
    axes[2].legend(loc="upper left", frameon=True)

    fig.savefig(out_path, dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_detection_years(df: pd.DataFrame, thresholds: Dict[str, float], out_path: Path) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8.2, 6.0), constrained_layout=True)

    heat_df = _year_df(df, HEAT_YEAR)
    cold_df = _year_df(df, COLD_YEAR)

    axes[0].plot(heat_df["date"], heat_df["t_mean"], color="#d84c4c", linewidth=1.0)
    axes[0].axhline(thresholds["t_mean_p95"], color="black", linestyle="--", linewidth=1.2)
    axes[0].set_title(f"heatwave detection {HEAT_YEAR}")
    axes[0].set_ylabel("Tmean (degC)")

    axes[1].plot(cold_df["date"], cold_df["t_mean"], color="#3a7bd5", linewidth=1.0)
    axes[1].axhline(thresholds["t_mean_p05"], color="black", linestyle="--", linewidth=1.2)
    axes[1].set_title(f"coldspell detection {COLD_YEAR}")
    axes[1].set_ylabel("Tmean (degC)")

    for ax in axes:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))

    fig.savefig(out_path, dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_event_window_timeseries(df: pd.DataFrame, thresholds: Dict[str, float], out_path: Path) -> Dict[str, Tuple[pd.Timestamp, pd.Timestamp]]:
    fig, axes = plt.subplots(2, 1, figsize=(8.2, 6.0), constrained_layout=True)

    heat_df = _year_df(df, HEAT_YEAR)
    cold_df = _year_df(df, COLD_YEAR)

    heat_mask = heat_df["t_max"] >= thresholds["t_max_p95"]
    cold_mask = cold_df["t_min"] <= thresholds["t_min_p05"]

    heat_segments = _contiguous_segments(heat_df["date"], heat_mask)
    cold_segments = _contiguous_segments(cold_df["date"], cold_mask)

    heat_window = _select_longest_segment(heat_segments)
    cold_window = _select_longest_segment(cold_segments)

    def _plot_panel(ax, df_year, value_col, thr, segments, window, color, title):
        context = pd.Timedelta(days=7)
        start = window[0] - context
        end = window[1] + context
        plot_df = df_year[(df_year["date"] >= start) & (df_year["date"] <= end)].copy()

        ax.plot(plot_df["date"], plot_df[value_col], color=color, linewidth=1.0)
        ax.axhline(thr, color="black", linestyle="--", linewidth=1.2)

        for seg in segments:
            seg_start = max(seg[0], start)
            seg_end = min(seg[1], end)
            if seg_start <= seg_end:
                ax.axvspan(seg_start, seg_end, color=color, alpha=0.18, linewidth=0)

        ax.axvspan(window[0], window[1], color=color, alpha=0.30, linewidth=0)
        ax.set_title(title)
        label = "Tmax" if value_col == "t_max" else "Tmin"
        ax.set_ylabel(f"{label} (degC)")
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=3))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))

    _plot_panel(
        axes[0],
        heat_df,
        "t_max",
        thresholds["t_max_p95"],
        heat_segments,
        heat_window,
        "#d84c4c",
        f"Heatwave event window ({HEAT_YEAR})",
    )
    _plot_panel(
        axes[1],
        cold_df,
        "t_min",
        thresholds["t_min_p05"],
        cold_segments,
        cold_window,
        "#3a7bd5",
        f"Coldspell event window ({COLD_YEAR})",
    )

    fig.savefig(out_path, dpi=600, bbox_inches="tight")
    plt.close(fig)

    return {"heat": heat_window, "cold": cold_window}


def _select_time_window(da: "xr.DataArray", window: Tuple[pd.Timestamp, pd.Timestamp]) -> "xr.DataArray":
    dates = pd.date_range(window[0], window[1], freq="D")
    times = pd.to_datetime(da["time"].values)
    mask = np.isin(times.normalize(), dates.normalize())
    if not mask.any():
        raise RuntimeError("No matching dates in grid data for event window.")
    return da.isel(time=np.where(mask)[0])


def _load_boundary() -> Optional[Tuple["gpd.GeoDataFrame", str]]:
    if gpd is None:
        return None
    candidates = _find_files(["*.gpkg", "*.shp"], skip_dirs=["Results_S2", "Results_S3"])
    for p in candidates:
        name = p.name.lower()
        if "xinwu" in name or "boundary" in name or "grid" in name:
            try:
                gdf = gpd.read_file(p)
                if not gdf.empty:
                    return gdf, str(gdf.crs) if gdf.crs else ""
            except Exception:
                continue
    return None


def plot_event_window_spatial(grid: GridData, windows: Dict[str, Tuple[pd.Timestamp, pd.Timestamp]], out_path: Path) -> None:
    heat_window = windows["heat"]
    cold_window = windows["cold"]

    heat_da = _select_time_window(grid.tmax, heat_window).mean(dim="time")
    cold_da = _select_time_window(grid.tmin, cold_window).mean(dim="time")

    lat = heat_da[grid.lat_name].values
    lon = heat_da[grid.lon_name].values

    if lat.ndim == 1 and lon.ndim == 1:
        lon2d, lat2d = np.meshgrid(lon, lat)
        heat_vals = heat_da.values
        cold_vals = cold_da.values
    else:
        lon2d, lat2d = lon, lat
        heat_vals = heat_da.values
        cold_vals = cold_da.values

    fig, axes = plt.subplots(1, 2, figsize=(9.2, 4.2), constrained_layout=True)

    h = axes[0].pcolormesh(lon2d, lat2d, heat_vals, shading="auto", cmap="Reds")
    axes[0].set_title("Heatwave window mean Tmax")
    axes[0].set_xlabel("Lon")
    axes[0].set_ylabel("Lat")
    cbar_h = fig.colorbar(h, ax=axes[0], shrink=0.85)
    cbar_h.set_label("Tmax (degC)")

    c = axes[1].pcolormesh(lon2d, lat2d, cold_vals, shading="auto", cmap="Blues")
    axes[1].set_title("Coldspell window mean Tmin")
    axes[1].set_xlabel("Lon")
    axes[1].set_ylabel("Lat")
    cbar_c = fig.colorbar(c, ax=axes[1], shrink=0.85)
    cbar_c.set_label("Tmin (degC)")

    boundary = _load_boundary()
    if boundary is not None:
        gdf, _ = boundary
        if gdf.crs is not None and grid.lat_name in ["lat", "latitude"]:
            gdf = gdf.to_crs("EPSG:4326")
        gdf.boundary.plot(ax=axes[0], color="black", linewidth=0.6)
        gdf.boundary.plot(ax=axes[1], color="black", linewidth=0.6)
        bounds = gdf.total_bounds
        axes[0].set_xlim(bounds[0], bounds[2])
        axes[0].set_ylim(bounds[1], bounds[3])
        axes[1].set_xlim(bounds[0], bounds[2])
        axes[1].set_ylim(bounds[1], bounds[3])

    fig.savefig(out_path, dpi=600, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--only",
        choices=["Fig_S1_2", "Fig_S1_3", "Fig_S1_4", "Fig_S1_5", "all"],
        default="all",
        help="Generate only one figure (default: all).",
    )
    parser.add_argument(
        "--daily-path",
        default="",
        help="Optional explicit daily climate parquet/csv path.",
    )
    parser.add_argument(
        "--output-suffix",
        default="",
        help="Append suffix to output filenames, e.g. 'absolute'.",
    )
    args = parser.parse_args()

    _set_style()
    grid = None
    if args.daily_path:
        daily_path = Path(args.daily_path)
        if not daily_path.is_file():
            raise FileNotFoundError(f"Daily climate file not found: {daily_path}")
        region_daily = _load_daily_climate(daily_path)
        daily_source = str(daily_path)
    else:
        grid = find_grid_climate()
        if grid is not None:
            region_daily = region_daily_from_grid(grid)
            daily_source = str(grid.source)
        else:
            region_daily = find_region_daily()
            daily_source = str(region_daily.source)

    df = region_daily.df
    thresholds = _compute_thresholds(df)

    outputs = []

    suffix = args.output_suffix.strip().strip("_")

    def out_file(base_name: str) -> Path:
        p = Path(base_name)
        if not suffix:
            return OUT_DIR / p.name
        return OUT_DIR / f"{p.stem}_{suffix}{p.suffix}"

    if args.only in ["all", "Fig_S1_2"]:
        out_path = out_file("Fig_S1_2_meteo_distributions.png")
        plot_meteo_distributions(df, thresholds, out_path)
        outputs.append((out_path, daily_source))

    if args.only in ["all", "Fig_S1_3"]:
        out_path = out_file("Fig_S1_3_extreme_detection_years.png")
        plot_detection_years(df, thresholds, out_path)
        outputs.append((out_path, daily_source))

    windows = None
    if args.only in ["all", "Fig_S1_4"]:
        out_path = out_file("Fig_S1_4_event_window_timeseries.png")
        windows = plot_event_window_timeseries(df, thresholds, out_path)
        outputs.append((out_path, daily_source))

    if args.only in ["all", "Fig_S1_5"]:
        if grid is None:
            raise RuntimeError(
                "No gridded climate data found for spatial figure. "
                "Place Zenodo 4km grid data under Paper06 and rerun."
            )
        if windows is None:
            windows = plot_event_window_timeseries(df, thresholds, OUT_DIR / "_tmp_event_window.png")
            (OUT_DIR / "_tmp_event_window.png").unlink(missing_ok=True)
        out_path = out_file("Fig_S1_5_event_window_spatial_consistency.png")
        plot_event_window_spatial(grid, windows, out_path)
        outputs.append((out_path, str(grid.source)))

    for out_path, src in outputs:
        print(f"Wrote {out_path} (input: {src})")


if __name__ == "__main__":
    main()
