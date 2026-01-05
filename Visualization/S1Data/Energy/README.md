# S1 能耗空间图（基准年）

本目录用于生成 Paper06 的 S1 数据层能耗地图（仅基准负荷侧）。

## 输出

生成 1 张 PNG（dpi=600）：
- `Fig_S1_6_energy_spatial_map_baseline.png`

## 运行

```bash
python /home/dogtoree/Paper06/Visualization/S1Data/Energy/make_S1_energy_map.py
```

## 依赖

必需：
- Python 3.8+
- `numpy`, `pandas`, `matplotlib`, `geopandas`

## 数据自动定位（脚本会自动检索）

脚本在 `/home/dogtoree/Paper06` 下自动查找：

1) 规划节点空间数据（必须）
- 识别 `*.gpkg / *.shp / *.geojson`，并自动挑选最可能的 100 节点数据
- 优先文件名包含 `planning_nodes`
- 必须包含节点 ID 字段（如 `node_id`/`NODE`/`id` 等）

2) 节点年能耗数据（基准年）
- 优先：`Data/A_BaselineInputs/xinwu_nodes_energy_hourly.parquet`
- 备选：任意包含 `node_id` 与负荷列（如 `P_total_el_node_kW`/`load_kW` 等）的表格
- 若为逐时负荷：按 8760 小时求和
- 若为年汇总：直接使用

## 计算口径（固定）

节点年能耗：

E_annual = Σ (P_t × 1h)

- 若字段为 kW：求和后即 kWh
- 若字段为 kWh：直接求和
- 若存在分项（cooling/heating/other）：先合并为总负荷再求和

## 绘图规则

- 仅显示研究区范围
- 色带为连续型（choropleth）
- 色标自动换单位（kWh/MWh/GWh），并写明单位
- 叠加研究区外边界与节点边界
- 右下角比例尺 + 北箭头

## 终端输出

脚本会打印：
- 输出图路径
- 选择的节点矢量文件与 ID 字段
- 选择的能耗文件与负荷字段、聚合口径
- 边界数据来源（如有）
