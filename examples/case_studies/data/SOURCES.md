# Data sources and licences

Every file here is a small extract made by `build_data.py` (from GGPGNode), by case 10's `build_index.py`
(from NOAA ERSST v5), or by case 11 (from GGPGNode). Re-running those scripts rebuilds them. If you
publish anything derived from these files, keep the attribution below.

| File | What it is | Source | Licence |
|---|---|---|---|
| `kenya_counties.geojson` | Kenya's 47 counties, simplified | geoBoundaries gbOpen KEN ADM1 (from RCMRD GeoPortal), 2020 boundaries; via GGPGNode `gh.data.ggpg.ne-admin1` | Public Domain (geoBoundaries per-boundary metadata) |
| `kenya_county_population_2020.csv` | WorldPop 2020 total per county | WorldPop 1 km UN-adjusted counts, doi:10.5258/SOTON/WP00671; summed per county by `build_data.py` | CC BY 4.0, WorldPop (University of Southampton) |
| `nairobi_subcounties.geojson` | Nairobi's 17 sub-counties (constituencies) | geoBoundaries gbOpen KEN ADM2 (from IEBC, OCHA ROSEA); via `gh.data.ggpg.gb-adm2` | CC BY 3.0 IGO |
| `nairobi_hospitals.geojson` | 284 `amenity=hospital` points inside Nairobi | OpenStreetMap, via `gh.data.ggpg.osm-hospitals` | ODbL 1.0, © OpenStreetMap contributors |
| `nairobi_worldpop_2020.tif` | People per ~1 km cell, Nairobi bbox, 2020 | WorldPop 1 km UN-adjusted, via `gh.data.ggpg.worldpop-1km-2020` | CC BY 4.0, WorldPop |
| `nairobi_population_2000_2020.csv` | Total population of the Nairobi bbox, each year | as above, one GGPGNode call per year (case 11) | CC BY 4.0, WorldPop |
| `chirps_eastern_kenya_monthly_1981_2024.csv` | Monthly rainfall, mean over 37.5-40.5E, 3.5S-0.5N | CHIRPS v3.0 (Climate Hazards Center, UC Santa Barbara), via `gh.data.ggpg.chirps-monthly` (case 11) | CC0 1.0 |
| `maize_east_africa_1990_2023.csv` | Maize yield (t/ha) for Kenya, Tanzania, Uganda, Ethiopia (Ethiopia from 1993) | FAOSTAT QCL, via `gh.data.ggpg.fao-maize` | CC BY 4.0, FAO |
| `nino34_ersst_v5_1950_2025.csv` | Nino 3.4 SST, anomaly (1991-2020 base) and ONI | NOAA ERSST v5 (`sst.mnmean.nc`, NOAA PSL); computed by `c10_nino34/build_index.py` | Public domain (U.S. Government work) |

Notes

- GGPGNode labels its admin-boundary collections CC-BY-4.0 as a whole. geoBoundaries licenses each country
  and level separately; the table gives the Kenya-specific terms from the geoBoundaries metadata.
- `nairobi_hospitals.geojson` and anything derived from it as a database (case 5's
  `hospitals_per_subcounty.geojson`) fall under ODbL: attribute OpenStreetMap and share alike.
- OSM's `amenity=hospital` tag also covers clinics and health centres in Nairobi, so case 5 counts
  "places tagged hospital", not inpatient hospitals.
- WorldPop county totals are model estimates and can differ from the 2019 census (Mandera is the largest gap).
