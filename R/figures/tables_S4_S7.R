# Supplementary Tables S4-S7 of the onset analysis (calibrated detection at drought onset, Section 2.8): samples (S4),
# calibration (S5), calibration check (S6) and all comparisons, main and sensitivity variants (S7), written as
# Markdown to tables/supplementary_tables_S4_S7.md. Reads {onset_detection.out_dir}/*.csv; nothing is recomputed.
# Usage (from the repository root): Rscript R/figures/tables_S4_S7.R

source("R/config.R")
suppressPackageStartupMessages({ library(readr); library(dplyr) })
cfg <- load_config(); root <- find_repo_root()
od <- file.path(root, cfg$onset_detection$out_dir)
out <- file.path(root, "tables", "supplementary_tables_S4_S7.md")
dir.create(dirname(out), showWarnings = FALSE, recursive = TRUE)

IND <- c(sif_apar = "SIF/APAR", ndvi = "NDVI", evi = "EVI", sif_apar_corr = "SIF/APAR (PAR-corr.)")
ST <- c(shrubland = "Shrubland", forest = "Forest", grassland = "Grassland")
pc <- function(x, d = 1) ifelse(is.finite(x), formatC(100 * x, format = "f", digits = d), "–")
f2 <- function(x, d = 2) ifelse(is.finite(x), sub("^-", "−", formatC(x, format = "f", digits = d)), "–")
sg <- function(x, d = 2) ifelse(is.finite(x), sub("^-", "−", formatC(x, format = "f", digits = d, flag = "+")),
                                "–")
ci <- function(e, lo, hi, d = 2) ifelse(is.finite(e), sprintf("%s [%s, %s]", sg(e, d), sg(lo, d), sg(hi, d)), "–")
md <- function(df) {
  c(paste0("| ", paste(names(df), collapse = " | "), " |"),
    paste0("| ", paste(rep("---", ncol(df)), collapse = " | "), " |"),
    apply(df, 1, function(r) paste0("| ", paste(r, collapse = " | "), " |")))
}

# S4 samples -----------------------------------------------------------------------------------------------------
s <- read_csv(file.path(od, "samples.csv"), show_col_types = FALSE)
t1 <- s |> transmute(Season = tools::toTitleCase(season), Stratum = ST[stratum], `Cell-episodes` = n_episodes,
                     Events = n_events, `SIF/APAR (%)` = pc(evaluable_sif_apar), `NDVI (%)` = pc(evaluable_ndvi),
                     `EVI (%)` = pc(evaluable_evi),
                     `Pairs vs NDVI (events)` = ifelse(is.finite(pairs_ndvi), sprintf("%d (%d)", pairs_ndvi, events_ndvi), "–"),
                     `Pairs vs EVI (events)` = ifelse(is.finite(pairs_evi), sprintf("%d (%d)", pairs_evi, events_evi), "–"))

# S5 calibration ---------------------------------------------------------------------------------------------------
k <- read_csv(file.path(od, "calibration.csv"), show_col_types = FALSE) |> filter(variant == "main")
t2 <- k |> filter(indicator %in% names(IND)) |>
  arrange(match(stratum, names(ST)), month, match(indicator, names(IND))) |>
  transmute(Stratum = ST[stratum], `Onset month` = month.abb[month], Indicator = IND[indicator],
            `Null windows` = n_pool, Intercept = f2(intercept), `Slope on baseline` = f2(slope_b),
            `Baseline P1–P99` = sprintf("%s to %s", f2(b_p01), f2(b_p99)), `Pooled threshold` = f2(c_pool),
            `Coverage classes` = n_classes)

# S6 calibration check ------------------------------------------------------------------------------------------
ck <- read_csv(file.path(od, "calibration_check.csv"), show_col_types = FALSE)
t3 <- ck |> arrange(match(stratum, names(ST)), match(indicator, names(IND))) |>
  transmute(Stratum = ST[stratum], Indicator = IND[indicator], `Null windows` = n_null,
            `Null rate (%)` = pc(null_detect_rate),
            `Null rate by baseline tercile, low/mid/high (%)` = paste(pc(null_rate_b0), pc(null_rate_b1), pc(null_rate_b2), sep = " / "),
            `Episodes by baseline tercile (%)` = paste(pc(episode_share_b0, 0), pc(episode_share_b1, 0), pc(episode_share_b2, 0), sep = " / "),
            `Episodes outside null baseline P1–P99 (%)` = pc(episodes_outside_null_b_range))

# S7 comparisons ----------------------------------------------------------------------------------------------------
VAR <- c(main = "Main", common = "Common opportunities", far10 = "10% null rate", no_onset = "No-onset null",
         par_corrected = "PAR-corrected SIF/APAR")
TY <- c(all = "All", entry = "Entries", intensification = "Early intensifications")
cm <- read_csv(file.path(od, "comparison.csv"), show_col_types = FALSE) |>
  arrange(match(stratum, names(ST)), match(against, c("ndvi", "evi")), match(variant, names(VAR)), match(type, names(TY)))
t4 <- cm |> transmute(Stratum = ST[stratum], Reference = toupper(against), Variant = VAR[variant], Episodes = TY[type],
                      `Pairs (events)` = sprintf("%d (%d)", n_pairs, n_events),
                      `Detected: SIF/APAR / ref. (%)` = paste(pc(detect_a), pc(detect_b), sep = " / "),
                      `Expected null: SIF/APAR / ref. (%)` = paste(pc(far_a), pc(far_b), sep = " / "),
                      `ΔF [95% CI]` = ci(freq_diff, freq_lo, freq_hi),
                      `Both detect (events)` = sprintf("%d (%d)", n_both_detect, n_events_both),
                      `Median latency, d [95% CI]` = ci(latency_median, latency_lo, latency_hi, 1),
                      `SIF/APAR first (%)` = pc(share_a_first, 0))

txt <- c(
  "# Supplementary Tables S4-S7: calibrated detection at drought onset", "",
  "Generated by `R/figures/tables_S4_S7.R` from the outputs of `python -m physiofire.onset_detection`.", "",
  "## Table S4. Samples", "",
  "Drought-onset cell-episodes in events, by season of the cell onset. Evaluable: baseline with at least 8 daily observations in days −60 to −31 and no stretch longer than 15 days without an eligible run start in days −30 to +16. Pairs: summer episodes evaluable and calibrated for SIF/APAR and the reference. Spring is not evaluated (optical series too sparse).", "",
  md(t1), "",
  "## Table S5. Calibration (strict null, 5% null detection rate)", "",
  "Null windows: pseudo-onsets on the 1st and 15th of May–October with SPEI-3 ≥ −1 on every day from −60 to +30, pooled over the onset month ± 1. The drop statistic D (minimum over eligible runs of run maximum minus baseline) was regressed on the baseline level in the null windows only; thresholds are the 5% quantiles of the residual within coverage classes (terciles of baseline observations × terciles of the share of eligible starts, at least 300 windows per class). Pooled threshold: the same quantile over the whole pool (shown for reference).", "",
  md(t2), "",
  "## Table S6. Calibration check", "",
  "Full detector applied to the summer null windows with the thresholds of their own month and class: realised detection rate overall and by tercile of the baseline level (terciles of the null windows), share of drought episodes in each tercile, and share of episodes whose baseline lies outside the 1–99% range of the null windows of their calibration pool.", "",
  md(t3), "",
  "## Table S7. Comparisons of SIF/APAR with NDVI and EVI (summer)", "",
  "Pairs: episodes evaluable and calibrated for both indicators. ΔF: paired difference in the share of episodes with a confirmed detection by day +30 minus the difference in the expected null rates (> 0: SIF/APAR more frequent). Latency: median difference in confirmation day (SIF/APAR − reference; > 0: SIF/APAR later), only in pairs in which both indicators detected a change; it does not describe the episodes without a detection. 95% intervals: 2000 bootstrap replicates of blocks of year × 1° tile. Latency not estimated with fewer than 10 such pairs. Entries/early intensifications: descriptive split by SPEI-3 on the day before onset (≥ −1 / < −1).", "",
  md(t4), "")
writeLines(txt, out, useBytes = TRUE)
message("wrote ", out)
