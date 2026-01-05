# S3Planning_ENS（Heatwave only）

本目录用于生成 S3（规划 ENS 潜力）相关的 3 张图与 4 份 CSV，**仅分析热浪情景**，不涉及成本、PV/ESS 或其他技术选择。

## 使用方法

在工程根目录运行：

```bash
python /home/dogtoree/Paper06/Visualization/S3Planning_ENS/make_S3_planning_ENS_figs_and_tables.py
```

## 输出图（PNG, dpi=600）

- `Fig_S3_1_ENS_vs_capacity_expansion_heatwave.png`  
  热浪下，容量扩展与系统 ENS（事件窗口累计）的关系曲线。
- `Fig_S3_2_ENS_target_to_required_capacity_heatwave.png`  
  反问题：给定 ENS 目标，所需容量扩展量。
- `Fig_S3_3_resilience_potential_summary_heatwave.png`  
  两柱对比：Baseline ENS vs Max planning 后的最小 ENS。

## 输出 CSV（统一写入 Data 目录）

- `S3_heatwave_capacity_scan.csv`  
  `capacity_expansion`, `ENS_heatwave_GWh`, `ENS_reduction_ratio`
- `S3_heatwave_ENS_target_mapping.csv`  
  `ENS_target_GWh`, `required_capacity_expansion`, `interpolation_method`
- `S3_heatwave_summary.csv`  
  `baseline_ENS_GWh`, `min_ENS_GWh`, `max_capacity_expansion`, `max_ENS_reduction_ratio`
- `S3_inputs_manifest.csv`  
  输入文件与字段溯源清单（含路径、关键字段、备注）

## 数据口径说明

- 仅使用 Heatwave 规划扫描结果（capacity expansion × ENS）。  
- 系统 ENS 来自事件窗口内累计（单位统一为 GWh）。  
- baseline ENS 来自 S2 结果（`S2ENS_results_eventwindow_system.csv`）。  
- 事件窗口定义同样来自 S2 结果文件，仅用于溯源记录。  
- capacity expansion 单位使用扫描结果原始字段并转换为 MW（详见 `S3_inputs_manifest.csv` 的 notes）。  

## 不做的事情

- 不输出 coldspell 相关图表。  
- 不涉及成本、PV、ESS 或其他规划技术选择。  
