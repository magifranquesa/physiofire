# Figure 2 (section 2.6): design of the 2025 fire analysis, with schematic timing and SYNTHETIC curves
# (no data). (a) Time line of one fire around ignition (day 0), rows in the order of the calculation: analysed window
# (days -60 to -1), masking from ignition, day-of-year median, 15-day backward mean ending on the evaluated day, SD
# of the anomaly (days before -60), and the fPAR composites cut before ignition, without persistence (as Fig. 3 and
# the lead times in the text: sif_apar_nopersist), which leaves the last days without SIF/APAR.
# (b) Lead-time rule of Eqs. (3)-(5) on two synthetic
# burned-minus-control differences in the sign expected for SIF/APAR (negative): one meets the criterion on every day
# from day -L to day -1, the other qualifies on some days but not on day -1 (L = 0).
# Usage (from the repository root): Rscript R/figures/fig2_methods_epoch.R

source("R/figures/style.R")
thr <- as.numeric(cfg$epoch$effect_threshold_sd)                  # 0.5 SD
TXT <- BASE_PT / ggplot2::.pt                                     # 7 pt in geom_text units (mm)
TXT_S <- (BASE_PT - 0.5) / ggplot2::.pt                           # 6.5 pt
ACC <- "#d95f02"

# ------------------------------------------------------------------------------------------------- (a) time line
rows <- c("Analysed window", "Masked data", "Day-of-year median", "15-day backward mean", "SD of the anomaly",
          "fPAR composites (4 days)")
yr <- setNames(rev(seq_along(rows)), rows)
x_left <- -100; x_right <- 22
bars <- tribble(
  ~row,                    ~x0,     ~x1,  ~fill,     ~lab,
  "Analysed window",       -60.5,   -0.5, "grey80",  "days −60 to −1",
  "Masked data",           -0.5,    x_right, "grey55", "all cells, from day 0",
  "Day-of-year median",    x_left,  -0.5, "grey90",
  "values within ±15 days of the day of year, all years before ignition (from May 2018)",
  "SD of the anomaly",     x_left,  -60.5, "grey90", "values before day −60",
  "15-day backward mean",  -34.5,   -19.5, ACC,      NA) |>
  mutate(y = yr[row])
y_bm <- yr[["15-day backward mean"]]; y_fp <- yr[["fPAR composites (4 days)"]]
# 4-day fPAR composites: those ending on or after ignition are removed before the daily interpolation, and fPAR is
# not extrapolated (no persistence, as in Fig. 3). Each composite is placed at 12:00 of its second day (x = start + 1,
# days drawn as unit tiles centred on integers), so with the last kept composite on days -6 to -3 SIF/APAR is missing
# on days -4 to -1 (2-5 days in the 2025 fires)
comp <- tibble(start = seq(-22, 2, by = 4)) |>
  mutate(end = start + 3, kept = end < 0, y = y_fp)
last_c <- max(comp$start[comp$kept]) + 1
pa <- ggplot() +
  geom_vline(xintercept = -0.5, linewidth = 0.4, colour = "black") +
  geom_rect(data = bars, aes(xmin = x0, xmax = x1, ymin = y - 0.28, ymax = y + 0.28, fill = I(fill)),
            colour = NA) +
  geom_text(data = filter(bars, !is.na(lab)), aes(x = pmax(x0, x_left) + 1, y = y + 0.45, label = lab),
            hjust = 0, vjust = 0, size = TXT_S, family = FONT, colour = "grey15") +
  annotate("segment", x = x_left + 3, xend = x_left, y = yr[c("Day-of-year median", "SD of the anomaly")],
           yend = yr[c("Day-of-year median", "SD of the anomaly")], linewidth = 0.3,
           arrow = arrow(length = unit(1.2, "mm"), type = "closed")) +
  # backward mean: label to the left of the bar, so it does not cross the ignition line
  annotate("text", x = -36, y = y_bm, hjust = 1, vjust = 0.5, size = TXT_S, family = FONT, colour = "grey15",
           label = "mean of the 15 days ending on the evaluated day (here day −20)") +
  geom_point(aes(x = -20, y = y_bm), size = 1.3, colour = "black") +
  geom_rect(data = comp, aes(xmin = start - 0.5, xmax = end + 0.5, ymin = y - 0.28, ymax = y + 0.28,
                             fill = I(ifelse(kept, "#bdbdbd", "white")), linetype = I(ifelse(kept, 1, 2))),
            colour = "grey30", linewidth = 0.25) +
  annotate("text", x = -24, y = y_fp, hjust = 1, vjust = 0.5, size = TXT_S, family = FONT, colour = "grey15",
           label = "grey: kept; dashed: ending on or after day 0, removed") +
  # days without fPAR (after the centre of the last kept composite), hence without SIF/APAR
  annotate("segment", x = last_c, xend = last_c, y = y_fp - 0.4, yend = y_fp + 0.4, linewidth = 0.3, colour = ACC) +
  annotate("rect", xmin = last_c + 0.5, xmax = -0.5, ymin = y_fp - 0.55, ymax = y_fp - 0.38, fill = ACC,
           alpha = 0.6) +
  annotate("text", x = last_c - 1, y = y_fp - 0.47, hjust = 1, vjust = 0.5, size = TXT_S, family = FONT,
           colour = ACC, label = "no fPAR after the centre of the last kept composite: no SIF/APAR") +
  annotate("text", x = 0.5, y = max(yr) + 0.75, label = "Ignition (day 0)", hjust = 0, size = TXT, family = FONT) +
  scale_y_continuous(breaks = yr, labels = names(yr), expand = expansion(add = c(0.9, 0.9))) +
  scale_x_continuous(breaks = seq(-90, 0, 15), labels = sub("-", "−", seq(-90, 0, 15), fixed = TRUE),
                     expand = expansion(add = 0)) +
  coord_cartesian(xlim = c(x_left, x_right), clip = "off") +
  labs(x = "Days relative to ignition", y = NULL) + theme_ms() +
  theme(panel.grid.major.y = element_blank(), axis.ticks.y = element_blank(),
        axis.text.y = element_text(size = BASE_PT, colour = "grey10"))

# --------------------------------------------------------------------------------------- (b) lead-time rule
# Sign expected for SIF/APAR (and NDVI, EVI): burned lower than controls; FWI and AED have the opposite sign.
t <- -60:-1
mk <- function(delta, hw, case) tibble(t = t, delta = delta, lo = delta - hw, hi = delta + hw, case = case)
c1 <- mk(-(1.0 / (1 + exp(-(t + 16) / 2.5)) + 0.04 * sin(t / 3)), 0.22 + 0.03 * cos(t / 5),
         "Sustained difference up to day −1")
c2 <- mk(-(0.85 * exp(-((t + 20) / 8)^2) + 0.04 * sin(t / 3)), 0.22 + 0.03 * cos(t / 5),
         "Difference not sustained to day −1")
cur <- bind_rows(c1, c2) |>
  mutate(case = factor(case, levels = unique(case)), ok = delta <= -thr & hi < 0)
lead <- cur |> group_by(case) |> arrange(desc(t), .by_group = TRUE) |>
  summarise(L = { r <- rle(ok); if (r$values[1]) r$lengths[1] else 0L }, .groups = "drop")
lab_l <- lead |> mutate(lab = sprintf("L = %d days", L), x = ifelse(L > 0, -L - 0.5, -30), y = -1.62)
lab_ok <- tibble(case = factor(levels(cur$case)[1], levels = levels(cur$case)), x = -59.5, y = 0.42,
                 lab = "days with Δ ≤ −0.5 SD and 95% interval below 0")
pb <- ggplot(cur, aes(t)) +
  geom_hline(yintercept = 0, linewidth = 0.3, colour = "grey60") +
  geom_hline(yintercept = -thr, linewidth = 0.3, linetype = "longdash", colour = "grey40") +
  geom_ribbon(aes(ymin = lo, ymax = hi), fill = "grey75", alpha = 0.7) +
  geom_line(aes(y = delta), linewidth = 0.5, colour = "black") +
  geom_point(data = filter(cur, ok), aes(y = 0.42), shape = 15, size = 0.9, colour = ACC) +
  geom_segment(data = filter(lab_l, L > 0), aes(x = -L - 0.5, xend = -0.5, y = -1.48, yend = -1.48),
               linewidth = 0.3, arrow = arrow(ends = "both", length = unit(1, "mm"), type = "closed")) +
  geom_text(data = lab_l, aes(x = x, y = y, label = lab), hjust = 0, vjust = 1, size = TXT, family = FONT) +
  annotate("text", x = -59.5, y = -thr - 0.06, label = "−0.5 SD", hjust = 0, vjust = 1, size = TXT_S,
           family = FONT, colour = "grey30") +
  geom_text(data = lab_ok, aes(x = x, y = y, label = lab), hjust = 0, vjust = 0.5, size = TXT_S, family = FONT,
            colour = ACC) +
  facet_wrap(~case, nrow = 1) +
  scale_x_continuous(breaks = c(-60, -45, -30, -15, -1), labels = c("−60", "−45", "−30", "−15", "−1"),
                     expand = expansion(add = 0.5)) +
  scale_y_continuous(limits = c(-1.85, 0.6), breaks = c(-1, -0.5, 0), labels = c("−1", "−0.5", "0")) +
  labs(x = "Days before ignition", y = "Burned − control, Δ (SD)") + theme_ms() +
  theme(panel.spacing.x = unit(6, "mm"))

# free(): panel (b) is not aligned with the long row labels of (a), so it uses the full width
p <- pa / free(pb) + plot_layout(heights = c(1, 1)) + tags_abc()
save_fig(p, "fig2_methods_epoch", WIDTH_DOUBLE, 125)
