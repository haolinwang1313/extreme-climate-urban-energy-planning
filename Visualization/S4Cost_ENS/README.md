# S4 Cost-ENS (epsilon-constraint)

This folder generates the cost-ENS epsilon-constraint visualizations using the fixed input:

`Planning/Results_S3/S3_3_Pareto_GridExp/pareto_curve.csv`

## Run

```bash
python /home/dogtoree/Paper06/Visualization/S4Cost_ENS/make_S4_pareto_figs_and_tables.py
```

## Figures (PNG, dpi=600)

- `Fig_S4_1_pareto_cost_vs_ENS.png`  
  Pareto frontier: ENS achieved (x) vs total cost (y, billion CNY).
- `Fig_S4_2_incremental_cost_curve.png`  
  Marginal cost curve (million CNY per GWh) vs ENS mid-point.
- `Fig_S4_3_pareto_knee_point.png`  
  Knee point on the Pareto curve (max distance to the min-cost ↔ min-ENS line).

## CSV outputs (in `Data/`)

- `S4_pareto_curve_clean.csv`  
  `eps_id`, `ENS_target_GWh`, `ENS_achieved_GWh`, `total_cost_yuan`, `total_cost_billion_cny`
- `S4_pareto_marginal_cost.csv`  
  `k`, `ENS_mid_GWh`, `delta_ENS_GWh`, `delta_cost_billion_cny`, `MAC_million_cny_per_GWh`
- `S4_pareto_knee_point.csv`  
  `knee_eps_id`, `ENS_achieved_GWh`, `total_cost_billion_cny`
- `S4_inputs_manifest.csv`  
  Input trace with key columns and notes.

## Notes

- ENS uses `ENS_achieved_GWh` if available, otherwise `ENS_target_GWh`.
- Total cost is converted to billion CNY (`total_cost_yuan / 1e9`).
- The knee point is the max perpendicular distance to the line between min-cost and min-ENS endpoints in normalized space.
