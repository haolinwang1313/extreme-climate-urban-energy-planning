# Workflow of Urban Energy Demand in Xinwu District During Extreme Heat and Cold Events via ENS

This repository contains the codebase for ENS resilience assessment and planning for the XinWu case. The main work includes:

- Node-level ENS quantification under extreme climate scenarios
- ENS-based capacity expansion planning analysis
- Robustness analysis for candidate event windows

## Main Directories

- `Data/`: baseline input data and scenario data
- `Quantification/`: scripts and core methods for ENS quantification
- `Planning/`: planning models, grid expansion analysis, and supporting experiments
- `Robustness/`: robustness experiments for candidate event windows
- `Outputs/`: local output directory for results, ignored by Git and not uploaded to the remote repository
- `Visualization/`: local directory for figures and visualization files, ignored by Git and not uploaded to the remote repository

## Basic Workflow

1. Prepare baseline data and extreme climate scenario data under `Data/`.
2. Run the scripts in `Quantification/scripts/` to compute ENS.
3. Run the scripts in `Planning/scripts/` to perform planning and expansion analysis.
4. Run the scripts in `Robustness/` as needed for robustness checks.

## Notes

- This repository tracks code and essential text files only.
- `Outputs/` and `Visualization/` are kept locally for results and figures and are not pushed to the remote repository.
