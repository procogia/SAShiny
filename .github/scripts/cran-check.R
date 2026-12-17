# CRAN-like check of the R package, run by .github/workflows/R-CMD-check.yml.
#
# Usage: Rscript .github/scripts/cran-check.R <package dir> <results dir>
#
# Builds the package tarball and runs `R CMD check --as-cran` on it with the
# settings CRAN uses, then writes one JSON file of results for the summary job.
# Settings come from environment variables, so every platform runs the same code:
#
#   CHECK_LABEL      name of this platform in the results table (required)
#   CHECK_MANUAL     "true" to build and check the PDF manual (needs LaTeX)
#   CHECK_ERROR_ON   "warning" (default), "error" or "note": what fails the job
#   CHECK_REMOTE     "true" to run CRAN's incoming checks that need the network
#                    (CRAN version and URL lookups)
#
# NOT_CRAN is forced to "false", so tests that call skip_on_cran() skip here as
# they do on CRAN.

args <- commandArgs(trailingOnly = TRUE)
pkg <- if (length(args) >= 1L) args[[1L]] else "."
out_dir <- if (length(args) >= 2L) args[[2L]] else "check-results"

flag <- function(name, default = "false") {
  tolower(Sys.getenv(name, default)) %in% c("true", "1", "yes")
}
label <- Sys.getenv("CHECK_LABEL")
if (!nzchar(label)) stop("CHECK_LABEL is not set")
manual <- flag("CHECK_MANUAL")
error_on <- Sys.getenv("CHECK_ERROR_ON", "warning")
if (!error_on %in% c("error", "warning", "note")) stop("CHECK_ERROR_ON must be error, warning or note")

Sys.setenv(
  NOT_CRAN = "false",
  `_R_CHECK_CRAN_INCOMING_REMOTE_` = if (flag("CHECK_REMOTE")) "true" else "false"
)

no_manual <- if (manual) character() else "--no-manual"
started <- Sys.time()
res <- rcmdcheck::rcmdcheck(
  pkg,
  args = c("--as-cran", no_manual),
  build_args = c(no_manual, "--compact-vignettes=gs+qpdf"),
  error_on = "never",
  check_dir = "check"
)
minutes <- round(as.numeric(difftime(Sys.time(), started, units = "mins")), 1)

status <- if (length(res$errors)) {
  "FAIL"
} else if (length(res$warnings)) {
  "WARNING"
} else if (length(res$notes)) {
  "NOTE"
} else {
  "PASS"
}

# Keep each message short enough for a PR comment.
clip <- function(x, n = 2000L) {
  x <- as.character(x)
  ifelse(nchar(x) > n, paste0(substr(x, 1L, n), "\n[... cut, see the job log]"), x)
}

result <- list(
  label = label,
  r_version = paste(R.version$major, R.version$minor, sep = "."),
  r_status = R.version$status,
  platform = R.version$platform,
  manual = manual,
  remote = flag("CHECK_REMOTE"),
  status = status,
  errors = length(res$errors),
  warnings = length(res$warnings),
  notes = length(res$notes),
  minutes = minutes,
  messages = list(
    # I() keeps a single message as a JSON array under auto_unbox.
    errors = I(clip(res$errors)),
    warnings = I(clip(res$warnings)),
    notes = I(clip(res$notes))
  ),
  run_url = if (nzchar(Sys.getenv("GITHUB_RUN_ID"))) {
    sprintf(
      "%s/%s/actions/runs/%s",
      Sys.getenv("GITHUB_SERVER_URL"), Sys.getenv("GITHUB_REPOSITORY"), Sys.getenv("GITHUB_RUN_ID")
    )
  } else {
    ""
  }
)

dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
file <- file.path(out_dir, paste0(gsub("[^A-Za-z0-9._-]+", "-", label), ".json"))
jsonlite::write_json(result, file, auto_unbox = TRUE, pretty = TRUE)
cat(sprintf(
  "\n%s: %s (%d errors, %d warnings, %d notes) in %.1f min; results in %s\n",
  label, status, result$errors, result$warnings, result$notes, minutes, file
))

failed <- switch(error_on,
  error = result$errors > 0,
  warning = result$errors + result$warnings > 0,
  note = result$errors + result$warnings + result$notes > 0
)
if (failed) quit(status = 1L)
