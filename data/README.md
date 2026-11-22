# Data

Nothing in this folder is versioned except this file and `fires/selected_fires.csv`, the fire table of the 2025 fire analysis (22 fires; ignition dates and sources, fuel class, numbers of burned and control cells, exclusion flags).

## Processed data

The processed data needed to re-run the analyses, figures and tables without downloading the original products are in a Zenodo data record (DOI: to be added). Unpack the archives in the repository root; the paths below are kept.

## Layout

| Folder | Content | Written by |
| --- | --- | --- |
| `raw/` | Original products: TROPOSIF subsets, EFFIS, FIRMS, ESFire30, FirEUrisk, CEMS FWI, Natural Earth | `physiofire.download.*`, manual downloads (`docs/data_sources.md`) |
| `interim/gee/` | Google Earth Engine extractions on the 0.05° and 0.25° grids (fPAR, shortwave, MOD09GA, MYD09GA, NBAR; land mask; burn history and dates; CORINE; elevation) | `physiofire.download.gee` |
| `interim/troposif_grid/` | Daily gridded SIF | `physiofire.preprocess.troposif_grid` |
| `interim/era5land_fwi/`, `interim/era5land_aed/`, `interim/era5land_precip/` | ERA5-Land inputs, FWI System and ET₀ (0.1°) | `physiofire.download.era5land_*`, `physiofire.preprocess.fwi`, `.aed` |
| `interim/spei/` | Daily water balance, SPEI and EDDI | `physiofire.preprocess.water_balance`, `R/spei_daily.R`, `R/eddi.R` |
| `interim/static/` | Fuel-type fractions and aridity index per cell | `physiofire.preprocess.fuel`, `.aridity_era5land` |
| `interim/fires/`, `interim/firms/` | EFFIS perimeters of Spain and Portugal, candidate fires and short list; cleaned FIRMS detections | `R/effis_perimeters.R`, `R/fire_*.R`, `R/firms_clean.R` |
| `interim/explore/` | Cells and series of Fig. 4 and S1–S6 | `physiofire.explore_timeseries`, `R/explore_spei.R` |
| `processed/epoch/` | 2025 fire analysis: cells, cell series, effects, lead times | `R/epoch_cells.R`, `physiofire.epoch`, `R/epoch_*.R` |
| `processed/timescale/` | Time-scale analysis: cells, daily series, results | `R/timescale_cells.R`, `physiofire.timescale`, `.timescale_report` |
| `processed/timescale_sensitivity/` | PAR and noise sensitivities (Table 2) | `physiofire.timescale_sensitivity` |
| `processed/onset_detection/` | Drought onsets and calibrated detection | `physiofire.onsets`, `.onset_detection` |
| `processed/nbar_check/` | Table S2 | `physiofire.nbar_check` |
| `processed/screening/` | SIF/APAR validity thresholds | `physiofire.screening_thresholds` |
