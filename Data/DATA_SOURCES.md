# Data Sources and Licenses

The [MIT License](../LICENSE) covers the code, the parameter and scenario files and the results. It does not cover the spatial data and node tables listed here, which keep the licenses of their sources.

| Files in `Data/A_BaselineInputs/` | Source | License |
| --- | --- | --- |
| `xinwu_grid_250m.gpkg` | 250 m grid within the OpenStreetMap boundary of Xinwu District, Wuxi, China | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| `planning_nodes.gpkg`, `grid250_to_node.csv`, `node_summary.csv` | The grid cells grouped into 100 planning nodes in this project, with land use from EULUC-China 2.0 [1], building counts and floor areas from 3D-GloBFP [2], and simulated demand | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| `k100_node_pv_potential.csv`, `k100_node_pv_potential_unique.csv`, `node_wind_potential.csv`, `node_grid_connection.csv`, `node_grid_limits.csv`, `node_battery_limits.csv` | Potentials and capacity limits of the planning nodes, computed in this project from the same sources | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |

## Two versions of the rooftop PV potential

`k100_node_pv_potential.csv` is the input of the published runs. It counts a building once for every land-use parcel and planning node that the building touches, which gives 5,178.1 MW in total. `k100_node_pv_potential_unique.csv` assigns each building to the parcel and the node with the largest overlap and counts it once, which gives 4,444.5 MW. Both exclude transport and airport parcels and buildings above 60 m, and assume that 70% of the footprint is usable at 0.2 kW/m². To use the second table, change `pv_path` in `Planning/scripts/s3_0_prepare_inputs.py`.

## Attribution

If you use these data, please credit the sources:

- OpenStreetMap data: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright.
- [1] Z. Li and B. Chen, "EULUC China 2.0: Essential Urban Land Use Categories Map across China for 2022," Zenodo, 2025. https://doi.org/10.5281/zenodo.15180905
- [2] Y. Che et al., "Building height of Asia in 3D-GloBFP," Zenodo, 2024. https://doi.org/10.5281/zenodo.12674244

The daily climate data behind the scenarios (CDMet and CMFD) are not redistributed here.
