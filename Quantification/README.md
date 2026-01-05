# S2 Quantification（ENS 计算与聚合）

本目录负责在不改变任何容量、不引入规划和成本的前提下，对极端高温与严寒情景逐节点逐小时计算 ENS，并输出标准汇总结果。

## 输入数据（相对仓库根路径）
- `Data/C_HourlyClimate/scenario_load_heatwave_2013.parquet`（字段：timestamp, node_id, P_total_s_kW）
- `Data/C_HourlyClimate/scenario_load_coldspell_2018.parquet`（字段同上）
- `Data/A_BaselineInputs/node_grid_connection.csv`（使用字段 `P_grid_existing_kW` 作为现有接口容量，单位 kW）

## 输出数据
- `Quantification/Results_S2/ens_hourly_heatwave_2013.parquet`
- `Quantification/Results_S2/ens_hourly_coldspell_2018.parquet`
- `Quantification/Results_S2/ens_summary_heatwave_2013.csv`
- `Quantification/Results_S2/ens_summary_coldspell_2018.csv`
- `Quantification/Results_S2/run_metadata.json`（运行元数据：commit、时间、输入路径与修改时间、容量字段名）

## 一键复现命令
在 `Quantification/` 目录下执行：
```
python scripts/s2_compute_ens.py
```

## 字段与口径说明
- `P_total_s_kW`：情景逐小时总负荷（kW）
- `Cap_base_kW`：节点现有接口容量（kW）
- `ENS_kW`：逐节点逐小时缺供电（kW），计算式 `max(0, P_total_s_kW - Cap_base_kW)`
- 汇总口径：`ENS_total_kWh = sum(ENS_kW)`（1h 分辨率），`ENS_total_GWh = ENS_total_kWh / 1e6`

## S2-3 Scenario Comparison (No Visualization)
- 输入：`Results_S2/ens_hourly_heatwave_2013.parquet`、`Results_S2/ens_hourly_coldspell_2018.parquet`（只读原子 ENS）；summary CSV 仅用于一致性校验
- 输出：`Results_S2/Compare_S2_3/tables/*.csv`（5 个固定表），`s2_3_key_metrics.json`，`run_metadata.json`
- 运行：在 `Quantification/` 下执行 `python scripts/s2_compare_scenarios.py`
- 说明：禁止回算 ENS、禁止读取负荷或容量文件，不生成任何图形
