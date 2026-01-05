# Planning

## S3-0 Prepare Inputs
为 S3 规划阶段冻结可复现的 heatwave-only 输入。内容包括：标准化情景负荷、容量与资源上限表，完成节点/时间一致性与单位核验，并记录输入快照与运行元数据。运行命令：
```
python scripts/s3_0_prepare_inputs.py
```

## S3-1 Baseline ENS Check
使用 S3-0 planning-ready 输入计算 heatwave 基线 ENS，并与 Quantification S2 结果严丝合缝比对（容差 1e-6）。输出 `Results_S3/S3_1_BaselineCheck/`。运行：
```
python scripts/s3_1_baseline_ens_check.py
```

## S3-2 ENS Minimization (Grid Expansion Only)
仅允许接口扩容，在扩容上限内最小化 ENS（解析最优），输出 `Results_S3/S3_2_ENSMin_GridExp/`。运行：
```
python scripts/s3_2_ens_min_gridexp.py
```

## S3-3 Cost–ENS Pareto (Grid Only)
基于接口扩容成本，构建 10 点 ε-constraint 成本–ENS 曲线，输出 `Results_S3/S3_3_Pareto_GridExp/`。运行：
```
python scripts/s3_3_pareto_gridexp.py
```

## S3-4 Mini Supplement (Grid vs Grid+PV vs Grid+PV+ESS)
固定 ENS 目标（10% 基线），对比三方案成本与规模，输出 `Results_S3/S3_4_MiniSupplement/`。运行：
```
python scripts/s3_4_mini_der_compare.py
```

### S3-4a PV CF Diagnostics
诊断 PV CF 对齐与关键缺供小时削峰潜力，输出 `Results_S3/S3_4_MiniSupplement/diagnostics/`。运行：
```
python scripts/s3_4a_pv_cf_diagnostics.py
```

### S3-4b Cost Economics Diagnostics
基于成本口径与关键小时 CF 计算 PV/ESS 经济性阈值，输出 `Results_S3/S3_4_MiniSupplement/diagnostics/`。运行：
```
python scripts/s3_4b_cost_economics_diagnostics.py
```

### S3-4c Low-cost Sensitivity
将 PV/ESS 成本切换为 low 场景，重跑三方案对比，输出 `Results_S3/S3_4c_MiniSupplement_LowCost/`。运行：
```
python scripts/s3_4c_mini_der_compare_lowcost.py
```
