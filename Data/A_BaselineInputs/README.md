# DataForP06 内容说明

本文件夹汇总了无锡新吴区项目的核心输入/结果，便于后续研究与移植使用。原始大文件未删除，以下均为副本。

## 节点与空间基础
- `xinwu_grid_250m.gpkg`：250m 网格矢量数据（grid250_id, geometry）。
- `planning_nodes.gpkg`：k100 规划节点矢量及属性（land_use_main_class, E_annual 等）。
- `grid_features.parquet`：每个网格的特征（E_annual 等）。
- `grid250_to_node.csv`：网格→节点映射（grid250_id, node_id）。
- `node_summary.csv`：节点汇总指标（E_annual, total_floor_area, component_count, land_use_main_class 等）。

## 节点时序/权重
- `xinwu_nodes_energy_hourly.parquet`：k100 节点逐时负荷（8760h × 100），单位 kW。
- `weights_k100_typical.csv/json`：典型日权重文件，用于压缩时序。

## 节点上限/潜力
- `k100_node_pv_potential.csv`：节点 PV 最大可装机（pv_potential_kwp）。
- `node_wind_potential.csv`：节点风电最大可装机（wind_cap_max_kW），可装节点 53/100。
- `node_grid_connection.csv`：节点电网接口容量（grid_max_kW）。
- `node_grid_limits.csv`：处理后接口上限表，含 Cap_grid_base_MW、Cap_grid_add_max_MW、grid_connection_cost_yuan_per_kW。
- `node_battery_limits.csv`：基于节点峰值负荷生成的储能上限，Cap_batP_max_MW = P_peak，Cap_batE_max_MWh = 3×P_peak。

## 成本与电价参数
- `pv_price_scenarios.json`：PV 成本（low/base/high），capex/OM/寿命。
- `storage_tech_params.json`：储能功率/能量成本，效率，寿命（low/base/high）。
- `wind_tech_params.json`：风电成本，OM，寿命（low/base/high）。
- `price_settings.json`：电价 multipliers（valley/flat/peak）与季节划分。
- `grid_price_hourly.csv`：逐时电价序列（按 TOU 生成，CNY/kWh）。

## 优化结果概要
- `summary_all_scenarios_new.csv`：各情景/各 cap 汇总（容量、购电、弃电、CO2、成本）。
- `pyomo_baseline_cap0.14.json`：基线 cap=0.14 的完整求解输出，含 dispatch_timeseries。

## 备注
- 此处仅保留精简版数据；原始逐时大文件（建筑/网格级）已在上层目录另行存放，未随本目录复制。
- 如果需要极端事件或更多情景的 dispatch 数据，请从 `Step3Formulation/outputs/*_new` 拷贝对应 JSON。***
