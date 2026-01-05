# Paper06: Heatwave/Coldspell Resilience Planning (Xinwu)

本仓库用于极端高温/严寒情景下的城市电力韧性评估与规划分析（新吴区）。主线包括：
气象情景与负荷构建、ENS 量化、基于电网接口扩容的规划扫描，以及对应的可视化输出。

## 目录结构

- `Data/`：原始与情景输入数据（负荷、气象、节点/容量约束等）
- `Quantification/`：ENS 计算与结果汇总
- `Planning/`：规划求解与扫描结果（包含 epsilon-constraint/Pareto 数据）
- `Visualization/`：S1–S4 结果图与脚本
- `Worklogs/`：项目过程记录与说明

## 可视化脚本入口

下面脚本均为“一键生成”，输出 PNG（dpi=600）与 CSV 溯源文件：

- `Visualization/S1Data/Weather/make_S1_weather_figs.py`
- `Visualization/S1Data/Energy/make_S1_energy_map.py`
- `Visualization/S2ENS/make_S2_ENS_figs_and_tables.py`
- `Visualization/S3Planning_ENS/make_S3_planning_ENS_figs_and_tables.py`
- `Visualization/S4Cost_ENS/make_S4_pareto_figs_and_tables.py`

示例运行：

```bash
python Visualization/S4Cost_ENS/make_S4_pareto_figs_and_tables.py
```

## 依赖环境

核心依赖：`pandas`, `numpy`, `matplotlib`  
空间绘图依赖：`geopandas`（S1 能耗地图、S2 空间图）  
parquet 读写：`pyarrow` 或 `fastparquet`

## 数据说明

出于仓库体积考虑，`.parquet` 文件默认被 `.gitignore` 忽略。
如需复现，请确保相关数据已放在 `Data/` 目录的既定路径下。

本项目尚未完成，需要对可视化部分的ipynb文件更新从而撰写文章