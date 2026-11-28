# Regional FINN fire shutoff

Prepare a new run or use a run-local copy of an existing FINNv2.5–GFAS case.
From the source checkout, use Python with NumPy, netCDF4 and PyYAML installed.

```bash
python scripts/configure_finn_fire_mask.py /path/to/run
python scripts/configure_finn_fire_mask.py /path/to/run --remove
```

The first command applies the Siberian preset. The second removes the multiplier
and its HEMCO definition. The helper updates only `HEMCO_Config.rc`. Applying
it again with the same mask is idempotent. Apply the mask after generating the
FINN/GFAS configuration.

Extension 165 reads each `FINNV25_INJECT_*` field with its existing factors and
the regional multiplier. It then distributes that column with the configured
GFAS profile. The multiplier therefore applies to every FINN species, including
the harmonized BrC and fire SOA precursor rows where enabled. A zero multiplier
sets emissions to zero throughout the column. GFAS input, height scaling, and
fallback are inherited from the case.

## Siberian preset

`siberia-2x25.nc` is a binary keep multiplier for the global 2° × 2.5° FIREX
grid, centered at 180° with half-size polar cells. It zeros 467 cells whose
centers are in Russia at 60°E or farther east, including the Russian Far East
across the dateline. The mask is static and applies every day it is enabled.
The season used to check its coverage is 1 June through 30 September 2019.

The area-weighted inventory audit uses 122 days of native 0.1° FINNv2.5
MODIS+VIIRS flux and accounts for the overlap with the masked model cells.
Russian source attribution in this calculation uses native cell centers.
These are offline estimates before HEMCO's time processing and model execution.

| FINN field | Russian flux removed | Removed flux from outside Russia |
| --- | ---: | ---: |
| CO | 97.70% | 0.11% |
| OC | 98.51% | 0.08% |
| BC | 98.39% | 0.09% |

See [the audit JSON](siberia-2x25-audit.json) for input paths and full precision.
The boundary is from [Natural Earth Admin 0, 1:50m, pinned GeoJSON](https://github.com/nvkelso/natural-earth-vector/blob/9380cca83db5f9aef52d5e762765100745f84b27/geojson/ne_50m_admin_0_countries.geojson).
Rebuild with `scripts/build_siberian_fire_mask.py` using that GeoJSON, a FIREX
restart or diagnostic file for the grid, and the source files listed in the
audit. The generator also requires Matplotlib.

## Other masks

Use `--mask /path/to/mask.nc` to install or replace a multiplier on a matching
global grid. Use the preset as the NetCDF schema. Provide `FINN_FIRE_KEEP` as a
dimensionless `(time, lat, lon)` field with one static time slice at
2019-01-01 00:00 and finite weights from 0 to 1. Zero removes a cell's FINN
emissions, one retains them, and intermediate values scale them proportionally.
