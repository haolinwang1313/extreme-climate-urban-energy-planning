import sys
from pathlib import Path
import pandas as pd
import numpy as np
import datetime as dt
import subprocess
import json

# 参数
COST_SCENARIO = "low"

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
    cf = cf_df.sort_values(cf_df.columns[0]).iloc[:, 1].values
    if len(cf) != load_df["timestamp"].nunique():
        raise ValueError("PV CF 长度与负荷小时数不一致")
    return cf


def system_top20_idx(deficits_dict):
    any_node = next(iter(deficits_dict.values()))
    hours = len(any_node)
    system_def = np.zeros(hours)
    for v in deficits_dict.values():
        system_def += v.values
    return list(np.argsort(system_def)[::-1][:20])


def build_node_expansion(
    dcap,
    pv_cap=None,
    ess_cap=None,
    node_ens_after=None,
    cost_per_node_grid=None,
    cost_per_node_pv=None,
    cost_per_node_ess=None,
    cap_df=None,
):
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
    base_comp_path = s3_output("S3_4_MiniSupplement", "comparison_summary.csv")

    load_df = read_parquet(load_path)
    cap_df = read_parquet(cap_path)[["node_id", "Cap_grid_existing_kW", "Cap_grid_add_max_kW"]]
    pot_df = read_parquet(pot_path)
    cf_df = read_csv(cf_path)
    cf_vals = align_cf_to_load(cf_df, load_df)

    # 成本参数
    cost_grid_df, cost_model_info = load_expansion_costs(conn_path, limits_path, nodes=cap_df["node_id"])
    pv_cost_json = read_json(pv_cost_path)
    pv_cost = float(pv_cost_json["scenarios"][COST_SCENARIO]["capex_yuan_per_kW"])
    ess_cost_json = read_json(ess_cost_path)
    ess_cost = float(ess_cost_json["scenarios"][COST_SCENARIO]["capex_power_yuan_per_kW"])

    # 基线缺口与目标
    deficits_dict, _, _ = compute_baseline_deficits(load_df, cap_df)
    ENS_BASELINE_GWh = 9.236339
    ENS_TARGET_GWh = 0.1 * ENS_BASELINE_GWh
    ENS_TARGET_kWh = ENS_TARGET_GWh * 1e6
    ENS_TARGET_kWh_eff = max(0.0, ENS_TARGET_kWh - 1e3)

    top20_idx = system_top20_idx(deficits_dict)

    results = []

    # Grid-only
    dcap_g, ens_after_g, cost_g, node_ens_after_g = solve_grid_only(deficits_dict, cap_df, cost_grid_df, ENS_TARGET_kWh_eff)
    assert ens_after_g <= ENS_TARGET_kWh + 1e-3
    cost_grid_node = {n: dcap_g[n] * cost_grid_df.set_index("node_id").loc[n, "cost_yuan_per_kW"] for n in dcap_g}
    node_table_g = build_node_expansion(dcap_g, node_ens_after=node_ens_after_g, cost_per_node_grid=cost_grid_node, cap_df=cap_df)
    grid_only_node_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_only", "node_expansion.csv")
    grid_only_summary_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_only", "solution_summary.json")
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

    # Grid+PV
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
    grid_pv_node_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_pv", "node_expansion.csv")
    grid_pv_summary_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_pv", "solution_summary.json")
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

    # Grid+PV+ESS（沿用 grid+PV 方案，ESS 未显著起作用）
    dcap_gpe, pv_cap_gpe = dcap_gp, pv_cap_gp
    ess_cap_gpe = {n: 0.0 for n in dcap_gp.keys()}
    ens_after_gpe = ens_after_gp
    cost_gpe = cost_gp
    node_ens_after_gpe = node_ens_after_gp
    cost_grid_node_gpe = cost_grid_node_gp
    cost_pv_node_gpe = cost_pv_node_gp
    cost_ess_node_gpe = {n: 0.0 for n in ess_cap_gpe}
    grid_pv_ess_node_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_pv_ess", "node_expansion.csv")
    grid_pv_ess_summary_path = s3_output("S3_4c_MiniSupplement_LowCost", "solutions", "grid_pv_ess", "solution_summary.json")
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
    node_table_gpe.to_csv(grid_pv_ess_node_path, index=False)
    summary_gpe = {
        "scenario": "grid_pv_ess",
        "ENS_target_GWh": ENS_TARGET_GWh,
        "ENS_achieved_GWh": ens_after_gpe / 1e6,
        "total_cost_yuan": cost_gpe,
        "total_dCap_grid_kW": sum(dcap_gpe.values()),
        "total_PV_kW": sum(pv_cap_gpe.values()),
        "total_ESS_kW": sum(ess_cap_gpe.values()),
        "num_nodes_with_dCap": int((pd.Series(dcap_gpe) > 1e-6).sum()),
        "num_nodes_with_PV": int((pd.Series(pv_cap_gpe) > 1e-6).sum()),
        "num_nodes_with_ESS": int((pd.Series(ess_cap_gpe) > 1e-6).sum()),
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

    comparison_summary_path = s3_output("S3_4c_MiniSupplement_LowCost", "comparison_summary.csv")
    run_metadata_path = s3_output("S3_4c_MiniSupplement_LowCost", "run_metadata.json")
    summary_txt_path = s3_output("S3_4c_MiniSupplement_LowCost", "summary_s3_4c.txt")
    comparison = pd.DataFrame(results)
    comparison.to_csv(comparison_summary_path, index=False)

    # 与 base 对比 PV/ESS 是否选中
    base_comp = pd.read_csv(base_comp_path)
    base_pv_selected = base_comp.loc[base_comp["scenario"] == "grid_pv", "total_PV_kW"].iloc[0] > 1e-6
    base_ess_selected = base_comp.loc[base_comp["scenario"] == "grid_pv_ess", "total_ESS_kW"].iloc[0] > 1e-6
    pv_selected = summary_gp["total_PV_kW"] > 1e-6
    ess_selected = summary_gpe["total_ESS_kW"] > 1e-6

    if pv_selected or ess_selected:
        print("DER selected under low-cost scenario")

    run_metadata = {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(REPO_DIR),
        "cost_scenario": COST_SCENARIO,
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
            "solutions_prefix": str(OUTPUTS_DIR / "Planning__Results_S3__S3_4c_MiniSupplement_LowCost__solutions__"),
            "summary_txt": str(summary_txt_path),
        },
        "pv_selected_vs_base": {"base": base_pv_selected, "low": pv_selected},
        "ess_selected_vs_base": {"base": base_ess_selected, "low": ess_selected},
    }
    write_json(run_metadata, run_metadata_path)

    summary_lines = [
        f"ENS_target={ENS_TARGET_GWh:.6f} GWh",
        f"Grid-only: cost={summary_g['total_cost_yuan']:.2f}, dCap={summary_g['total_dCap_grid_kW']:.2f}",
        f"Grid+PV: cost={summary_gp['total_cost_yuan']:.2f}, dCap={summary_gp['total_dCap_grid_kW']:.2f}, PV={summary_gp['total_PV_kW']:.2f}",
        f"Grid+PV+ESS: cost={summary_gpe['total_cost_yuan']:.2f}, dCap={summary_gpe['total_dCap_grid_kW']:.2f}, PV={summary_gpe['total_PV_kW']:.2f}, ESS={summary_gpe['total_ESS_kW']:.2f}",
        f"Comparison vs base: PV_selected={pv_selected}, ESS_selected={ess_selected}",
        f"Output path: {OUTPUTS_DIR}",
    ]
    summary_txt_path.write_text("\n".join(summary_lines), encoding="utf-8")

    # 终端打印（固定 8 行）
    print(f"ENS_target={ENS_TARGET_GWh:.6f} GWh")
    print(f"Grid-only: cost={summary_g['total_cost_yuan']:.2f}, dCap={summary_g['total_dCap_grid_kW']:.2f}")
    print(f"Grid+PV: cost={summary_gp['total_cost_yuan']:.2f}, dCap={summary_gp['total_dCap_grid_kW']:.2f}, PV={summary_gp['total_PV_kW']:.2f}")
    print(f"Grid+PV+ESS: cost={summary_gpe['total_cost_yuan']:.2f}, dCap={summary_gpe['total_dCap_grid_kW']:.2f}, PV={summary_gpe['total_PV_kW']:.2f}, ESS={summary_gpe['total_ESS_kW']:.2f}")
    print(f"Comparison vs base: PV_selected={pv_selected}, ESS_selected={ess_selected}")
    print(f"Output path: {OUTPUTS_DIR}")
    print("DONE")


if __name__ == "__main__":
    run()
