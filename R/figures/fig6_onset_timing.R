# Figure 6: calibrated detection of sustained vegetation declines at summer drought onsets, shrubland stratum
# (onset analysis, Section 2.8; double column).
# Inputs (python -m physiofire.onset_detection): {onset_detection.out_dir}/comparison.csv, episode_detections.csv
# and curves.csv. Main variant (strict null, 5 % null detection rate, own opportunities).
# (a) detection frequency by +30 days in the PAIRED episodes (both indicators evaluable), SIF/APAR and the reference,
#     with the mean expected null rate and the null-adjusted paired difference with its 95 % block-bootstrap CI.
# (b) difference in confirmation day (SIF/APAR - reference) in the pairs in which BOTH indicators detected a change,
#     with the median and its 95 % CI (from comparison.csv).
# (c) cumulative share of episodes with a confirmed detection by day, each indicator on ITS OWN evaluable episodes
#     (solid), and the share expected from the null windows of the same calibration classes (dashed).
# Panel (b): paired differences recomputed from episode_detections.csv as in physiofire.onset_detection.compare;
# their number and median are checked against comparison.csv.
# Usage (from the repository root): Rscript R/figures/fig6_onset_timing.R

source("R/figures/style.R")
od <- file.path(root, cfg$onset_detection$out_dir)
REF <- c(ndvi = "NDVI", evi = "EVI")
TXT <- (BASE_PT - 1) / .pt
lgl <- function(x) as.logical(toupper(as.character(x)))

cmp <- read_csv(file.path(od, "comparison.csv"), show_col_types = FALSE) |>
  filter(variant == "main", stratum == "shrubland", type == "all", indicator == "sif_apar") |>
  mutate(ref = REF[against])
ep <- read_csv(file.path(od, "episode_detections.csv"), show_col_types = FALSE) |>
  filter(stratum == "shrubland") |> mutate(across(starts_with("eval_"), lgl))

# --- (b) data and check ----------------------------------------------------------------------------------------------
lat <- bind_rows(lapply(names(REF), function(b) {
  ok <- ep$eval_sif_apar & ep[[paste0("eval_", b)]] & is.finite(ep$far_sif_apar) & is.finite(ep[[paste0("far_", b)]])
  da <- ep$day_sif_apar; db <- ep[[paste0("day_", b)]]
  k <- ok & is.finite(da) & is.finite(db)
  tibble(ref = REF[[b]], d = (da - db)[k], event = ep$event[k])
}))
chk <- lat |> group_by(ref) |> summarise(n = n(), events = n_distinct(event), median = median(d), .groups = "drop") |>
  left_join(cmp |> select(ref, n_both_detect, n_events_both, latency_median), by = "ref")
print(as.data.frame(chk))
stopifnot(all(chk$n == chk$n_both_detect), all(chk$events == chk$n_events_both),
          all(abs(chk$median - chk$latency_median) < 1e-9))

row_lab <- setNames(sprintf("vs %s", cmp$ref), cmp$ref)
ylev <- rev(unname(row_lab[REF]))

# --- (a) detection frequency, paired episodes ----------------------------------------------------------------------
fa <- bind_rows(cmp |> transmute(ref, who = "SIF/APAR", rate = detect_a),
                cmp |> transmute(ref, who = ref, rate = detect_b)) |>
  mutate(row = factor(row_lab[ref], levels = ylev))
NULL_LAB <- sprintf("Nominal null detection rate (%g%%)", 100 * cfg$onset_detection$far)
fa_lab <- cmp |> mutate(row = factor(row_lab[ref], levels = ylev), null = cfg$onset_detection$far,
                        lab = sprintf("ΔF = %+.2f [%+.2f, %+.2f]\n%d pairs, %d events",
                                      freq_diff, freq_lo, freq_hi, n_pairs, n_events))
pa <- ggplot(fa, aes(rate, row)) +
  geom_vline(data = fa_lab, aes(xintercept = null, linetype = NULL_LAB), colour = "grey40",
             linewidth = 0.3, key_glyph = "path") +
  geom_line(aes(group = row), colour = "grey70", linewidth = 0.4) +
  geom_point(aes(colour = who), size = 1.8) +
  geom_text(data = fa_lab, aes(x = 0.45, y = row, label = lab), hjust = 1, vjust = 0.5, size = TXT, family = FONT,
            lineheight = 0.9, colour = "grey20", nudge_y = 0.32) +
  scale_colour_manual(values = VAR_COL, breaks = c("SIF/APAR", "NDVI", "EVI"), name = NULL) +
  scale_linetype_manual(values = setNames("22", NULL_LAB), name = NULL) +
  scale_x_continuous(limits = c(0, 0.45), breaks = seq(0, 0.4, 0.1), labels = function(x) paste0(100 * x, "%")) +
  scale_y_discrete(expand = expansion(add = c(0.4, 0.8))) +
  labs(x = "Detected by day +30\n(paired episodes)", y = NULL,
       title = "Detection frequency") +
  theme_ms() + theme(legend.position = "bottom", legend.margin = margin(0, 0, 0, 0),
                     plot.title = element_text(size = BASE_PT + 0.5))

# --- (b) latency when both detect ------------------------------------------------------------------------------------
lb <- lat |> mutate(row = factor(row_lab[ref], levels = rev(ylev)))
lb_lab <- cmp |> mutate(row = factor(row_lab[ref], levels = rev(ylev)),
                        lab = sprintf("median %+.0f d [%+.0f, %+.0f]\n%d pairs, %d events", latency_median,
                                      latency_lo, latency_hi, n_both_detect, n_events_both))
pb <- ggplot(lb, aes(d)) +
  geom_rect(data = lb_lab, aes(xmin = latency_lo, xmax = latency_hi, ymin = -Inf, ymax = Inf), inherit.aes = FALSE,
            fill = "grey85") +
  geom_histogram(aes(fill = ref), binwidth = 3, boundary = 0, colour = NA, alpha = 0.85) +
  geom_vline(xintercept = 0, colour = "grey30", linewidth = 0.3) +
  geom_vline(data = lb_lab, aes(xintercept = latency_median), colour = "grey10", linetype = "22", linewidth = 0.4) +
  geom_text(data = lb_lab, aes(x = -44, y = Inf, label = lab), hjust = 0, vjust = 1.2, size = TXT, family = FONT,
            lineheight = 0.9, colour = "grey20", inherit.aes = FALSE) +
  facet_wrap(~row, ncol = 1) +
  scale_fill_manual(values = VAR_COL, guide = "none") +
  scale_x_continuous(breaks = seq(-40, 40, 20)) + coord_cartesian(xlim = c(-47, 47)) +
  labs(x = "SIF/APAR − reference confirmation day\n(days; > 0: SIF/APAR later)", y = "Pairs",
       title = "Timing when both indicators detect") +
  theme_ms() + theme(plot.title = element_text(size = BASE_PT + 0.5))

# --- (c) cumulative detection, own evaluable episodes --------------------------------------------------------------
cu <- read_csv(file.path(od, "curves.csv"), show_col_types = FALSE) |>
  filter(stratum == "shrubland", indicator %in% c("sif_apar", "ndvi", "evi")) |>
  mutate(var = factor(VAR_LAB[indicator], levels = c("SIF/APAR", "NDVI", "EVI")))
cu_n <- cu |> group_by(var) |> summarise(n = first(n), .groups = "drop") |>
  mutate(lab = sprintf("%s: %s cell–episodes", var, format(n, big.mark = ",")))
cu_long <- bind_rows(cu |> transmute(var, day, share = cum_detected, set = "Observed (drought onsets)"),
                     cu |> transmute(var, day, share = cum_null_expected, set = "Expected (null windows)"))
pc <- ggplot(cu_long, aes(day, share, colour = var, linetype = set)) +
  geom_vline(xintercept = 0, colour = "grey30", linewidth = 0.3) +
  geom_step(linewidth = 0.5) +
  annotate("text", x = -15, y = 0.38, hjust = 0, vjust = 1, size = TXT, family = FONT, colour = "grey20",
           lineheight = 0.95, label = paste(cu_n$lab, collapse = "\n")) +
  scale_colour_manual(values = VAR_COL, name = NULL) +
  scale_linetype_manual(values = c(`Observed (drought onsets)` = "solid", `Expected (null windows)` = "22"),
                        breaks = c("Observed (drought onsets)", "Expected (null windows)"), name = NULL) +
  guides(colour = guide_legend(order = 1, nrow = 1),
         linetype = guide_legend(order = 2, nrow = 1, override.aes = list(colour = "grey20"))) +
  scale_x_continuous(breaks = seq(-10, 30, 10)) +
  scale_y_continuous(labels = function(x) paste0(100 * x, "%"), limits = c(0, 0.4)) +
  labs(x = "Confirmation day relative to drought onset (days)",
       y = "Cumulative share of episodes\n(each indicator's evaluable episodes)", title = "Cumulative detection") +
  theme_ms() + theme(legend.position = "bottom", legend.box = "horizontal", legend.margin = margin(0, 6, 0, 6),
                     legend.box.spacing = unit(1, "mm"), legend.key.width = unit(6, "mm"),
                     plot.title = element_text(size = BASE_PT + 0.5))

p <- ((pa | pb) + plot_layout(widths = c(1, 1.15))) / pc + plot_layout(heights = c(1, 0.9)) + tags_abc()
save_fig(p, "fig6_onset_timing", WIDTH_DOUBLE, 125)
