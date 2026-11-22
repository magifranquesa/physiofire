# Daily Evaporative Demand Drought Index (EDDI; config eddi), the AED variable of the 2025 fire analysis and of the
# time-scale analysis. Parametric EDDI of Noguera et al. (2022, Int. J.
# Climatol. 42, 834-849): log-logistic fitted by unbiased PWM to accumulated reference evapotranspiration (ET0),
# here one fit per day of year (29 February removed) on 1991-2020, i.e. the daily SPEI function (R/spei_lib.R)
# applied to ET0 instead of P - ET0. Sign of Hobbins et al. (2016): positive = higher evaporative demand (no
# inversion). Values clipped to +-eddi$clip, as the SPEI. Checked on synthetic data in R/tests/test_eddi.R.
#
# Cells: the ERA5-Land 0.1 deg cells containing the time-scale cells (cells.csv) and the cells of the
# 2025 fire analysis (epoch_cells.csv).
# Output: {eddi$out_file}: eddi_<scale>(time, cell) for the days of eddi$period, lon01, lat01;
#         eddi_clamped.csv next to it (clipped values per cell and scale, infinite and finite separately)
# Usage (from the repository root): Rscript R/eddi.R [n_cores]

source("R/config.R")
source("R/spei_lib.R")
source("R/timescale_lib.R")
suppressPackageStartupMessages({ library(readr); library(terra); library(parallel); library(ncdf4) })
cfg <- load_config(); root <- find_repo_root()
ed <- cfg$eddi; q <- cfg$timescale
args <- commandArgs(trailingOnly = TRUE)
n_cores <- if (length(args) >= 1) as.integer(args[1]) else max(1L, detectCores() - 2L)
scales <- as.integer(unlist(ed$scales_days)); ref <- as.integer(unlist(ed$reference)); limit <- as.numeric(ed$clip)
period <- as.Date(unlist(ed$period))

# ERA5-Land cells: time-scale analysis and 2025 fire analysis
qc <- read_csv(file.path(repo_path(root, q$out_dir), "cells.csv"), show_col_types = FALSE)
ep <- read_csv(file.path(root, cfg$epoch$out_dir, "epoch_cells.csv"), show_col_types = FALSE)
e5 <- unique(rbind(data.frame(lon01 = qc$lon01, lat01 = qc$lat01),
                   data.frame(lon01 = containing_centre(ep$lon), lat01 = containing_centre(ep$lat))))
e5 <- e5[order(e5$lat01, e5$lon01), ]; rownames(e5) <- NULL
xy <- as.matrix(e5[, c("lon01", "lat01")])
message(nrow(e5), " ERA5-Land cells (time-scale analysis: ", nrow(unique(qc[, c("lon01", "lat01")])), ")")

wb_dir <- repo_path(root, q$spei$out_dir)
y_first <- ref[1]; y_last <- as.integer(format(period[2], "%Y"))
E <- do.call(rbind, lapply(y_first:y_last, function(y) {
  r <- rast(file.path(wb_dir, sprintf("water_balance_%d.nc", y)), subds = "et0")
  v <- t(as.matrix(terra::extract(r, xy, method = "simple")))
  if (nrow(v) != length(seq(as.Date(sprintf("%d-01-01", y)), as.Date(sprintf("%d-12-31", y)), by = "day")))
    stop("unexpected number of days in ", y)
  v
}))
dates <- seq(as.Date(sprintf("%d-01-01", y_first)), as.Date(sprintf("%d-12-31", y_last)), by = "day")
stopifnot(nrow(E) == length(dates))
nl <- drop_feb29(seq_along(dates), dates)
En <- E[nl$x, , drop = FALSE]
in_out <- dates >= period[1] & dates <= period[2]

one_cell <- function(j) {
  if (all(is.na(En[, j]))) {                      # ERA5-Land cell without land data (coast): EDDI missing
    zero <- clip_counts(numeric(0), limit)
    res <- lapply(scales, function(s) list(eddi = rep(NA_real_, sum(in_out)), n = zero))
    names(res) <- paste0("eddi_", sprintf("%03d", scales))
    return(res)
  }
  res <- lapply(scales, function(s) {
    r <- spei_daily(En[, j], y_first, s, ref)     # log-logistic, ub-pwm, one fit per day of year
    v <- clamp_spei(r$spei, limit)
    list(eddi = restore_feb29(v, nl$dates, dates)[in_out], n = clip_counts(r$spei, limit))
  })
  names(res) <- paste0("eddi_", sprintf("%03d", scales))
  res
}
t0 <- Sys.time()
lib_paths <- .libPaths()
cl <- makeCluster(n_cores, setup_timeout = 300, rscript_args = "--no-init-file")
invisible(clusterCall(cl, function(p) .libPaths(p), lib_paths))
clusterExport(cl, c("En", "nl", "dates", "in_out", "scales", "ref", "limit", "y_first", "spei_daily", "roll_sum",
                    "clamp_spei", "clip_counts", "restore_feb29"))
clusterEvalQ(cl, suppressPackageStartupMessages(library(SPEI)))
res <- parLapply(cl, seq_len(ncol(En)), one_cell)
stopCluster(cl)
message(sprintf("EDDI for %d cells x %d scales in %.1f min", ncol(En), length(scales),
                as.numeric(difftime(Sys.time(), t0, units = "mins"))))

out_days <- dates[in_out]
tdim <- ncdim_def("time", "days since 1970-01-01", as.numeric(out_days))
cdim <- ncdim_def("cell", "", seq_len(nrow(e5)), create_dimvar = FALSE)
vars <- c(lapply(names(res[[1]]), function(v) ncvar_def(v, "1", list(tdim, cdim), NA, prec = "float",
                                                         longname = sprintf("daily EDDI, %s-day scale", sub("eddi_0*", "", v)),
                                                         compression = 4)),
          list(ncvar_def("lon01", "degrees_east", cdim, NA, prec = "double"),
               ncvar_def("lat01", "degrees_north", cdim, NA, prec = "double")))
f <- file.path(root, ed$out_file)
nco <- nc_create(f, vars)
for (v in names(res[[1]])) ncvar_put(nco, v, sapply(res, function(r) r[[v]]$eddi))
ncvar_put(nco, "lon01", e5$lon01); ncvar_put(nco, "lat01", e5$lat01)
ncatt_put(nco, 0, "method", sprintf(paste("EDDI: log-logistic, ub-pwm, one fit per day of year (29 Feb removed),",
                                          "reference %d-%d, SPEI package %s applied to accumulated ET0;",
                                          "sign of Hobbins et al. (2016), positive = higher demand;",
                                          "values clipped to +-%s"),
                                    ref[1], ref[2], as.character(packageVersion("SPEI")), limit))
nc_close(nco)
clamp_tab <- do.call(rbind, lapply(seq_along(res), function(j) cbind(
  data.frame(cell = j, lon01 = e5$lon01[j], lat01 = e5$lat01[j], scale_days = scales),
  do.call(rbind, lapply(res[[j]], function(r) r$n)))))
rownames(clamp_tab) <- NULL
write.csv(clamp_tab, file.path(dirname(f), "eddi_clamped.csv"), row.names = FALSE)
num <- setdiff(names(clamp_tab), c("cell", "lon01", "lat01", "scale_days"))
print(aggregate(clamp_tab[num], list(scale_days = clamp_tab$scale_days), sum))
message("wrote ", f)
