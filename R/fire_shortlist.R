# Candidate large fires of one year (short list): CSV used by R/epoch_cells.R and R/select_fires.R, and a Markdown
# table for inspection (data/interim/fires/fire_shortlist_{year}.{csv,md}), and the fire list read by R/epoch_cells.R
# (data/interim/fires/shortlist_fires_{year}.csv: fire_id, country, ignition_date).
#
# From the candidate table (R/fire_candidates.R): perimeters above shortlist.min_area_ha, with the date of each
# source, the final ignition date and its source, the coherence and review flags, the vegetation (FirEUrisk fuel
# classes, main, and CORINE 2018 groups, support; fractions on the 0.05 deg grid, area-weighted over the cells
# overlapping the perimeter) and, if
# R/epoch_cells.R has been run on the short list, the number of burned cells and of valid control cells.
# Static data only: no vegetation or meteorological time series are extracted.
#
# Usage (from the repository root): Rscript R/fire_shortlist.R [year]   (default: fires$case_year)
# Run it twice: before and after `Rscript R/epoch_cells.R data/interim/fires/shortlist_fires_{year}.csv
# data/interim/fires/shortlist_cells_{year}`, which adds the burned-cell and control counts used by R/select_fires.R.

suppressPackageStartupMessages({
  library(dplyr)
  library(readr)
  library(sf)
  library(terra)
})
source("R/config.R")
source("R/epoch_lib.R")
cfg <- load_config()
root <- find_repo_root()
sc <- cfg$shortlist
args <- commandArgs(trailingOnly = TRUE)
year <- if (length(args)) as.integer(args[1]) else as.integer(cfg$fires$case_year)
out_dir <- file.path(root, cfg$effis$out_dir)

cand <- read_csv(file.path(out_dir, sprintf("fire_candidates_%d.csv", year)), show_col_types = FALSE,
                 col_types = cols(effis_id = col_character())) |>
  filter(burned_ha >= as.numeric(sc$min_area_ha))
gpkg <- list.files(out_dir, pattern = "^effis_iberia_[0-9]+_[0-9]+\\.gpkg$", full.names = TRUE)
per <- st_read(gpkg, quiet = TRUE) |> mutate(id = as.character(id)) |> filter(id %in% cand$effis_id)
per <- per[match(cand$effis_id, per$id), ]

# Vegetation fractions on the 0.05 deg grid, area-weighted over the cells overlapping the perimeter:
# FirEUrisk fuel classes (main: dominant class, stratum, control matching) and CORINE 2018 groups (support)
ec <- cfg$epoch
pv <- vect(st_transform(per, 4326))
perim_mean <- function(fr) {
  x <- terra::extract(fr, pv, exact = TRUE)
  x |> group_by(ID) |>
    summarise(across(all_of(names(fr)), ~ 100 * sum(.x * fraction, na.rm = TRUE) / sum(fraction)), .groups = "drop")
}
fuel_cls <- names(ec$fuel$classes)
fv <- perim_mean(vegetation_fractions(cfg, root, "fine", "fuel"))
fv$dominant <- fuel_cls[apply(as.matrix(fv[, fuel_cls]), 1, which.max)]
groups <- names(ec$corine$groups)
cv <- perim_mean(vegetation_fractions(cfg, root, "fine", "corine"))
names(cv)[-1] <- paste0("clc_", groups)
cv$clc_dominant <- groups[apply(as.matrix(cv[, paste0("clc_", groups)]), 1, which.max)]
veg <- fv |> left_join(cv, by = "ID")

# Burned cells and valid controls per fire (R/epoch_cells.R run on all short-listed perimeters; static data only)
cs_file <- file.path(out_dir, sprintf("shortlist_cells_%d", year), "epoch_cells_status.csv")
cs <- if (file.exists(cs_file)) read_csv(cs_file, show_col_types = FALSE, col_types = cols(fire_id = col_character()))
if (is.null(cs)) message("no ", cs_file, ": burned-cell and control columns left empty")

tab <- cand |> bind_cols(veg[match(seq_len(nrow(cand)), veg$ID), -1]) |>
  mutate(name = ifelse(is.na(commune), province, paste0(commune, " (", province, ")")),
         dominant_perimeter = dominant)
if (!is.null(cs)) {
  tab <- tab |> left_join(cs |> transmute(effis_id = fire_id, n_burned_cells = n_burned,
                                          n_controls = suppressWarnings(ifelse(grepl("^insufficient", status),
                                                              as.integer(sub(".*\\(([0-9]+)\\).*", "\\1", status)),
                                                              n_control)),
                                          cells_status = status, fire_veg), by = "effis_id")
  # the class used for matching and strata is the dominant class of the burned cells (R/epoch_cells.R);
  # the perimeter-weighted dominant is used only when the fire has no burned cells
  tab$dominant <- ifelse(is.na(tab$fire_veg), tab$dominant_perimeter, tab$fire_veg)
} else {
  tab$n_burned_cells <- NA_integer_; tab$n_controls <- NA_integer_; tab$cells_status <- NA_character_
  tab$fire_veg <- NA_character_
}
tab$stratum <- group_stratum(tab$dominant, ec$strata$fuel)
write_csv(tab, file.path(out_dir, sprintf("fire_shortlist_%d.csv", year)))
write_csv(tab |> transmute(fire_id = effis_id, country, ignition_date),
          file.path(out_dir, sprintf("shortlist_fires_%d.csv", year)))

fuel_lab <- c(closed_forest = "closed forest", open_forest = "open forest", shrubland = "shrubland",
              wet_heath = "heathland", grassland = "grassland", cropland = "cropland", nonfuel = "non-fuel")
veg_lab <- gsub("_", " ", setNames(groups, groups))
str_lab <- c(woodland = "forest", shrubland = "shrubland", grassland = "grassland", other = "other")

# --- Markdown -----------------------------------------------------------------------------------------------------
fmt_d <- function(d) ifelse(is.na(d), "—", format(as.Date(d), "%d/%m"))
fmt_p <- function(p) ifelse(is.na(p), "—", sprintf("%.0f", p))
flag <- function(f) ifelse(f, "**yes**", "no")
fmt_n <- function(n) ifelse(is.na(n), "—", as.character(n))
rows <- sprintf("| %d | %s | %s | %s | %s | %s | %s | %s | %s | **%s** (%s) | %s | %s | %s | %s | %s | %s | %s | %s (%s) | %s | %s | %s | %s | %s |",
                seq_len(nrow(tab)), tab$effis_id, tab$name, tab$country,
                formatC(round(tab$burned_ha), format = "d", big.mark = ","),
                fmt_d(tab$effis_first), fmt_d(tab$viirs_first), fmt_d(tab$mcd64a1_first), fmt_d(tab$vnp64a1_first),
                fmt_d(tab$ignition_date), gsub("\\+", ", ", tab$ignition_source),
                fmt_p(tab$closed_forest), fmt_p(tab$open_forest), fmt_p(tab$shrubland), fmt_p(tab$wet_heath),
                fmt_p(tab$grassland), fmt_p(tab$cropland), fmt_p(tab$nonfuel),
                paste0(fuel_lab[tab$dominant], ifelse(tab$dominant != tab$dominant_perimeter, "†", "")),
                str_lab[tab$stratum], veg_lab[tab$clc_dominant],
                fmt_n(tab$n_burned_cells), fmt_n(tab$n_controls),
                ifelse(tab$coherence_flag, sprintf("**yes** (%d VIIRS, %.1f %%)", tab$viirs_n_prior,
                                                   100 * tab$viirs_prior_frac), "no"),
                flag(tab$review_early))
md <- c(
  sprintf("# Candidate large fires of %d (EFFIS perimeters > %s ha)", year,
          formatC(as.numeric(sc$min_area_ha), format = "d", big.mark = ",")),
  "",
  sprintf("Generated with `Rscript R/fire_shortlist.R` from `data/interim/fires/fire_candidates_%d.csv`. Static information only: no vegetation or meteorological series are read.", year),
  "",
  "**Columns**",
  "",
  "- **Dates** (day/month, UTC): first date of each source inside the perimeter, between FIREDATE − 30 days and FINALDATE + 1 day. VIIRS: detections with `type = 0` and confidence not low.",
  "- **Ignition**: the earliest of the four sources; in brackets, the source(s) that set it.",
  "- **Fuel classes (FirEUrisk fuel map, 1 km, circa 2019; aggregated to 0.05°)**: percentage of each class, weighted by the perimeter area in each 0.05° cell. Cl. for. = closed forest (canopy cover ≥ 70 %; types 1122, 1212, 1302), Op. for. = open forest (15–70 %; 1121, 1211, 1301), Shrub = shrubland (21–23), Heath = heathland, wet and peat/semi-peat land (51–53), Grass = grassland (31–33), Crop = herbaceous and woody cropland (41, 42), Non-fuel = urban, water, bare soil and sparse vegetation (61, 62, 7). \"Dominant\" is the class with the largest area in the burned cells (≥ 25 % inside the perimeter, weighted by their burned fraction), used for control matching and strata; † = different from the dominant class of the whole perimeter (that of the percentages). Stratum: forest = closed or open forest, shrubland = shrubland or heathland, grassland = grassland. **CORINE**: dominant CORINE 2018 group (support; all groups in the CSV).",
  "- **Cells / Controls**: 0.05° cells with at least 25 % inside the perimeter, and valid control cells (at most 5 used; 3 required) by the rules in `config.yaml` (`epoch.controls`).",
  "- **Coherence**: VIIRS or MCD64A1/VNP64A1 activity inside the perimeter between 90 and 30 days before FIREDATE; in brackets, prior detections and their share of the total.",
  "- **Review**: ignition more than 3 days before FIREDATE without a coherence flag (possible merged perimeters).",
  "",
  "| # | EFFIS ID | Municipality (province) | Country | ha | EFFIS | VIIRS | MCD64A1 | VNP64A1 | Ignition (source) | Cl. for. % | Op. for. % | Shrub % | Heath % | Grass % | Crop % | Non-fuel % | Dominant (stratum) | CORINE | Cells | Controls | Coherence | Review |",
  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
  rows,
  ""
)
md_file <- file.path(out_dir, sprintf("fire_shortlist_%d.md", year))
writeLines(md, md_file, useBytes = TRUE)
message(sprintf("%d perimeters > %s ha -> %s", nrow(tab), sc$min_area_ha, md_file))
