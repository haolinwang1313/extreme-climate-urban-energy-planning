# Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events

> Initial open-source release accompanying the online publication of our paper in *Energy and Buildings*.

This repository contains the code and processed inputs used to assess climate-driven energy demand stress, quantify energy-not-served (ENS), and explore resilience-oriented planning strategies for the Xinwu District case study under extreme heat and cold events.

Paper link: https://doi.org/10.1016/j.enbuild.2026.117436

## Overview

The repository is organized as a paper companion codebase rather than a generic software package. It follows the main analytical workflow of the study:

- build hourly node-level load scenarios for extreme climate events;
- quantify ENS under existing grid connection capacities;
- compare spatial and temporal ENS patterns across hazards;
- evaluate resilience planning options through grid expansion and cost-ENS trade-off analysis;
- test robustness across alternative candidate event windows.

The current release is centered on reproducibility of the study workflow and result generation. Most scripts write structured outputs and run metadata to local output folders for traceability.

## Repository Structure

```text
.
|-- Data/
|   |-- A_BaselineInputs/          # Baseline node loads, grid limits, prices, and resource potentials
|   |-- B_ResilienceScenarios/     # Extreme climate scenario factors and metadata
|   `-- C_HourlyClimate/           # Scripts for generating hourly scenario loads
|-- Quantification/
|   |-- scripts/                   # S2 ENS computation, comparison, and diagnostics
|   `-- src/                       # ENS calculation, aggregation, checks, and I/O utilities
|-- Planning/
|   |-- scripts/                   # S3 planning workflow and supplementary comparisons
|   `-- src/                       # Planning models, post-processing, and cost logic
|-- Robustness/                    # Candidate event robustness analysis
|-- Outputs/                       # Local generated results (gitignored)
|-- Visualization/                 # Local figure scripts/notebooks and derived figures (gitignored)
`-- README.md
```

## Main Workflow

Run the following scripts from the repository root in sequence.

### 1. Generate hourly climate-stress load scenarios

```bash
python Data/C_HourlyClimate/generate_hourly_climate.py
```

This step converts baseline hourly node demand into event-conditioned hourly loads for `heatwave_2013` and `coldspell_2018`.

### 2. Quantify ENS under extreme climate scenarios

```bash
python Quantification/scripts/s2_compute_ens.py
python Quantification/scripts/s2_compare_scenarios.py
python Quantification/scripts/s2_diagnose_coldspell_zero_ens.py
```

These scripts compute node-hour ENS, summarize scenario-level and node-level outcomes, compare heatwave and coldspell concentration patterns, and diagnose why the coldspell case can yield zero ENS.

### 3. Run resilience planning analysis

```bash
python Planning/scripts/s3_0_prepare_inputs.py
python Planning/scripts/s3_1_baseline_ens_check.py
python Planning/scripts/s3_2_ens_min_gridexp.py
python Planning/scripts/s3_3_pareto_gridexp.py
python Planning/scripts/s3_4_mini_der_compare.py
python Planning/scripts/s3_4c_mini_der_compare_lowcost.py
```

These scripts prepare planning-ready inputs, cross-check the planning baseline against the ENS quantification stage, identify required grid expansion, construct the Pareto-style cost-ENS trade-off curve, and provide supplementary DER comparison cases.

### 4. Run candidate-event robustness analysis

```bash
python Robustness/run_candidate_event_robustness.py
```

This step evaluates whether the main ENS conclusions remain stable across alternative heatwave and coldspell event windows.

## Data and Outputs

- `Data/` stores the processed baseline inputs and extreme-event scenario inputs required by the workflow.
- `Outputs/` is the main local results directory written by the quantification and planning scripts.
- `Visualization/` contains local plotting scripts, notebooks, and figure outputs derived from the analytical results.

`Outputs/` and `Visualization/` are treated as local generated folders in this repository and are ignored by Git in the current release.

## Minimal Environment

No packaged environment file is included in the current release. For the main workflow, prepare a Python environment with at least:

- `numpy`
- `pandas`
- a parquet engine such as `pyarrow`

Additional notebook or plotting dependencies may be needed if you also run the visualization scripts.

## Citation

If this repository is useful for your research, please cite the paper:

```bibtex
@article{ENSXinWu,
  author={Wang, Haolin and Wu, Zhi and Gu, Wei and Liu, Pengxiang and Sun, Qirun and Wang, Wei},
  title={Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events},
  journal={Energy and Buildings},
  year={2026},
  pages={117436},
  doi={10.1016/j.enbuild.2026.117436},
  url={https://doi.org/10.1016/j.enbuild.2026.117436}
}
```
