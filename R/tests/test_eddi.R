# Synthetic checks of the daily EDDI: the parametric EDDI of Noguera et al. (2022, IJC 42,
# 834-849) is the log-logistic (ub-pwm) standardisation of accumulated reference evapotranspiration, i.e. the daily
# SPEI function (R/spei_lib.R) applied to ET0 instead of P - ET0, with the sign of Hobbins et al. (2016): positive =
# higher evaporative demand. Checks: sign, ~N(0,1) in the reference period, reference-only fit, equality with
# qnorm(log-logistic CDF), and failed fits / non-finite values on a strictly positive series.
# Usage: Rscript R/tests/test_eddi.R
source("R/spei_lib.R")
suppressPackageStartupMessages(library(lmom))
ok <- function(cond, msg) { if (!isTRUE(cond)) stop("FAIL: ", msg); cat("ok -", msg, "\n") }
set.seed(7)

# Synthetic daily ET0 (mm/day): seasonal cycle 1-7 mm/day, multiplicative noise, always > 0, 35 years
ny <- 35; year0 <- 1991
doy <- rep(1:365, ny)
et0 <- (4 - 3 * cos(2 * pi * (doy - 15) / 365)) * exp(rnorm(365 * ny, 0, 0.25))
ok(all(et0 > 0), "synthetic ET0 strictly positive")

for (k in c(15, 90, 365)) {
  r <- spei_daily(et0, year0, k)
  acc <- roll_sum(et0, k)
  # sign: within each day of year, higher accumulated ET0 gives a higher index (Hobbins sign, no inversion)
  s <- matrix(r$spei, nrow = 365); a <- matrix(acc, nrow = 365)
  rho <- sapply(2:365, function(d) suppressWarnings(cor(s[d, ], a[d, ], method = "spearman", use = "complete.obs")))
  ok(min(rho, na.rm = TRUE) > 0.99, sprintf("k = %d: index increases with accumulated ET0 on every day of year", k))
  # reference period ~N(0,1) by day of year
  ref_cols <- (1991:2020) - year0 + 1
  m <- rowMeans(s[, ref_cols], na.rm = TRUE); sd_ <- apply(s[, ref_cols], 1, sd, na.rm = TRUE)
  ok(abs(mean(m, na.rm = TRUE)) < 0.05 && abs(mean(sd_, na.rm = TRUE) - 1) < 0.1,
     sprintf("k = %d: reference period ~N(0,1) (mean %.3f, SD %.3f)", k, mean(m, na.rm = TRUE), mean(sd_, na.rm = TRUE)))
  # failed fits and non-finite values
  n_fail <- sum(apply(r$coef, 2, function(p) any(!is.finite(p))))
  ok(n_fail == 0, sprintf("k = %d: no failed day-of-year fits (%d of 365)", k, n_fail))
  cat(sprintf("  k = %d: non-finite values %d of %d\n", k, sum(is.infinite(r$spei)), sum(!is.na(r$spei))))
}

# reference-only fit and response to a post-2020 increase in demand (+20 % ET0 from 2021)
k <- 30
r1 <- spei_daily(et0, year0, k)
et0b <- et0; post <- (2021 - year0) * 365 + 1; et0b[post:length(et0b)] <- 1.2 * et0b[post:length(et0b)]
r2 <- spei_daily(et0b, year0, k)
ok(isTRUE(all.equal(r2$coef, r1$coef)), "parameters depend only on the reference period")
ok(median(r2$spei[(post + k):length(et0)], na.rm = TRUE) > median(r1$spei[(post + k):length(et0)], na.rm = TRUE) + 1,
   "higher demand after 2020 gives a higher EDDI")

# transformation = qnorm(cdfglo(accumulated ET0, parameters of that day of year)): day 200 of 2023
acc <- roll_sum(et0, k); i <- (2023 - year0) * 365 + 200
ok(isTRUE(all.equal(r1$spei[i], qnorm(lmom::cdfglo(acc[i], r1$coef[, 200])))),
   "EDDI = qnorm(log-logistic CDF with the day-of-year parameters)")
cat("all EDDI checks passed\n")
