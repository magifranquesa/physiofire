# Workflow

All commands run from the repository root, with the `physiofire` conda environment for Python and the renv library for R. Every parameter is read from `config/config.yaml`; folders below are the defaults of that file. Python modules print their options with `python -m <module> --help`.

Steps 1–3 need the original products (days of downloads, Google Earth Engine and Copernicus accounts). The Zenodo data record contains the outputs of those steps that the later steps read, so steps 4–9 can start from it (see `data/README.md`).

## 1. Downloads

| Command | Output |
| --- | --- |
| `python -m physiofire.download.troposif --start 2018-05-01 --end 2025-12-31` | Daily TROPOSIF L2B files subset to the region (`data/raw/troposif/l2b_iberia/`, resumable, manifest CSV). Each global file is downloaded, subset and deleted |
| `python -m physiofire.download.gee mask` | Fraction of each cell inside mainland Spain and Portugal (`data/interim/gee/mask_peninsula_{grid}.nc`) |
| `python -m physiofire.download.gee series --start 2018-04-20 --end 2025-12-31` | Yearly 0.05° and 0.25° files of MCD15A3H fPAR, ERA5-Land downward shortwave, MOD09GA and MYD09GA reflectance and MCD43A4 NBAR (`data/interim/gee/series/`); images failing the plausibility check are logged in `rejected_images.csv` |
| `python -m physiofire.download.gee burn_history` and `... burn_history --burn-product vnp64a1` | Yearly burned fraction per cell, MCD64A1 and VNP64A1, 2013–2025 |
| `python -m physiofire.download.gee burn_dates --burn-product mcd64a1 --start 2024-10-01 --end 2026-01-31` (and `vnp64a1`) | Monthly burn dates at ~500 m for ignition dating (`data/interim/gee/burndate/`) |
| `python -m physiofire.download.gee static` and `... corine` | SRTM mean elevation and CORINE 2018 group fractions per cell |
| `python -m physiofire.download.era5land_fwi --start 2017-01-01 --end 2025-12-31` | ERA5-Land noon inputs of the FWI, 0.1°, one file per month |
| `python -m physiofire.download.era5land_aed --start 1991-01-01 --end 2025-12-31` | ERA5-Land daily inputs of FAO-56 ET₀, 0.1° |
| `python -m physiofire.download.era5land_precip --start 1991-01-01 --end 2025-12-31` | ERA5-Land daily precipitation (sum of 24 hourly values), 0.1° |
| `python -m physiofire.download.cems_fwi --year 2025 --months 8` | CEMS fire danger reanalysis, August 2025 (reference FWI) |

Manual downloads (`docs/data_sources.md`): EFFIS burnt-area perimeters (`effis.raw_dir`), FIRMS VIIRS archives for Spain and Portugal (`firms.raw_dir`), ESFire30 (`epoch.esfire30.raw_dir`), FirEUrisk fuel map (`epoch.fuel.file`), Natural Earth admin-0 countries 1:10m (`data/raw/naturalearth/`, Fig. 1 only).

## 2. Gridded inputs and meteorological indices

| Command | Output |
| --- | --- |
| `python -m physiofire.preprocess.troposif_grid --start YYYY-01-01 --end YYYY-12-31 --grids fine` for each year (2018 from 05-01) | Daily footprint-weighted SIF on the grid (`data/interim/troposif_grid/troposif_sif_fine_*.nc`) |
| `python -m physiofire.preprocess.fwi --start 2017-01-01 --end 2025-12-31` | FWI System (FFMC, DMC, DC, ISI, BUI, FWI), continuous from 1 January 2017 (`data/interim/era5land_fwi/`) |
| `python -m physiofire.preprocess.aed --start 2017-01-01 --end 2025-12-31` | Daily ET₀ (`data/interim/era5land_aed/aed_era5land_*.nc`) |
| `python -m physiofire.preprocess.water_balance --years 1991 2025` | Daily P, ET₀ and P − ET₀ per year (`data/interim/spei/water_balance_YYYY.nc`) |
| `python -m physiofire.preprocess.aridity_era5land` | Aridity index P/ET₀ 1991–2020 (`data/interim/static/aridity_era5land_*.nc`) |
| `python -m physiofire.preprocess.fuel` | FirEUrisk fuel-type fractions per cell (`data/interim/static/fuel_fireurisk_*.nc`) |
| `python -m physiofire.screening_thresholds --classes shrubland wet_heath --tag shrubland --noise-factor 2` | Noise of SIF/APAR by bins of fPAR, PAR and footprint weight and the validity thresholds (`data/processed/screening/`) |
| `python -m physiofire.screening_summary` | Share of June–August cell-days removed by each threshold in the calibration cells (`data/processed/screening/shrubland/screening_summary.csv`) |

## 3. Fire sample and cells (2025 fire analysis)

| Command | Output |
| --- | --- |
| `Rscript R/effis_perimeters.R` | EFFIS perimeters of Spain and Portugal 2018–2026 (`data/interim/fires/effis_iberia_2018_2026.gpkg`) |
| `Rscript R/firms_clean.R` | Cleaned VIIRS active fires (`data/interim/firms/firms_iberia_clean.csv`) |
| `Rscript R/fire_candidates.R` | 2025 perimeters with ignition date (earliest of EFFIS, VIIRS, MCD64A1, VNP64A1) and coherence flag |
| `Rscript R/fire_shortlist.R` | Perimeters > 2000 ha with dates, flags and vegetation; also writes `shortlist_fires_2025.csv` |
| `Rscript R/epoch_cells.R data/interim/fires/shortlist_fires_2025.csv data/interim/fires/shortlist_cells_2025` | Burned and control cells of every short-listed fire |
| `Rscript R/fire_shortlist.R` (second run) | Adds the numbers of burned and control cells (`fire_shortlist_2025.csv`, `.md`) |
| `Rscript R/select_fires.R` | Fire table `data/fires/selected_fires.csv` (22 fires; columns `exclude`, `exclude_reason`) |
| `Rscript R/epoch_cells.R` | Burned and control cells of the selected fires (`data/processed/epoch/epoch_cells.csv`, `epoch_cells_status.csv`) |
| `Rscript R/timescale_cells.R` | Cells of the time-scale and onset analyses (`data/processed/timescale/cells.csv`) |
| `Rscript R/spei_daily.R [n_cores]` | Daily SPEI at 15–365 days for the ERA5-Land cells of the time-scale cells (`data/interim/spei/spei.nc`, `spei_clamped.csv`, `spei_params.rds`) |
| `Rscript R/eddi.R [n_cores]` | Daily EDDI at the same scales for the time-scale cells and the epoch cells (`data/interim/spei/eddi.nc`, `eddi_clamped.csv`) |
| `Rscript R/fires_spei3_spring.R` | Daily SPEI-3 of 2025 for the epoch cells and its April–May summary per fire (`data/processed/epoch/spei3_fires_2025_*.csv`) |

## 4. 2025 fire analysis (Section 2.6)

| Command | Output |
| --- | --- |
| `python -m physiofire.epoch --grid fine` | Standardised anomalies of every burned and control cell, days −60 to −1, masked from ignition (`data/processed/epoch/epoch_series_fine.csv`) |
| `Rscript R/epoch_analysis.R data/processed/epoch/epoch_series_fine.csv` | Burned − control differences with fire-level bootstrap, by stratum and country; per-fire daily means (`epoch_effects_*.csv`, `epoch_fire_days.csv`, `epoch_lead_times.csv`) |
| `Rscript R/epoch_report_2025.R` | Effects and lead times with bootstrap intervals for the reported series (`report2025_effects.csv`, `report2025_lead_times.csv`) |
| `python -m physiofire.report_valid_days` | Valid SIF/APAR cell-days in the pre-fire windows (`report2025_valid_days.csv`) |

`epoch.py` also computes series that are not reported (LOESS anomalies, Terra, Aqua and NBAR indices separately, SIF/APAR with fPAR persistence); the reported SIF/APAR is `sif_apar_nopersist` with the median-by-day-of-year series.

## 5. Time-scale analysis (Section 2.7)

| Command | Output (`data/processed/timescale/`, `timescale_sensitivity/`) |
| --- | --- |
| `python -m physiofire.timescale series` | Daily series of the 6,771 cells (`series.nc`) |
| `python -m physiofire.timescale analysis --workers N` | Optimal scale and lag per cell and variable with permutation p-values (`scale_lag_cells.csv`); scale (H1) and lag (H2) criteria by stratum (`hypotheses.csv`) |
| `python -m physiofire.timescale_report` | Summary tables and the radiation diagnostic (`summary_*.csv`, `par_diagnostic.csv`, `par_cells.csv`) |
| `python -m physiofire.timescale_sensitivity par` | Daily PAR of the cells (`par_series.nc`) |
| `python -m physiofire.timescale_sensitivity analysis --workers N` | Scale analysis with PAR-corrected SIF/APAR (`sensitivity_cells.csv`, `par_fit.csv`) |
| `python -m physiofire.timescale_sensitivity noise --workers N` | Noise-matched NDVI and EVI, five replicates (`noise_cells.csv`, `noise_fraction.csv`) |
| `python -m physiofire.timescale_sensitivity tests` | Scale criterion for both sensitivities (`tests.csv`, Table 2) |

## 6. Onset analysis (Section 2.8)

| Command | Output (`data/processed/onset_detection/`) |
| --- | --- |
| `python -m physiofire.onsets` | Drought onsets from daily SPEI-3 and events (`episodes.csv`) |
| `python -m physiofire.onset_detection` | Null windows, calibration, detections and comparisons (`calibration.csv`, `episode_detections.csv`, `comparison.csv`, `samples.csv`, `curves.csv`, `calibration_check.csv`, `summary.json`) |

`onset_detection` reads `series.nc` (time-scale analysis) and `par_series.nc` (PAR-corrected sensitivity).

## 7. Exploratory series and descriptive checks

| Command | Output |
| --- | --- |
| `python -m physiofire.explore_timeseries cells` | Cells of Fig. 4 and S1–S6, chosen by the rules of `explore_timeseries` (`data/interim/explore/explore_cells.csv`) |
| `Rscript R/explore_spei.R` | SPEI-3 of their ERA5-Land cells (`data/interim/explore/spei.nc`) |
| `python -m physiofire.explore_timeseries series` | Daily and smoothed anomalies (`explore_series.csv`) |
| `python -m physiofire.nbar_check` | EVI, NDVI and NIR anomalies of June 2025 from daily reflectance and NBAR in the 18 fire cells (`data/processed/nbar_check/`, Table S2) |
| `python -m physiofire.heathland_check` | CORINE 2018 composition of the heathland (FirEUrisk wet_heath) cells (`data/processed/epoch/heathland_check.csv`, Section 2.4) |

## 8. Checks of the FWI implementation

| Command | Output |
| --- | --- |
| `python -m physiofire.preprocess.fwi_cffdrs_sample` then `Rscript R/check_fwi_cffdrs.R` and `Rscript R/check_fwi_cffdrs.R data/interim/era5land_fwi/cffdrs_check_sample.csv 147.2` | Differences between xclim and cffdrs 1.9.2 in 34 cells, January–August 2025, with the cffdrs and the Van Wagner (1987) FFMC coefficients |
| `python -m physiofire.preprocess.fwi_cems_compare --fwi <FWI file> --cems data/raw/cems_fwi/cems_fwi_202508.nc` | Agreement with the CEMS reanalysis, August 2025 (`fwi_cems_compare_202508.csv`) |

## 9. Figures and tables

| Command | Output (`figures/`, `tables/`) |
| --- | --- |
| `Rscript R/figures/fig1_study_area.R` | Fig. 1 |
| `Rscript R/figures/fig2_methods_epoch.R` | Fig. 2 (design of the 2025 fire analysis; synthetic curves) |
| `Rscript R/figures/fig3_epoch.R` | Fig. 3 |
| `Rscript R/figures/fig4_explore.R` | Fig. 4 and Figs. S1–S6 |
| `Rscript R/figures/fig5_scales.R` | Fig. 5 |
| `Rscript R/figures/fig6_onset_timing.R` | Fig. 6 |
| `Rscript R/figures/figS7_secondary_scales.R` | Fig. S7 |
| `Rscript R/figures/all_figures.R` | All figures in one PDF |
| `Rscript R/figures/export_supplement.R` | Supplementary figures as 300 ppi PNG (`figures/supplement/`) |
| `Rscript R/figures/tables_S4_S7.R` | Supplementary Tables S4–S7 (Markdown) |

Figures follow the Elsevier artwork specifications (190 mm width, Arial 7 pt, vector PDF, TIFF at 1000 ppi for graphs and 500 ppi for maps).

## Article items and their sources

| Item | Produced by | File |
| --- | --- | --- |
| Table 1, Table S3 | Documentation of the datasets (`docs/data_sources.md`) | — |
| Table S1 | `epoch.fuel.classes` in `config/config.yaml` | — |
| Screening thresholds (Section 2.2) | `physiofire.screening_thresholds` | `data/processed/screening/` |
| Cell-days removed by the thresholds (Section 2.2) | `physiofire.screening_summary` | `screening_summary.csv` (row `Jun-Aug 2018-2026`) |
| Rejected Terra image (Section 2.2) | `physiofire.download.gee series` | `data/interim/gee/series/rejected_images.csv` |
| FWI checks (Section 2.3) | Step 8 | printed output, `fwi_cems_compare_202508.csv` |
| SPEI and EDDI clipping (Section 2.3) | `R/spei_daily.R`, `R/eddi.R`, `physiofire.timescale_report` | `summary_spei_clip.csv`, `eddi_clamped.csv` |
| CORINE composition of heathland cells (Section 2.4) | `physiofire.heathland_check` | `heathland_check.csv` |
| Fire sample (Section 2.6) | Step 3 | `data/fires/selected_fires.csv`, `epoch_cells.csv`, `epoch_cells_status.csv`, `fire_shortlist_2025.md` |
| Section 3.1, Fig. 3 | Step 4 | `report2025_effects.csv`, `report2025_lead_times.csv`, `report2025_valid_days.csv`, `epoch_fire_days.csv` |
| Spring SPEI-3 of 2025 (Section 3.1) | `R/fires_spei3_spring.R` | `spei3_fires_2025_spring.csv` |
| Table S2, June NIR anomalies (Section 3.1) | `physiofire.nbar_check` | `data/processed/nbar_check/` |
| Section 3.2, Fig. 5, Fig. S7 | Step 5 | `scale_lag_cells.csv`, `hypotheses.csv`, `summary_*.csv` |
| Table 2 | `physiofire.timescale` and `physiofire.timescale_sensitivity tests` | `hypotheses.csv` (H1), `tests.csv` (`H1_par_corrected`, `H1_noise_matched`) |
| PAR, AED and SPEI-1 correlations (Section 3.2) | `physiofire.timescale_report` | `par_diagnostic.csv` |
| Section 3.3, Fig. 6, Tables S4–S7 | Step 6 | `samples.csv`, `calibration.csv`, `calibration_check.csv`, `comparison.csv`, `curves.csv`, `episode_detections.csv` |
