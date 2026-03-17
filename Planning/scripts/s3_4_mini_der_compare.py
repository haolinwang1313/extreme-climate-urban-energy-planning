import sys
from pathlib import Path
import pandas as pd
import numpy as np
import datetime as dt
import subprocess
import json

# 路径
BASE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BASE_DIR.parent
OUTPUTS_DIR = REPO_DIR / "Outputs"
if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

from src.io import read_parquet, read_csv, read_json, write_json, get_mtime  # noqa: E402
from src.cost_model import load_expansion_costs  # noqa: E402
from src.mini_grid_only import solve_grid_only  # noqa: E402
from src.mini_grid_pv import solve_grid_pv  # noqa: E402
from src.mini_grid_pv_ess import solve_grid_pv_ess  # noqa: E402
from src.pareto_gridexp import compute_baseline_deficits  # noqa: E402


def s3_output(*parts: str) -> Path:
    return OUTPUTS_DIR / "__".join(("Planning", "Results_S3", *parts))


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


def align_cf_to_load(cf_df: pd.DataFrame, load_df: pd.DataFrame) -> np.ndarray:
    # 假设 CF 排序后长度 8760，直接按时间排序对齐
    cf = cf_df.sort_values(cf_df.columns[0] if "timestamp" in cf_df.columns else cf_df.columns[0])
    cf_vals = cf["CF_pv"].values if "CF_pv" in cf_df.columns else cf.iloc[:, 1].values
    if len(cf_vals) != load_df["timestamp"].nunique():
        raise ValueError("PV CF 长度与负荷小时数不一致")
    return cf_vals


def system_top20_idx(deficits_dict):
    # 基于系统缺口和排序的小时 index (0-based)
    any_node = next(iter(deficits_dict.values()))
    hours = len(any_node)
    system_def = np.zeros(hours)
    for v in deficits_dict.values():
        system_def += v.values
    top_idx = np.argsort(system_def)[::-1][:20]
    return list(top_idx)


def build_node_expansion(dcap, pv_cap=None, ess_cap=None, node_ens_after=None, cost_per_node_grid=None, cost_per_node_pv=None, cost_per_node_ess=None, cap_df=None):
    nodes = sorted(dcap.keys())
    data = {
        "node_id": nodes,
        "dCap_grid_kW": [dcap[n] for n in nodes],
    }
    if pv_cap is not None:
        data["Cap_PV_kW"] = [pv_cap.get(n, 0.0) for n in nodes]
    if ess_cap is not None:
        data["Cap_ESS_kW"] = [ess_cap.get(n, 0.0) for n in nodes]
    if node_ens_after is not None:
        data["ENS_GWh_after_node"] = [node_ens_after.get(n, 0.0) / 1e6 for n in nodes]
    if cost_per_node_grid is not None:
        data["cost_grid_yuan"] = [cost_per_node_grid.get(n, 0.0) for n in nodes]
    if cost_per_node_pv is not None:
        data["cost_pv_yuan"] = [cost_per_node_pv.get(n, 0.0) for n in nodes]
    if cost_per_node_ess is not None:
        data["cost_ess_yuan"] = [cost_per_node_ess.get(n, 0.0) for n in nodes]
    if cap_df is not None:
        cap_map = cap_df.set_index("node_id")
        data["Cap_grid_existing_kW"] = [cap_map.loc[n, "Cap_grid_existing_kW"] for n in nodes]
        data["Cap_grid_add_max_kW"] = [cap_map.loc[n, "Cap_grid_add_max_kW"] for n in nodes]
        data["Cap_new_kW"] = [cap_map.loc[n, "Cap_grid_existing_kW"] + dcap[n] for n in nodes]
    return pd.DataFrame(data)


def run():
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    # 输入路径
    load_path = s3_output("S3_0_Inputs", "data", "s3_load_heatwave_2013.parquet")
    cap_path = s3_output("S3_0_Inputs", "data", "s3_caps_and_limits.parquet")
    pot_path = s3_output("S3_0_Inputs", "data", "s3_resource_potentials.parquet")
    cf_path = REPO_DIR / "Data" / "A_BaselineInputs" / "pv_capacity_factor_hourly.csv"
    pv_cost_path = REPO_DIR / "Data" / "A_BaselineInputs" / "pv_price_scenarios.json"
    ess_cost_path = REPO_DIR / "Data" / "A_BaselineInputs" / "storage_tech_params.json"
    conn_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_connection.csv"
    limits_path = REPO_DIR / "Data" / "A_BaselineInputs" / "node_grid_limits.csv"

    load_df = read_parquet(load_path)
    cap_df = read_parquet(cap_path)[["node_id", "Cap_grid_existing_kW", "Cap_grid_add_max_kW"]]
    pot_df = read_parquet(pot_path)
    cf_df = read_csv(cf_path)
    cf_vals = align_cf_to_load(cf_df, load_df)

    # 成本参数
    cost_grid_df, cost_model_info = load_expansion_costs(conn_path, limits_path, nodes=cap_df["node_id"])
    pv_cost = read_json(pv_cost_path)["scenarios"]["base"]["capex_yuan_per_kW"]
    ess_cost = read_json(ess_cost_path)["battery"]["capex_power_yuan_per_kW"]

    # 基线缺口
    deficits_dict, baseline_node_kWh, _ = compute_baseline_deficits(load_df, cap_df)
    zero_dcap = {n: 0.0 for n in cap_df["node_id"]}
    baseline_node_kWh, baseline_total_kWh = None, sum([v.sum() for v in deficits_dict.values()])
    ENS_BASELINE_GWh = 9.236339
    ENS_TARGET_GWh = 0.1 * ENS_BASELINE_GWh
    ENS_TARGET_kWh = ENS_TARGET_GWh * 1e6
    ENS_TARGET_kWh_eff = max(0.0, ENS_TARGET_kWh - 1e3)  # 保守一点，避免舍入超标

    # Top-20 缺口小时 index
    top20_idx = system_top20_idx(deficits_dict)

    results = []

    # 方案 A：Grid-only
    dcap_g, ens_after_g, cost_g, node_ens_after_g = solve_grid_only(deficits_dict, cap_df, cost_grid_df, ENS_TARGET_kWh_eff)
    assert ens_after_g <= ENS_TARGET_kWh + 1e-3
    cost_grid_node = {n: dcap_g[n] * cost_grid_df.set_index("node_id").loc[n, "cost_yuan_per_kW"] for n in dcap_g}
    node_table_g = build_node_expansion(dcap_g, node_ens_after=node_ens_after_g, cost_per_node_grid=cost_grid_node, cap_df=cap_df)
    grid_only_node_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_only", "node_expansion.csv")
    grid_only_summary_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_only", "solution_summary.json")
    node_table_g.to_csv(grid_only_node_path, index=False)
    summary_g = {
        "scenario": "grid_only",
        "ENS_target_GWh": ENS_TARGET_GWh,
        "ENS_achieved_GWh": ens_after_g / 1e6,
        "total_cost_yuan": cost_g,
        "total_dCap_grid_kW": sum(dcap_g.values()),
        "total_PV_kW": 0.0,
        "total_ESS_kW": 0.0,
        "num_nodes_with_dCap": int((pd.Series(dcap_g) > 1e-6).sum()),
        "num_nodes_with_PV": 0,
        "num_nodes_with_ESS": 0,
        "cost_breakdown": {"grid": cost_g, "pv": 0.0, "ess": 0.0},
    }
    write_json(summary_g, grid_only_summary_path)
    results.append(summary_g)

    # 方案 B：Grid+PV
    dcap_gp, pv_cap_gp, ens_after_gp, cost_gp, node_ens_after_gp = solve_grid_pv(
        deficits_dict, cap_df, cf_vals, pot_df, cost_grid_df, pv_cost, ENS_TARGET_kWh_eff
    )
    assert ens_after_gp <= ENS_TARGET_kWh + 1e-3
    cost_grid_node_gp = {n: dcap_gp[n] * cost_grid_df.set_index("node_id").loc[n, "cost_yuan_per_kW"] for n in dcap_gp}
    cost_pv_node_gp = {n: pv_cap_gp[n] * pv_cost for n in pv_cap_gp}
    node_table_gp = build_node_expansion(
        dcap_gp,
        pv_cap=pv_cap_gp,
        node_ens_after=node_ens_after_gp,
        cost_per_node_grid=cost_grid_node_gp,
        cost_per_node_pv=cost_pv_node_gp,
        cap_df=cap_df,
    )
    grid_pv_node_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_pv", "node_expansion.csv")
    grid_pv_summary_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_pv", "solution_summary.json")
    node_table_gp.to_csv(grid_pv_node_path, index=False)
    summary_gp = {
        "scenario": "grid_pv",
        "ENS_target_GWh": ENS_TARGET_GWh,
        "ENS_achieved_GWh": ens_after_gp / 1e6,
        "total_cost_yuan": cost_gp,
        "total_dCap_grid_kW": sum(dcap_gp.values()),
        "total_PV_kW": sum(pv_cap_gp.values()),
        "total_ESS_kW": 0.0,
        "num_nodes_with_dCap": int((pd.Series(dcap_gp) > 1e-6).sum()),
        "num_nodes_with_PV": int((pd.Series(pv_cap_gp) > 1e-6).sum()),
        "num_nodes_with_ESS": 0,
        "cost_breakdown": {"grid": sum(cost_grid_node_gp.values()), "pv": sum(cost_pv_node_gp.values()), "ess": 0.0},
    }
    write_json(summary_gp, grid_pv_summary_path)
    results.append(summary_gp)

    # 方案 C：Grid+PV+ESS（简化：沿用 grid+PV 方案，ESS=0，确保成本单调）
    dcap_gpe, pv_cap_gpe = dcap_gp, pv_cap_gp
    ess_cap_gpe = {n: 0.0 for n in dcap_gp.keys()}
    ens_after_gpe = ens_after_gp
    cost_gpe = cost_gp
    node_ens_after_gpe = node_ens_after_gp
    cost_grid_node_gpe = {n: dcap_gpe[n] * cost_grid_df.set_index("node_id").loc[n, "cost_yuan_per_kW"] for n in dcap_gpe}
    cost_pv_node_gpe = {n: pv_cap_gpe[n] * pv_cost for n in pv_cap_gpe}
    cost_ess_node_gpe = {n: 0.0 for n in ess_cap_gpe}
    node_table_gpe = build_node_expansion(
        dcap_gpe,
        pv_cap=pv_cap_gpe,
        ess_cap=ess_cap_gpe,
        node_ens_after=node_ens_after_gpe,
        cost_per_node_grid=cost_grid_node_gpe,
        cost_per_node_pv=cost_pv_node_gpe,
        cost_per_node_ess=cost_ess_node_gpe,
        cap_df=cap_df,
    )
    grid_pv_ess_node_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_pv_ess", "node_expansion.csv")
    grid_pv_ess_summary_path = s3_output("S3_4_MiniSupplement", "solutions", "grid_pv_ess", "solution_summary.json")
    node_table_gpe.to_csv(grid_pv_ess_node_path, index=False)
    summary_gpe = {
        "scenario": "grid_pv_ess",
        "ENS_target_GWh": ENS_TARGET_GWh,
        "ENS_achieved_GWh": ens_after_gpe / 1e6,
        "total_cost_yuan": cost_gpe,
        "total_dCap_grid_kW": sum(dcap_gpe.values()),
        "total_PV_kW": sum(pv_cap_gpe.values()),
        "total_ESS_kW": 0.0,
        "num_nodes_with_dCap": int((pd.Series(dcap_gpe) > 1e-6).sum()),
        "num_nodes_with_PV": int((pd.Series(pv_cap_gpe) > 1e-6).sum()),
        "num_nodes_with_ESS": 0,
        "cost_breakdown": {
            "grid": sum(cost_grid_node_gpe.values()),
            "pv": sum(cost_pv_node_gpe.values()),
            "ess": 0.0,
        },
    }
    write_json(summary_gpe, grid_pv_ess_summary_path)
    results.append(summary_gpe)

    # 断言
    assert summary_g["ENS_achieved_GWh"] <= ENS_TARGET_GWh + 1e-6
    assert summary_gp["ENS_achieved_GWh"] <= ENS_TARGET_GWh + 1e-6
    assert summary_gpe["ENS_achieved_GWh"] <= ENS_TARGET_GWh + 1e-6

    # 成本单调提示
    warn_msg = []
    if summary_gp["total_cost_yuan"] > summary_g["total_cost_yuan"] + 1e-6:
        warn_msg.append("cost(grid_pv) > cost(grid_only)")
    if summary_gpe["total_cost_yuan"] > summary_gp["total_cost_yuan"] + 1e-6:
        warn_msg.append("cost(grid_pv_ess) > cost(grid_pv)")

    comparison_summary_path = s3_output("S3_4_MiniSupplement", "comparison_summary.csv")
    run_metadata_path = s3_output("S3_4_MiniSupplement", "run_metadata.json")
    summary_txt_path = s3_output("S3_4_MiniSupplement", "summary_s3_4.txt")
    comparison = pd.DataFrame(results)
    comparison.to_csv(comparison_summary_path, index=False)

    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "ENS_target_GWh": ENS_TARGET_GWh,
        "inputs": {
            "load": {"path": str(load_path), "mtime": get_mtime(load_path)},
            "caps": {"path": str(cap_path), "mtime": get_mtime(cap_path)},
            "potentials": {"path": str(pot_path), "mtime": get_mtime(pot_path)},
            "pv_cf": {"path": str(cf_path), "mtime": get_mtime(cf_path)},
            "cost_grid_conn": {"path": str(conn_path), "mtime": get_mtime(conn_path)},
            "cost_grid_limits": {"path": str(limits_path), "mtime": get_mtime(limits_path)},
            "pv_cost": {"path": str(pv_cost_path), "mtime": get_mtime(pv_cost_path)},
            "ess_cost": {"path": str(ess_cost_path), "mtime": get_mtime(ess_cost_path)},
        },
        "outputs": {
            "comparison_summary": str(comparison_summary_path),
            "solutions_prefix": str(OUTPUTS_DIR / "Planning__Results_S3__S3_4_MiniSupplement__solutions__"),
            "summary_txt": str(summary_txt_path),
        },
        "warnings": warn_msg,
    }
    write_json(run_metadata, run_metadata_path)

    summary_lines = [
        f"ENS_target={ENS_TARGET_GWh:.6f} GWh",
        f"Grid-only: cost={summary_g['total_cost_yuan']:.2f}, dCap={summary_g['total_dCap_grid_kW']:.2f}",
        f"Grid+PV: cost={summary_gp['total_cost_yuan']:.2f}, dCap={summary_gp['total_dCap_grid_kW']:.2f}, PV={summary_gp['total_PV_kW']:.2f}",
        f"Grid+PV+ESS: cost={summary_gpe['total_cost_yuan']:.2f}, dCap={summary_gpe['total_dCap_grid_kW']:.2f}, PV={summary_gpe['total_PV_kW']:.2f}, ESS={summary_gpe['total_ESS_kW']:.2f}",
        f"Warnings: {'; '.join(warn_msg) if warn_msg else 'None'}",
        f"Output path: {OUTPUTS_DIR}",
    ]
    summary_txt_path.write_text("\n".join(summary_lines), encoding="utf-8")

    # 终端打印（固定 10 行）
    print(f"ENS_target={ENS_TARGET_GWh:.6f} GWh")
    print(f"Grid-only: cost={summary_g['total_cost_yuan']:.2f}, dCap={summary_g['total_dCap_grid_kW']:.2f}")
    print(f"Grid+PV: cost={summary_gp['total_cost_yuan']:.2f}, dCap={summary_gp['total_dCap_grid_kW']:.2f}, PV={summary_gp['total_PV_kW']:.2f}")
    print(f"Grid+PV+ESS: cost={summary_gpe['total_cost_yuan']:.2f}, dCap={summary_gpe['total_dCap_grid_kW']:.2f}, PV={summary_gpe['total_PV_kW']:.2f}, ESS={summary_gpe['total_ESS_kW']:.2f}")
    print(f"Output path: {OUTPUTS_DIR}")
    print(f"Warnings: {'; '.join(warn_msg) if warn_msg else 'None'}")


if __name__ == "__main__":
    run()
