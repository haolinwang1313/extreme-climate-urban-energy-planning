#!/usr/bin/env python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
DATA_DIR = OUT_DIR / "Data"
INPUT_REL = Path("Planning/Results_S3/S3_3_Pareto_GridExp/pareto_curve.csv")

FONT_FAMILY = "DejaVu Serif"


@dataclass
class ParetoData:
    df: pd.DataFrame
    ens_col: str
    order_col: str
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


def load_pareto_curve() -> ParetoData:
    path = ROOT / INPUT_REL
    if not path.exists():
        raise RuntimeError(f"Input pareto curve not found: {path}")
    df = pd.read_csv(path)
    if "total_cost_yuan" not in df.columns:
        raise RuntimeError("pareto_curve.csv missing total_cost_yuan")

    ens_col = "ENS_achieved_GWh" if "ENS_achieved_GWh" in df.columns else "ENS_target_GWh"
    if ens_col not in df.columns:
        raise RuntimeError("pareto_curve.csv missing ENS_achieved_GWh/ENS_target_GWh")

    df = df.copy()
    df["total_cost_yuan"] = pd.to_numeric(df["total_cost_yuan"], errors="coerce")
    df[ens_col] = pd.to_numeric(df[ens_col], errors="coerce")

    if "ENS_target_GWh" not in df.columns:
        df["ENS_target_GWh"] = df[ens_col]
    if "ENS_achieved_GWh" not in df.columns:
        df["ENS_achieved_GWh"] = df["ENS_target_GWh"]

    df = df.dropna(subset=["total_cost_yuan", "ENS_achieved_GWh"])

    order_col = "ENS_target_GWh" if "ENS_target_GWh" in df.columns else ens_col
    df = df.sort_values(order_col, ascending=False).reset_index(drop=True)

    if "eps_id" in df.columns:
        df["eps_id"] = df["eps_id"].astype(str)
    else:
        df["eps_id"] = [f"eps_{i:02d}" for i in range(len(df))]

    df["total_cost_billion_cny"] = df["total_cost_yuan"] / 1e9
    return ParetoData(df=df, ens_col=ens_col, order_col=order_col, source=path)


def build_clean_csv(pareto: ParetoData) -> pd.DataFrame:
    df = pareto.df.copy()
    return df[
        [
            "eps_id",
            "ENS_target_GWh",
            "ENS_achieved_GWh",
            "total_cost_yuan",
            "total_cost_billion_cny",
        ]
    ]


def build_marginal_cost(df: pd.DataFrame) -> pd.DataFrame:
    ens = df["ENS_achieved_GWh"].to_numpy()
    cost_b = df["total_cost_billion_cny"].to_numpy()
    if len(ens) < 2:
        raise RuntimeError("Not enough points for marginal cost curve.")

    delta_ens = ens[1:] - ens[:-1]
    delta_cost_b = cost_b[1:] - cost_b[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        mac = (delta_cost_b * 1000.0) / (-delta_ens)
        mac[~np.isfinite(mac)] = np.nan
        mac[(-delta_ens) <= 0] = np.nan

    ens_mid = (ens[1:] + ens[:-1]) / 2.0
    out = pd.DataFrame(
        {
            "k": np.arange(1, len(ens)),
            "ENS_mid_GWh": ens_mid,
            "delta_ENS_GWh": delta_ens,
            "delta_cost_billion_cny": delta_cost_b,
            "MAC_million_cny_per_GWh": mac,
        }
    )
    return out


def _normalize(values: np.ndarray) -> np.ndarray:
    vmin = np.min(values)
    vmax = np.max(values)
    if np.isclose(vmax, vmin):
        return np.zeros_like(values)
    return (values - vmin) / (vmax - vmin)


def compute_knee(df: pd.DataFrame) -> Tuple[int, pd.DataFrame]:
    ens = df["ENS_achieved_GWh"].to_numpy()
    cost = df["total_cost_billion_cny"].to_numpy()

    ens_norm = _normalize(ens)
    cost_norm = _normalize(cost)

    idx_cost_min = int(np.argmin(cost))
    idx_ens_min = int(np.argmin(ens))
    ax, ay = ens_norm[idx_cost_min], cost_norm[idx_cost_min]
    bx, by = ens_norm[idx_ens_min], cost_norm[idx_ens_min]

    if np.isclose(ax, bx) and np.isclose(ay, by):
        distances = np.zeros_like(ens_norm)
    else:
        distances = np.abs((by - ay) * ens_norm - (bx - ax) * cost_norm + bx * ay - by * ax) / np.hypot(
            by - ay, bx - ax
        )
    knee_idx = int(np.nanargmax(distances))

    knee_df = pd.DataFrame(
        [
            {
                "knee_eps_id": df.loc[knee_idx, "eps_id"],
                "ENS_achieved_GWh": df.loc[knee_idx, "ENS_achieved_GWh"],
                "total_cost_billion_cny": df.loc[knee_idx, "total_cost_billion_cny"],
            }
        ]
    )
    return knee_idx, knee_df


def plot_pareto(df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(1, 1, figsize=(6.5, 4.2))
    ax.plot(
        df["ENS_achieved_GWh"],
        df["total_cost_billion_cny"],
        marker="o",
        linewidth=1.2,
        color="#2f5d8a",
    )
    ax.set_xlabel("ENS achieved (GWh)")
    ax.set_ylabel("Total cost (billion CNY)")
    ax.set_title("Pareto frontier (epsilon-constraint)")
    ax.grid(alpha=0.2, linewidth=0.4)

    idx_cost_min = int(df["total_cost_billion_cny"].idxmin())
    idx_ens_min = int(df["ENS_achieved_GWh"].idxmin())
    ax.scatter(
        df.loc[idx_cost_min, "ENS_achieved_GWh"],
        df.loc[idx_cost_min, "total_cost_billion_cny"],
        color="#1f77b4",
        s=40,
        zorder=3,
    )
    ax.scatter(
        df.loc[idx_ens_min, "ENS_achieved_GWh"],
        df.loc[idx_ens_min, "total_cost_billion_cny"],
        color="#d62728",
        s=40,
        zorder=3,
    )
    ax.annotate(
        "Min cost",
        (df.loc[idx_cost_min, "ENS_achieved_GWh"], df.loc[idx_cost_min, "total_cost_billion_cny"]),
        xytext=(6, -6),
        textcoords="offset points",
    )
    ax.annotate(
        "Min ENS",
        (df.loc[idx_ens_min, "ENS_achieved_GWh"], df.loc[idx_ens_min, "total_cost_billion_cny"]),
        xytext=(6, -6),
        textcoords="offset points",
    )

    fig.savefig(OUT_DIR / "Fig_S4_1_pareto_cost_vs_ENS.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_marginal_cost(mc_df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(1, 1, figsize=(6.5, 4.2))
    ax.plot(
        mc_df["ENS_mid_GWh"],
        mc_df["MAC_million_cny_per_GWh"],
        marker="o",
        linewidth=1.2,
        color="#c23b3b",
    )
    ax.set_xlabel("ENS mid-point (GWh)")
    ax.set_ylabel("MAC (million CNY per GWh)")
    ax.set_title("Incremental cost curve")
    ax.grid(alpha=0.2, linewidth=0.4)
    fig.savefig(OUT_DIR / "Fig_S4_2_incremental_cost_curve.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def plot_knee(df: pd.DataFrame, knee_idx: int) -> None:
    fig, ax = plt.subplots(1, 1, figsize=(6.5, 4.2))
    ax.plot(
        df["ENS_achieved_GWh"],
        df["total_cost_billion_cny"],
        marker="o",
        linewidth=1.2,
        color="#2f5d8a",
    )
    ax.scatter(
        df.loc[knee_idx, "ENS_achieved_GWh"],
        df.loc[knee_idx, "total_cost_billion_cny"],
        color="#f59e0b",
        edgecolor="#111111",
        s=60,
        zorder=4,
    )
    ax.set_xlabel("ENS achieved (GWh)")
    ax.set_ylabel("Total cost (billion CNY)")
    ax.set_title("Knee point on Pareto frontier")
    ax.grid(alpha=0.2, linewidth=0.4)

    ens_val = df.loc[knee_idx, "ENS_achieved_GWh"]
    cost_val = df.loc[knee_idx, "total_cost_billion_cny"]
    ax.annotate(
        f"Knee: ENS={ens_val:.2f} GWh, Cost={cost_val:.2f} B CNY",
        (ens_val, cost_val),
        xytext=(8, 8),
        textcoords="offset points",
    )

    fig.savefig(OUT_DIR / "Fig_S4_3_pareto_knee_point.png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _set_style()

    pareto = load_pareto_curve()
    clean_df = build_clean_csv(pareto)
    mc_df = build_marginal_cost(pareto.df)
    knee_idx, knee_df = compute_knee(pareto.df)

    clean_df.to_csv(DATA_DIR / "S4_pareto_curve_clean.csv", index=False)
    mc_df.to_csv(DATA_DIR / "S4_pareto_marginal_cost.csv", index=False)
    knee_df.to_csv(DATA_DIR / "S4_pareto_knee_point.csv", index=False)

    manifest = pd.DataFrame(
        [
            {
                "item": "pareto_curve",
                "filepath": str(pareto.source),
                "key_columns": "ENS_target_GWh,ENS_achieved_GWh,total_cost_yuan",
                "notes": "epsilon-constraint scan results (heatwave only)",
            }
        ]
    )
    manifest.to_csv(DATA_DIR / "S4_inputs_manifest.csv", index=False)

    plot_pareto(pareto.df)
    plot_marginal_cost(mc_df)
    plot_knee(pareto.df, knee_idx)

    print("S4 cost-ENS outputs generated:")
    print(f"  input: {pareto.source}")
    print(f"  figs: {OUT_DIR}")
    print(f"  data: {DATA_DIR}")


if __name__ == "__main__":
    main()
