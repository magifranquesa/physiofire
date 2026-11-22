# physiofire

Code and configuration of the study **"Drought sensitivity versus anticipation: satellite chlorophyll fluorescence and fire-prone conditions in the Iberian Peninsula"** (Franquesa, Torres-Vázquez, Otón, Halifa-Marín and Vicente-Serrano; manuscript in preparation).

The study tests whether TROPOMI solar-induced chlorophyll fluorescence normalised by absorbed PAR (SIF/APAR) detects water stress and fire-prone conditions earlier than MODIS greenness indices (NDVI, EVI) and the Fire Weather Index (FWI) in mainland Spain and Portugal, 2018–2025, on a 0.05° grid. It contains three analyses:

| Analysis | Article | Main modules |
| --- | --- | --- |
| 2025 fire analysis: burned versus matched control cells during the 60 days before 22 large fires of 2025 | Sections 2.6, 3.1; Figs. 2–4, S1–S5 | `R/fire_*.R`, `R/select_fires.R`, `R/epoch_*.R`, `physiofire.epoch` |
| Time-scale analysis: SPEI accumulation scale and lag of maximum correlation of SIF/APAR, NDVI and EVI | Sections 2.7, 3.2; Fig. 5, Table 2, Fig. S7 | `physiofire.timescale`, `physiofire.timescale_sensitivity`, `physiofire.timescale_report` |
| Onset analysis: calibrated detection of sustained vegetation declines at drought onset | Sections 2.8, 3.3; Fig. 6, Tables S4–S7 | `physiofire.onsets`, `physiofire.onset_detection` |

- Article: reference and DOI will be added on publication.
- Processed data: Zenodo data record (DOI pending; see [data/README.md](data/README.md)).

## Repository layout

| Path | Content |
| --- | --- |
| `config/config.yaml` | Every parameter of the data processing and the analyses (region, grids, product versions, screening thresholds, anomaly method, fire selection and control matching, analysis settings, output folders). Read by Python and R |
| `src/physiofire/` | Python package: downloads (`download/`), gridding and meteorological indices (`preprocess/`), SIF/APAR chain (`indices.py`), anomalies and spike filter (`anomalies.py`), cell series of the 2025 fire analysis (`epoch.py`), time-scale analysis, drought onsets and onset detection, checks |
| `R/` | Fire sample (EFFIS, FIRMS, ignition dates, selection, burned and control cells), statistics of the 2025 fire analysis, daily SPEI and EDDI, FWI check against cffdrs |
| `R/figures/` | Figures 1–6 and S1–S7 and Supplementary Tables S4–S7 |
| `tests/`, `R/tests/` | Unit tests (synthetic data) of the Python modules and the R functions |
| `docs/workflow.md` | Full pipeline: commands in order, inputs and outputs of each step, and the script behind every figure, table and number of the article |
| `docs/data_sources.md` | Original datasets: versions, access, accounts and licences |
| `data/` | Inputs and outputs (not versioned except `data/fires/selected_fires.csv`, the fire table of the 2025 analysis); layout in [data/README.md](data/README.md) |
| `figures/`, `tables/` | Generated figures and tables (not versioned) |

## Software

- **Python 3.11** (conda-forge). `environment.yml` lists the packages; `environment.lock.yml` is the exact environment used (exported on Windows, win-64; on other platforms use `environment.yml`). Key versions: numpy 2.4.6, pandas 3.1.1, xarray 2026.9.0, xclim 1.0.0, statsmodels 0.15.0, earthengine-api 1.7.51, cdsapi 0.7.7.
- **R 4.6.1** (CRAN). Package versions pinned with renv in `renv.lock` (e.g. SPEI 1.8.1, sf, terra, ncdf4, ggplot2, patchwork, cffdrs 1.9.2).

```
conda env create -f environment.yml
conda activate physiofire
pip install -e . --no-deps
pytest
```

```r
install.packages("renv")
renv::restore()
```

R tests: `Rscript R/tests/test_spei.R`, `test_eddi.R`, `test_epoch.R`, `test_timescale.R` and `test_spei_run.R`. All commands run from the repository root.

## Data

Two entry points:

1. **From the processed data (recommended).** Download the Zenodo data record and unpack it in the repository root (paths are kept). It contains the daily cell series, SPEI and EDDI, static layers, the fire perimeters and burned and control cells used, and the result tables, so every analysis, figure and table can be re-run without downloading satellite or reanalysis data. See [data/README.md](data/README.md).
2. **From the original products.** All inputs are public (TROPOSIF, MODIS and VIIRS through Google Earth Engine, ERA5-Land, CEMS, EFFIS, FIRMS, ESFire30, FirEUrisk, CORINE, SRTM, Natural Earth). Downloads take several days and need accounts for Google Earth Engine, NASA Earthdata and the Copernicus CDS/EWDS ([docs/data_sources.md](docs/data_sources.md)). The EFFIS database is updated continuously, so the perimeters used (download of 7 November 2026) are provided in the data record.

## Reproducing the study

The complete sequence, with inputs and outputs of every step, is in [docs/workflow.md](docs/workflow.md). With the processed data in place:

```
# 2025 fire analysis (Figs. 3-4, S1-S5; Section 3.1)
Rscript R/epoch_analysis.R data/processed/epoch/epoch_series_fine.csv
Rscript R/epoch_report_2025.R

# Time-scale analysis (Fig. 5, Table 2, Fig. S7; Section 3.2)
python -m physiofire.timescale analysis --workers 8
python -m physiofire.timescale_report
python -m physiofire.timescale_sensitivity analysis --workers 8
python -m physiofire.timescale_sensitivity noise --workers 8
python -m physiofire.timescale_sensitivity tests

# Onset analysis (Fig. 6, Tables S4-S7; Section 3.3)
python -m physiofire.onsets
python -m physiofire.onset_detection

# Figures and tables
Rscript R/figures/fig1_study_area.R          # and fig2 ... fig6, figS7, fig4_explore (Fig. 4 and S1-S6)
Rscript R/figures/all_figures.R              # all figures in figures/all_figures.pdf
Rscript R/figures/tables_S4_S7.R             # tables/supplementary_tables_S4_S7.md
```

Figures are written to `figures/` (vector PDF, TIFF and PNG at the final size of the article), tables to `tables/`, and analysis results to the `out_dir` folders of `config/config.yaml` under `data/processed/`. The permutation tests of the time-scale analysis are the slowest step; `--workers` runs cells in parallel with identical results. Random seeds are fixed in the configuration (`random_seed: 42`).

## Credentials

None are stored in the repository.

- **Google Earth Engine:** set `gee.project` in `config/config.yaml` to your Cloud project registered for Earth Engine and authenticate with application-default credentials, for example `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform` (if the default client is blocked, add `--client-id-file=<your OAuth desktop client JSON>`). `physiofire.download.gee.initialize()` passes these credentials to `ee.Initialize`.
- **Copernicus CDS / EWDS:** personal access token in `~/.cdsapirc` (also used for the EWDS; accept the dataset licence on the EWDS web page once).
- **NASA Earthdata:** needed only to request the FIRMS archive download.

## Licence and citation

Code: MIT licence (`LICENSE`). Citation metadata: `CITATION.cff`. Data providers are acknowledged in [docs/data_sources.md](docs/data_sources.md).
