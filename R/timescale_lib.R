# Functions of the time-scale analysis (config timescale): cell selection, SPEI clipping and helpers.
# Tested with synthetic data in R/tests/test_timescale.R.

# Aridity class from the aridity index (epoch.static.aridity; classes: named list of [lower, upper) bounds)
aridity_class <- function(ai, classes) {
  out <- rep(NA_character_, length(ai))
  for (k in names(classes)) {
    b <- as.numeric(unlist(classes[[k]]))
    out[!is.na(ai) & ai >= b[1] & ai < b[2]] <- k
  }
  out
}

# Centre of the coarse cell (centres at multiples of res, e.g. ERA5-Land 0.1 deg) that contains each point
containing_centre <- function(x, res = 0.1) round(round(x / res) * res, 6)

# Stratum of a fuel class (strata: named list of class vectors); NA if none
class_stratum <- function(cls, strata) {
  out <- rep(NA_character_, length(cls))
  for (s in names(strata)) out[cls %in% unlist(strata[[s]])] <- s
  out
}

# Cell selection from a cell table with columns land_fraction, fuel_class, burned_any (TRUE if any burned area since
# timescale.cells.unburned_since by any source), aridity_index. Returns the selected rows with stratum, aridity
# class and the containing ERA5-Land cell.
select_timescale_cells <- function(ct, qcfg) {
  cc <- qcfg$cells
  keep <- !is.na(ct$land_fraction) & ct$land_fraction >= as.numeric(cc$min_land_fraction) &
    ct$fuel_class %in% unlist(cc$fuel_classes) & !is.na(ct$burned_any) & !ct$burned_any
  out <- ct[keep, ]
  out$stratum <- class_stratum(out$fuel_class, qcfg$strata)
  out$aridity_class <- aridity_class(out$aridity_index, qcfg$aridity_classes)
  out$lon01 <- containing_centre(out$lon); out$lat01 <- containing_centre(out$lat)
  out
}

# Clip every SPEI value to [-limit, +limit] (NULL = keep): infinite values (outside the support of the fitted
# distribution) and finite values beyond the limit alike, so that the ordering of the values is kept
clamp_spei <- function(x, limit) {
  if (is.null(limit)) return(x)
  pmin(pmax(x, -limit), limit)
}

# Counts of clipped values, infinite and finite separately (x = SPEI before clipping)
clip_counts <- function(x, limit) {
  fin <- is.finite(x)
  c(n_inf_low = sum(x == -Inf, na.rm = TRUE), n_inf_high = sum(x == Inf, na.rm = TRUE),
    n_finite_low = if (is.null(limit)) 0L else sum(fin & x < -limit),
    n_finite_high = if (is.null(limit)) 0L else sum(fin & x > limit))
}

# Put 29 February back as NA: x has 365 values per year for dates_noleap; returns values on dates_all
restore_feb29 <- function(x, dates_noleap, dates_all) {
  out <- rep(NA_real_, length(dates_all))
  out[match(dates_noleap, dates_all)] <- x
  out
}

# Path from the configuration: absolute paths are kept, relative ones are taken from the repository root
repo_path <- function(root, p) if (grepl("^([A-Za-z]:)?[/\\]", p)) p else file.path(root, p)
