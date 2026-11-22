# Supplementary figures as PNG at 600 ppi in figures/supplement/, numbered in the order of the supplement:
#   figS1-figS5 = exploratory series of the other five fires (figS1_explore_* ... figS5_explore_*), figS6 = summer
#   2022 drought (figS6_explore_drought_2022), figS7 = optimal SPEI scale of SIF, SIF/PAR and fPAR
#   (figS7_secondary_scales).
# Same plots as the individual files (save_fig() in collect mode, as all_figures.R); same size, only the resolution
# changes. Nothing is recomputed.
# Usage (from the repository root): Rscript R/figures/export_supplement.R

collected <- new.env()
options(ms.collect = collected)
for (s in c("fig4_explore.R", "figS7_secondary_scales.R"))
  source(file.path("R/figures", s), local = new.env())
options(ms.collect = NULL)
source("R/figures/style.R")

# figS1 ... figS6 in the numbering of fig4_explore.R (the fires follow the rule of config explore_timeseries)
s16 <- sort(grep("^figS[1-6]_explore_", ls(collected), value = TRUE))
stopifnot(length(s16) == 6, grepl("_drought_", s16[6]))
order <- c(setNames(s16, sub("^(figS[0-9])_.*", "\\1", s16)), figS7 = "figS7_secondary_scales")
out_dir <- file.path(root, "figures/supplement")
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)
for (k in names(order)) {
  f <- get(order[[k]], envir = collected)
  ggsave(file.path(out_dir, paste0(k, ".png")), f$plot, width = f$width, height = f$height, units = "mm",
         dpi = 600, type = "cairo")
  message(sprintf("%s.png <- %s (%d x %d mm, 600 ppi)", k, order[[k]], f$width, f$height))
}
