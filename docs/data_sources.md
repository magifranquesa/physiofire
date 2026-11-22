# Data sources

Original datasets used in the study (Supplementary Table S3 of the article), how to obtain them and where the code expects them. Configuration keys refer to `config/config.yaml`. Licences are summarised for convenience; the provider's terms prevail.

| Dataset | Version | Access | Used for | Expected location |
| --- | --- | --- | --- | --- |
| TROPOSIF L2B solar-induced fluorescence (ESA S5P-PAL) | Processor 01.00.01, Sentinel-5P Collection 03 | STAC catalogue https://data-portal.s5p-pal.com/api/s5p-l2, collection `L2B_SIF___`, direct HTTPS download (no account); product page https://data-portal.s5p-pal.com/products/troposif.html | SIF (743–758 nm window, `SIF_Corr_743`) | `physiofire.download.troposif` → `troposif.out_dir` |
| MODIS MCD15A3H fPAR | v061 | Google Earth Engine `MODIS/061/MCD15A3H` | fPAR | `physiofire.download.gee series` |
| MODIS MOD09GA / MYD09GA surface reflectance | v061 | GEE `MODIS/061/MOD09GA`, `MODIS/061/MYD09GA` | NDVI, EVI | `physiofire.download.gee series` |
| MODIS MCD43A4 NBAR | v061 | GEE `MODIS/061/MCD43A4` | Viewing-geometry check (Table S2) | `physiofire.download.gee series` |
| MODIS MCD64A1 / VIIRS VNP64A1 burned area | v061 / v002 | GEE `MODIS/061/MCD64A1`, `NASA/VIIRS/002/VNP64A1` | Ignition dates, fire history | `physiofire.download.gee burn_history`, `burn_dates` |
| ERA5-Land hourly and daily aggregates | — | GEE `ECMWF/ERA5_LAND/HOURLY`, `ECMWF/ERA5_LAND/DAILY_AGGR` | FWI, ET₀ (AED), precipitation, PAR | `physiofire.download.era5land_*`, `gee series` (shortwave) |
| CEMS fire danger indices, historical (reference FWI) | System version 4.1, reanalysis | Copernicus EWDS API https://ewds.climate.copernicus.eu/api, dataset `cems-fire-historical-v1` (DOI 10.24381/cds.0e89c522) | FWI consistency check | `physiofire.download.cems_fwi` → `fwi.cems.raw_dir` |
| EFFIS burnt-area perimeters | Database download of 7 November 2026 | https://forest-fire.emergency.copernicus.eu/downloads/data.request.form/effis_layer.zip (layer `modis.ba.poly`) | Fire perimeters and dates | Unzip into `effis.raw_dir` |
| NASA FIRMS VIIRS active fires, 375 m (S-NPP, NOAA-20, NOAA-21) | Collection 2 | Archive download request, https://firms.modaps.eosdis.nasa.gov/download/ (NASA Earthdata login), one request per country, 2018–2026 | Ignition dates | `firms.raw_dir/{spain,portugal}/DL_FIRE_*` |
| ESFire30 annual burned-area perimeters, Spain (Ochoa et al.) | Zenodo record of 26 May 2026 | https://doi.org/10.5281/zenodo.20257001, file `ESFire30_1985_2025.zip` | Fire history (Spain) | Unzip into `epoch.esfire30.raw_dir` |
| FirEUrisk European fuel map (Aragoneses et al., 2023) | v2.0 | https://doi.org/10.21950/YABYCN (e-cienciaDatos) | Fuel classes, strata, control matching | `epoch.fuel.file` |
| CORINE Land Cover 2018 | V20, 100 m | GEE `COPERNICUS/CORINE/V20/100m/2018` | Heathland check | `physiofire.download.gee corine` |
| CGIAR-CSI SRTM elevation | v4.1, 90 m | GEE `CGIAR/SRTM90_V4` | Control matching | `physiofire.download.gee static` |
| USDOS Large Scale International Boundaries, simplified | 2017 | GEE `USDOS/LSIB_SIMPLE/2017` | Land mask | `physiofire.download.gee mask` |
| Natural Earth Admin 0 – Countries, 1:10m | 5.1.1 | https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip | Fig. 1 only | `data/raw/naturalearth/ne_10m_admin_0_countries/` |

## Accounts

- **Google Earth Engine:** a Google Cloud project registered for Earth Engine (`gee.project`) and application-default credentials (README, "Credentials").
- **Copernicus CDS/EWDS:** personal access token in `~/.cdsapirc`; the CEMS dataset licence must be accepted once on the EWDS web page.
- **NASA Earthdata:** FIRMS archive requests.

## Notes on specific products

- **TROPOSIF L2B** files contain only retrievals with quality value above 0.5. Each daily global file (~400 MB) is downloaded, subset to the region plus a 0.1° buffer and deleted; the downloader is resumable.
- **MOD09GA/MYD09GA:** images whose median reflectance falls outside the plausible ranges of `gee.plausible_median` are rejected and logged; in 2018–2025 only the Terra image of 29 March 2025 was rejected (more than 10 % of screened pixels with negative reflectance).
- **EFFIS** is updated twice a day, so a new download differs from the one used. The perimeters of Spain and Portugal used in the study are provided in the Zenodo data record.
- **ERA5-Land precipitation** is summed from the 24 hourly `total_precipitation_hourly` images of each UTC day (each image holds the amount of the hour ending at its time stamp).

## Licences and attribution

| Dataset | Terms (summary) |
| --- | --- |
| TROPOSIF | ESA S5P-PAL product; contains modified Copernicus Sentinel data (2018–2025); free and open use with attribution |
| MODIS and VIIRS products, FIRMS | NASA open data policy (no restrictions on use or redistribution; cite the products) |
| ERA5-Land, CEMS fire danger indices | Copernicus licence: free use and redistribution of derived products with attribution to the Copernicus Climate Change Service and the Copernicus Emergency Management Service |
| EFFIS perimeters | Copernicus Emergency Management Service, European Forest Fire Information System; free use with attribution |
| ESFire30, FirEUrisk fuel map | CC BY 4.0 |
| CORINE Land Cover | Copernicus Land Monitoring Service, free and open use with attribution |
| SRTM v4.1 (CGIAR-CSI) | Terms of the CGIAR Consortium for Spatial Information |
| USDOS LSIB, Natural Earth | Public domain |

References: Guanter et al. (2021) for TROPOSIF; Myneni et al. (2021), Vermote and Wolfe (2021), Giglio et al. (2018) and Giglio (2024) for MODIS and VIIRS; Muñoz-Sabater et al. (2021) for ERA5-Land; Vitolo et al. (2020) for the CEMS fire danger reanalysis; San-Miguel-Ayanz et al. (2012) for EFFIS; Ochoa et al. (2026) for ESFire30; Aragoneses et al. (2023) for FirEUrisk; Jarvis et al. (2008) for SRTM.
