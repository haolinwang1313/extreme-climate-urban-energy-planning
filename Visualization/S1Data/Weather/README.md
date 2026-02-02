# S1 气象图（Paper06）

本目录用于生成 S1 气象数据层的 4 张期刊级 PNG 图。

## 输出

脚本会在本目录生成以下文件（dpi=600）：  
- `Fig_S1_2_meteo_distributions.png`  
- `Fig_S1_3_extreme_detection_years.png`  
- `Fig_S1_4_event_window_timeseries.png`  
- `Fig_S1_5_event_window_spatial_consistency.png`

## 脚本

任意目录运行：

```bash
python /home/dogtoree/Paper06/Visualization/S1Data/Weather/make_S1_weather_figs.py
```

只生成单张图（示例）：

```bash
python /home/dogtoree/Paper06/Visualization/S1Data/Weather/make_S1_weather_figs.py --only Fig_S1_2
```

使用外部/指定日尺度数据并避免覆盖原图（示例：绝对气温版）：

```bash
python /home/dogtoree/Paper06/Visualization/S1Data/Weather/make_S1_weather_figs.py \
  --only Fig_S1_2 \
  --daily-path /home/dogtoree/Paper06/Data/B_ResilienceScenarios/xinwu_daily_climate_absolute.parquet \
  --output-suffix absolute
```

## 依赖

必需：
- Python 3.8+
- `numpy`, `pandas`, `matplotlib`

可选（用于格点数据与边界叠加）：
- `xarray`（读取 NetCDF）
- `geopandas`（边界叠加）

## 数据自动定位（脚本会自动检索）

脚本在 `/home/dogtoree/Paper06` 下自动查找：

1) 区域日尺度气象表（fallback）
- 优先：`Data/B_ResilienceScenarios/xinwu_daily_climate_without_wind.parquet`
- 备选：任意 `*daily*climate*.parquet/csv`，需包含 `date` 与 `t_max/t_min/t_mean` 列

2) 4km 格点气象数据（Fig_S1_5 必需）
- NetCDF（`*.nc`, `*.nc4`, `*.netcdf`），需包含时间 + 经纬度（或 x/y）与 `tmax/tmin` 变量
- 或含 `date`, `lat`, `lon`, `t_max`, `t_min` 的表格（parquet/csv）

3) 研究区边界（可选叠加）
- 任意 `*.gpkg` 或 `*.shp`，文件名包含 `xinwu` 或 `boundary`

若没有找到格点气象数据，脚本会在生成 Fig_S1_5 时直接报错（其余图可用 `--only` 单独生成）。

温度单位说明：
- 若输入温度看起来是 Kelvin（典型中位数 > 150），脚本会自动转换为 Celsius 后再作图。
- 若输入已是 Celsius 或 anomaly（围绕 0 波动），不会做单位转换。

## 逻辑说明

- 分布图与阈值使用区域日尺度序列（若有格点数据则使用空间均值，否则用日表）。  
- 阈值：热浪使用 p95，寒潮使用 p05。  
- 事件窗口：代表年内“最长连续超阈值区段”。  
- 空间图：事件窗口内的 Tmax/Tmin 平均值（仅格点数据可用）。

## 终端输出

脚本会打印每张图的输出路径以及所用的输入数据文件路径。

## 三张图的详细解读（当前版本只输出 Fig_S1_2 / Fig_S1_3 / Fig_S1_4）

### Fig_S1_2_meteo_distributions.png — 长期气象分布与尾部

- **核心信息**：展示多年日尺度温度分布（Tmax/Tmean/Tmin），证明极端温度属于分布尾部而非偶然噪声。  
- **阈值含义**：  
  - Tmax/Tmean 的 **p95** 作为热浪阈值基准；  
  - Tmin/Tmean 的 **p05** 作为寒潮阈值基准。  
- **如何解读**：  
  - 分布主体反映常态气候区间；  
  - 阈值线右侧（高温）与左侧（低温）对应“极端尾部”；  
  - 这为后续事件检测提供统计学基础：极端不是随意选取，而是基于分位数阈值。

### Fig_S1_3_extreme_detection_years.png — 代表年份的极端检测概览

- **核心信息**：用代表年（日尺度温度序列）与阈值线对照，直观展示极端触发的时间位置与强度。  
- **热浪（2013）**：  
  - 曲线为 2013 年日尺度温度序列；  
  - 虚线为热浪阈值（p95）；  
  - 多次跨越阈值，说明该年具备代表性的高温异常。  
- **寒潮（2018）**：  
  - 曲线为 2018 年日尺度温度序列；  
  - 虚线为寒潮阈值（p05）；  
  - 低温阶段明显穿越阈值，具备代表性的寒潮特征。  
- **结论**：代表年份的选择具有一致的统计规则（阈值驱动），而非主观指定。

### Fig_S1_4_event_window_timeseries.png — 典型事件窗口的时间连续性

- **核心信息**：把“阈值检测结果”转化为“连续事件窗口”，证明极端是持续冲击而非单日波动。  
- **热浪窗口**：  
  - 以 Tmax 为主变量，标注 p95 阈值线；  
  - 连续超阈值区段以半透明阴影标注；  
  - 最长连续区段被选为典型事件窗口。  
- **寒潮窗口**：  
  - 以 Tmin 为主变量，标注 p05 阈值线；  
  - 连续低于阈值区段用阴影标注；  
  - 最长连续区段作为寒潮事件窗口。  
- **结论**：事件窗口呈现明显连续性，满足“极端气候冲击持续性”的建模需求。

### 使用注意

- 当前版本**不使用格点气象数据**，因此没有 Fig_S1_5。  
- 若后续需要空间一致性图，请提供包含 `lat/lon` 的 4km 格点数据（NetCDF 或表格），再补画 Fig_S1_5。
