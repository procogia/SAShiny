# Report-only CRAN submission checks, run by .github/workflows/R-CMD-check.yml.
#
# Usage: Rscript .github/scripts/cran-extras.R <package dir> <results dir>
#
# Checks the URLs in the package (CRAN notes broken or redirected links at
# submission) and its spelling against `Language:` in DESCRIPTION and
# inst/WORDLIST. Findings are reported as NOTEs and never fail the job: external
# sites go down, and a new word may only need adding to the WORDLIST.

args <- commandArgs(trailingOnly = TRUE)
pkg <- if (length(args) >= 1L) args[[1L]] else "."
out_dir <- if (length(args) >= 2L) args[[2L]] else "check-results"

notes <- character()

urls <- tryCatch(urlchecker::url_check(pkg, progress = FALSE), error = function(e) e)
if (inherits(urls, "error")) {
  notes <- c(notes, paste("URL check could not run:", conditionMessage(urls)))
} else if (nrow(urls)) {
  print(urls)
  notes <- c(notes, sprintf(
    "URL: %s (%s%s) in %s",
    urls$URL, urls$Status, ifelse(nzchar(urls$New), paste0(", moved to ", urls$New), ""),
    vapply(urls$From, paste, character(1), collapse = ", ")
  ))
}

words <- tryCatch(spelling::spell_check_package(pkg), error = function(e) e)
if (inherits(words, "error")) {
  notes <- c(notes, paste("Spelling check could not run:", conditionMessage(words)))
} else if (nrow(words)) {
  print(words)
  notes <- c(notes, sprintf(
    "Spelling: '%s' in %s (add it to inst/WORDLIST if it is correct)",
    words$word, vapply(words$found, paste, character(1), collapse = ", ")
  ))
}

result <- list(
  label = "URLs and spelling (report only)",
  r_version = paste(R.version$major, R.version$minor, sep = "."),
  r_status = R.version$status,
  platform = R.version$platform,
  report_only = TRUE,
  status = if (length(notes)) "NOTE" else "PASS",
  errors = 0L,
  warnings = 0L,
  notes = length(notes),
  messages = list(errors = I(character()), warnings = I(character()), notes = I(notes))
)
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
jsonlite::write_json(result, file.path(out_dir, "url-spelling.json"), auto_unbox = TRUE, pretty = TRUE)
cat(sprintf("\nURLs and spelling: %s (%d notes)\n", result$status, length(notes)))
