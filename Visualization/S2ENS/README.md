# S2ENS 可视化（四图 + CSV）

本目录用于生成 S2 ENS 的图表与汇总 CSV，全部输出为 PNG（dpi=600）与 CSV。

## 运行命令

```bash
python /home/dogtoree/Paper06/Visualization/S2ENS/make_S2_ENS_figs_and_tables.py
```

可选：跳过 Fig_S2_4

```bash
python /home/dogtoree/Paper06/Visualization/S2ENS/make_S2_ENS_figs_and_tables.py --skip-fig4
```

## 字体

脚本固定使用 `DejaVu Serif`，不做字体探测。

## 图输出（PNG, dpi=600）

- `Fig_S2_1_system_ENS_timeseries.png`
  - 系统逐小时 ENS 时间序列（热浪/寒潮两子图）
  - 对齐事件窗口并用阴影标注

- `Fig_S2_2_total_ENS_comparison.png`
  - 100 节点 ENS 分布（热浪情景）
  - 横轴为节点序号（1-100），纵轴为 ENS（MWh）

- `Fig_S2_3_node_ENS_spatial_map.png`
  - 100 节点 ENS 空间分布（热浪/寒潮两面板）
  - 连续色标，单位 MWh
  - 研究区边界裁剪

- `Fig_S2_4_node_load_capacity_ENS_example.png`（可选）
  - 代表节点（热浪事件窗口累计 ENS 最大）
  - 同一时间轴：load、capacity、ENS 阴影
  - 主图不含放大镜
  - 若缺少负荷/容量字段则自动跳过

- `Fig_S2_4_node_load_capacity_ENS_example_zoom.png`（可选）
  - 尖峰放大图，单独输出
  - 无横纵轴刻度，便于后期拼接

## CSV 输出（统一放在 `Visualization/S2ENS/Data/`）

- `S2ENS_results_hourly_system.csv`
  - datetime
  - ENS_system_MWh
  - event_type（heatwave / coldspell）
  - is_event_window（0/1）

- `S2ENS_results_eventwindow_system.csv`
  - event_type
  - start_datetime, end_datetime, hours
  - ENS_total_GWh
  - ENS_peak_MWh_per_h
  - ENS_p95_MWh_per_h

- `S2ENS_results_node_annual.csv`
  - node_id
  - ENS_heatwave_MWh
  - ENS_coldspell_MWh
  - ENS_heatwave_rank
  - ENS_coldspell_rank

- `S2ENS_results_node_hourly_topK.csv`
  - TopK=10（按热浪累计 ENS 排名）
  - datetime, node_id, ENS_MWh, event_type

- `S2ENS_inputs_manifest.csv`
  - item, filepath, key_columns, notes
  - 记录输入数据与字段映射

## 事件窗口口径（固定）

- 事件窗口来自既有的日尺度情景因子文件：
  - heatwave：`cooling_factor > 1` 的最长连续日序列
  - coldspell：`heating_factor > 1` 的最长连续日序列
- 事件窗口映射到 2017 年时间轴（与 ENS 数据一致）
- 不重新检测极端、不更改阈值

## ENS 口径（固定）

- ENS_kW → ENS_MWh：`ENS_kW / 1000`（1 小时）
- 系统逐小时 ENS：`sum_i ENS(i,t)`
- 节点累计 ENS：`sum_t ENS(i,t)`

## 输入数据自动定位

脚本在 `/home/dogtoree/Paper06` 下自动检索：

- ENS：`Quantification/Results_S2/ens_hourly_heatwave_2013.parquet` 与 `ens_hourly_coldspell_2018.parquet`
- 事件因子：
  - `Data/B_ResilienceScenarios/heatwave_2013/load_pv_factors.parquet`
  - `Data/B_ResilienceScenarios/coldspell_2018/load_pv_factors.parquet`
- 规划节点矢量：`*.gpkg / *.shp / *.geojson`（自动挑选最可能的 100 节点）
- 研究区边界：优先文件名包含 `xinwu` / `boundary` / `grid`

若节点与 ENS 的 node_id 不完全一致，脚本会直接报错并列出缺失列表。
