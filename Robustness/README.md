# Robustness: Candidate Event ENS Analysis

本目录用于做“候选事件窗口鲁棒性分析”，目标不是证明所有事件完全相同，而是检验以下结论是否稳定：

- heatwave 是否始终比 coldspell 更容易触发 ENS
- ENS 是否仍表现为明显的时间和空间集中
- 高风险节点是否具有一定稳定性
- 事件选择是否主要影响 ENS 量级，而不是主导机制

## 方法口径

- 候选事件识别与正文 S1 保持一致：
  - heatwave：使用区域日尺度 `t_max` 的 `p95`
  - coldspell：使用区域日尺度 `t_min` 的 `p05`
  - 代表年固定为 2013 / 2018
  - 基线事件为该年内最长连续超阈值区段
- 候选事件 ENS 重跑方式：
  - 仅在候选事件窗口内施加该代表年对应的日负荷因子
  - 其他日期恢复为 baseline 负荷
  - 接口容量使用 `node_grid_connection.csv` 中的 `P_grid_existing_kW`

## 运行

在仓库根目录执行：

```bash
python /home/dogtoree/Paper06/Robustness/run_candidate_event_robustness.py
```

## 输出

结果统一写入：

`/home/dogtoree/Paper06/Robustness/Results_CandidateEventRobustness/`

主要文件包括：

- `candidate_events_all.csv`
  - 所有连续候选事件段及其阈值超额指标
- `selected_events.csv`
  - 6 个最终候选事件的信息表
- `ens_system_metrics.csv`
  - 系统 ENS 指标表
- `heatwave_node_stability.csv`
  - 热浪候选 Top5 节点与 baseline 重叠
- `heatwave_top5_node_details.csv`
  - 热浪候选 Top5 节点累计 ENS 数值
- `temporal_concentration.csv`
  - 时间集中度指标
- `system_hourly_ens.csv`
  - 支撑表：逐事件逐小时系统 ENS
- `node_ens_rankings.csv`
  - 支撑表：逐事件节点 ENS 排名
- `summary.txt`
  - 可直接用于写作或回复的摘要
- `run_metadata.json`
  - 运行元数据与输入输出路径
