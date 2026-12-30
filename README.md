# Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events

[![Journal](https://img.shields.io/badge/Journal-Energy%20and%20Buildings-2f855a.svg)](https://doi.org/10.1016/j.enbuild.2026.117436)
[![DOI](https://img.shields.io/badge/DOI-10.1016%2Fj.enbuild.2026.117436-2b6cb0.svg)](https://doi.org/10.1016/j.enbuild.2026.117436)
[![License](https://img.shields.io/badge/License-MIT-dd6b20.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3-805ad5.svg)](https://www.python.org/)

This repository accompanies the paper **"Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events"** (*Energy and Buildings*, 2026). It contains the code and processed inputs used to assess climate-driven energy demand stress, quantify energy-not-served (ENS), and explore resilience-oriented planning strategies for the Xinwu District case study under extreme heat and cold events.

## Publication

H. Wang, Z. Wu, W. Gu, P. Liu, Q. Sun, and W. Wang, "Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events," *Energy and Buildings*, vol. 360, Art. no. 117436, 2026. [https://doi.org/10.1016/j.enbuild.2026.117436](https://doi.org/10.1016/j.enbuild.2026.117436)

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
|-- CITATION.cff                 # Citation metadata
|-- LICENSE                      # MIT License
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

If this repository is useful in your research, please cite the paper:

```bibtex
@article{wang2026climate,
  title   = {Towards climate-resilient cities: assessing and planning urban energy demand under extreme climate events},
  author  = {Wang, Haolin and Wu, Zhi and Gu, Wei and Liu, Pengxiang and Sun, Qirun and Wang, Wei},
  journal = {Energy and Buildings},
  volume  = {360},
  pages   = {117436},
  year    = {2026},
  doi     = {10.1016/j.enbuild.2026.117436},
  url     = {https://doi.org/10.1016/j.enbuild.2026.117436}
}
```

## License

The code, parameter and scenario files and results are licensed under the [MIT License](LICENSE). The spatial data (the 250 m grid and the planning-node tables) are available under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), © OpenStreetMap contributors. [Data sources and licenses](Data/DATA_SOURCES.md) lists the source and license of each file.
